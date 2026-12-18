"""DETERMINISTIC EVAL: memory keeps its sources (decision 0087).

A fact stores the sentence it was taken from, when and where that was said and
by whom, the chat rows behind it, a known end date and when it was last used.
An edit replaces a fact and never overwrites it: the old text is closed and
kept as history. A state.db from before the columns existed migrates with
every row kept.

Offline: SQLite in tmp_path, no keys, no network.
"""

from __future__ import annotations

import json
import sqlite3

from estate.db import connect
from estate.memory.semantic.store import SAID_BY, SAID_WHERE, SqliteFactStore
from estate.tools import notes
from evals.helpers import fact_store as _store

SENTENCE = "I am moving to Lyon in March, the flat is sorted."


def _row(conn, fact_id):
    return conn.execute("SELECT * FROM facts WHERE id = ?", (fact_id,)).fetchone()


def _only_fact(facts):
    """The single open fact, as file() shows it."""
    topics = facts.file()
    assert len(topics) == 1 and len(topics[0]["facts"]) == 1
    return topics[0]["facts"][0]


def test_fact_keeps_its_sentence_date_place_and_speaker(tmp_path):
    conn, facts = _store(tmp_path)
    fid = facts.write("owner", "The owner is moving to Lyon in March", quote=SENTENCE,
                      said_at="2026-12-01 09:30:00", said_where="chat", said_by="owner",
                      source_rows=[41, 42], ends_at="2999-03-31")["id"]
    fact = _only_fact(facts)
    assert fact["id"] == fid
    assert fact["quote"] == SENTENCE
    assert fact["said_at"] == "2026-12-01 09:30:00"
    assert fact["said_where"] == "chat" and fact["said_by"] == "owner"
    assert fact["ends_at"] == "2999-03-31" and fact["ended"] is False
    assert fact["history"] == []
    assert json.loads(_row(conn, fid)["source_rows"]) == [41, 42]


def test_the_places_and_speakers_are_named():
    assert SAID_WHERE == ("chat", "mail", "call", "told")
    assert SAID_BY == ("owner", "inferred")


def test_add_stores_the_same_provenance(tmp_path):
    conn, facts = _store(tmp_path)
    fid = facts.add("alex", "Alex rows on Sundays", quote="I row every Sunday", said_where="call",
                    said_by="inferred", source_rows=[7])
    row = _row(conn, fid)
    assert (row["quote"], row["said_where"], row["said_by"]) == ("I row every Sunday", "call", "inferred")
    assert json.loads(row["source_rows"]) == [7]
    assert row["said_at"] == row["learnt_at"]   # no date given: the write time


def test_a_blank_date_is_the_write_time_only_when_something_was_said(tmp_path):
    conn, facts = _store(tmp_path)
    plain = facts.write("alex", "Alex lives in Paris")["id"]
    quoted = facts.write("priya", "Priya plays chess", quote="I play chess")["id"]
    placed = facts.write("sam", "Sam keeps bees", said_where="mail", learnt_at="2026-11-02 08:00:00")["id"]
    assert _row(conn, plain)["said_at"] == ""
    assert _row(conn, quoted)["said_at"] == _row(conn, quoted)["learnt_at"]
    assert _row(conn, placed)["said_at"] == "2026-11-02 08:00:00"


def test_an_unknown_speaker_is_blank_and_another_place_is_stored_as_given(tmp_path):
    conn, facts = _store(tmp_path)
    fid = facts.write("alex", "Alex lives in Paris", said_where="messages", said_by="alex")["id"]
    assert _row(conn, fid)["said_where"] == "messages"
    assert _row(conn, fid)["said_by"] == ""


