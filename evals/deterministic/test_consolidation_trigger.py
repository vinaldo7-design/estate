"""DETERMINISTIC EVAL: consolidation runs when enough has accumulated (decision 0021).

Every N exchanges spent a summariser call on a batch of thanks and jokes, and
made a fact the owner asked to keep wait for the count. Now each user message
gets a rule-based importance score, and a batch is due when the sum reaches
the threshold, when the chat went idle with something in it, or at a backstop.
ESTATE_CONSOLIDATE_TRIGGER=count keeps the old rule.
"""

from __future__ import annotations

import pytest

from estate.memory import consolidation
from estate.memory.consolidation import due, exchange_importance, trigger_mode


def _rows(*messages, minutes=()):
    rows = []
    for i, text in enumerate(messages):
        when = f"2026-12-08 09:{(minutes[i] if i < len(minutes) else i):02d}:00"
        rows += [{"role": "user", "content": text, "created_at": when},
                 {"role": "assistant", "content": "ok", "created_at": when}]
    return rows


@pytest.mark.parametrize("text", ["thanks", "ok", "tell me a joke", "hi", "nice one"])
def test_chit_chat_scores_nothing(text):
    assert exchange_importance(text) == 0


@pytest.mark.parametrize("text,least", [
    ("Remember that my sister Priya moves to Lisbon in March 2027", 1.0),
    ("My dentist is now Dr Shah at 14 Harley Street", 0.9),
    ("I've decided to switch my gym to Third Space in Soho", 0.7),
])
def test_a_durable_statement_scores_high(text, least):
    assert exchange_importance(text) >= least


def test_a_batch_of_chit_chat_is_not_due_until_the_backstop():
    chat = ["thanks", "ok", "tell me a joke", "hi", "nice one", "cheers"]
    assert due(_rows(*chat), every_n=6, trigger="importance") == ""
    assert due(_rows(*chat), every_n=6, trigger="count") == "count"
    assert due(_rows(*chat * 3), every_n=6, trigger="importance") == "backstop"


def test_one_important_message_makes_the_batch_due_at_once():
    rows = _rows("hi", "Remember that my sister Priya moves to Lisbon in March 2027")
    assert due(rows, every_n=6, trigger="importance") == "importance"
    assert due(rows, every_n=6, trigger="count") == ""


def test_an_idle_gap_runs_a_batch_that_holds_something():
    some = ("I've decided to switch my gym", "ok")
    assert due(_rows(*some, minutes=(0, 5)), 6, "importance") == ""
    assert due(_rows(*some, minutes=(0, 45)), 6, "importance") == "idle"
    assert due(_rows("ok", "thanks", minutes=(0, 45)), 6, "importance") == ""


def test_the_setting(monkeypatch):
    monkeypatch.delenv("ESTATE_CONSOLIDATE_TRIGGER", raising=False)
    assert trigger_mode() == "importance"
    monkeypatch.setenv("ESTATE_CONSOLIDATE_TRIGGER", "count")
    assert trigger_mode() == "count"


def test_memory_uses_the_importance_trigger_by_default(tmp_path, monkeypatch):
    """Memory.maybe_consolidate passes the setting; with none, chit-chat waits."""
    from types import SimpleNamespace

    from estate.config import Settings
    from estate.db import connect
    from estate.memory import Memory

    monkeypatch.delenv("ESTATE_CONSOLIDATE_TRIGGER", raising=False)
    calls = []
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **k: calls.append(k)))
    memory = Memory(connect(tmp_path), Settings(home=tmp_path, consolidate_every=1), client=client)
    memory.log_chat("thanks", "you're welcome")
    memory.maybe_consolidate()
    assert calls == []
    monkeypatch.setenv("ESTATE_CONSOLIDATE_TRIGGER", "count")
    memory.maybe_consolidate()
    assert len(calls) == 1


def test_the_ledger_names_why_the_batch_ran(tmp_path):
    from types import SimpleNamespace

    from estate.db import connect
    from estate.memory.episodic.store import SqliteEpisodeStore
    from estate.memory.semantic.store import SqliteFactStore

    conn = connect(tmp_path)
    for text in ("hi", "Remember that my sister Priya moves to Lisbon in March 2027"):
        conn.execute("INSERT INTO chat_log (role, content, session_id) VALUES ('user', ?, 's')", (text,))
        conn.execute("INSERT INTO chat_log (role, content, session_id) VALUES ('assistant', 'ok', 's')")
    conn.commit()
    reply = SimpleNamespace(content=[SimpleNamespace(type="text", text='{"facts": [], "episode": "x"}')])
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **k: reply))
    detail: dict = {}
    consolidation.kept_if_due(conn, client, "m", 6, SqliteFactStore(conn), SqliteEpisodeStore(conn),
                              detail=detail, trigger="importance")
    assert detail["trigger"] == "importance"
