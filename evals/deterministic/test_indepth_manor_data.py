"""The Manor's data (decision 0155): Alfred's seven sections, read only."""

import inspect
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from estate import db
from estate.config import Settings
from estate.ops import indepth_manor
from estate.runtime import approvals, inbox_sorter, model_router, selfmem

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
KEYS = ("vitals", "did", "works", "over_time", "learned", "handoffs", "rules")
MODEL = model_router.TABLE["standard"]


def _at(day: int, clock: str = "00:00:00") -> str:
    return f"2026-12-{day:02d}T{clock}+00:00"


def _listing(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")) if root.exists() else []


def _jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _insert(conn, table: str, **values) -> None:
    conn.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' for _ in values)})",
                 tuple(values.values()))


def _turn(agent: str | None, turn_id: str, start: str, end: str, channel: str, inside: list[dict]) -> list[dict]:
    """One traced turn. With no agent the lines are untagged, as an old trace is."""
    rows = [{"type": "turn_start", "ts": start, "turn_id": turn_id, "user_message": f"ask {turn_id}"},
            {"type": "channel", "ts": start, "channel": channel},
            *({"ts": start, **ev} for ev in inside),
            {"type": "turn_end", "ts": end, "iterations": 1, "reply": f"reply {turn_id}"}]
    return [{**r, "agent": agent} if agent else r for r in rows]


def _traces(home: Path) -> None:
    llm = {"type": "llm", "kind": "loop", "model": MODEL}
    rows = [
        *_turn("alfred", "t1", _at(10, "08:00:00"), _at(10, "08:00:05"), "cli", [
            {**llm, "usage": {"in": 100, "out": 10}}]),
        *_turn("alfred", "t2", _at(11, "09:00:00"), _at(11, "09:00:30"), "phone", [
            {"type": "memory_injected", "facts": 2, "episodes": 0},
            {**llm, "usage": {"in": 1000, "out": 100, "cached": 400}},
            {"type": "tool", "tool": "read_mail", "ok": True, "duration_ms": 120},
            {"type": "tool", "tool": "send_mail", "ok": False, "duration_ms": 80},
            {**llm, "usage": {"in": 1500, "out": 50, "cached": 1000}}]),
        *_turn("fox", "f1", _at(11, "09:30:00"), _at(11, "09:31:00"), "workshop", [
            {"type": "tool", "tool": "bash", "ok": False, "duration_ms": 5}]),
        *_turn(None, "u1", _at(11, "09:40:00"), _at(11, "09:41:00"), "cli", [
            {"type": "tool", "tool": "read_mail", "ok": True, "duration_ms": 5}]),
        *_turn("alfred", "t3", _at(11, "10:00:00"), _at(11, "10:00:10"), "phone", [
            {"type": "memory_injected", "facts": 0, "episodes": 0},
            {**llm, "usage": {"in": 800, "out": 40}},
            {"type": "tool", "tool": "delegate_task", "ok": True, "duration_ms": 300}]),
        {"type": "consolidation", "agent": "alfred", "ts": _at(11, "10:01:00")},
    ]
    _jsonl(home / "traces" / "2026-12-11.jsonl", rows)
    blocks = [{"type": "soul", "tokens": 300, "in_cached_prefix": True},
              {"type": "tools", "tokens": 500, "in_cached_prefix": True},
              {"type": "tools", "tokens": 100, "in_cached_prefix": False},
              {"type": "user", "tokens": 20, "in_cached_prefix": False}]
    _jsonl(home / "traces" / "manifests" / "2026-12-11.jsonl", [
        {"type": "context_manifest", "agent": "fox", "turn_id": "t2", "call_index": 0, "kind": "loop",
         "blocks": [{"type": "soul", "tokens": 9999, "in_cached_prefix": False}]},
        {"type": "context_manifest", "agent": "alfred", "turn_id": "t2", "call_index": 1, "kind": "loop",
         "blocks": [{"type": "history", "tokens": 7, "in_cached_prefix": False}]},
        {"type": "context_manifest", "agent": "alfred", "turn_id": "t2", "call_index": 0, "kind": "loop",
         "blocks": blocks},
    ])


