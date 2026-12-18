"""DETERMINISTIC EVAL: the morning brief and the evening wrap (decision 0122).

Both are put together by code from local stores, on a fake clock. No model,
no network.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.db import connect
from estate.ops import phone
from estate.runtime import approvals, daily, jobs, scheduler

# Local times, so the suite reads the same in any time zone.
MORNING = datetime(2026, 12, 14, 8, 0).astimezone()
EVENING = datetime(2026, 12, 14, 22, 0).astimezone()


def _stamp(at: datetime) -> str:
    return at.replace(tzinfo=None).isoformat(timespec="minutes")


def _fill(home: Path) -> None:
    with closing(connect(home)) as conn, conn:
        for title, at in (("Dentist", MORNING.replace(hour=15)), ("Standup", MORNING.replace(hour=10)),
                          ("Flight to Lyon", MORNING.replace(hour=9) + timedelta(days=1))):
            conn.execute('INSERT INTO calendar_events (title, start, "end") VALUES (?, ?, ?)',
                         (title, _stamp(at), _stamp(at)))
        conn.execute("INSERT INTO promises (owes, owed_to, what, due, status) VALUES "
                     "('owner', 'Sam', 'send the deck', '2026-12-14', 'open')")
        conn.execute("INSERT INTO promises (owes, owed_to, what, due, status) VALUES "
                     "('owner', 'Priya', 'review the lease', '2026-12-20', 'open')")
        jobs.ensure(conn)
        waiting = jobs.create(conn, "Add a page")
        conn.execute("UPDATE jobs SET status = 'awaiting_mr' WHERE id = ?", (waiting,))
        for when in (EVENING - timedelta(hours=3), EVENING - timedelta(days=2)):
            shipped = jobs.create(conn, "A build")
            conn.execute("UPDATE jobs SET status = 'live', updated_at = ? WHERE id = ?",
                         (when.astimezone(jobs.UTC).isoformat(timespec="seconds"), shipped))
    approvals.Store(home).queue("send_message", {"to": "a friend", "body": "hello"})


def _oracle(home: Path, *items: tuple[str, int], day: str = "2026-12-14") -> None:
    path = home / "oracle" / "oracle.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS brief_items (id INTEGER PRIMARY KEY, day TEXT, "
                     "headline TEXT, private INTEGER DEFAULT 0)")
        for headline, private in items:
            conn.execute("INSERT INTO brief_items (day, headline, private) VALUES (?, ?, ?)",
                         (day, headline, private))


def test_the_morning_brief_says_the_day_from_the_stores(tmp_path, monkeypatch):
    monkeypatch.setattr(daily, "_waiting", lambda at: ["Asha on WhatsApp, 5 hours"])
    _fill(tmp_path)
    text = daily.morning(tmp_path, MORNING)
    assert text.startswith("Your morning brief for Monday.")
    assert "2 events today: 10:00 Standup; 15:00 Dentist." in text      # earliest first, today only
    assert "Flight to Lyon" not in text
    assert "1 promise due: You owe Sam: send the deck." in text and "lease" not in text
    assert "1 write waits for your verdict." in text
    assert "1 chat waits on your reply: Asha on WhatsApp, 5 hours." in text
    assert "1 build of Fox awaits your ship." in text
    assert "Donna" not in text                 # she filed nothing: her slot stays shut


def test_an_empty_home_still_gets_a_short_brief(tmp_path, monkeypatch):
    monkeypatch.setattr(daily, "_waiting", lambda at: [])
    assert daily.morning(tmp_path, MORNING) == ("Your morning brief for Monday. "
                                                "Nothing is on your calendar today.")
    assert not (tmp_path / "state.db").exists()     # a read never creates a store


def test_the_oracle_has_a_slot_and_her_private_items_are_never_named(tmp_path, monkeypatch):
    monkeypatch.setattr(daily, "_waiting", lambda at: [])
    _oracle(tmp_path, ("A new agent benchmark.", 0), ("Something about his bank", 1),
            ("Two", 0), ("Three", 0), ("Four", 0))
    _oracle(tmp_path, ("Yesterday's news", 0), day="2026-12-13")
    text = daily.morning(tmp_path, MORNING)
    assert text.endswith("Donna filed 5 items overnight: A new agent benchmark; Two; Three; and 1 more.")
    assert "bank" not in text and "Yesterday" not in text
    assert daily.oracle_slot(tmp_path, "2026-12-01") == ""


def test_the_evening_wrap_says_what_shipped_and_what_waits(tmp_path, monkeypatch):
    monkeypatch.setattr("estate.ops.pricing.daily_tokens", lambda home, at: {"used": 2_340_000})
    _fill(tmp_path)
    assert daily.evening(tmp_path, EVENING) == (
        "Your evening wrap. 1 build of Fox went live today. 1 build awaits your ship. "
        "1 write still waits for your verdict. 1 promise is still open: You owe Sam: send the deck. "
        "Today used 2.3 million tokens. Tomorrow starts with Flight to Lyon at 09:00.")


def test_a_quiet_day_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr("estate.ops.pricing.daily_tokens", lambda home, at: {"used": 0})
    assert daily.evening(tmp_path, EVENING) == (
        "Your evening wrap. A quiet day: nothing shipped and nothing waits. "
        "Nothing is on your calendar tomorrow.")


def test_both_run_once_a_day_at_their_hour_with_no_checks_file(tmp_path, monkeypatch):
    monkeypatch.setattr(daily, "_waiting", lambda at: [])
    by_name = {c.name: c for c in scheduler.defaults()}
    assert by_name["morning_brief"].at == "08:00" and by_name["evening_wrap"].at == "22:00"
    assert by_name["events_soon"].every == 5        # the others keep their minutes
    # checks.json naming the built-in with no time gets its hour too
    parsed, problems = scheduler.parse([{"name": "brief", "run": "morning_brief"}])
    assert problems == [] and parsed[0].at == "08:00" and parsed[0].every is None

    briefs = [c for c in scheduler.defaults() if c.name in ("morning_brief", "evening_wrap")]
    s = scheduler.Scheduler(tmp_path)
    assert s.tick(MORNING - timedelta(minutes=1), briefs) == []
    assert len(s.tick(MORNING, briefs)) == 1
    assert s.tick(MORNING + timedelta(minutes=5), briefs) == []         # once a day
    assert len(s.tick(EVENING, briefs)) == 1
    assert [n["source"] for n in s.store.all()] == ["evening_wrap", "morning_brief"]


def test_a_piece_whose_hour_is_long_past_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(daily, "_waiting", lambda at: [])
    assert daily.findings(daily.MORNING, tmp_path, MORNING + timedelta(hours=2))
    assert daily.findings(daily.MORNING, tmp_path, MORNING + timedelta(hours=7)) == []


def test_the_next_call_opens_with_a_fresh_piece_once(tmp_path, monkeypatch):
    monkeypatch.setattr(daily, "_waiting", lambda at: [])
    assert daily.to_say(tmp_path, MORNING) == ""            # no nudges yet, and none made
    assert not (tmp_path / "nudges.db").exists()
    s = scheduler.Scheduler(tmp_path)
    s.tick(MORNING, [c for c in scheduler.defaults() if c.name == "morning_brief"])
    s.store.add("events_soon", "event:1", "'Standup' starts at 10:00, in 20 minutes.", MORNING)

    monkeypatch.setattr(phone, "load_settings", lambda: type("S", (), {"home": tmp_path})())
    monkeypatch.setattr(scheduler, "now", lambda: MORNING + timedelta(minutes=30))
    fox = phone.greeting({"hour": 8, "agent": "fox"})
    assert "morning brief" not in fox["line"] and "brief" not in fox    # Alfred's to say
    first = phone.greeting({"hour": 8})
    assert first["brief"] is True and first["line"].endswith(
        "Your morning brief for Monday. Nothing is on your calendar today.")
    second = phone.greeting({"hour": 8})
    assert "morning brief" not in second["line"] and "brief" not in second

    # stale: a call seven hours on does not open with the morning
    s2 = scheduler.Scheduler(tmp_path / "other")
    s2.tick(MORNING, [c for c in scheduler.defaults() if c.name == "morning_brief"])
    assert daily.to_say(tmp_path / "other", MORNING + timedelta(hours=7)) == ""
    assert daily.to_say(tmp_path / "other", MORNING + timedelta(hours=1)).startswith("Your morning brief")


def test_brief_and_wrap_typed_in_chat_answer_at_once_with_no_model(tmp_path, monkeypatch):
    from estate.ops import dashboard

    monkeypatch.setattr(daily, "_waiting", lambda at: [])
    monkeypatch.setattr("estate.ops.pricing.daily_tokens", lambda home, at: {"used": 0})
    monkeypatch.setattr("estate.config.load_settings", lambda: SimpleNamespace(home=tmp_path))
    monkeypatch.setattr(dashboard, "browser_agent", SimpleNamespace(
        current=lambda: pytest.fail("a typed /brief reached the model")))
    sent: list = []

    def emit(kind, data):
        sent.append((kind, data))

    for command, piece in (("brief", daily.morning), ("wrap", daily.evening)):
        sent.clear()
        dashboard._run_command((command, ""), emit)
        (kind, data), = sent
        assert kind == "done" and data["iterations"] == 0 and data["tools"] == []
        assert data["reply"].split(".")[0] == piece(tmp_path, datetime.now().astimezone()).split(".")[0]
    # at any hour, and nothing is kept: the scheduled piece still arrives
    late = MORNING.replace(hour=15)
    assert daily.reply("brief", tmp_path, late) == daily.morning(tmp_path, late)
    assert not (tmp_path / "nudges.db").exists()


def test_the_wrap_counts_the_whole_house_and_says_when_fox_spent_most(tmp_path, monkeypatch):
    """The training record holds Alfred's own turns only: on 2026-12-11 it said
    69,344 tokens on a day the ledger held 134.7 million, nearly all Fox's builds."""
    import json

    monkeypatch.setattr("estate.ops.pricing.daily_tokens", lambda home, at: {"used": 69_344})
    stamp = EVENING.replace(hour=14).isoformat()
    rows = [{"ts": stamp, "turn_id": "t1", "kind": "loop", "in": 60_000, "out": 1_000, "agent": "alfred"},
            {"ts": stamp, "turn_id": "t2", "kind": "loop", "in": 4_000_000, "out": 9_000, "agent": "fox"},
            {"ts": stamp, "turn_id": "", "kind": "subagent", "in": 8_300_000, "out": 30_000, "agent": "fox",
             "subagent": "writer:page"}]
    (tmp_path / "usage.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert "Today used 12.4 million tokens, 12.3 million of it Fox's builds." in daily.evening(tmp_path, EVENING)
    # an empty ledger falls back to the training record, and Fox is not named
    (tmp_path / "usage.jsonl").write_text("")
    assert "Today used 69,344 tokens." in daily.evening(tmp_path, EVENING)
