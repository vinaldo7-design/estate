"""DETERMINISTIC EVAL -- facts written from someone else's mail are third party
(decision 0003).

A fact Alfred keeps in a turn that read someone else's email or messages can
hold their words. Pinned here, offline, with invented people:

  1. in the episode, a save_note after a mail read is third party with
     `from: mail`; one before it is still the owner's own
  2. a whole turn that reads mail and saves a note stores the fact with
     origin "mail", and the next turn starts with no origin
  3. a later turn that reads that fact back keeps its line under `context`,
     and a fact of the owner's own is not there
  4. the export leaves both out unless `--include mail`; `--include memory`
     is not enough
  5. consolidation marks the facts of a batch that read mail
  6. an old database gets the `origin` column
"""

from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

from estate import db
from estate.memory import consolidation
from estate.memory.episodic.store import SqliteEpisodeStore
from estate.memory.semantic.store import SqliteFactStore
from estate.ops import corpus
from estate.ops.corpus_export import clean_episode
from estate.tools.registry import Tool
from evals.helpers import ScriptedClient, make_alfred, text_block, tool_block

MAIL = "From: Priya Shah <priya.shah@example.org>\nI am moving to Leeds in March."
FACT = "Priya is moving to Leeds in March."
NO_GATE = '{"retrieve": false, "query": "", "reason": "chat"}'
GATE = '{"retrieve": true, "query": "leeds", "reason": "asks about priya"}'


def _response(blocks, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, content=blocks,
                           usage=SimpleNamespace(input_tokens=10, output_tokens=5))


def _episode(home, steps):
    episode = corpus.Episode(home, "What did Priya say?")
    episode.id = "t_00000000000000p1"
    for n, (tool, output) in enumerate(steps, start=1):
        episode.observe("tool", {"tool": tool, "args": {}, "output": output,
                                 "call_id": f"tu_{n}", "duration_ms": 1})
    return episode


def _mail_app(tmp_path, script):
    app = make_alfred(tmp_path / "home", client=ScriptedClient(script),
                      model="claude-sonnet-5", small_model="claude-haiku-5")
    app.tools.register(Tool("read_apple_mail", "Read mail.",
                            {"type": "object", "properties": {}}, lambda: MAIL))
    return app


def test_a_note_saved_after_a_mail_read_is_third_party_in_the_episode(tmp_path):
    episode = _episode(tmp_path, [("save_note", "Saved here."),
                                  ("read_apple_mail", MAIL),
                                  ("save_note", "Saved here."),
                                  ("send_message", "Drafted.")])
    before, mail, after, message = episode.record()["tool_calls"]

    assert before["source"] == "memory" and before["third_party"] is False and "from" not in before
    assert mail["source"] == "mail" and mail["third_party"] is True
    assert after["source"] == "memory" and after["third_party"] is True and after["from"] == "mail"
    # only a memory write is marked: a drafted message is still the owner's
    assert message["third_party"] is False and "from" not in message


def test_a_turn_that_reads_mail_stores_the_fact_with_its_origin(tmp_path):
    app = _mail_app(tmp_path, [
        _response([text_block(NO_GATE)]),
        _response([tool_block("read_apple_mail", {}, "tu_1")], "tool_use"),
        _response([tool_block("save_note", {"subject": "priya", "content": FACT}, "tu_2")],
                  "tool_use"),
        _response([text_block("Noted, sir.")]),
    ])
    app.respond("What did Priya write?")

    rows = app.memory.conn.execute("SELECT subject, content, origin FROM facts").fetchall()
    assert [tuple(r) for r in rows] == [("priya", FACT, "mail")]
    assert app.memory.origin == ""          # the next turn starts clean
    ep = next(iter(corpus.episodes(tmp_path / "home")))
    saved = next(c for c in ep["tool_calls"] if c["tool"] == "save_note")
    assert saved["third_party"] is True and saved["from"] == "mail"


def test_the_mail_tool_marks_the_origin_as_it_runs_not_when_reported(tmp_path):
    # On the plan route the `tool` event can arrive after the next tool has
    # run, so the mail tool itself sets the origin, and only once wrapped.
    app = _mail_app(tmp_path, [])
    app._mark_correspondence()
    tool = app.tools.get("read_apple_mail")
    wrapped = tool.fn
    app._mark_correspondence()
    assert tool.fn is wrapped

    assert app.memory.origin == ""
    assert tool.fn() == MAIL
    assert app.memory.origin == "mail"