def _ledgers(home: Path) -> None:
    spent = {"ts": _at(11, "09:00:30"), "agent": "alfred", "model": MODEL, "kind": "turn", "turn_id": "t2",
             "in": 2500, "out": 150, "cached": 1400}
    _jsonl(home / "usage.jsonl", [
        spent, spent,                                            # the same turn row written twice
        {**spent, "ts": _at(11, "10:00:10"), "turn_id": "t3", "in": 800, "out": 40, "cached": 0},
        {**spent, "agent": "fox", "turn_id": "f1", "in": 90000, "out": 9000, "cached": 0},
        {"ts": _at(11, "09:41:00"), "model": MODEL, "turn_id": "u1", "in": 70000, "out": 7000},
    ])
    _jsonl(home / "routing.jsonl", [
        {"ts": _at(11, "09:00:00"), "turn_id": "t2", "size": "standard", "pick": MODEL, "used": MODEL,
         "escalated": True, "sticky": False},
        {"ts": _at(11, "10:00:00"), "turn_id": "t3", "size": "quick", "pick": MODEL, "used": MODEL,
         "escalated": False, "sticky": True},
    ])


def _memory(home: Path) -> None:
    with closing(sqlite3.connect(home / "state.db")) as conn, conn:
        conn.executescript(db.SCHEMA)
        fact = {"subject": "Mr Nair", "learnt_at": _at(1)}
        _insert(conn, "facts", id=1, content="tea at four", **fact)
        _insert(conn, "facts", id=2, content="lives in Pune", valid_to=_at(9), superseded_by=3, **fact)
        _insert(conn, "facts", id=3, content="lives in Mumbai", subject="Mr Nair", learnt_at=_at(9))
        # forgotten: closed with no successor, one before a week ago and one after
        _insert(conn, "facts", id=4, content="forgotten early", valid_to=_at(2), **fact)
        _insert(conn, "facts", id=5, content="forgotten late", valid_to=_at(8), **fact)
        _insert(conn, "episodes", happened_at="2026-12-01", summary="a walk", created_at=_at(1))
        _insert(conn, "episodes", happened_at="2026-12-10", summary="a call", created_at=_at(10))
        _insert(conn, "pending_facts", subject="Mr Nair", content="likes jazz", reason="said once",
                created_at=_at(10))
    (home / "self").mkdir()
    with closing(sqlite3.connect(home / "self" / "self.db")) as conn, conn:
        conn.executescript(selfmem.SCHEMA)
        _insert(conn, "lessons", text="Check the diary first", evidence="t1", source="turn", confidence=0.5,
                created_at=_at(1), updated_at=_at(1))


