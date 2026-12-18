"""The Graph page's data (decision 0091): estate/ops/wiring.payload.

Every field of GET /api/wiring is proved on made-up fixture homes: the flow
and the memory check from the trace, the counts from approvals.db, state.db
and the trace, each store's size, memory health as the memory job gives it,
and that an empty home answers with null panels and is left as it was found.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from estate.db import connect
from estate.memory.episodic.store import SqliteEpisodeStore
from estate.ops import memory_health, wiring
from estate.runtime import approvals, jobs, ship

PANELS = {"now", "flow", "gate", "counts", "stores", "health"}
FLOW_KEYS = {"messages", "turns", "to_alfred", "to_fox", "alfred_asked_fox"}
COUNT_KEYS = {"asked", "waiting", "merge_asks", "merges", "jobs_today", "queued", "chats_saved",
              "fox_tools"}
ALFRED_KEYS = {"who", "facts", "events", "skills"}
FOX_KEYS = {"lessons", "recipes", "decisions", "journal"}
# A fixed local noon, so today does not move under the test.
NOW = datetime(2026, 12, 11, 12, 0).astimezone()
ASK = "A made-up question about the made-up widget."


def _at(days: float = 0, hours: float = 0, minutes: float = 0) -> datetime:
    """A local time that long before NOW."""
    return NOW - timedelta(days=days, hours=hours, minutes=minutes)


def _iso(when: datetime) -> str:
    return when.isoformat(timespec="seconds")


def _sql_time(when: datetime) -> str:
    """A time as SQLite's datetime('now') writes it: naive UTC."""
    return when.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _trace(home: Path, *events, name: str = "made-up-day.jsonl") -> None:
    """A trace file of made-up events, as test_idle_overview.py writes one."""
    path = home / "traces" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")


def _ev(kind: str, turn_id: str, agent: str, when: datetime, **more) -> dict:
    return {"type": kind, "turn_id": turn_id, "agent": agent, "ts": _iso(when), **more}


def _day_trace(home: Path) -> None:
    """Three turns today and one yesterday:

    t_owner     Alfred, started by the owner: a memory check that looked, a
                pass to Fox
    t_sched     Alfred, started by the scheduler: a memory check that skipped
    t_fox       Fox, from the workshop: two tool calls
    t_old       yesterday: Alfred with a check and a pass, and a Fox tool call
    """
    _trace(home,
           _ev("turn_start", "t_old", "alfred", _at(days=1), user_message=ASK),
           _ev("gate", "t_old", "alfred", _at(days=1), decision="retrieve", reason="made up"),
           _ev("tool", "t_old", "alfred", _at(days=1), tool="pass_to_fox", args={}, ok=True),
           _ev("tool", "t_old", "fox", _at(days=1), tool="Read", args={}, ok=True),
           _ev("turn_end", "t_old", "alfred", _at(days=1), reply="A made-up reply."),
           _ev("turn_start", "t_owner", "alfred", _at(hours=3), user_message=ASK),
           _ev("gate", "t_owner", "alfred", _at(hours=3), decision="retrieve", reason="made up"),
           _ev("tool", "t_owner", "alfred", _at(hours=3), tool="pass_to_fox", args={}, ok=True),
           _ev("turn_end", "t_owner", "alfred", _at(hours=3), reply="A made-up reply."),
           _ev("turn_start", "t_sched", "alfred", _at(hours=2), user_message="A made-up check."),
           _ev("channel", "t_sched", "alfred", _at(hours=2), channel="scheduler"),
           _ev("gate", "t_sched", "alfred", _at(hours=2), decision="skip", reason="made up"),
           _ev("turn_end", "t_sched", "alfred", _at(hours=2), reply="A made-up reply."),
           _ev("turn_start", "t_fox", "fox", _at(hours=1), user_message="A made-up build."),
           _ev("channel", "t_fox", "fox", _at(hours=1), channel="workshop"),
           _ev("tool", "t_fox", "fox", _at(hours=1), tool="Read", args={}, ok=True),
           _ev("tool", "t_fox", "fox", _at(hours=1), tool="Edit", args={}, ok=True),
           _ev("turn_end", "t_fox", "fox", _at(hours=1), reply="A made-up reply."))


