"""DETERMINISTIC EVAL: consolidation reads the chat rows again before it keeps a fact (decision 0087).

- A fact no chat row of the batch supports has no source turn, and is dropped.
- A kept fact stores the exact sentence, when and where it was said, who said
  it, and the chat row.
- A fact whose quoted sentence is in a row, but which names a value no row
  holds, is corrected to the sentence.
- A known end is kept; a fact that waits for the owner keeps its sentence.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from estate.db import connect
from estate.memory import consolidation
from estate.memory.episodic.store import SqliteEpisodeStore
from estate.memory.semantic.store import SqliteFactStore


def _client(facts, episode="Talked."):
    body = json.dumps({"facts": facts, "episode": episode})
    reply = SimpleNamespace(content=[SimpleNamespace(type="text", text=body)])
    return SimpleNamespace(messages=SimpleNamespace(create=lambda **k: reply))


def _chat(conn, user, reply="ok", channel=None, when="2026-12-09 08:15:00"):
    """One exchange; returns the user row's id."""
    cur = conn.execute("INSERT INTO chat_log (role, content, session_id, source, created_at) "
                       "VALUES ('user', ?, 's', ?, ?)", (user, channel, when))
    conn.execute("INSERT INTO chat_log (role, content, session_id, source, created_at) "
                 "VALUES ('assistant', ?, 's', ?, ?)", (reply, channel, when))
    conn.commit()
    return cur.lastrowid


@pytest.fixture
def stores(tmp_path):
    conn = connect(tmp_path)
    return conn, SqliteFactStore(conn), SqliteEpisodeStore(conn)


def _run(stores, facts, **kw):
    conn, f, e = stores
    detail: dict = {}
    out = consolidation.kept_if_due(conn, _client(facts), "m", 1, f, e, detail=detail, **kw)
    return out, detail


def _fact(conn):
    return conn.execute("SELECT * FROM facts ORDER BY id DESC").fetchone()


def test_fact_with_no_source_turn_is_dropped(stores):
    conn, _, _ = stores
    _chat(conn, "What is the weather like today?")
    out, detail = _run(stores, [{"subject": "vinay", "content": "Vinay enjoys long-distance cycling."}])
    assert out == []
    assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM pending_facts").fetchone()[0] == 0
    row = detail["proposed"][0]
    assert (row["verdict"], row["filter"]) == ("dropped", "ungrounded")
    assert row["reason"] == consolidation.REASONS["ungrounded"]
    assert "ungrounded" in detail["filters_run"]


def test_a_quote_that_has_nothing_to_do_with_the_fact_is_no_source(stores):
    """The summariser cannot pass the check by quoting any sentence of his."""
    conn, _, _ = stores
    _chat(conn, "What is the weather like today?")
    out, detail = _run(stores, [{"subject": "vinay", "content": "Vinay enjoys long-distance cycling.",
                                 "quote": "What is the weather like today?"}])
    assert out == [] and detail["proposed"][0]["filter"] == "ungrounded"
    assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 0


def test_a_loose_reading_of_his_sentence_is_inferred(stores):
    conn, _, _ = stores
    _chat(conn, "I cycled to the office again today")
    _run(stores, [{"subject": "vinay", "content": "Vinay commutes to the office by bicycle every weekday morning.",
                   "quote": "I cycled to the office again today"}])
    fact = _fact(conn)
    assert fact["quote"] == "I cycled to the office again today"
    assert fact["said_by"] == "inferred"


def test_quoted_sentence_is_kept_word_for_word_with_date_place_and_speaker(stores):
    conn, _, _ = stores
    row_id = _chat(conn, "Quick one. I am working at Acme until March. Can you note it?")
    _run(stores, [{"subject": "vinay", "content": "Works at Acme",
                   "quote": "I am working at Acme until March."}])
    fact = _fact(conn)
    assert fact["content"] == "Works at Acme"
    assert fact["quote"] == "I am working at Acme until March."
    assert (fact["said_by"], fact["said_where"]) == ("owner", "chat")
    assert fact["said_at"] == "2026-12-09 08:15:00"
    assert json.loads(fact["source_rows"]) == [row_id]


def test_note_the_logbook_contradicts_is_corrected(stores):
    conn, _, _ = stores
    _chat(conn, "I am in Singapore until 16 Dec")
    _, detail = _run(stores, [{"subject": "vinay", "content": "Vinay is in Singapore until 18 Dec.",
                               "quote": "I am in Singapore until 16 Dec"}])
    fact = _fact(conn)
    assert fact["content"] == "I am in Singapore until 16 Dec"
    assert "18" not in fact["content"]
    row = detail["proposed"][0]
    assert row["verdict"] == "kept"
    assert row["corrected_from"] == "Vinay is in Singapore until 18 Dec."
    assert row["content"] == "I am in Singapore until 16 Dec"