@pytest.fixture
def home(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    _traces(home)
    _ledgers(home)
    _memory(home)
    with closing(sqlite3.connect(home / "approvals.db")) as conn, conn:
        conn.executescript(approvals.SCHEMA)
        _insert(conn, "requests", tool="send_mail", args="{}", created_at=_at(11, "09:00:10"),
                status="approved", decided_at=_at(11, "09:05:10"))
        _insert(conn, "requests", tool="set_alarm", args="{}", created_at=_at(11, "10:00:05"))
    with closing(sqlite3.connect(home / inbox_sorter.FILE)) as conn, conn:
        conn.executescript(inbox_sorter.SCHEMA)
        for mail, category, when in (("a", "bills", _at(11, "08:00:00")), ("b", "noise", _at(11, "08:00:00")),
                                     ("c", "reply", _at(1))):
            _insert(conn, "sorted", id=mail, category=category, why="rule", link="x", sorted_at=when)
    return home


def _tiles(out: dict) -> dict:
    return {t["key"]: t for t in out["sections"]["vitals"]["tiles"]}


@pytest.mark.parametrize("made", [False, True])
def test_an_empty_home_is_all_none_and_writes_nothing(tmp_path, made):
    home = tmp_path / "home"
    if made:
        home.mkdir()
    before = _listing(tmp_path)
    out = indepth_manor.sections(home, now=NOW)
    assert _listing(tmp_path) == before
    assert out["sections"] == dict.fromkeys(KEYS)
    assert out["picker"] == {"unit": "turn", "options": [], "picked": None}
    assert out["gaps"] == [indepth_manor.NO_STORE, *indepth_manor.ALWAYS_GAPS]


def test_a_trace_with_no_line_of_alfreds_is_no_store(tmp_path):
    home = tmp_path / "home"
    _jsonl(home / "traces" / "2026-12-11.jsonl", [
        *_turn("fox", "f1", _at(11, "09:30:00"), _at(11, "09:31:00"), "workshop", []),
        *_turn(None, "u1", _at(11, "09:40:00"), _at(11, "09:41:00"), "cli", [])])
    out = indepth_manor.sections(home, now=NOW)
    assert out["sections"] == dict.fromkeys(KEYS)
    assert out["gaps"][0] == indepth_manor.NO_STORE


def test_a_filled_read_writes_nothing_and_fills_every_section(home, tmp_path):
    before = _listing(tmp_path)
    out = indepth_manor.sections(home, now=NOW, pick="t2")
    assert _listing(tmp_path) == before
    assert tuple(out["sections"]) == KEYS
    assert all(out["sections"][key] is not None for key in KEYS)
    assert out["gaps"] == list(indepth_manor.ALWAYS_GAPS)


def test_only_alfreds_lines_are_counted(home):
    out = indepth_manor.sections(home, now=NOW)
    tiles = _tiles(out)
    assert len(tiles) == 12
    assert (tiles["turns"]["value"], tiles["turns"]["baseline"]) == (2, 0.14)   # t1 is the week before
    assert tiles["tool_calls"]["value"] == 3          # Fox's bash and the untagged read are not his
    assert tiles["tool_fails"]["value"] == 1
    assert tiles["median_turn"]["value"] == 20.0
    assert tiles["escalated"]["value"] == 1
    assert tiles["memory_hit"]["value"] == 50.0
    assert tiles["approvals"]["value"] == 2
    assert tiles["mail_sorted"]["value"] == 2
    assert tiles["claims_ok"]["value"] is None
    did = out["sections"]["did"]
    assert did["channels"] == [{"channel": "phone", "count": 2}]
    assert [row["turn"] for row in did["logbook"]] == ["t3", "t2"]
    assert did["logbook"][1] == {
        "turn": "t2", "at": _at(11, "09:00:00"), "channel": "phone", "route": "standard", "tools": 2,
        "tokens": 1250, "seconds": 30.0, "outcome": "tool failed"}
    assert did["routes"] == [{"route": "quick", "count": 1}, {"route": "standard", "count": 1},
                             {"route": "deep", "count": 0}]
    assert (did["escalated"], did["sticky"]) == (1, 1)
    assert {row["category"]: row["count"] for row in did["inbox"]}["bills"] == 1
    tools = {row["tool"]: row for row in out["sections"]["over_time"]["tools"]}
    assert sorted(tools) == ["delegate_task", "read_mail", "send_mail"]
    assert tools["read_mail"] == {"tool": "read_mail", "calls": 1, "fail": 0, "p50_ms": 120, "p95_ms": 120}
    flows = {f["key"]: f["count"] for f in out["sections"]["handoffs"]["flows"]}
    assert flows == {"approvals": 2, "fox": 1, "memory": 1, "donna": None, "gordon": None}
    assert out["sections"]["handoffs"]["approvals"] == [
        {"id": 2, "tool": "set_alarm", "verdict": "pending", "minutes": None},
        {"id": 1, "tool": "send_mail", "verdict": "approved", "minutes": 5.0}]


def test_a_usage_row_written_twice_counts_once(home):
    out = indepth_manor.sections(home, now=NOW)
    tiles = _tiles(out)
    assert tiles["tokens"]["value"] == (2500 - 1400 + 150) + (800 + 40)
    assert tiles["cache_hit"]["value"] == round(100 * 1400 / 3300, 1)
    assert tiles["dollars"]["value"] is not None
    models = out["sections"]["over_time"]["models"]
    assert [(m["model"], m["turns"], m["tokens"]) for m in models] == [(MODEL, 2, 2090)]


def test_the_pick_opens_another_turn_and_an_unknown_one_the_latest(home):
    latest = indepth_manor.sections(home, now=NOW)
    assert latest["picker"] == {"unit": "turn", "picked": "t3", "options": [
        {"id": "t3", "label": "11 Dec 10:00, phone"}, {"id": "t2", "label": "11 Dec 09:00, phone"},
        {"id": "t1", "label": "10 Dec 08:00, cli"}]}
    assert latest["sections"]["works"]["turn"]["id"] == "t3"
    assert latest["sections"]["works"]["context"] is None        # t3 has no manifest
    assert any(line.startswith("How it works: the context table") for line in latest["gaps"])
    assert indepth_manor.sections(home, now=NOW, pick="nope")["picker"]["picked"] == "t3"

    out = indepth_manor.sections(home, now=NOW, pick="t2")
    works = out["sections"]["works"]
    assert out["picker"]["picked"] == "t2"
    assert works["turn"] == {"id": "t2", "at": _at(11, "09:00:00"), "channel": "phone", "seconds": 30.0,
                             "route": "standard", "model": MODEL}
    assert works["said"] == {"you": "ask t2", "alfred": "reply t2"}
    assert works["context"] == [{"source": "soul", "tokens": 300, "cached": 300},
                                {"source": "tools", "tokens": 600, "cached": 500},
                                {"source": "user", "tokens": 20, "cached": 0}]
    assert [(r["step"], r["in"], r["tool"], r["result"]) for r in works["loop"]] == [
        (1, 1000, "read_mail", "ok"), (1, None, "send_mail", "failed"), (2, 1500, None, None)]
    assert works["totals"] == {"in": 2500, "cached": 1400, "out": 150, "calls": 2, "failed": 1}
    assert (works["budget"]["tokens"], works["budget"]["steps"]) == (1650, 2)
    assert works["budget"]["cached_pct"] == 56.0
    assert out["gaps"] == list(indepth_manor.ALWAYS_GAPS)


def test_the_rules_are_read_from_the_code_as_it_runs(home, monkeypatch):
    monkeypatch.setenv("ESTATE_MAX_ITERATIONS", "7")
    monkeypatch.setattr(model_router, "STICKY_MINUTES", 45)
    out = indepth_manor.sections(home, now=NOW)
    values = [rule["value"] for rule in out["sections"]["rules"]["rules"]]
    assert Settings().max_iterations == 7
    assert 7 in values and 45 in values
    assert model_router.model_name(model_router.TABLE["deep"]) in values
    assert out["sections"]["works"]["budget"]["steps_limit"] == 7
    limits = out["sections"]["works"]["budget"]
    assert limits["tokens_limit"] in values and limits["seconds_limit"] in values


def test_a_missing_approvals_store_is_none_and_a_gap(home):
    (home / "approvals.db").unlink()
    out = indepth_manor.sections(home, now=NOW, pick="t2")
    handoffs = out["sections"]["handoffs"]
    assert handoffs["approvals"] is None
    assert {f["key"]: f["count"] for f in handoffs["flows"]}["approvals"] is None
    assert _tiles(out)["approvals"]["value"] is None
    assert [line for line in out["gaps"] if line not in indepth_manor.ALWAYS_GAPS] == [
        "Handoffs: approvals are not recorded, there is no approvals store"]
    assert not (home / "approvals.db").exists()


def test_a_forgotten_fact_is_not_held(home):
    learned = indepth_manor.sections(home, now=NOW)["sections"]["learned"]
    counts = {c["key"]: (c["value"], c["week_ago"]) for c in learned["counts"]}
    # now: tea and Mumbai. A week ago: tea, Pune and the fact forgotten after it,
    # never the one forgotten before it.
    assert counts["facts"] == (2, 3)
    assert counts["episodes"] == (2, 1)
    assert counts["pending"] == (1, 0)
    assert counts["lessons"] == (1, 1)
    assert learned["superseded"] == [{"before": "lives in Pune", "after": "lives in Mumbai", "at": _at(9)}]
    assert learned["lessons"] == [{"text": "Check the diary first", "status": "candidate"}]


def test_every_database_is_opened_read_only():
    source = inspect.getsource(indepth_manor)
    assert "sqlite3.connect(" not in source
    assert "mode=ro" in inspect.getsource(indepth_manor.read_only)
    for writer in ("db.connect", "ensure_home", "approvals.Store", "selfmem.Store", "mkdir", "write_text"):
        assert writer not in source


def test_no_em_dashes_or_emojis():
    banned = f"[{chr(0x2014)}{chr(0x1F300)}-{chr(0x1FAFF)}{chr(0x2600)}-{chr(0x27BF)}]"
    for path in (Path(inspect.getfile(indepth_manor)), Path(__file__)):
        assert not re.search(banned, path.read_text(encoding="utf-8")), path


def test_each_turn_carries_its_route_and_escalation_from_the_ledger(home):
    did = indepth_manor.sections(home, now=NOW)["sections"]["did"]
    by_at = {t["at"]: t for t in did["turns"]}
    routed = {(t["route"], t["escalated"]) for t in did["turns"] if t["route"]}
    assert ("standard", True) in routed and ("quick", False) in routed
    for t in did["turns"]:
        assert (t["route"] is None) == (t["escalated"] is None), "no route means no escalation either"
    assert len(by_at) == len(did["turns"])