def test_a_note_in_a_turn_without_mail_has_no_origin(tmp_path):
    app = _mail_app(tmp_path, [
        _response([text_block(NO_GATE)]),
        _response([tool_block("save_note", {"subject": "sam", "content": "Sam likes tea."},
                              "tu_1")], "tool_use"),
        _response([text_block("Noted.")]),
    ])
    app.respond("Remember I like tea.")

    assert app.memory.conn.execute("SELECT origin FROM facts").fetchone()["origin"] == ""


def test_a_later_turn_that_reads_the_fact_marks_it_and_the_export_cuts_it(tmp_path):
    app = _mail_app(tmp_path, [_response([text_block(GATE)]),
                               _response([text_block("She is off to Leeds.")])])
    conn = app.memory.conn
    conn.execute("INSERT INTO facts (subject, content, origin) VALUES ('priya', ?, 'mail')", (FACT,))
    conn.execute("INSERT INTO facts (subject, content) VALUES ('sam', 'Sam visits Leeds often.')")
    conn.commit()
    app.respond("Where is Priya going?")

    ep = next(iter(corpus.episodes(tmp_path / "home")))
    line = f"[priya] {FACT}"
    assert ep["context"] == {"memory:mail:1": line}
    system = ep["messages"][0]["content"]
    assert line in system and "Sam visits Leeds often." in system

    cut = clean_episode(ep)["messages"][0]["content"]
    assert "Leeds in March" not in cut and "[left out: mail]" in cut
    assert "visits Leeds often" in cut               # the owner's own fact stays
    assert "[left out: mail]" in clean_episode(ep, include={"memory"})["messages"][0]["content"]
    assert "Leeds in March" in clean_episode(ep, include={"mail"})["messages"][0]["content"]


def test_the_export_keeps_a_note_from_mail_only_when_mail_is_included(tmp_path):
    episode = _episode(tmp_path, [("read_apple_mail", MAIL), ("save_note", "Saved: " + FACT)])
    record = episode.record()

    def note(include):
        out = clean_episode(record, include=include)
        return next(c for c in out["tool_calls"] if c["tool"] == "save_note"), out

    left, out = note(())
    assert left["output"] == "[left out: mail]" and left["from"] == "mail"
    assert out["left_out"] == {"mail": 2}
    assert note({"memory"})[0]["output"] == "[left out: mail]"
    assert "Leeds" in note({"mail"})[0]["output"]


def test_consolidation_marks_the_facts_of_a_batch_that_read_mail(tmp_path):
    def run(tool, asked="What did Priya say?"):
        home = tmp_path / f"{tool}-{len(asked)}"
        home.mkdir()
        conn = db.connect(home)
        meta = json.dumps({"tools": [{"tool": tool, "status": "ok"}]})
        conn.execute("INSERT INTO chat_log (role, content) VALUES ('user', ?)", (asked,))
        conn.execute("INSERT INTO chat_log (role, content, meta) VALUES ('assistant', ?, ?)",
                     (FACT, meta))
        conn.commit()
        answer = json.dumps({"facts": [{"subject": "priya", "content": FACT}], "episode": ""})
        consolidation.kept_if_due(conn, ScriptedClient([_response([text_block(answer)])]),
                                  "claude-haiku-5", 1, SqliteFactStore(conn),
                                  SqliteEpisodeStore(conn))
        return ([r["origin"] for r in conn.execute("SELECT origin FROM facts")],
                [r["origin"] for r in conn.execute("SELECT origin FROM pending_facts")])

    # Decision 0021: only the mail says it, so it waits for the owner, marked
    assert run("read_apple_mail") == ([], ["mail"])
    assert run("search_web") == ([], ["web"])
    # the owner said it too: it is kept, and still marked with the mail it read
    assert run("read_apple_mail", asked=f"Note this: {FACT}") == (["mail"], [])
    assert run("list_events", asked="What did Priya say?") == ([""], [])
    assert consolidation.batch_origin([{"meta": None}, {"meta": "not json"}]) == ""


def test_an_old_database_gets_the_origin_column(tmp_path):
    old = sqlite3.connect(tmp_path / "state.db")
    old.execute("CREATE TABLE facts (id INTEGER PRIMARY KEY, subject TEXT NOT NULL, "
                "content TEXT NOT NULL, source TEXT DEFAULT 'user', created_at TEXT)")
    old.execute("INSERT INTO facts (subject, content) VALUES ('sam', 'Sam likes tea.')")
    old.commit()
    old.close()

    conn = db.connect(tmp_path)
    assert conn.execute("SELECT origin FROM facts").fetchone()["origin"] == ""
