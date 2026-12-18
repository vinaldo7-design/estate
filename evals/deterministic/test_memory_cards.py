"""DETERMINISTIC EVAL: a memory approval says exactly what it is (decision 0067).

On 2026-12-09 the owner saw "Delete fact 83" and could not tell what he was
approving. Each memory request now carries the whole fact, the old and new
text for a change, and what he said that led to it.
"""

from __future__ import annotations

import sqlite3

from estate.runtime import approvals


def _home(tmp_path):
    conn = sqlite3.connect(tmp_path / "state.db")
    conn.execute("CREATE TABLE facts (id INTEGER PRIMARY KEY, content TEXT)")
    conn.execute("CREATE TABLE episodes (id INTEGER PRIMARY KEY, summary TEXT)")
    conn.execute("INSERT INTO facts VALUES (83, 'He likes Kerala-inspired design.')")
    conn.execute("INSERT INTO episodes VALUES (5, 'Talked about the trip home.')")
    conn.commit()
    conn.close()
    return tmp_path


def test_a_deletion_names_the_fact_in_full(tmp_path):
    home = _home(tmp_path)
    text = approvals.detail("manage_memory", {"action": "delete", "id": 83}, home=home)
    assert text == 'Forget fact 83: "He likes Kerala-inspired design."'
    gone = approvals.detail("manage_memory", {"action": "delete", "id": 9}, home=home)
    assert gone == "Forget fact 9 (no longer in memory)"
    ep = approvals.detail("manage_memory", {"action": "delete", "kind": "episode", "id": 5},
                           home=home)
    assert ep == 'Forget episode 5: "Talked about the trip home."'


def test_a_change_shows_old_and_new(tmp_path):
    home = _home(tmp_path)
    text = approvals.detail("manage_memory", {"action": "update", "id": 83,
                                               "content": "He likes plain design."}, home=home)
    assert text == ('Change fact 83 from "He likes Kerala-inspired design." '
                    'to "He likes plain design."')


def test_a_new_fact_is_whole_and_quotes_what_he_said(tmp_path):
    content = "Vinay built Madhuram for his parents to track their glucose. " * 6
    text = approvals.detail("save_note", {"subject": "madhuram", "content": content},
                             said="It's called Madhuram, the glucose app I built for my parents.")
    assert text.startswith('New fact (madhuram): "Vinay built Madhuram')
    assert content.strip() in text                       # never cut at the usual 160
    assert text.endswith('You said: "It\'s called Madhuram, the glucose app I built for my parents."')


def test_other_writes_keep_the_short_line():
    # A message's body is whole (decision 0237); other writes stay one short line.
    text = approvals.detail("create_event", {"title": "x" * 400, "start": "today"}, said="book it")
    assert len(text) <= approvals.SUMMARY_MAX and "You said" not in text


def test_the_queue_stores_the_quote(tmp_path):
    home = _home(tmp_path)
    store = approvals.Store(home)
    rid = store.queue("manage_memory", {"action": "delete", "id": 83}, said="forget the Kerala one")
    assert store.get(rid)["summary"] == ('Forget fact 83: "He likes Kerala-inspired design." '
                                         'You said: "forget the Kerala one"')
