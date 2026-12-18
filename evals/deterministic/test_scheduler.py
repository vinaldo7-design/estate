"""DETERMINISTIC EVAL: scheduled checks and nudges (decision 0008).

Every check takes `now`, so these run on a fake clock: nothing sleeps and
nothing depends on the time of day the suite runs. No model, no network, and
osascript is never really called.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.runtime import approvals, inbox_sorter, scheduler, selfmem

NOW = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[2]


def _local(at: datetime) -> str:
    """How the calendar tool stores a start: local time, no offset."""
    return at.astimezone().replace(tzinfo=None).isoformat(timespec="minutes")


def _event(home: Path, title: str, start: str) -> None:
    from estate.db import connect

    with closing(connect(home)) as conn, conn:
        conn.execute('INSERT INTO calendar_events (title, start, "end") VALUES (?, ?, ?)', (title, start, start))


def _request(home: Path, waited: timedelta, status: str = "pending") -> int:
    store = approvals.Store(home)
    request_id = store.queue("send_message", {"to": "a friend", "body": "hello"}, status=status)
    with closing(sqlite3.connect(store.path)) as conn, conn:
        conn.execute("UPDATE requests SET created_at = ? WHERE id = ?",
                     ((NOW - waited).isoformat(timespec="seconds"), request_id))
    return request_id


def _runs(home: Path, *failed: int) -> None:
    path = home / "self" / "self.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript(selfmem.SCHEMA)
        for f in failed:
            conn.execute("INSERT INTO eval_runs (ran_at, passed, failed) VALUES (?, ?, ?)",
                         (NOW.isoformat(), 100, f))


# ---- each built-in fires, and stays quiet --------------------------------------

def test_events_soon_fires_inside_thirty_minutes_only(tmp_path):
    _event(tmp_path, "Coffee", _local(NOW + timedelta(minutes=10)))
    _event(tmp_path, "Lunch", _local(NOW + timedelta(minutes=45)))
    _event(tmp_path, "Breakfast", _local(NOW - timedelta(minutes=5)))
    found = scheduler.events_soon(tmp_path, NOW)
    assert [f.text for f in found] == [
        f"'Coffee' starts at {(NOW + timedelta(minutes=10)).astimezone():%H:%M}, in 10 minutes."]


def test_events_soon_is_quiet_with_no_calendar(tmp_path):
    assert scheduler.events_soon(tmp_path, NOW) == []
    assert not (tmp_path / "state.db").exists()   # a check never creates a store


def test_approvals_waiting_fires_after_an_hour_for_pending_only(tmp_path):
    old = _request(tmp_path, timedelta(minutes=90))
    _request(tmp_path, timedelta(minutes=30))
    _request(tmp_path, timedelta(hours=5), status="declined")
    found = scheduler.approvals_waiting(tmp_path, NOW)
    assert [f.key for f in found] == [f"approval:{old}"]
    assert "Message to a friend" in found[0].text


def test_mail_needs_reply_fires_for_the_reply_category_only(tmp_path):
    inbox_sorter.Store(tmp_path).save([
        {"id": "m1", "category": "reply", "why": "asks", "link": ""},
        {"id": "m2", "category": "people", "why": "a person", "link": ""},
        {"id": "m3", "category": "bills", "why": "receipt", "link": ""}])
    assert [f.key for f in scheduler.mail_needs_reply(tmp_path, NOW)] == ["mail:m1"]


def test_mail_needs_reply_is_quiet_with_no_sorted_copy(tmp_path):
    assert scheduler.mail_needs_reply(tmp_path, NOW) == []


def test_scoreboard_red_fires_when_the_latest_run_fails(tmp_path):
    _runs(tmp_path, 0, 3)
    found = scheduler.scoreboard_red(tmp_path, NOW)
    assert [f.key for f in found] == ["eval-red:2"]
    assert "run 2 has 3 failing of 103" in found[0].text


def test_scoreboard_red_is_quiet_when_green_again(tmp_path):
    _runs(tmp_path, 2, 0)
    assert scheduler.scoreboard_red(tmp_path, NOW) == []


# ---- a nudge is not repeated ---------------------------------------------------

def test_the_same_item_nudges_once_across_ticks(tmp_path):
    _event(tmp_path, "Coffee", _local(NOW + timedelta(minutes=20)))
    s = scheduler.Scheduler(tmp_path)
    checks = [scheduler.Check("events_soon", every=5, run="events_soon")]
    assert len(s.tick(NOW, checks)) == 1
    assert s.tick(NOW + timedelta(minutes=5), checks) == []   # due again, same event
    assert len(s.store.all()) == 1


def test_a_red_streak_nudges_once(tmp_path):
    _runs(tmp_path, 0, 2)
    s = scheduler.Scheduler(tmp_path)
    checks = [scheduler.Check("scoreboard_red", every=30, run="scoreboard_red")]
    assert len(s.tick(NOW, checks)) == 1
    _runs(tmp_path, 4)   # still red: the same streak
    assert s.tick(NOW + timedelta(minutes=30), checks) == []
    _runs(tmp_path, 0, 1)   # green, then red again: a new streak
    assert len(s.tick(NOW + timedelta(minutes=60), checks)) == 1


# ---- the fake clock decides what is due ----------------------------------------

def test_every_and_at_are_due_on_the_fake_clock():
    every = scheduler.Check("e", every=15, run="events_soon")
    assert scheduler.is_due(every, None, NOW)
    assert not scheduler.is_due(every, NOW, NOW + timedelta(minutes=14))
    assert scheduler.is_due(every, NOW, NOW + timedelta(minutes=15))
    local = NOW.astimezone()
    daily = scheduler.Check("d", at=f"{local:%H:%M}", ask="anything?")
    assert not scheduler.is_due(daily, None, NOW - timedelta(minutes=1))
    assert scheduler.is_due(daily, None, NOW)
    assert not scheduler.is_due(daily, NOW, NOW + timedelta(hours=3))   # once a day
    assert scheduler.is_due(daily, NOW, NOW + timedelta(days=1))


def test_a_check_that_is_not_due_does_not_run(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setitem(scheduler.BUILTINS, "events_soon", (5, lambda h, at: calls.append(at) or []))
    s = scheduler.Scheduler(tmp_path)
    checks = [scheduler.Check("events_soon", every=5, run="events_soon")]
    s.tick(NOW, checks)
    s.tick(NOW + timedelta(minutes=2), checks)
    assert calls == [NOW]


# ---- the owner's checks.json ---------------------------------------------------

def test_no_file_means_the_four_builtins(tmp_path):
    checks, problems = scheduler.load_checks(tmp_path)
    assert [c.run for c in checks] == list(scheduler.BUILTINS) and problems == []


def test_a_bad_entry_is_skipped_with_a_reason(tmp_path):
    (tmp_path / "checks.json").write_text(json.dumps({"checks": [
        {"name": "soon", "run": "events_soon", "every": 10},
        {"name": "nope", "run": "rm -rf"},
        {"name": "both", "run": "events_soon", "ask": "hi", "every": 5},
        {"name": "morning", "at": "8am", "ask": "hi"},
        {"name": "brief", "at": "08:00", "ask": "Anything today?"}]}), encoding="utf-8")
    checks, problems = scheduler.load_checks(tmp_path)
    assert [c.name for c in checks] == ["soon", "brief"]
    assert len(problems) == 3 and "'rm -rf' is not a built-in" in problems[0]


def test_an_unreadable_file_runs_nothing(tmp_path):
    (tmp_path / "checks.json").write_text("{not json", encoding="utf-8")
    checks, problems = scheduler.load_checks(tmp_path)
    assert checks == [] and "could not be read" in problems[0]


# ---- the thread, the lock and the notification ---------------------------------

def _threads() -> list[str]:
    return [t.name for t in threading.enumerate() if t.name == "alfred-scheduler"]


def test_off_means_no_thread(tmp_path):
    before = _threads()
    assert scheduler.start(tmp_path, env={}) is None
    assert scheduler.start(tmp_path, env={"ESTATE_SCHEDULER": "off"}) is None
    assert _threads() == before


def test_on_runs_one_daemon_thread_and_notify_off_never_calls_osascript(tmp_path, monkeypatch):
    _event(tmp_path, "Coffee", _local(NOW + timedelta(minutes=10)))
    monkeypatch.setattr(scheduler.subprocess, "run", lambda *a, **k: pytest.fail("osascript ran"))
    stop = threading.Event()

    def clock():
        stop.set()   # one tick, then the loop ends
        return NOW

    thread = scheduler.start(tmp_path, env={"ESTATE_SCHEDULER": "on"}, stop=stop, clock=clock, tick_seconds=0.01)
    assert thread is not None and thread.daemon
    thread.join(5)
    assert not thread.is_alive()
    assert scheduler.Nudges(tmp_path).all()[0]["text"].startswith("'Coffee'")


def test_notify_on_passes_the_text_as_an_argument(tmp_path):
    seen = []
    assert scheduler.notify('say "hi" & quit', runner=lambda cmd, **k: seen.append(cmd), platform="darwin")
    assert seen[0][0] == "osascript" and seen[0][-1] == 'say "hi" & quit'
    assert not any('say "hi"' in part for part in seen[0][:-1])   # never inside the script
    assert not scheduler.notify("x", runner=lambda *a, **k: pytest.fail("ran"), platform="linux")


def test_notify_on_sends_each_new_nudge_once(tmp_path):
    _event(tmp_path, "Coffee", _local(NOW + timedelta(minutes=10)))
    sent = []
    s = scheduler.Scheduler(tmp_path, notifier=sent.append)
    checks = [scheduler.Check("events_soon", every=5, run="events_soon")]
    s.tick(NOW, checks)
    s.tick(NOW + timedelta(minutes=5), checks)
    assert len(sent) == 1


def test_an_ask_check_waits_while_another_turn_holds_the_lock(tmp_path):
    lock = threading.Lock()
    asked = []
    turn = scheduler.locked_turn(lock, lambda m: asked.append(m) or "Two meetings today.")
    s = scheduler.Scheduler(tmp_path, turn=turn)
    checks = [scheduler.Check("brief", every=60, ask="Anything today?")]
    lock.acquire()   # a chat turn is running
    try:
        assert s.tick(NOW, checks) == []
        assert asked == [] and s.store.last_run("brief") is None   # not run, due again
    finally:
        lock.release()
    assert len(s.tick(NOW + timedelta(minutes=1), checks)) == 1
    assert asked == ["Anything today?"]
    assert scheduler.Nudges(tmp_path).all()[0]["text"] == "Two meetings today."


def test_a_code_check_needs_no_turn(tmp_path):
    _runs(tmp_path, 1)
    s = scheduler.Scheduler(tmp_path, turn=lambda m: pytest.fail("a model turn ran"))
    assert len(s.tick(NOW, [scheduler.Check("red", every=30, run="scoreboard_red")])) == 1


# ---- what the owner reads ------------------------------------------------------

def test_nudges_reply_lists_the_unseen_then_marks_them_seen(tmp_path):
    store = scheduler.Nudges(tmp_path)
    store.add("events_soon", "event:1", "'Coffee' starts soon.", NOW)
    out = scheduler.reply(tmp_path, env={})
    assert "1 new nudge:" in out and "'Coffee' starts soon." in out and "off" in out
    assert scheduler.reply(tmp_path, env={}).startswith("No new nudges.")


def test_alfred_checks_runs_every_check_once(tmp_path):
    _runs(tmp_path, 2)
    first = scheduler.run_once(tmp_path, NOW)
    assert "events_soon: nothing" in first
    assert any(line.startswith("scoreboard_red: The eval scoreboard is red") for line in first)
    assert any(line.endswith("(already nudged)") for line in scheduler.run_once(tmp_path, NOW))


def test_the_dashboard_lists_nudges(tmp_path, monkeypatch):
    from estate.ops import dashboard

    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    scheduler.Nudges(tmp_path).add("mail_needs_reply", "mail:m1", "Message m1 needs a reply.", NOW)
    data = dashboard.nudges_data()
    assert data["unseen"] == 1 and data["nudges"][0]["source"] == "mail_needs_reply"
    assert dashboard.nudges_seen({})["ok"] is False
    assert dashboard.nudges_seen({"ids": [data["nudges"][0]["id"]]})["marked"] == 1
    assert dashboard.nudges_data()["unseen"] == 0


def test_marking_seen_leaves_a_nudge_added_meanwhile(tmp_path):
    store = scheduler.Nudges(tmp_path)
    shown = store.add("events_soon", "event:1", "first", NOW)
    store.add("events_soon", "event:2", "arrived after the page drew", NOW)
    assert store.mark_seen([shown]) == 1
    assert [n["text"] for n in store.unseen()] == ["arrived after the page drew"]


def test_a_check_that_raises_leaves_one_failed_nudge_a_day(tmp_path, monkeypatch):
    def broken(home, at):
        raise RuntimeError("disk on fire")
    monkeypatch.setitem(scheduler.BUILTINS, "events_soon", (5, broken))
    s = scheduler.Scheduler(tmp_path)
    checks = [scheduler.Check("events_soon", every=5, run="events_soon")]
    assert len(s.tick(NOW, checks)) == 1
    assert s.tick(NOW + timedelta(minutes=5), checks) == []
    assert "events_soon check failed (RuntimeError)" in s.store.all()[0]["text"]


def test_notifications_are_capped_per_tick(tmp_path):
    inbox_sorter.Store(tmp_path).save([{"id": f"m{i}", "category": "reply", "why": "", "link": ""}
                                       for i in range(7)])
    sent = []
    s = scheduler.Scheduler(tmp_path, notifier=sent.append)
    assert len(s.tick(NOW, [scheduler.Check("mail", every=15, run="mail_needs_reply")])) == 7
    assert len(sent) == scheduler.NOTIFY_MAX + 1
    assert sent[-1] == "4 more nudges are on the Nudges page."


def test_an_ask_turn_runs_in_its_own_thread_and_puts_the_owner_back(monkeypatch):
    from estate.ops import dashboard

    switched = []
    session = SimpleNamespace(session_id="dashboard-1")

    def switch(sid):
        switched.append(sid)
        session.session_id = sid
    session.switch = switch
    replies = iter([SimpleNamespace(reply="Two meetings — both before noon."), RuntimeError("model down")])

    def respond(message, source=""):
        assert source == "scheduler" and session.session_id == "scheduler"
        r = next(replies)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(dashboard, "get_agent", lambda: SimpleNamespace(session=session, respond=respond))
    assert "—" not in dashboard.scheduler_respond("Anything today?")
    assert session.session_id == "dashboard-1"
    with pytest.raises(RuntimeError):
        dashboard.scheduler_respond("Anything today?")
    assert session.session_id == "dashboard-1"   # put back even when the turn fails
    assert switched == ["scheduler", "dashboard-1", "scheduler", "dashboard-1"]


def test_the_settings_are_in_the_registry_and_off_by_default():
    from estate import integrations

    block = integrations.render_env_example_block()
    assert "ESTATE_SCHEDULER" in block and "ESTATE_NOTIFY" in block
    assert not scheduler.scheduler_on({}) and not scheduler.notify_on({})


def test_make_checks_is_a_target_and_documented():
    assert "checks:" in (ROOT / "Makefile").read_text(encoding="utf-8")
    commands = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    assert "`estate checks`" in commands and "`/nudges`" in commands
