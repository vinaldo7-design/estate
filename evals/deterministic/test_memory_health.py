"""DETERMINISTIC EVAL: the Memory health numbers (decision 0087).

How many open facts carry their source, how many facts were replaced, how many
have gone unused, how many lessons and recipes point to a job, and how much is
waiting for the owner. The read never writes and never creates a database.

Offline: SQLite in tmp_path, no keys, no network.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from estate.db import connect
from estate.memory.semantic.store import SqliteFactStore
from estate.ops.memory_health import memory_health
from estate.runtime.selfmem import SelfMemory

ZEROS = {
    "facts": {"sourced": 0, "total": 0},
    "replaced": 0,
    "unused_30d": 0,
    "lessons": {"with_job": 0, "total": 0},
    "recipes": {"with_job": 0, "total": 0},
    "waiting": {"facts": 0, "lessons": 0, "total": 0},
}
STEPS = ["Read the view.", "Write the test.", "Run the suite."]


def _set(conn, fact_id, **values):
    for column, value in values.items():
        conn.execute(f"UPDATE facts SET {column} = ? WHERE id = ?", (value, fact_id))
    conn.commit()


def test_the_five_numbers(tmp_path):
    conn = connect(tmp_path)
    facts = SqliteFactStore(conn)
    facts.write("alex", "Alex rows on Sundays", quote="I row every Sunday")
    facts.write("priya", "Priya plays chess")
    paris = facts.write("sam", "Sam lives in Paris", quote="I live in Paris")["id"]
    assert facts.update(paris, "Sam lives in Berlin")
    old = facts.write("kit", "Kit keeps bees")["id"]
    _set(conn, old, learnt_at="2000-01-01 10:00:00")
    facts.hold("lee", "Lee likes jazz", "third_party", origin="mail")

    memory = SelfMemory(tmp_path, journal_dir=None, owner=[])
    memory.add_lesson("Run make lint before each commit.", "Job 5: lint was red.", "review", 0.5)
    memory.add_lesson("Read the gotchas file first.", "Commit 125785c.", "commit", 0.5)
    settled = memory.add_lesson("Keep every pull request small.", "Commit 9f1c2ab.", "commit", 0.5)
    with sqlite3.connect(memory.path) as own:
        own.execute("UPDATE lessons SET status = 'confirmed' WHERE id = ?", (settled,))
    own.close()
    memory.add_recipe("add a panel", "A new panel.", STEPS, "Job 7, PR 3.")
    memory.add_skill("tidy a view", "A messy view.", STEPS, "Job 8.")   # a self-skill, not a recipe

    assert memory_health(tmp_path) == {
        "facts": {"sourced": 1, "total": 4},
        "replaced": 1,
        "unused_30d": 1,
        "lessons": {"with_job": 1, "total": 3},
        "recipes": {"with_job": 1, "total": 1},
        "waiting": {"facts": 1, "lessons": 2, "total": 3},
    }


def test_empty_home_is_all_zeros_and_creates_nothing(tmp_path):
    assert memory_health(tmp_path) == ZEROS
    assert list(tmp_path.iterdir()) == []


def test_database_from_before_the_migration_reads_as_zeros(tmp_path):
    old = sqlite3.connect(tmp_path / "state.db")
    old.executescript(
        "CREATE TABLE facts (id INTEGER PRIMARY KEY, subject TEXT, content TEXT, created_at TEXT);"
        "INSERT INTO facts (subject, content, created_at) VALUES ('alex', 'Alex rows', '2000-01-01');")
    old.close()
    (tmp_path / "self").mkdir()
    own = sqlite3.connect(tmp_path / "self" / "self.db")
    own.executescript(
        "CREATE TABLE lessons (id INTEGER PRIMARY KEY, text TEXT, status TEXT);"
        "INSERT INTO lessons (text, status) VALUES ('Lint first.', 'candidate');")
    own.close()

    health = memory_health(tmp_path)
    # no `jobs` column and no skills or pending_facts table; the waiting lesson can still be read
    assert health == {**ZEROS, "waiting": {"facts": 0, "lessons": 1, "total": 1}}


def test_a_fact_used_this_week_is_not_unused(tmp_path):
    conn = connect(tmp_path)
    facts = SqliteFactStore(conn)
    fact = facts.write("alex", "Alex likes jazz")["id"]
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    _set(conn, fact, learnt_at="2026-01-01 10:00:00", last_used="2026-12-08 10:00:00")
    assert memory_health(tmp_path, now)["unused_30d"] == 0
    _set(conn, fact, last_used="2026-10-01 10:00:00")
    assert memory_health(tmp_path, now)["unused_30d"] == 1


def test_unused_means_more_than_30_days_by_the_best_date_there_is(tmp_path):
    conn = connect(tmp_path)
    facts = SqliteFactStore(conn)
    fact = facts.write("alex", "Alex likes jazz")["id"]
    now = datetime(2026, 12, 11, 0, 0, tzinfo=UTC)

    def unused(learnt_at, created_at="2026-12-10 10:00:00"):
        _set(conn, fact, learnt_at=learnt_at, created_at=created_at)
        return memory_health(tmp_path, now)["unused_30d"]

    assert unused("2026-11-11") == 0                      # a bare date is midnight: exactly 30 days
    assert unused("2026-11-10 23:59:59") == 1
    assert unused(None, created_at="2026-01-01") == 1     # an older row has only created_at
    assert unused("long ago", created_at="2026-01-01") == 0   # does not parse: not counted
