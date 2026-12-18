"""The Wing's data (decision 0154): Fox's seven sections, read only."""

import inspect
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from estate.ops import indepth_wing
from estate.runtime import approvals, jobs, selfmem, ship, tree
from estate.runtime.gordon import store

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
KEYS = ("vitals", "did", "works", "over_time", "learned", "handoffs", "rules")
AT = "2026-12-11T09:00:00+00:00"
END = "2026-12-11T10:00:00+00:00"


def _listing(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")) if root.exists() else []


def _jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _insert(conn, table: str, **values) -> None:
    conn.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' for _ in values)})",
                 tuple(values.values()))


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    card = approvals.Store(home).queue(ship.MERGE_TOOL, {"pr": 41, "job": 1}, said="ship it")
    with closing(sqlite3.connect(home / "approvals.db")) as conn, conn:
        conn.execute("UPDATE requests SET created_at = ?", (END,))
    with closing(sqlite3.connect(home / "state.db")) as conn, conn:
        conn.executescript(jobs.SCHEMA)
        _insert(conn, "jobs", id=1, agent="fox", brief="first", status=jobs.LIVE, pr=41, card=card,
                recipe_id=1, followed="yes", created_at=AT, updated_at=END, started_at=AT, ended_at=END,
                tokens_in=1000, tokens_out=100, tokens_cached=400)
        _insert(conn, "jobs", id=2, agent="fox", brief="second", status=jobs.NEEDS_YOU, reason="a question",
                created_at=AT, updated_at=END)
        _insert(conn, "jobs", id=3, agent="alfred", brief="not his", status=jobs.LIVE,
                created_at=AT, updated_at=END)
        _insert(conn, "slices", job_id=1, name="data", files='["a.py"]', model=jobs.SONNET, steps=9,
                minutes=12.5, step_ups=1, verdict=tree.MERGED, created_at=END, started_at=AT, ended_at=END,
                tokens_in=500, tokens_out=50, tokens_cached=200)
        _insert(conn, "slices", job_id=2, name="page", model=tree.HAIKU, verdict=tree.BACK, created_at=END)
    _jsonl(home / "usage.jsonl", [
        {"ts": "2026-12-11T09:30:00+00:00", "agent": "fox", "model": jobs.SONNET, "kind": "subagent",
         "turn_id": "", "subagent": "writer:data", "in": 500, "out": 50, "cached": 200},
    ])
    _jsonl(home / "traces" / "2026-12-11.jsonl", [
        {"type": "llm", "agent": "fox", "worker": "data", "ts": AT, "model": jobs.SONNET},
        {"type": "tool", "agent": "fox", "worker": "data", "ts": AT, "tool": "bash", "ok": False},
    ])
    monkeypatch.setattr(store, "now", lambda: END, raising=False)
    store.record(home, "review", "PR 41", "pass", item="overall", deterministic=False, reason="sound")
    with closing(sqlite3.connect(home / "gordon" / store.DB)) as conn, conn:
        conn.execute("UPDATE verdicts SET created_at = ?", (END,))
    (home / "self").mkdir()
    with closing(sqlite3.connect(home / "self" / "self.db")) as conn, conn:
        conn.executescript(selfmem.SCHEMA)
        _insert(conn, "skills", id=1, name="add a page", when_to_use="a page", steps="[]", evidence="job 1",
                created_at=AT, status="proven")
        _insert(conn, "skills", id=2, name="a self skill", when_to_use="x", steps="[]", evidence="y",
                created_at=AT)
    _jsonl(home / "agents" / "fox" / "audits" / "2026-12-10.md", [])
    return home


@pytest.mark.parametrize("made", [False, True])
def test_an_empty_home_is_all_none_and_writes_nothing(tmp_path, made):
    home = tmp_path / "home"
    if made:
        home.mkdir()
    before = _listing(tmp_path)
    out = indepth_wing.sections(home, now=NOW)
    assert _listing(tmp_path) == before
    assert out["sections"] == dict.fromkeys(KEYS)
    assert out["picker"] == {"unit": "job", "options": [], "picked": None}
    assert indepth_wing.NO_STORE in out["gaps"]


def test_a_board_with_no_job_of_his_is_all_none(tmp_path):
    with closing(sqlite3.connect(tmp_path / "state.db")) as conn, conn:
        conn.executescript(jobs.SCHEMA)
    out = indepth_wing.sections(tmp_path, now=NOW)
    assert out["sections"] == dict.fromkeys(KEYS)
    assert indepth_wing.NO_JOB in out["gaps"]