def test_skip_fills_blank_provenance_and_never_replaces_it(tmp_path):
    conn, facts = _store(tmp_path)
    first = facts.write("alex", "Alex lives in Paris", source_rows=[1])["id"]
    again = facts.write("alex", "Alex lives in Paris", quote="I live in Paris now",
                        said_at="2026-12-01 10:00:00", said_where="chat", said_by="owner",
                        source_rows=[1, 2], ends_at="2999-01-01")
    assert again == {"decision": "skip", "id": first, "replaced": None}
    row = _row(conn, first)
    assert row["quote"] == "I live in Paris now" and row["said_at"] == "2026-12-01 10:00:00"
    assert row["said_where"] == "chat" and row["said_by"] == "owner"
    assert row["ends_at"] == "2999-01-01"
    assert json.loads(row["source_rows"]) == [1, 2]

    # a second repeat brings other values: none of the filled fields changes
    facts.write("alex", "Alex lives in Paris", quote="Paris is home", said_at="2026-12-09 10:00:00",
                said_where="mail", said_by="inferred", source_rows=[3], ends_at="2999-06-01")
    row = _row(conn, first)
    assert row["quote"] == "I live in Paris now" and row["said_at"] == "2026-12-01 10:00:00"
    assert row["said_where"] == "chat" and row["said_by"] == "owner"
    assert row["ends_at"] == "2999-01-01"
    assert json.loads(row["source_rows"]) == [1, 2, 3]   # the rows are merged, never dropped
    assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 1


def test_update_replaces_and_keeps_the_old_text_as_history(tmp_path):
    conn, facts = _store(tmp_path)
    old = facts.write("alex", "Alex lives in Paris", source="consolidation", origin="mail",
                      scope="work", episode_ids=[5], confirmed=True, quote="I live in Paris",
                      said_where="mail", said_by="inferred", ends_at="2999-01-01")["id"]
    assert facts.update(old, "Alex lives in Berlin") is True

    closed = _row(conn, old)
    assert closed["content"] == "Alex lives in Paris"   # kept, not overwritten
    assert closed["quote"] == "I live in Paris"         # and so is its sentence
    assert closed["valid_to"] is not None
    new = _row(conn, closed["superseded_by"])
    assert new["id"] != old and new["valid_to"] is None
    assert new["content"] == "Alex lives in Berlin" and new["subject"] == "alex"
    assert (new["source"], new["origin"], new["scope"]) == ("consolidation", "mail", "work")
    assert json.loads(new["episode_ids"]) == [5] and new["confirmed"] == 1
    assert new["ends_at"] == "2999-01-01"
    assert new["valid_from"] == new["learnt_at"] == closed["valid_to"]
    # the old sentence did not say the new text, so the new fact claims no sentence
    assert (new["quote"], new["said_at"], new["said_where"], new["said_by"]) == ("", "", "", "")

    assert facts.search("where does alex live", 5) == ["[alex] Alex lives in Berlin"]
    assert [r["content"] for r in facts.history(new["id"])] == ["Alex lives in Paris"]
    assert _only_fact(facts)["history"][0]["content"] == "Alex lives in Paris"
    assert facts.retired() == [{
        "id": old, "subject": "alex", "content": "Alex lives in Paris",
        "valid_from": closed["valid_from"], "valid_to": closed["valid_to"],
        "superseded_by": new["id"], "replaced_by": "Alex lives in Berlin"}]


def test_update_can_move_the_fact_and_refuses_a_closed_or_missing_one(tmp_path):
    conn, facts = _store(tmp_path)
    old = facts.write("tea", "Alex likes tea")["id"]
    assert facts.update(old, "Alex likes oolong tea", subject=" Alex ") is True
    assert facts.search("oolong", 5) == ["[alex] Alex likes oolong tea"]
    assert facts.update(old, "Alex likes coffee") is False   # already closed
    assert facts.update(9999, "x") is False
    assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 2


def test_update_sends_the_new_text_to_shared_memory_and_never_the_old(tmp_path):
    """The reviewer's case: a fact edited before it was sent must leave the
    new text waiting, not the closed one."""
    conn, facts = _store(tmp_path)
    waiting = facts.add_unsynced("alex", "Alex lives in Paris", "global")
    assert facts.update(waiting, "Alex lives in Berlin") is True
    assert [(r["content"], r["scope"]) for r in facts.unsynced()] == [("Alex lives in Berlin", "global")]
    assert _row(conn, waiting)["synced"] == 1

    sent = facts.write("priya", "Priya plays chess")["id"]   # synced = 1: nothing to send
    assert facts.update(sent, "Priya plays go") is True
    assert [r["content"] for r in facts.unsynced()] == ["Alex lives in Berlin"]


