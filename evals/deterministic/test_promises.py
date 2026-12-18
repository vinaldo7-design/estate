"""DETERMINISTIC EVAL: the promises ledger (decision 0054).

- Consolidation keeps a promise the summariser found, with its episode.
- A promise only mail or the web said waits for the owner, marked with its source.
- A dry run writes no promise; a repeat is not added twice.
- The promises_due built-in nudges once, on the due day only.
- /promises lists, closes, drops and confirms.

A fake summariser and tmp folders throughout: no model, no real ~/.estate.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from estate.db import connect
from estate.memory import consolidation, promises
from estate.memory.episodic.store import SqliteEpisodeStore
from estate.memory.semantic.store import SqliteFactStore
from estate.runtime import scheduler

DECK = {"owes": "user", "to": "Sam", "what": "send the deck", "due": "2026-12-11"}
CONTRACT = {"owes": "Priya", "to": "user", "what": "the signed contract", "due": "2026-12-12"}


def _client(found, facts=(), episode="Planned the Sam pitch."):
    body = json.dumps({"facts": list(facts), "episode": episode, "promises": found})
    reply = SimpleNamespace(content=[SimpleNamespace(type="text", text=body)])
    seen = []

    def create(**kw):
        seen.append(kw["messages"][0]["content"])
        return reply
    return SimpleNamespace(messages=SimpleNamespace(create=create), seen=seen)


def _chat(conn, user, tools=()):
    conn.execute("INSERT INTO chat_log (role, content, session_id) VALUES ('user', ?, 's')", (user,))
    meta = json.dumps({"tools": [{"tool": t} for t in tools]}) if tools else None
    conn.execute("INSERT INTO chat_log (role, content, session_id, meta) VALUES ('assistant', 'ok', 's', ?)",
                 (meta,))
    conn.commit()


@pytest.fixture
def conn(tmp_path):
    return connect(tmp_path)


def _run(conn, found, **kw):
    detail: dict = {}
    client = _client(found)
    consolidation.kept_if_due(conn, client, "m", 1, SqliteFactStore(conn), SqliteEpisodeStore(conn),
                              detail=detail, **kw)
    return detail, client


def _rows(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM promises ORDER BY id")]


def test_the_summariser_is_asked_for_promises_with_todays_date(conn):
    _chat(conn, "I'll send Sam the deck on Friday")
    _, client = _run(conn, [])
    assert '"promises"' in client.seen[0] and "Today is " in client.seen[0]


def test_a_promise_is_kept_with_its_episode(conn):
    _chat(conn, "I'll send Sam the deck on Friday")
    detail, _ = _run(conn, [DECK])
    [row] = _rows(conn)
    assert (row["owes"], row["owed_to"], row["what"], row["due"]) == ("user", "Sam", "send the deck", "2026-12-11")
    assert row["episode_id"] == detail["episode_id"] and row["episode_id"] is not None
    assert row["status"] == "open" and row["origin"] == ""
    assert detail["promises"][0]["id"] == row["id"]


def test_a_promise_with_no_facts_and_no_episode_still_names_an_episode(conn):
    _chat(conn, "I'll send Sam the deck on Friday")
    detail: dict = {}
    consolidation.kept_if_due(conn, _client([DECK], episode=""), "m", 1, SqliteFactStore(conn),
                              SqliteEpisodeStore(conn), detail=detail)
    [row] = _rows(conn)
    assert row["episode_id"] is not None
    assert "send the deck" in conn.execute("SELECT summary FROM episodes").fetchone()[0]


def test_a_due_that_is_not_a_date_is_kept_as_none(conn):
    _chat(conn, "I'll send Sam the deck soon")
    _run(conn, [{**DECK, "due": "Friday"}, {"owes": "user", "what": ""}, "junk"])
    assert [(r["what"], r["due"]) for r in _rows(conn)] == [("send the deck", "")]


@pytest.mark.parametrize("tool", ["list_mail", "search_web"])
def test_a_promise_only_third_party_text_says_waits_marked(conn, tool):
    _chat(conn, "anything new in there?", tools=[tool])
    _run(conn, [CONTRACT])
    [row] = _rows(conn)
    assert row["status"] == "waiting" and row["origin"] in ("mail", "web")


def test_a_promise_the_owner_typed_is_his_even_after_reading_mail(conn):
    _chat(conn, "I'll send Sam the deck on Friday", tools=["list_mail"])
    _run(conn, [DECK])
    [row] = _rows(conn)
    assert row["status"] == "open" and row["origin"] == ""


@pytest.mark.parametrize("value", [None, "none", {"owes": "user"}])
def test_a_reply_with_no_promises_list_keeps_none_and_still_consolidates(conn, value):
    _chat(conn, "I'll send Sam the deck on Friday")
    body = {"facts": [], "episode": "Talked."}
    if value is not None:
        body["promises"] = value
    reply = SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(body))])
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **k: reply))
    consolidation.kept_if_due(conn, client, "m", 1, SqliteFactStore(conn), SqliteEpisodeStore(conn))
    assert _rows(conn) == []
    assert conn.execute("SELECT COUNT(*) FROM chat_log WHERE consolidated = 0").fetchone()[0] == 0


def test_a_dry_run_on_mail_shows_the_promise_marked_and_writes_none(conn):
    _chat(conn, "anything new?", tools=["list_mail"])
    detail, _ = _run(conn, [CONTRACT], trigger="now", dry_run=True)
    assert _rows(conn) == [] and detail["promises"][0]["origin"] == "mail"


def test_a_dry_run_writes_no_promise(conn):
    _chat(conn, "I'll send Sam the deck on Friday")
    detail, _ = _run(conn, [DECK], trigger="now", dry_run=True)
    assert _rows(conn) == [] and detail["promises"][0]["what"] == "send the deck"


def test_a_repeated_open_promise_is_kept_once(conn):
    _chat(conn, "I'll send Sam the deck on Friday")
    _run(conn, [DECK])
    _chat(conn, "Remember, the deck for Sam on Friday")
    _run(conn, [DECK])
    assert len(_rows(conn)) == 1


# ---- the due-day nudge -------------------------------------------------------

def _seed(tmp_path, *items, status="open"):
    conn = connect(tmp_path)
    ids = [promises.add(conn, {**p, "status": status}) for p in items]
    conn.close()
    return ids


def _local(day: str) -> datetime:
    return datetime.fromisoformat(f"{day}T09:00").astimezone()


def test_the_builtin_is_registered_and_reads_only():
    assert "promises_due" in scheduler.BUILTINS


def test_a_promise_nudges_on_its_due_day_and_not_before(tmp_path):
    _seed(tmp_path, DECK)
    assert scheduler.promises_due(tmp_path, _local("2026-12-10")) == []
    [found] = scheduler.promises_due(tmp_path, _local("2026-12-11"))
    assert "send the deck" in found.text and "Sam" in found.text and found.text.startswith("Due today")


def test_a_missed_due_day_is_caught_up_under_the_same_key(tmp_path):
    """The Mac was asleep on the 11th: the 12th says it was due, and the key
    is the one the due day would have used, so it still nudges only once."""
    _seed(tmp_path, DECK)
    [late] = scheduler.promises_due(tmp_path, _local("2026-12-12"))
    [on_time] = scheduler.promises_due(tmp_path, _local("2026-12-11"))
    assert late.text.startswith("Was due 2026-12-11") and late.key == on_time.key


def test_a_promise_with_no_due_date_never_nudges(tmp_path):
    _seed(tmp_path, {**DECK, "due": ""})
    assert scheduler.promises_due(tmp_path, _local("2026-12-11")) == []


def test_a_kept_waiting_promise_then_nudges(tmp_path):
    conn = connect(tmp_path)
    a = promises.add(conn, {**DECK, "origin": "mail"})
    assert scheduler.promises_due(tmp_path, _local("2026-12-11")) == []
    promises.reply(conn, f"keep {a}")
    conn.close()
    assert len(scheduler.promises_due(tmp_path, _local("2026-12-11"))) == 1


def test_the_due_day_nudge_fires_once(tmp_path):
    _seed(tmp_path, DECK)
    sched = scheduler.Scheduler(tmp_path)
    check = scheduler.Check("promises_due", every=60, run="promises_due")
    at = _local("2026-12-11")
    assert len(sched.tick(at, [check])) == 1
    assert sched.tick(at + timedelta(hours=2), [check]) == []


def test_waiting_done_and_dropped_promises_never_nudge(tmp_path):
    for status in ("waiting", "done", "dropped"):
        _seed(tmp_path, DECK, status=status)
    assert scheduler.promises_due(tmp_path, _local("2026-12-11")) == []


def test_no_state_db_means_no_nudge_and_no_file(tmp_path):
    assert scheduler.promises_due(tmp_path, _local("2026-12-11")) == []
    assert not (tmp_path / "state.db").exists()


# ---- /promises ----------------------------------------------------------------

def test_promises_lists_open_and_waiting_apart(tmp_path):
    conn = connect(tmp_path)
    promises.add(conn, DECK)
    promises.add(conn, {**CONTRACT, "status": "waiting", "origin": "mail"})
    out = promises.reply(conn, "", today="2026-12-09")
    assert "You owe Sam: send the deck (due 2026-12-11)" in out
    assert "Priya owes you: the signed contract" in out and "from mail" in out
    assert out.index("send the deck") < out.index("Waiting for you")


def test_done_drop_and_keep_change_only_the_status(tmp_path):
    conn = connect(tmp_path)
    a = promises.add(conn, DECK)
    b = promises.add(conn, {**CONTRACT, "status": "waiting", "origin": "mail"})
    c = promises.add(conn, {**DECK, "what": "book the room"})
    assert "done" in promises.reply(conn, f"done {a}")
    assert "open" in promises.reply(conn, f"keep {b}")
    assert "dropped" in promises.reply(conn, f"drop {c}")
    status = {r["id"]: r["status"] for r in _rows(conn)}
    assert status == {a: "done", b: "open", c: "dropped"}
    assert all(r["decided_at"] for r in _rows(conn) if r["id"] in (a, c))
    assert len(_rows(conn)) == 3   # nothing is deleted


def test_an_overdue_promise_is_marked_in_the_list(tmp_path):
    conn = connect(tmp_path)
    promises.add(conn, DECK)
    assert "(due 2026-12-11, overdue)" in promises.reply(conn, "", today="2026-12-12")


def test_a_closed_or_unknown_promise_cannot_be_changed(tmp_path):
    conn = connect(tmp_path)
    a = promises.add(conn, DECK)
    promises.reply(conn, f"done {a}")
    assert "No open promise" in promises.reply(conn, f"drop {a}")
    assert "No open promise" in promises.reply(conn, "done 999")


@pytest.mark.parametrize("arg", ["frobnicate 1", "done", "done abc", "done 3 4"])
def test_a_malformed_command_gets_the_usage_line(tmp_path, arg):
    assert promises.reply(connect(tmp_path), arg) == promises.USAGE


def test_a_waiting_promise_is_not_added_twice_but_a_done_one_can_return(tmp_path):
    conn = connect(tmp_path)
    assert promises.add(conn, {**CONTRACT, "origin": "mail"}) is not None
    assert promises.add(conn, CONTRACT) is None
    a = promises.add(conn, DECK)
    promises.reply(conn, f"done {a}")
    assert promises.add(conn, DECK) is not None


def test_keep_only_opens_a_waiting_promise(tmp_path):
    conn = connect(tmp_path)
    a = promises.add(conn, DECK)
    assert "No promise waiting" in promises.reply(conn, f"keep {a}")


def test_no_promises_says_so(tmp_path):
    assert promises.reply(connect(tmp_path), "").startswith("No open promises")


def test_chat_promises_command_replies(monkeypatch, tmp_path):
    from estate.ops import commands, dashboard

    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    conn = connect(tmp_path)
    promises.add(conn, DECK)
    conn.close()
    events = []
    dashboard._run_command(commands.parse("/promises"), lambda kind, ev: events.append((kind, ev)))
    kind, ev = events[-1]
    assert kind == "done" and "send the deck" in ev["reply"]
