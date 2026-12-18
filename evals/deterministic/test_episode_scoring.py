"""DETERMINISTIC EVAL: structured episodes, scored in SQL (decision 0020).

Each episode keeps its channel, the facts kept with it and an importance. The
search ranks by BM25 plus recency decay plus importance, in one SQL query;
ESTATE_MEMORY_RANK=bm25 keeps the order from before.
"""

from __future__ import annotations

import json

from estate.db import connect
from estate.memory.consolidation import kept_if_due
from estate.memory.episodic.store import SqliteEpisodeStore, importance_of
from estate.memory.semantic.store import SqliteFactStore
from evals.helpers import ScriptedClient, response, text_block


def _stores(tmp_path):
    conn = connect(tmp_path)
    return conn, SqliteFactStore(conn), SqliteEpisodeStore(conn)


def test_the_columns_exist_and_add_returns_the_id(tmp_path):
    conn, _, episodes = _stores(tmp_path)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(episodes)")}
    assert {"channel", "fact_ids", "importance"} <= cols
    eid = episodes.add("Walked the canal", "2026-11-01", channel="voice", fact_ids=[4, 7])
    row = conn.execute("SELECT * FROM episodes WHERE id = ?", (eid,)).fetchone()
    assert (row["channel"], json.loads(row["fact_ids"]), row["importance"]) == (
        "voice", [4, 7], importance_of([4, 7]))


def test_of_two_equal_matches_the_newer_wins(tmp_path):
    _, _, episodes = _stores(tmp_path)
    episodes.add("Dinner with Priya", "2026-03-01")
    episodes.add("Dinner with Priya", "2026-11-30")
    assert episodes.search("dinner priya", 1, today="2026-12-08") == ["(2026-11-30) Dinner with Priya"]


def test_importance_lifts_an_episode_of_the_same_age(tmp_path):
    _, _, episodes = _stores(tmp_path)
    episodes.add("Lunch with Alex at Rosa", "2026-11-30", importance=0.3)
    episodes.add("Lunch with Alex at Mews", "2026-11-30", importance=1.0)
    assert episodes.search("lunch alex", 1, today="2026-12-08") == [
        "(2026-11-30) Lunch with Alex at Mews"]


def test_relevance_still_beats_a_newer_weak_match(tmp_path):
    _, _, episodes = _stores(tmp_path)
    # BM25 needs a corpus: with two rows every word is in half of them
    for i, topic in enumerate(("Gym session", "Called mum", "Read Middlemarch", "Fixed the bike",
                               "Tax return with Sam", "Walked the canal", "Booked the MOT")):
        episodes.add(topic, f"2026-0{i + 1}-15")
    episodes.add("Booked the Lisbon hotel, the Memmo Alfama, for the Lisbon trip", "2026-06-01")
    episodes.add("Paid the gas bill, mentioned Lisbon", "2026-12-07")
    assert "Memmo" in episodes.search("Lisbon hotel trip", 1, today="2026-12-08")[0]


def test_bm25_mode_keeps_the_old_order(tmp_path, monkeypatch):
    _, _, episodes = _stores(tmp_path)
    episodes.add("Dinner with Priya", "2026-03-01")
    episodes.add("Dinner with Priya and Ben at Dishoom", "2026-11-30")
    monkeypatch.setenv("ESTATE_MEMORY_RANK", "bm25")
    assert episodes.search("dinner priya", 1)[0].startswith("(2026-03-01)")


def test_consolidation_stores_the_channel_the_facts_and_three_lines(tmp_path):
    conn, facts, episodes = _stores(tmp_path)
    conn.execute("INSERT INTO chat_log (role, content, source) VALUES ('user', 'hi', 'voice')")
    conn.execute("INSERT INTO chat_log (role, content, source) VALUES ('assistant', 'ok', 'voice')")
    conn.commit()
    distilled = json.dumps({"facts": [{"subject": "alex", "content": "Alex lives in Berlin"}],
                            "episode": "One.\nTwo.\nThree.\nFour."})
    detail: dict = {}
    kept_if_due(conn, ScriptedClient([response([text_block(distilled)])]), "small", 1,
                facts, episodes, detail=detail)
    row = conn.execute("SELECT * FROM episodes").fetchone()
    assert row["summary"] == "One.\nTwo.\nThree."
    assert row["channel"] == "voice"
    assert json.loads(row["fact_ids"]) == detail["kept_ids"]
    assert detail["episode_id"] == row["id"]