def _ask(home: Path, tool: str, created: datetime, status: str = approvals.PENDING,
         decided: datetime | None = None) -> int:
    """A made-up request in approvals.db, with its times and status set."""
    args = {"pr": 7, "title": "Made-up PR", "job": 1} if tool == ship.MERGE_TOOL else {"x": "made up"}
    request_id = approvals.Store(home).queue(tool, args, said="A made-up ask.")
    with sqlite3.connect(home / approvals.FILE) as db:
        db.execute("UPDATE requests SET created_at = ?, status = ?, decided_at = ? WHERE id = ?",
                   (_iso(created.astimezone(UTC)), status,
                    _iso(decided.astimezone(UTC)) if decided else None, request_id))
    db.close()
    return int(request_id)


def _job(conn, status: str, created: datetime, ended: datetime | None = None) -> None:
    job_id = jobs.create(conn, "A made-up job about the widget.", model=jobs.OPUS)
    conn.execute("UPDATE jobs SET status = ?, created_at = ?, updated_at = ?, ended_at = ? "
                 "WHERE id = ?", (status, _iso(created), _iso(ended or created),
                                  _iso(ended) if ended else None, job_id))
    conn.commit()


def _repo(tmp_path: Path) -> Path:
    """A made-up repository: two decisions and a README, two journal entries
    and a note."""
    repo = tmp_path / "repo"
    (repo / "docs" / "decisions").mkdir(parents=True)
    (repo / "docs" / "journal").mkdir(parents=True)
    for name in ("0001-made-up.md", "0002-made-up.md", "README.md"):
        (repo / "docs" / "decisions" / name).write_text("made up\n", encoding="utf-8")
    for name in ("2026-12-10.json", "2026-12-11.json", "notes.txt"):
        (repo / "docs" / "journal" / name).write_text("{}\n", encoding="utf-8")
    return repo


def _self_db(home: Path) -> None:
    (home / "self").mkdir(exist_ok=True)
    with sqlite3.connect(home / "self" / "self.db") as db:
        db.execute("CREATE TABLE lessons (id INTEGER PRIMARY KEY, jobs TEXT, status TEXT)")
        db.execute("CREATE TABLE skills (id INTEGER PRIMARY KEY, name TEXT, status TEXT, jobs TEXT)")
        db.executemany("INSERT INTO lessons (jobs, status) VALUES (?, ?)",
                       [("[1]", "kept"), ("[]", "candidate")])
        db.executemany("INSERT INTO skills (name, status, jobs) VALUES (?, ?, ?)",
                       [("made-up-recipe", "trial", "[2]"), ("made-up-draft", "", "[]")])
    db.close()


@pytest.fixture
def home(tmp_path):
    """A made-up home with every store, and a made-up repository."""
    home = tmp_path / "home"
    home.mkdir()
    conn = connect(home)
    _job(conn, jobs.QUEUED, _at(hours=2))
    _job(conn, jobs.QUEUED, _at(days=1))
    _job(conn, jobs.LIVE, _at(days=1), ended=_at(hours=1))
    _job(conn, jobs.CANCELLED, _at(days=2), ended=_at(days=1))
    conn.executemany("INSERT INTO chat_log (role, content, created_at) VALUES (?, ?, ?)",
                     [("user", "A made-up line.", _sql_time(_at(hours=3))),
                      ("assistant", "A made-up answer.", _sql_time(_at(hours=3))),
                      ("user", "A made-up old line.", _sql_time(_at(days=1)))])
    conn.executemany("INSERT INTO facts (subject, content, valid_to) VALUES (?, ?, ?)",
                     [("widget", "The made-up widget is blue.", None),
                      ("widget", "The made-up widget is round.", None),
                      ("gadget", "The made-up gadget is small.", None),
                      ("widget", "The made-up widget was red.", _sql_time(_at(days=3)))])
    conn.commit()
    episodes = SqliteEpisodeStore(conn)
    episodes.add("A made-up afternoon.", "2026-12-10")
    episodes.add("A made-up morning.", "2026-12-11")
    conn.close()
    (home / "YOU.md").write_text("A made-up owner.\n", encoding="utf-8")
    skill = home / "skills" / "made-up-skill" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: made-up-skill\ndescription: Use when a made-up thing.\n---\nDo it.\n",
                     encoding="utf-8")
    broken = home / "skills" / "broken" / "SKILL.md"
    broken.parent.mkdir(parents=True)
    broken.write_text("no front matter\n", encoding="utf-8")
    _self_db(home)
    _ask(home, ship.MERGE_TOOL, _at(hours=3), approvals.VERBS["approve"], decided=_at(hours=2))
    _ask(home, ship.MERGE_TOOL, _at(hours=1))
    _ask(home, ship.MERGE_TOOL, _at(days=1), approvals.VERBS["approve"], decided=_at(days=1))
    _ask(home, "made_up_tool", _at(hours=2))
    _ask(home, "made_up_tool", _at(hours=2), approvals.RAN_UNASKED[0], decided=_at(hours=2))
    _ask(home, "made_up_tool", _at(days=1))
    _day_trace(home)
    return home, _repo(tmp_path)


