"""The Memory health numbers, read from state.db and self.db (decision 0087).

Both databases are opened read-only: nothing is written and neither is created.
A missing file, table or column (a database from before the migration) counts
as zero.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

UNUSED_DAYS = 30


def _rows(path: Path, sql: str) -> list[tuple]:
    """The rows `sql` reads from the database at `path`, or none when the file,
    a table or a column is missing."""
    if not path.is_file():
        return []
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    try:
        return conn.execute(sql).fetchall()
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()


def _older(value, cutoff: datetime) -> bool:
    """Whether `value` is a time or bare date (midnight), UTC, before `cutoff`.
    A value that does not parse is not."""
    try:
        when = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return False
    return (when if when.tzinfo else when.replace(tzinfo=UTC)) < cutoff


def _has_job(jobs) -> bool:
    """Whether a `jobs` column holds a non-empty JSON list."""
    try:
        found = json.loads(jobs)
    except (TypeError, ValueError):
        return False
    return isinstance(found, list) and bool(found)


def _with_job(rows: list[tuple]) -> dict:
    return {"with_job": sum(_has_job(r[0]) for r in rows), "total": len(rows)}


def memory_health(home: Path, now: datetime | None = None) -> dict:
    """The five Memory health numbers for the Alfred home at `home`:

    facts       open facts that keep both their sentence and its date, of all open facts
    replaced    facts closed in favour of a successor
    unused_30d  open facts not used (or, never used, not learnt) for more than
                UNUSED_DAYS days before `now`. Lessons and recipes keep no use
                date, so they are not counted.
    lessons     lessons that point to a job, of all lessons
    recipes     recipes that point to a job, of all recipes
    waiting     facts and candidate lessons that wait for the owner
    """
    now = now or datetime.now(UTC)
    cutoff = (now if now.tzinfo else now.replace(tzinfo=UTC)) - timedelta(days=UNUSED_DAYS)
    state, own = home / "state.db", home / "self" / "self.db"

    sourced = [r[0] for r in _rows(
        state, "SELECT COALESCE(quote, '') != '' AND COALESCE(said_at, '') != '' "
               "FROM facts WHERE valid_to IS NULL")]
    replaced = len(_rows(state, "SELECT id FROM facts WHERE superseded_by IS NOT NULL"))
    last_seen = _rows(state, "SELECT COALESCE(last_used, learnt_at, created_at) "
                             "FROM facts WHERE valid_to IS NULL")
    waiting_facts = len(_rows(state, "SELECT id FROM pending_facts WHERE status = 'waiting'"))
    waiting_lessons = len(_rows(own, "SELECT id FROM lessons WHERE status = 'candidate'"))

    return {
        "facts": {"sourced": sum(sourced), "total": len(sourced)},
        "replaced": replaced,
        "unused_30d": sum(_older(r[0], cutoff) for r in last_seen),
        "lessons": _with_job(_rows(own, "SELECT jobs FROM lessons")),
        "recipes": _with_job(_rows(own, "SELECT jobs FROM skills WHERE status != ''")),
        "waiting": {"facts": waiting_facts, "lessons": waiting_lessons,
                    "total": waiting_facts + waiting_lessons},
    }
