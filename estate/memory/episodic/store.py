"""Episodic memory — dated events: what happened, and when.

Semantic memory answers "what do I know?"; episodic answers "what happened
last Tuesday?". Same SQLite file, but every row carries a date and retrieval
blends relevance (FTS rank) with recency — the whiteboard's "RAG for
relevance + SQL for recency".

Decision 0020: each episode also keeps its channel, the ids of the facts kept
with it and an importance, and the search scores all of it in SQL:

    bm25 / (1 + bm25)  +  RECENCY / (1 + age in days / HALF_LIFE_DAYS)  +  IMPORTANCE * importance

`ESTATE_MEMORY_RANK=bm25` keeps the order from before: relevance, then date.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date

from estate.memory.semantic.store import STOP, _fts_query, rank_mode

RECENCY = 0.15
HALF_LIFE_DAYS = 30.0
IMPORTANCE = 0.2


def importance_of(fact_ids: list) -> float:
    """0.3 for an episode with no facts, 0.1 more for each fact kept, to 1."""
    return min(1.0, 0.3 + 0.1 * len(fact_ids))


class SqliteEpisodeStore:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def add(self, summary: str, happened_at: str, channel: str = "",
            fact_ids: list | None = None, importance: float | None = None) -> int:
        fact_ids = list(fact_ids or [])
        cur = self.conn.execute(
            "INSERT INTO episodes (happened_at, summary, channel, fact_ids, importance) "
            "VALUES (?,?,?,?,?)",
            (happened_at, summary, channel, json.dumps(fact_ids),
             importance_of(fact_ids) if importance is None else importance),
        )
        self.conn.commit()
        return cur.lastrowid

    def set_facts(self, episode_id: int, fact_ids: list) -> None:
        """Decision 0021: consolidation writes the episode before its facts
        (each fact names its episode), then records the facts here."""
        fact_ids = list(fact_ids)
        self.conn.execute("UPDATE episodes SET fact_ids = ?, importance = ? WHERE id = ?",
                          (json.dumps(fact_ids), importance_of(fact_ids), episode_id))
        self.conn.commit()

    def search(self, query: str, top_k: int = 3, since: str | None = None,
               until: str | None = None, today: str | None = None) -> list[str]:
        """Best first. `since` and `until` (ISO dates, `until` exclusive) keep
        the search to a window before anything is ranked (decision 0019);
        with no match inside it, the window's newest come back. `today` is
        the date recency is measured from."""
        window, params = "", []
        if since:
            window, params = window + " AND e.happened_at >= ?", [*params, since]
        if until:
            window, params = window + " AND e.happened_at < ?", [*params, until]
        rows = []
        if rank_mode() == "bm25":
            fts = _fts_query(query)
            if fts:
                rows = self.conn.execute(
                    "SELECT e.happened_at, e.summary FROM episodes_fts JOIN episodes e "
                    f"ON e.id = episodes_fts.rowid WHERE episodes_fts MATCH ?{window} "
                    "ORDER BY rank, e.happened_at DESC LIMIT ?",
                    (fts, *params, top_k),
                ).fetchall()
        else:
            fts = _fts_query(query, STOP)
            if fts:
                rows = self.conn.execute(
                    "SELECT e.happened_at, e.summary FROM episodes_fts JOIN episodes e "
                    f"ON e.id = episodes_fts.rowid WHERE episodes_fts MATCH ?{window} "
                    "ORDER BY (-bm25(episodes_fts)) / (1.0 - bm25(episodes_fts)) "
                    "+ ? / (1.0 + MAX(0.0, COALESCE(julianday(?) - julianday(e.happened_at), 0.0)) / ?) "
                    "+ ? * COALESCE(e.importance, 0.3) DESC, e.happened_at DESC LIMIT ?",
                    (fts, *params, RECENCY, today or date.today().isoformat(), HALF_LIFE_DAYS,
                     IMPORTANCE, top_k),
                ).fetchall()
        if not rows and (window or not fts):
            rows = self.conn.execute(
                f"SELECT e.happened_at, e.summary FROM episodes e WHERE 1=1{window} "
                "ORDER BY e.happened_at DESC LIMIT ?", (*params, top_k)).fetchall()
        return [f"({r['happened_at']}) {r['summary']}" for r in rows]

    def recent(self, top_k: int = 3) -> list[str]:
        rows = self.conn.execute(
            "SELECT happened_at, summary FROM episodes ORDER BY happened_at DESC LIMIT ?",
            (top_k,),
        ).fetchall()
        return [f"({r['happened_at']}) {r['summary']}" for r in rows]

    def list(self, limit: int = 200) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id, happened_at, summary, created_at, channel, fact_ids, importance "
            "FROM episodes ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def delete(self, episode_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM episodes WHERE id=?", (episode_id,))
        self.conn.commit()
        return cur.rowcount > 0