def test_retired_lists_closed_facts_newest_closed_first(tmp_path):
    _conn, facts = _store(tmp_path)
    paris = facts.write("alex", "Alex lives in Paris", learnt_at="2026-09-01 10:00:00")["id"]
    facts.write("alex", "Alex lives in Berlin", learnt_at="2026-11-01 10:00:00")
    gone = facts.write("tea", "The owner hates coffee", learnt_at="2026-10-01 10:00:00")["id"]
    facts.forget(gone)   # closed now, with no successor
    retired = facts.retired()
    assert [r["id"] for r in retired] == [gone, paris]
    assert retired[0]["replaced_by"] is None and retired[0]["superseded_by"] is None
    assert retired[1]["replaced_by"] == "Alex lives in Berlin"
    assert [r["id"] for r in facts.retired(limit=1)] == [gone]


def test_known_end_is_carried_and_bad_dates_are_not(tmp_path):
    conn, facts = _store(tmp_path)
    over = facts.write("alex", "Alex is on leave", ends_at="2000-01-31")["id"]
    for subject, bad in (("priya", "next Friday"), ("sam", "2026-13-40"), ("kit", ""),
                         ("lee", "2026-12-01 10:00:00"), ("mo", 20261201)):
        fid = facts.write(subject, f"{subject} is away for a while", ends_at=bad)["id"]
        assert _row(conn, fid)["ends_at"] is None, bad
    assert _row(conn, over)["ends_at"] == "2000-01-31"
    by_id = {f["id"]: f for t in facts.file() for f in t["facts"]}
    assert by_id[over]["ended"] is True            # the end is before today
    assert all(f["ended"] is False for i, f in by_id.items() if i != over)


OLD_SCHEMA = """
CREATE TABLE facts (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    content TEXT NOT NULL,
    source TEXT DEFAULT 'user',
    created_at TEXT DEFAULT (datetime('now')),
    synced INTEGER DEFAULT 1,
    scope TEXT DEFAULT 'global',
    origin TEXT DEFAULT '',
    valid_from TEXT,
    valid_to TEXT,
    learnt_at TEXT,
    superseded_by INTEGER,
    used INTEGER DEFAULT 0,
    episode_ids TEXT DEFAULT '[]',
    confirmed INTEGER DEFAULT 0
);
CREATE TABLE pending_facts (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    content TEXT NOT NULL,
    reason TEXT NOT NULL,
    origin TEXT DEFAULT '',
    contradicts INTEGER,
    episode_ids TEXT DEFAULT '[]',
    status TEXT DEFAULT 'waiting',
    created_at TEXT DEFAULT (datetime('now')),
    decided_at TEXT,
    fact_id INTEGER
);
"""
OLD_FACT_COLUMNS = ("id, subject, content, source, created_at, synced, scope, origin, valid_from, "
                    "valid_to, learnt_at, superseded_by, used, episode_ids, confirmed")
OLD_PENDING_COLUMNS = ("id, subject, content, reason, origin, contradicts, episode_ids, status, "
                       "created_at, decided_at, fact_id")


def test_old_database_migrates_with_every_row_kept(tmp_path):
    old = sqlite3.connect(tmp_path / "state.db")
    old.executescript(OLD_SCHEMA)
    old.executemany(
        f"INSERT INTO facts ({OLD_FACT_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(1, "alex", "Alex lives in Paris", "user", "2026-09-01 10:00:00", 1, "global", "",
          "2026-09-01 10:00:00", "2026-11-01 10:00:00", "2026-09-01 10:00:00", 2, 3, "[4]", 1),
         (2, "alex", "Alex lives in Berlin", "consolidation", "2026-11-01 10:00:00", 0, "work", "mail",
          "2026-11-01 10:00:00", None, "2026-11-01 10:00:00", None, 0, "[]", 0),
         (3, "tea", "The owner likes green tea", "user", "2026-10-01 10:00:00", 1, "global", "",
          None, None, None, None, 0, "[]", 0)])
    old.execute(
        f"INSERT INTO pending_facts ({OLD_PENDING_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (1, "sam", "Sam keeps bees", "third_party", "mail", None, "[9]", "waiting",
         "2026-11-05 10:00:00", None, None))
    old.commit()
    facts_before = [tuple(r) for r in old.execute(f"SELECT {OLD_FACT_COLUMNS} FROM facts ORDER BY id")]
    pending_before = [tuple(r) for r in old.execute(
        f"SELECT {OLD_PENDING_COLUMNS} FROM pending_facts ORDER BY id")]
    old.close()

    conn = connect(tmp_path)
    assert [tuple(r) for r in conn.execute(
        f"SELECT {OLD_FACT_COLUMNS} FROM facts ORDER BY id")] == facts_before
    assert [tuple(r) for r in conn.execute(
        f"SELECT {OLD_PENDING_COLUMNS} FROM pending_facts ORDER BY id")] == pending_before
    blank = ("", "", "", "", "[]", None)
    for row in conn.execute("SELECT quote, said_at, said_where, said_by, source_rows, ends_at, "
                            "last_used FROM facts"):
        assert tuple(row) == (*blank, None)
    for row in conn.execute("SELECT quote, said_at, said_where, said_by, source_rows, ends_at "
                            "FROM pending_facts"):
        assert tuple(row) == blank

    # the migrated file works, and a second open changes nothing
    store = SqliteFactStore(conn)
    assert [f["content"] for t in store.file() for f in t["facts"]] == [
        "Alex lives in Berlin", "The owner likes green tea"]
    assert [r["content"] for r in store.retired()] == ["Alex lives in Paris"]
    assert store.pending()[0]["quote"] == ""
    conn.close()
    again = connect(tmp_path)
    assert again.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 3
    assert again.execute("SELECT COUNT(*) FROM pending_facts").fetchone()[0] == 1


