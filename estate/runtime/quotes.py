"""Quotes: the owner's message text never enters self.db or a commit (decision 0078).

Fox may read the owner's words in two places: the brief of a build that was
passed to him, and the system logs. He uses both only to diagnose. This
module is the check that they go no further:

    note_shown   records every text the `logs` tool showed him (state.db,
                 table `fox_shown`)
    sources      every run of RUN words in a row from a brief's words or a
                 shown log text
    found        True when a text repeats one of those runs

self.db's write gate (estate/runtime/selfmem.py `_text`) and the Done gate
(estate/runtime/brief.py `done`) both ask `found`. A text shorter than RUN
words is not checked: it is too short to be told apart from ordinary prose.
Standard library only, so selfmem can import it.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

RUN = 8                 # words in a row that count as a quote
SHOWN_CHARS = 4000      # each shown text, cut, before it is recorded
SHOWN_SCHEMA = """
CREATE TABLE IF NOT EXISTS fox_shown (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""
_WORD = re.compile(r"[\w']+")


def runs(text: str) -> set[str]:
    """Every run of RUN words in a row in `text`, lower case."""
    words = _WORD.findall(str(text or "").lower())
    return {" ".join(words[i:i + RUN]) for i in range(len(words) - RUN + 1)}


def found(text: str, quoted: Iterable[str]) -> bool:
    """True when `text` repeats a run from `quoted` (what `sources` returns)."""
    quoted = quoted if isinstance(quoted, (set, frozenset)) else set(quoted)
    return bool(quoted) and not runs(text).isdisjoint(quoted)


def note_shown(conn: sqlite3.Connection, texts: Iterable[str]) -> int:
    """Record what the logs tool showed Fox, so it can be refused later."""
    conn.executescript(SHOWN_SCHEMA)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    rows = [(str(t)[:SHOWN_CHARS], now) for t in texts if len(_WORD.findall(str(t or ""))) >= RUN]
    conn.executemany("INSERT INTO fox_shown (text, created_at) VALUES (?, ?)", rows)
    conn.commit()
    return len(rows)


_CACHE: dict[str, tuple[tuple, frozenset[str]]] = {}   # db path -> (stamp, runs)


def sources(home: Path) -> frozenset[str]:
    """The runs nothing may repeat: from the words of every brief on the job
    board and from every shown log text. state.db is opened read-only; with
    no state.db there is nothing to protect yet. The runs are kept between
    calls and built again whenever a brief or a shown text has been added,
    which one small query tells, so a read is never stale."""
    import json  # noqa: PLC0415

    db = Path(home) / "state.db"
    if not db.is_file():
        return frozenset()
    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        briefs = "jobs" in tables and "contract" in {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
        shown = "fox_shown" in tables
        stamp = (
            conn.execute("SELECT COUNT(*), MAX(id) FROM jobs WHERE contract != ''").fetchone() if briefs else None,
            conn.execute("SELECT COUNT(*), MAX(id) FROM fox_shown").fetchone() if shown else None)
        stamp = tuple(tuple(s) if s else None for s in stamp)
        kept = _CACHE.get(str(db))
        if kept is not None and kept[0] == stamp:
            return kept[1]
        out: set[str] = set()
        if briefs:
            for (contract,) in conn.execute("SELECT contract FROM jobs WHERE contract != ''"):
                for said in json.loads(contract).get("words", []):
                    out |= runs(said)
        if shown:
            for (text,) in conn.execute("SELECT text FROM fox_shown"):
                out |= runs(text)
    finally:
        conn.close()
    _CACHE[str(db)] = (stamp, frozenset(out))
    return _CACHE[str(db)][1]