# ---------------------------------------------------------------------------
# An empty home
# ---------------------------------------------------------------------------

def test_an_empty_home_gives_null_panels_and_writes_nothing(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    repo = _repo(tmp_path)
    out = wiring.payload(home, now=NOW, repo=repo)
    assert set(out) == PANELS
    assert out["now"] == NOW.isoformat(timespec="seconds")
    assert out["flow"] is None and out["gate"] is None and out["health"] is None
    assert out["counts"] == dict.fromkeys(COUNT_KEYS)
    assert out["stores"] == {"alfred": dict.fromkeys(ALFRED_KEYS),
                             "fox": {"lessons": None, "recipes": None, "decisions": 2, "journal": 2}}
    assert list(home.iterdir()) == []
    bare = wiring.payload(home, now=NOW, repo=tmp_path / "no-repo")
    assert bare["stores"]["fox"]["decisions"] is None and bare["stores"]["fox"]["journal"] is None
    assert list(home.iterdir()) == []


def test_a_state_db_with_no_tables_gives_null_counts_and_is_not_changed(tmp_path):
    with sqlite3.connect(tmp_path / "state.db") as conn:
        conn.execute("CREATE TABLE made_up (x)")
    conn.close()
    before = (tmp_path / "state.db").read_bytes()
    out = wiring.payload(tmp_path, now=NOW, repo=tmp_path / "no-repo")
    assert out["counts"] == dict.fromkeys(COUNT_KEYS)
    assert out["stores"]["alfred"] == dict.fromkeys(ALFRED_KEYS)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.db"]
    assert (tmp_path / "state.db").read_bytes() == before


# ---------------------------------------------------------------------------
# Flow and the memory check, from the trace
# ---------------------------------------------------------------------------

def test_the_flow_counts_today_turns_by_who_started_them_and_by_agent(home):
    home, repo = home
    flow = wiring.payload(home, now=NOW, repo=repo)["flow"]
    assert set(flow) == FLOW_KEYS
    assert flow == {"messages": 1, "turns": 3, "to_alfred": 2, "to_fox": 1, "alfred_asked_fox": 1}


def test_the_memory_check_counts_today_looks_and_skips(home):
    home, repo = home
    assert wiring.payload(home, now=NOW, repo=repo)["gate"] == {"looked": 1, "skipped": 1}


def test_a_trace_with_nothing_today_gives_zeros_and_no_memory_check(tmp_path):
    _trace(tmp_path, _ev("turn_start", "t_old", "alfred", _at(days=1), user_message=ASK),
           _ev("gate", "t_old", "alfred", _at(days=1), decision="retrieve"),
           _ev("turn_end", "t_old", "alfred", _at(days=1), reply="A made-up reply."))
    out = wiring.payload(tmp_path, now=NOW, repo=tmp_path / "no-repo")
    assert out["flow"] == dict.fromkeys(FLOW_KEYS, 0)
    assert out["gate"] is None
    assert out["counts"]["fox_tools"] == 0


def test_an_empty_trace_folder_is_no_trace(tmp_path):
    (tmp_path / "traces").mkdir()
    out = wiring.payload(tmp_path, now=NOW, repo=tmp_path / "no-repo")
    assert out["flow"] is None and out["counts"]["fox_tools"] is None


def test_no_message_text_leaves_the_house(home):
    home, repo = home
    text = json.dumps(wiring.payload(home, now=NOW, repo=repo))
    assert ASK not in text and "made-up reply" not in text.lower() and "made-up line" not in text


# ---------------------------------------------------------------------------
# The counts
# ---------------------------------------------------------------------------

def test_the_counts_are_today_figures_from_each_store(home):
    home, repo = home
    counts = wiring.payload(home, now=NOW, repo=repo)["counts"]
    assert counts == {
        "asked": 3,          # two merge cards and one other ask today; the one that ran unasked is not
        "waiting": 3,        # pending now, whenever asked
        "merge_asks": 2,
        "merges": 1,         # yesterday's approved card is not today's
        "jobs_today": 2,     # one created today, one shipped today
        "queued": 2,
        "chats_saved": 2,
        "fox_tools": 2,      # yesterday's Fox call is not today's
    }


def test_an_edited_merge_card_counts_as_approved(tmp_path):
    _ask(tmp_path, ship.MERGE_TOOL, _at(hours=2), approvals.VERBS["edit"], decided=_at(hours=1))
    _ask(tmp_path, ship.MERGE_TOOL, _at(hours=2), approvals.VERBS["decline"], decided=_at(hours=1))
    counts = wiring.payload(tmp_path, now=NOW, repo=tmp_path / "no-repo")["counts"]
    assert counts["merges"] == 1 and counts["merge_asks"] == 2 and counts["waiting"] == 0
    assert counts["jobs_today"] is None and counts["chats_saved"] is None


# ---------------------------------------------------------------------------
# The stores and memory health
# ---------------------------------------------------------------------------

def test_each_store_gives_its_size(home):
    home, repo = home
    stores = wiring.payload(home, now=NOW, repo=repo)["stores"]
    assert stores == {"alfred": {"who": 1, "facts": 3, "events": 2, "skills": 1},
                      "fox": {"lessons": 2, "recipes": 1, "decisions": 2, "journal": 2}}


def test_an_older_facts_table_counts_every_fact(tmp_path):
    with sqlite3.connect(tmp_path / "state.db") as conn:
        conn.execute("CREATE TABLE facts (id INTEGER PRIMARY KEY, subject TEXT, content TEXT)")
        conn.executemany("INSERT INTO facts (subject, content) VALUES (?, ?)",
                         [("widget", "made up"), ("gadget", "made up")])
    conn.close()
    assert wiring.payload(tmp_path, now=NOW, repo=tmp_path / "no-repo")["stores"]["alfred"]["facts"] == 2


def test_health_is_the_memory_job_answer_as_it_is(home):
    home, repo = home
    assert wiring.payload(home, now=NOW, repo=repo)["health"] == memory_health.memory_health(home, NOW)


def test_health_with_only_self_db(tmp_path):
    _self_db(tmp_path)
    health = wiring.payload(tmp_path, now=NOW, repo=tmp_path / "no-repo")["health"]
    assert health["lessons"] == {"with_job": 1, "total": 2}
    assert health["recipes"] == {"with_job": 1, "total": 1}
    assert health["facts"] == {"sourced": 0, "total": 0}


# ---------------------------------------------------------------------------
# The whole answer
# ---------------------------------------------------------------------------

def test_a_failing_panel_is_null_and_the_rest_still_answer(home, monkeypatch):
    home, repo = home

    def broken(*_args, **_kwargs):
        raise RuntimeError("made-up failure")

    monkeypatch.setattr(wiring.memory_health, "memory_health", broken)
    monkeypatch.setattr(wiring, "_gate", broken)
    out = wiring.payload(home, now=NOW, repo=repo)
    assert out["health"] is None and out["gate"] is None
    assert out["flow"]["turns"] == 3 and out["stores"]["alfred"]["facts"] == 3


def test_reading_a_full_home_changes_no_file(home):
    home, repo = home

    def files() -> dict:
        # SQLite's own -wal and -shm files come and go with any reader
        return {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in home.rglob("*")
                if p.is_file() and not p.name.endswith(("-wal", "-shm"))}

    before = files()
    wiring.payload(home, now=NOW, repo=repo)
    assert files() == before


def test_the_whole_answer_survives_json(home):
    home, repo = home
    out = wiring.payload(home, now=NOW, repo=repo)
    assert json.loads(json.dumps(out)) == out