def test_waiting_fact_keeps_provenance_through_confirm(tmp_path):
    conn, facts = _store(tmp_path)
    pid = facts.hold("sam", "Sam keeps bees", "third_party", origin="mail",
                     quote="We have three hives now", said_at="2026-12-02 08:00:00",
                     said_where="mail", said_by="inferred", source_rows=[11], ends_at="2999-01-01")
    waiting = facts.pending()[0]
    assert waiting["id"] == pid
    assert waiting["quote"] == "We have three hives now"
    assert waiting["said_at"] == "2026-12-02 08:00:00"
    assert (waiting["said_where"], waiting["said_by"]) == ("mail", "inferred")
    assert waiting["source_rows"] == [11] and waiting["ends_at"] == "2999-01-01"

    out = facts.decide_pending(pid, "confirm")
    assert out["ok"] is True
    row = _row(conn, out["fact_id"])
    assert row["quote"] == "We have three hives now" and row["said_at"] == "2026-12-02 08:00:00"
    assert (row["said_where"], row["said_by"]) == ("mail", "inferred")
    assert json.loads(row["source_rows"]) == [11] and row["ends_at"] == "2999-01-01"


def test_a_waiting_fact_with_no_date_is_dated_when_it_was_held(tmp_path):
    conn, facts = _store(tmp_path)
    pid = facts.hold("sam", "Sam keeps bees", "third_party", said_where="mail", ends_at="soon")
    held = conn.execute("SELECT said_at, ends_at, created_at FROM pending_facts WHERE id = ?",
                        (pid,)).fetchone()
    assert held["said_at"] != "" and held["ends_at"] is None


def test_mark_used_stamps_last_used(tmp_path):
    conn, facts = _store(tmp_path)
    used = facts.write("alex", "Alex likes jazz")["id"]
    idle = facts.write("priya", "Priya plays chess")["id"]
    assert _row(conn, used)["last_used"] is None
    facts.mark_used(["[alex] Alex likes jazz"])
    row = _row(conn, used)
    assert row["used"] == 1 and row["last_used"] is not None
    assert row["last_used"] >= row["learnt_at"]
    assert _row(conn, idle)["last_used"] is None


def test_save_note_is_told_by_the_owner(tmp_path):
    conn, _ = _store(tmp_path)
    assert notes.make_tool(conn).fn("alex", "Alex lives in Paris").startswith("Saved here.")
    row = conn.execute("SELECT * FROM facts").fetchone()
    assert (row["said_where"], row["said_by"]) == ("told", "owner")
    assert row["said_at"] == row["learnt_at"]
    assert row["quote"] == ""   # the tool has the model's wording, not the owner's sentence


def test_correction_is_the_owners_words(tmp_path):
    conn, facts = _store(tmp_path)
    old = facts.write("alex", "Alex lives in Paris", source="consolidation", quote="Paris, I think",
                      said_where="mail", said_by="inferred")["id"]
    out = facts.correct(old, "  Alex lives in Lyon ")
    new = _row(conn, out["id"])
    assert new["quote"] == "Alex lives in Lyon"
    assert (new["said_where"], new["said_by"]) == ("told", "owner")
    assert new["said_at"] == new["learnt_at"]
    assert _row(conn, old)["quote"] == "Paris, I think"   # the old fact keeps its own sentence