def test_a_full_home_fills_every_section_and_the_picker(home):
    before = _listing(home)
    out = indepth_wing.sections(home, now=NOW)
    assert _listing(home) == before
    s = out["sections"]
    assert tuple(s) == KEYS and all(s[k] for k in KEYS)
    assert out["picker"] == {"unit": "job", "picked": "2",
                             "options": [{"id": "2", "label": "Job 2, needs you"},
                                         {"id": "1", "label": "Job 1, live"}]}
    tiles = {t["key"]: t["value"] for t in s["vitals"]["tiles"]}
    assert len(s["vitals"]["tiles"]) == 14
    assert (tiles["moved"], tiles["live"], tiles["waiting"], tiles["slices"]) == (2, 1, 1, 2)
    assert (tiles["tokens"], tiles["cache_hit"], tiles["proven"]) == (350, 40.0, 1)
    assert tiles["dollars"] > 0
    assert tiles["rollbacks"] is None and tiles["tests_added"] is None and tiles["builders"] is None
    assert [lane["job"] for lane in s["did"]["lanes"]] == [2, 1]
    build = next(x for x in s["over_time"]["stages"] if x["stage"] == "build")
    assert (build["tokens"], build["calls"], build["failures"]) == (350, 1, 1)
    assert s["learned"] == {"recipes": [{"name": "add a page", "status": "proven", "stale": None}],
                            "audits": [{"name": "2026-12-10.md", "day": "2026-12-10"}]}
    assert {f["key"]: f["count"] for f in s["handoffs"]["flows"]}["reviews"] == 1
    assert any("Donna" in g for g in out["gaps"])


def test_pick_opens_the_other_job_and_an_unknown_pick_the_latest(home):
    works = indepth_wing.sections(home, now=NOW, pick="1")["sections"]["works"]
    assert works["job"]["id"] == 1
    (built,) = works["slices"]
    assert built["rungs"] == ["Haiku", "Sonnet"] and built["tokens"] == 350 and built["files"] == ["a.py"]
    assert works["recipe"]["name"] == "add a page"
    assert works["review"] == {"verdict": "pass", "reason": "sound", "at": END}
    assert works["card"] == {"status": "pending", "at": END, "pr": 41}
    assert [(x["stage"], x["tokens"]) for x in works["spend"]] == [("build", 350)]
    assert indepth_wing.sections(home, now=NOW, pick="99")["picker"]["picked"] == "2"


def test_no_slices_table_reads_none_not_zero_and_sent_back_is_a_gap(home):
    with closing(sqlite3.connect(home / "state.db")) as conn, conn:
        conn.execute("DROP TABLE slices")
    out = indepth_wing.sections(home, now=NOW)
    tiles = {t["key"]: t["value"] for t in out["sections"]["vitals"]["tiles"]}
    assert tiles["slices"] is None and tiles["step_ups"] is None and tiles["build_time"] is None
    assert any("slices are not recorded" in g for g in out["gaps"])
    flows = {f["key"]: f["count"] for f in out["sections"]["handoffs"]["flows"]}
    assert flows["sent_back"] is None
    assert any("sent back is not recorded" in g for g in out["gaps"])


def test_a_null_token_column_reads_none(home):
    works = indepth_wing.sections(home, now=NOW, pick="2")["sections"]["works"]
    assert works["job"]["tokens"] is None
    assert works["slices"][0]["tokens"] is None
    assert works["review"] is None and works["card"] is None


def test_every_database_is_opened_read_only():
    source = inspect.getsource(indepth_wing)
    assert "sqlite3.connect(" not in source
    assert "mode=ro" in inspect.getsource(indepth_wing.read_only)
    for writer in ("jobs.ensure", "jobs.connect", "SelfMemory(", "approvals.Store", "store.record"):
        assert writer not in source


def test_no_em_dashes_or_emojis():
    # Built from code points, so this file holds none of what it looks for.
    banned = f"[{chr(0x2014)}{chr(0x1F300)}-{chr(0x1FAFF)}{chr(0x2600)}-{chr(0x27BF)}]"
    for text in (inspect.getsource(indepth_wing), Path(__file__).read_text(encoding="utf-8")):
        assert not re.search(banned, text)
