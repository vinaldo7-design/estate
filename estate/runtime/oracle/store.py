"""Donna's own store: <home>/oracle/, the one place she may write (decision 0101).

    oracle.db             research requests and the stages each spent, findings,
                          brief items, the ledger, proposals for Fox, and one
                          row per run
    standing-brief.md     what she looks for; changed only through an
                          approved in-tray card (step 2), never by her
    briefs/, desks/       the files she writes each night

`path` resolves a name inside the store and refuses anything outside it, so
her store tools cannot reach Alfred's memory, Fox's self.db or the repo.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

FOLDER = "oracle"
DB = "oracle.db"
STANDING = "standing-brief.md"
# Files her own tools may never write: the database (written by the harness
# only) and the standing brief (changed only on Mr Nair's approval).
SEALED = frozenset({DB, STANDING})

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asker TEXT NOT NULL,               -- vinay, alfred, fox or gordon
    question TEXT NOT NULL,
    why TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'tonight',    -- tonight, now or standing
    deadline TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
        -- queued, needs_answer, running, filed, refused, out_of_budget, cancelled
    clarify TEXT NOT NULL DEFAULT '',  -- her one question back
    clarify_answer TEXT NOT NULL DEFAULT '',
    result_ref TEXT NOT NULL DEFAULT '',     -- the report's file in her store
    reason TEXT NOT NULL DEFAULT '',
    runs INTEGER NOT NULL DEFAULT 0,
    tokens INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_run_at TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,                -- night or desk or question
    desk TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'running',  -- running, done, empty, capped, failed
    tokens INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    ended_at TEXT
);
CREATE TABLE IF NOT EXISTS findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER,
    desk TEXT NOT NULL,
    claim TEXT NOT NULL,
    source_url TEXT NOT NULL,
    source_type TEXT NOT NULL,         -- primary or secondary
    quote TEXT NOT NULL DEFAULT '',
    published TEXT NOT NULL DEFAULT '',
    key TEXT NOT NULL,                 -- what the ledger compares
    score REAL NOT NULL DEFAULT 0,
    place TEXT NOT NULL DEFAULT 'shelf',     -- shelf, brief or dropped
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS brief_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL,
    run_id INTEGER,
    desk TEXT NOT NULL,
    headline TEXT NOT NULL,
    why_it_matters TEXT NOT NULL,
    rests_on TEXT NOT NULL,            -- paper, vendor post, news report, single source
    sources TEXT NOT NULL DEFAULT '[]',
    private INTEGER NOT NULL DEFAULT 0,
    confidence_note TEXT NOT NULL DEFAULT '',
    finding_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    desk TEXT NOT NULL,
    headline TEXT NOT NULL,
    claim TEXT NOT NULL DEFAULT '',
    item_id INTEGER,
    thumb TEXT NOT NULL DEFAULT '',    -- up, down or empty
    prediction TEXT NOT NULL DEFAULT '',
    check_by TEXT,
    first_briefed TEXT NOT NULL,
    last_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idea TEXT NOT NULL,
    evidence TEXT NOT NULL DEFAULT '[]',
    answers_question INTEGER,
    status TEXT NOT NULL DEFAULT 'proposed',
    created_at TEXT NOT NULL
);
-- Decision 0218: one row per stage a request spent, each status it held.
CREATE TABLE IF NOT EXISTS request_stages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER NOT NULL,
    stage TEXT NOT NULL,               -- a requests.status value: queued, running, filed...
    started_at TEXT NOT NULL,
    ended_at TEXT                      -- NULL while the request rests in it
);
CREATE INDEX IF NOT EXISTS request_stages_request ON request_stages (request_id);
"""


class OutsideStore(ValueError):
    """A path that is not inside Donna's store, or one she may not write."""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def folder(home: Path) -> Path:
    """<home>/oracle/. Not created here."""
    return Path(home) / FOLDER


def path(home: Path, name: str, *, writing: bool = False) -> Path:
    """`name` resolved inside her store. Anything that leaves it is refused,
    and so is a write to a sealed file."""
    base = folder(home).resolve()
    raw = str(name or "").strip()
    if not raw or raw.startswith(("/", "~")):
        raise OutsideStore(f"{raw or 'an empty name'} is not a name inside Donna's store.")
    target = (base / raw).resolve()
    if target != base and base not in target.parents:
        raise OutsideStore(f"{raw} is outside Donna's store.")
    if writing and target.relative_to(base).as_posix() in SEALED:
        raise OutsideStore(f"{raw} is sealed: the harness writes it, never her tools.")
    return target


def connect(home: Path) -> sqlite3.Connection:
    """Her database, created on first use."""
    base = folder(home)
    base.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(base / DB, timeout=10)
    conn.row_factory = sqlite3.Row
    with conn:
        conn.executescript(SCHEMA)
        # decision 0107: the editor's topic label, for counting recurrence
        if "topic" not in {r[1] for r in conn.execute("PRAGMA table_info(findings)")}:
            try:
                conn.execute("ALTER TABLE findings ADD COLUMN topic TEXT NOT NULL DEFAULT ''")
            except sqlite3.OperationalError:   # two connections raced to add it
                pass
    return conn


def rows(home: Path, sql: str, args: tuple = ()) -> list[dict]:
    with closing(connect(home)) as conn:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