def test_owner_sentence_is_found_when_the_model_gives_no_quote(stores):
    conn, _, _ = stores
    row_id = _chat(conn, "Morning. My dentist is Dr Tan on Orchard Road. Thanks")
    _, detail = _run(stores, [{"subject": "vinay", "content": "Vinay's dentist is Dr Tan on Orchard Road."}])
    fact = _fact(conn)
    assert fact["quote"] == "My dentist is Dr Tan on Orchard Road."
    assert fact["said_by"] == "owner"
    assert json.loads(fact["source_rows"]) == [row_id]
    assert detail["proposed"][0]["quote"] == fact["quote"]
    assert detail["proposed"][0]["corrected_from"] is None


def test_fact_only_the_assistant_said_is_inferred(stores):
    conn, _, _ = stores
    _chat(conn, "Who does my books?", reply="Your accountant is Priya Raman at Raman Partners.")
    _run(stores, [{"subject": "vinay", "content": "Vinay's accountant is Priya Raman at Raman Partners."}])
    fact = _fact(conn)
    assert fact["said_by"] == "inferred"
    assert fact["quote"] == "Your accountant is Priya Raman at Raman Partners."


def test_known_end_is_kept(stores):
    conn, _, _ = stores
    _chat(conn, "I am in Singapore until 16 Dec")
    _chat(conn, "My gym is Third Space in Soho")
    _run(stores, [{"subject": "vinay", "content": "Vinay is in Singapore until 16 Dec.",
                   "quote": "I am in Singapore until 16 Dec", "ends": "2026-12-16"},
                  {"subject": "gym", "content": "Vinay's gym is Third Space in Soho.", "ends": "soon"}])
    ends = {r["subject"]: r["ends_at"] for r in conn.execute("SELECT subject, ends_at FROM facts")}
    assert ends == {"vinay": "2026-12-16", "gym": None}


def test_call_row_is_said_on_a_call(stores):
    conn, _, _ = stores
    _chat(conn, "My gym is Third Space in Soho", channel="call")
    _run(stores, [{"subject": "vinay", "content": "Vinay's gym is Third Space in Soho."}])
    assert _fact(conn)["said_where"] == "call"


def test_waiting_fact_keeps_its_sentence(stores):
    """Both set-aside reasons: a fact only someone else's text says, and one
    that would replace a fact the owner confirmed."""
    conn, facts, _ = stores
    _chat(conn, "Check my mail please", reply="[data from gmail] Sam says the invoice number is 4417.")
    _run(stores, [{"subject": "sam", "content": "Sam's invoice number is 4417."}])
    waiting = conn.execute("SELECT * FROM pending_facts").fetchone()
    assert waiting["reason"] == "third_party"
    assert "invoice number is 4417" in waiting["quote"]
    assert (waiting["said_by"], waiting["said_where"]) == ("inferred", "mail")
    assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 0

    facts.write("vinay", "Vinay's gym is Third Space in Soho.", confirmed=True)
    _chat(conn, "My gym is now Third Space in Soho near Carnaby Street")
    _run(stores, [{"subject": "vinay", "content": "Vinay's gym is Third Space in Soho near Carnaby Street."}])
    waiting = conn.execute("SELECT * FROM pending_facts WHERE reason = 'contradicts'").fetchone()
    assert waiting["quote"] == "My gym is now Third Space in Soho near Carnaby Street"
    assert waiting["said_by"] == "owner"


def test_dry_run_reports_ungrounded_and_writes_nothing(stores):
    conn, _, _ = stores
    _chat(conn, "My gym is Third Space in Soho")
    rows, _ = _run(stores, [{"subject": "vinay", "content": "Vinay's gym is Third Space in Soho."},
                            {"subject": "vinay", "content": "Vinay enjoys long-distance cycling."}],
                   trigger="now", dry_run=True)
    assert [(r["verdict"], r["filter"]) for r in rows] == [("kept", None), ("dropped", "ungrounded")]
    assert rows[0]["quote"] == "My gym is Third Space in Soho"
    assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM chat_log WHERE consolidated = 1").fetchone()[0] == 0


def test_correction_shows_in_the_preview():
    rows = [{"subject": "vinay", "content": "I am in Singapore until 16 Dec", "verdict": "kept",
             "filter": None, "write": "add", "corrected_from": "Vinay is in Singapore until 18 Dec."}]
    text = consolidation.render_preview(rows, {"episode": "Talked."}, 1, "now")
    assert "correct:" in text and "18 Dec" in text
