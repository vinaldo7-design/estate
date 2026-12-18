"""A run over uncommitted edits does not turn the scoreboard red.

Every worktree's `make eval` lands in the same eval_runs table. On 9 to 11
December 121 of 147 red regression runs were over uncommitted edits in some
worktree, and they raised "scoreboard red" nudges about code nobody had
committed. scoreboard_red now reads committed (clean) runs only.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from estate.runtime import scheduler, selfmem

NOW = datetime(2026, 12, 11, 2, 0, tzinfo=UTC)


def _runs(home, *rows):
    path = home / "self" / "self.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript(selfmem.SCHEMA)
        for failed, dirty in rows:
            conn.execute("INSERT INTO eval_runs (ran_at, passed, failed, dirty) VALUES (?, ?, ?, ?)",
                         (NOW.isoformat(), 100, failed, dirty))


def test_a_dirty_red_run_is_ignored(tmp_path):
    _runs(tmp_path, (0, 0), (5, 1))
    assert scheduler.scoreboard_red(tmp_path, NOW) == []


def test_a_clean_red_run_still_nudges(tmp_path):
    _runs(tmp_path, (0, 0), (5, 1), (2, 0))
    found = scheduler.scoreboard_red(tmp_path, NOW)
    assert [f.key for f in found] == ["eval-red:3"]
    assert "run 3 has 2 failing of 102" in found[0].text


def test_the_streak_skips_dirty_runs(tmp_path):
    _runs(tmp_path, (0, 0), (1, 0), (0, 1), (2, 0))
    assert [f.key for f in scheduler.scoreboard_red(tmp_path, NOW)] == ["eval-red:2"]
