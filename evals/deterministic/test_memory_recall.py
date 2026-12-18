"""DETERMINISTIC EVAL: fact recall@5 and the hybrid ranking (decision 0020).

26 labelled questions over 40 facts in a seeded temp store
(evals/memory_sets.py). Recall@5 is pinned, and so is the number of changed
facts whose old value still reaches the top 5. `make recall` prints both.

The ranking is reciprocal rank fusion (k=60) over BM25 with the subject
weighted above the body, recency and times used. ESTATE_MEMORY_RANK=bm25 keeps
the order from before.
"""

from __future__ import annotations

from estate.db import connect
from estate.memory.semantic import store as store_mod
from estate.memory.semantic.store import SqliteFactStore
from evals import memory_sets

# Before decision 0020: 25 of 26, and 3 of the 4 changed facts' old values
# in the top 5.
PINNED_HITS = 25
PINNED_STALE = 0


def _seeded(tmp_path):
    conn = connect(tmp_path)
    facts = SqliteFactStore(conn)
    memory_sets.seed_recall(facts)
    return conn, facts


def test_recall_at_5_is_pinned(tmp_path):
    _, facts = _seeded(tmp_path)
    got = memory_sets.recall_at_5(facts)
    n = got["questions"]
    print(f"\nrecall@5 = {got['hits']}/{n} ({got['hits'] / n:.2f}), "
          f"stale old values in the top 5 = {got['stale']}, missed: {got['misses']}")
    assert n >= 20
    assert got["hits"] >= PINNED_HITS
    assert got["stale"] <= PINNED_STALE


def test_bm25_mode_keeps_the_old_order(tmp_path, monkeypatch):
    conn, facts = _seeded(tmp_path)
    monkeypatch.setenv("ESTATE_MEMORY_RANK", "bm25")
    query = "Where does Vinay live and work"
    old = [f"[{r[0]}] {r[1]}" for r in conn.execute(
        "SELECT f.subject, f.content FROM facts_fts JOIN facts f ON f.id = facts_fts.rowid "
        "WHERE facts_fts MATCH ? AND f.valid_to IS NULL ORDER BY rank LIMIT 5",
        (store_mod._fts_query(query),))]
    assert facts.search(query, 5) == old


def test_the_newer_of_two_equal_matches_ranks_first(tmp_path):
    conn = connect(tmp_path)
    facts = SqliteFactStore(conn)
    facts.write("travel", "Flight to Lyon on BA", learnt_at="2026-01-01")
    facts.write("work", "Flight to Lyon on BA booked by Jo", learnt_at="2026-11-01")
    assert facts.search("flight kochi", 2)[0] == "[work] Flight to Lyon on BA booked by Jo"


def test_times_used_lifts_a_fact(tmp_path):
    conn = connect(tmp_path)
    facts = SqliteFactStore(conn)
    for subject in ("a-one", "b-two", "c-three"):
        facts.write(subject, "Likes oolong tea", learnt_at="2026-01-01")
    before = facts.search("oolong", 3)
    facts.mark_used([before[-1]] * 5)
    assert facts.search("oolong", 3)[0] == before[-1]


def test_the_subject_outweighs_the_body(tmp_path):
    conn = connect(tmp_path)
    facts = SqliteFactStore(conn)
    facts.write("bank", "Vinay uses Monzo", learnt_at="2026-01-01")
    facts.write("notes", "The river bank walk was muddy", learnt_at="2026-01-01")
    assert facts.search("bank", 1) == ["[bank] Vinay uses Monzo"]


def test_a_question_about_nothing_stored_finds_nothing(tmp_path):
    _, facts = _seeded(tmp_path)
    assert facts.search("What is the wifi password?", 5) == []
