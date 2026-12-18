"""Fox's job store keeps tokens per job and per slice (decision 0151): the
columns are nullable, an older table gains them, and a figure that was never
recorded is NULL, never zero."""
from __future__ import annotations

from estate.db import connect
from estate.runtime import jobs

NEW = ("tokens_in", "tokens_out", "tokens_cached", "started_at", "ended_at")

# The two tables as they stood before decision 0151.
OLD_SCHEMA = """
CREATE TABLE jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL DEFAULT 'fox',
    brief TEXT NOT NULL,
    status TEXT NOT NULL,
    model TEXT NOT NULL DEFAULT '',
    steps INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    reply TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    pr INTEGER,
    card INTEGER,
    merge_commit TEXT NOT NULL DEFAULT '',
    restart_at TEXT,
    reopens INTEGER NOT NULL DEFAULT 0,
    contract TEXT NOT NULL DEFAULT '',
    checks TEXT NOT NULL DEFAULT '',
    report TEXT NOT NULL DEFAULT '',
    recipe_id INTEGER,
    followed TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    ended_at TEXT
);
CREATE TABLE slices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    files TEXT NOT NULL DEFAULT '[]',
    done TEXT NOT NULL DEFAULT '',
    test TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    steps INTEGER NOT NULL DEFAULT 0,
    minutes REAL NOT NULL DEFAULT 0,
    step_ups INTEGER NOT NULL DEFAULT 0,
    verdict TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""


def _record(**extra):
    return {"name": "store", "files": ["a.py"], "done": "it is stored", "test": "t.py::test_it",
            "model": jobs.SONNET, "steps": 4, "minutes": 1.5, "step_ups": 0,
            "verdict": "merged", "reason": "", **extra}


def test_a_slice_row_keeps_its_tokens_and_times(tmp_path):
    conn = connect(tmp_path)
    job = jobs.create(conn, "store tokens")
    kept = {"tokens_in": 1200, "tokens_out": 300, "tokens_cached": 800,
            "started_at": "2026-12-11T09:00:00+00:00", "ended_at": "2026-12-11T09:02:00+00:00"}

    jobs.record_slice(conn, job, _record(**kept))

    [row] = jobs.slices(conn, job)
    assert {k: row[k] for k in NEW} == kept


def test_a_slice_without_them_reads_back_none(tmp_path):
    conn = connect(tmp_path)
    job = jobs.create(conn, "store tokens")

    jobs.record_slice(conn, job, _record())
    jobs.record_slice(conn, job, _record(**dict.fromkeys(NEW)))

    rows = jobs.slices(conn, job)
    assert len(rows) == 2
    for row in rows:
        assert all(row[k] is None for k in NEW)


def test_an_older_database_gains_the_columns(tmp_path):
    conn = connect(tmp_path)
    conn.executescript(OLD_SCHEMA)
    conn.execute("INSERT INTO jobs (brief, status, steps, created_at, updated_at) "
                 "VALUES ('an old job', 'live', 7, 'then', 'then')")
    conn.execute("INSERT INTO slices (job_id, name, steps, created_at) VALUES (1, 'old', 3, 'then')")
    conn.commit()

    jobs.ensure(conn)
    jobs.ensure(conn)   # a second run finds nothing to add

    job = jobs.get(conn, 1)
    assert (job["brief"], job["status"], job["steps"]) == ("an old job", "live", 7)
    assert all(job[k] is None for k in ("tokens_in", "tokens_out", "tokens_cached"))
    [row] = jobs.slices(conn, 1)
    assert (row["name"], row["steps"], row["created_at"]) == ("old", 3, "then")
    assert all(row[k] is None for k in NEW)


def test_set_tokens_writes_a_jobs_three_figures(tmp_path):
    conn = connect(tmp_path)
    job = jobs.create(conn, "store tokens")

    jobs.set_tokens(conn, job, {"in": 5000, "out": 700, "cached": 4000})
    row = jobs.get(conn, job)
    assert (row["tokens_in"], row["tokens_out"], row["tokens_cached"]) == (5000, 700, 4000)

    jobs.set_tokens(conn, job, None)
    assert jobs.get(conn, job) == row

    jobs.set_tokens(conn, job, {"in": 6000, "out": 900})
    row = jobs.get(conn, job)
    assert (row["tokens_in"], row["tokens_out"], row["tokens_cached"]) == (6000, 900, None)
    assert row["status"] == jobs.QUEUED
