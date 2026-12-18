"""DETERMINISTIC EVAL: the Command channel as one group chat (decision 0158).

estate/ops/groupchat.py reads the agents' messages to each other from the
stores the house keeps: the hand-off log, the trace, Fox's job reports,
Gordon's verdicts and Donna's brief, proposals and requests. These cases
build each store by hand in a temporary home with the real schemas, and
check the order, the labels, that a private brief item is only counted, and
that reading an empty home writes nothing. No network, no model."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from estate.ops import command, groupchat
from estate.runtime import brief, jobs
from estate.runtime.gordon import store as gordon_store
from estate.runtime.oracle import store as oracle_store


def _now() -> datetime:
    """Local noon today, so every made-up time below falls on the same local day."""
    return datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0).astimezone(UTC)


def _at(now: datetime, minutes: float) -> str:
    return (now - timedelta(minutes=minutes)).isoformat(timespec="seconds")


def _trace(home: Path, lines: list[dict]) -> None:
    folder = home / "traces"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{datetime.now():%Y-%m-%d}.jsonl").open("a", encoding="utf-8") as f:
        for line in lines:
            f.write(json.dumps(line) + "\n")


def _handoffs(home: Path, rows: list[dict]) -> None:
    folder = home / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / brief.LOG).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _db(path: Path, schema: str) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(schema)
    return conn


def _owner_turn(turn_id: str, agent: str, message: str, reply: str, start: str, end: str) -> list[dict]:
    return [{"type": "turn_start", "turn_id": turn_id, "agent": agent, "user_message": message, "ts": start},
            {"type": "channel", "channel": "dashboard", "trust": "owner-mac", "agent": agent, "ts": start},
            {"type": "turn_end", "turn_id": turn_id, "agent": agent, "reply": reply, "ts": end}]


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    """No scheduler, no daily limit, and no probe of a real voice service."""
    monkeypatch.delenv("ESTATE_SCHEDULER", raising=False)
    monkeypatch.delenv("ESTATE_DAILY_TOKENS", raising=False)
    monkeypatch.setattr(command, "_voice", lambda: None)


def test_handoff_and_verdict_sit_between_owner_lines_in_time_order(tmp_path):
    now = _now()
    _trace(tmp_path, _owner_turn("t1", "alfred", "Can you get the button fixed?", "Passed to Fox.",
                                 _at(now, 60), _at(now, 58))
                     + _owner_turn("t2", "fox", "Fox, how did it go?", "Merged.", _at(now, 10), _at(now, 9)))
    _handoffs(tmp_path, [{"ts": _at(now, 59), "caller": "alfred", "callee": "fox", "turn_id": "t1",
                          "accepted": True, "job": 12, "dropped": [], "message_ids": []}])
    with _db(tmp_path / gordon_store.FOLDER / gordon_store.DB, gordon_store.SCHEMA) as conn:
        conn.execute('INSERT INTO verdicts ("check", subject, item, verdict, reason, deterministic, '
                     "created_at) VALUES ('review', 'PR 12', 'overall', 'pass', 'Tests cover it', 1, ?)",
                     (_at(now, 30),))
        conn.execute('INSERT INTO verdicts ("check", subject, item, verdict, reason, deterministic, '
                     "created_at) VALUES ('review', 'PR 12', 'tests', 'pass', 'per item', 1, ?)",
                     (_at(now, 30),))
    out = command.payload(tmp_path, now=now)["channel"]
    said = [(ln["from"], ln["to"], ln["text"]) for ln in out["lines"]]
    assert said == [("you", "alfred", "Can you get the button fixed?"),
                    ("alfred", "fox", "Passed a build: job 12"),
                    ("alfred", "you", "Passed to Fox."),
                    ("gordon", "fox", "PR 12: pass. Tests cover it."),
                    ("you", "fox", "Fox, how did it go?"),
                    ("fox", "you", "Merged.")]
    side = [ln for ln in out["lines"] if ln["side"]]
    assert [ln["source"] for ln in side] == ["handoffs", "gordon"]
    assert all(datetime.fromisoformat(ln["ts"]).utcoffset() == timedelta(0) for ln in side)


def test_a_spark_with_a_handoff_row_for_its_turn_shows_once(tmp_path):
    now = _now()
    _trace(tmp_path, [
        *_owner_turn("t1", "alfred", "Build me a clock.", "Done.", _at(now, 30), _at(now, 20)),
        {"type": "tool", "tool": "pass_to_fox", "output": "Job 4 is drafted for Fox.", "turn_id": "t1",
         "agent": "alfred", "call_id": "c1", "ts": _at(now, 25)},
        {"type": "tool", "tool": "forward", "output": "Mr Nair asked about the diary.", "turn_id": "t1",
         "agent": "fox", "call_id": "c2", "ts": _at(now, 24)},
    ])
    _handoffs(tmp_path, [{"ts": _at(now, 25), "caller": "alfred", "callee": "fox", "turn_id": "t1",
                          "accepted": True, "job": 4}])
    lines = command.payload(tmp_path, now=now)["channel"]["lines"]
    passes = [ln for ln in lines if (ln["from"], ln["to"]) == ("alfred", "fox")]
    assert [(ln["text"], ln["source"]) for ln in passes] == [("Passed a build: job 4", "handoffs")]
    # a forward has no hand-off row, so the trace's spark still shows
    assert [ln["text"] for ln in lines if ln["from"] == "fox" and ln["to"] == "alfred"] == \
        ["Mr Nair asked about the diary."]


def test_a_private_brief_item_is_counted_never_shown(tmp_path):
    now = _now()
    day = now.astimezone().date().isoformat()
    with _db(tmp_path / oracle_store.FOLDER / oracle_store.DB, oracle_store.SCHEMA) as conn:
        for headline, private in (("A new open model", 0), ("Your doctor's results are in", 1)):
            conn.execute("INSERT INTO brief_items (day, desk, headline, why_it_matters, rests_on, private, "
                         "created_at) VALUES (?, 'ai', ?, 'why', 'paper', ?, ?)",
                         (day, headline, private, _at(now, 120)))
        conn.execute("INSERT INTO proposals (idea, created_at) VALUES ('Cache the brief', ?)", (_at(now, 100),))
        conn.execute("INSERT INTO requests (asker, question, result_ref, created_at, updated_at, last_run_at) "
                     "VALUES ('fox', 'Which test runner?', 'inbox/fox/request-1.md', ?, ?, ?)",
                     (_at(now, 90), _at(now, 80), _at(now, 80)))
        conn.execute("INSERT INTO requests (asker, question, created_at, updated_at) "
                     "VALUES ('vinay', 'The owner asks this himself', ?, ?)", (_at(now, 85), _at(now, 85)))
    with _db(tmp_path / "state.db", jobs.SCHEMA) as conn:
        conn.execute("INSERT INTO jobs (agent, brief, status, pr, report, created_at, updated_at, ended_at) "
                     "VALUES ('fox', 'b', 'merged', 7, ?, ?, ?, ?)",
                     (json.dumps({"changed": ["the clock"]}), _at(now, 70), _at(now, 50), _at(now, 50)))
    out = groupchat.lines(tmp_path, {}, now)
    said = [(ln["from"], ln["to"], ln["text"]) for ln in out]
    assert said == [("oracle", "alfred", f"Brief for {day}: 2 items: A new open model (1 private held back)"),
                    ("oracle", "fox", "Proposal 1: Cache the brief"),
                    ("fox", "oracle", "Which test runner?"),
                    ("oracle", "fox", "Answered request 1"),
                    ("fox", "you", "Report on job 1 (PR 7): the clock")]
    assert "doctor" not in json.dumps(out)
    assert all(ln["source"] in ("donna", "jobs") and ln["side"] for ln in out)


def test_an_empty_home_gives_no_lines_and_writes_nothing(tmp_path):
    assert groupchat.lines(tmp_path, {}, _now()) == []
    assert command.channel(tmp_path, {}, [], None, _now())["lines"] == []
    assert list(tmp_path.iterdir()) == []


def test_an_owner_line_to_donna_is_labelled_to_oracle(tmp_path):
    now = _now()
    _trace(tmp_path, _owner_turn("t1", "oracle", "What is new in AI?", "Two papers.", _at(now, 20), _at(now, 19))
           + _owner_turn("t2", "gordon", "Gordon, is PR 3 sound?", "It is.", _at(now, 10), _at(now, 9)))
    out = command.payload(tmp_path, now=now)["channel"]
    said = [(ln["from"], ln["to"]) for ln in out["lines"]]
    assert said == [("you", "oracle"), ("oracle", "you"), ("you", "gordon"), ("gordon", "you")]
    assert out["lines"][2]["why"] == "you named Gordon"
    assert set(out["models"]) == {"alfred", "fox", "oracle", "gordon"}
    assert out["routing"]["names"]["oracle"] == ["donna"] and set(out["routing"]) == {"names"}   # 0174
