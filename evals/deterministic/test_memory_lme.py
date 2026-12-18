"""DETERMINISTIC EVAL: a local LongMemEval-style set over the retrieval layer (decision 0020).

30 synthetic multi-session conversations (evals/memory_sets.py), each one
dated fact and one episode, written through the real write path. 25 questions
in LongMemEval's five kinds: single fact, multi-session, temporal, knowledge
update and abstain. Each is scored on what retrieval hands the model (the top
5 facts and top 3 episodes), with no model call. `make recall` prints it.
"""

from __future__ import annotations

from estate.db import connect
from estate.memory.episodic.store import SqliteEpisodeStore
from estate.memory.semantic.store import SqliteFactStore
from evals import memory_sets

# Before decision 0020: single 5, multi 5, temporal 5, update 1, abstain 0.
PINNED = {"single": 5, "multi": 5, "temporal": 5, "update": 5, "abstain": 5}


def test_the_set_has_thirty_sessions_and_five_kinds():
    assert len(memory_sets.SESSIONS) == 30
    assert {q[0] for q in memory_sets.LME_QUESTIONS} == set(memory_sets.KINDS)


def test_each_kind_is_pinned(tmp_path):
    conn = connect(tmp_path)
    facts, episodes = SqliteFactStore(conn), SqliteEpisodeStore(conn)
    memory_sets.seed_sessions(facts, episodes)
    got = memory_sets.score_lme(facts, episodes)
    total = sum(got[k][0] for k in memory_sets.KINDS)
    print("\nLongMemEval-style: " + ", ".join(f"{k} {got[k][0]}/{got[k][1]}" for k in memory_sets.KINDS)
          + f", total {total}/{len(memory_sets.LME_QUESTIONS)}; failed: {got['failed']}")
    for kind, floor in PINNED.items():
        assert got[kind][0] >= floor, (kind, got["failed"])


def test_episodes_carry_their_channel_and_facts(tmp_path):
    conn = connect(tmp_path)
    memory_sets.seed_sessions(SqliteFactStore(conn), SqliteEpisodeStore(conn))
    rows = conn.execute("SELECT channel, fact_ids FROM episodes").fetchall()
    assert len(rows) == 30
    assert all(r["channel"] for r in rows)
    assert sum(r["fact_ids"] != "[]" for r in rows) == 30
