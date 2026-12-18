"""One SQLite file (state.db) holds everything Alfred remembers and does.

This mirrors the Hermes approach on the whiteboard: SQLite + FTS5, no server.
Open it yourself anytime:  sqlite3 ~/.estate/state.db '.tables'
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

SCHEMA = """
-- Flagship-task artifact: events the calendar tool creates. The deterministic
-- eval asserts directly on rows in this table ("did the meeting trigger?").
CREATE TABLE IF NOT EXISTS calendar_events (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    start TEXT NOT NULL,           -- ISO 8601
    "end" TEXT,
    attendees TEXT DEFAULT '',     -- comma-separated
    notes TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now'))
);

-- Semantic memory: durable facts about you, your people, your projects.
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,         -- who/what the fact is about, e.g. 'alex'
    content TEXT NOT NULL,         -- the fact itself
    source TEXT DEFAULT 'user',    -- 'user' (told directly) or 'consolidation'
    created_at TEXT DEFAULT (datetime('now')),
    -- Spec 006: 0 while a kept fact still has to reach Shared Memory, and the
    -- scope it goes to there. Every other fact is 1: nothing to send.
    synced INTEGER DEFAULT 1,
    scope TEXT DEFAULT 'global',
    -- Decision 0003: the source of someone else's words the fact was written
    -- from ('mail'), when its turn read one; '' for the owner's own facts.
    origin TEXT DEFAULT '',
    -- Decision 0020: bi-temporal. valid_from/valid_to bound when the fact
    -- held, learnt_at is when Alfred learnt it (NULL on older rows: read
    -- created_at), and a fact that changed points at its successor. Closed
    -- facts are kept as history and never searched. `used` counts the turns
    -- the fact was put in the prompt.
    valid_from TEXT,
    valid_to TEXT,
    learnt_at TEXT,
    superseded_by INTEGER,
    used INTEGER DEFAULT 0,
    -- Decision 0021: the episodes the fact came from (JSON list of ids), and
    -- 1 once the owner confirmed it (save_note, or Confirm on the Memory page).
    -- A consolidated fact that would replace a confirmed one waits instead.
    episode_ids TEXT DEFAULT '[]',
    confirmed INTEGER DEFAULT 0,
    -- Decision 0087: memory keeps its sources. `quote` is the sentence the
    -- fact was taken from, `said_at` when it was said, `said_where` the place
    -- ('chat', 'mail', 'call', 'told', or another source as given), `said_by`
    -- 'owner' or 'inferred', and `source_rows` the chat_log ids behind it
    -- (JSON list). `ends_at` is a known end date (YYYY-MM-DD) or NULL, and
    -- `last_used` is when the fact was last put in a prompt.
    quote TEXT DEFAULT '',
    said_at TEXT DEFAULT '',
    said_where TEXT DEFAULT '',
    said_by TEXT DEFAULT '',
    source_rows TEXT DEFAULT '[]',
    ends_at TEXT,
    last_used TEXT
);

-- Decision 0021: facts that wait for the owner. A fact only third-party text
-- supports ('third_party'), or one that would replace a confirmed fact
-- ('contradicts'). The prompt never reads this table; a confirm writes the
-- fact into `facts`, a reject keeps the row as 'rejected'. Nothing is deleted.
CREATE TABLE IF NOT EXISTS pending_facts (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    content TEXT NOT NULL,
    reason TEXT NOT NULL,
    origin TEXT DEFAULT '',
    contradicts INTEGER,
    episode_ids TEXT DEFAULT '[]',
    status TEXT DEFAULT 'waiting',
    created_at TEXT DEFAULT (datetime('now')),
    decided_at TEXT,
    fact_id INTEGER,
    -- Decision 0087: a waiting fact keeps its sentence, date, place, speaker,
    -- chat rows and known end, so a confirm carries them into `facts`.
    quote TEXT DEFAULT '',
    said_at TEXT DEFAULT '',
    said_where TEXT DEFAULT '',
    said_by TEXT DEFAULT '',
    source_rows TEXT DEFAULT '[]',
    ends_at TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(
    subject, content, content=facts, content_rowid=id
);
CREATE TRIGGER IF NOT EXISTS facts_ai AFTER INSERT ON facts BEGIN
    INSERT INTO facts_fts(rowid, subject, content) VALUES (new.id, new.subject, new.content);
END;
CREATE TRIGGER IF NOT EXISTS facts_ad AFTER DELETE ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, subject, content) VALUES ('delete', old.id, old.subject, old.content);
END;
CREATE TRIGGER IF NOT EXISTS facts_au AFTER UPDATE OF subject, content ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, subject, content) VALUES ('delete', old.id, old.subject, old.content);
    INSERT INTO facts_fts(rowid, subject, content) VALUES (new.id, new.subject, new.content);
END;

-- Episodic memory: dated things that happened (past chats, distilled).
CREATE TABLE IF NOT EXISTS episodes (
    id INTEGER PRIMARY KEY,
    happened_at TEXT NOT NULL,     -- ISO 8601 date of the episode
    summary TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now')),
    -- Decision 0020: the channel the conversation came through, the ids of
    -- the facts kept with it (JSON list) and an importance from 0 to 1.
    channel TEXT DEFAULT '',
    fact_ids TEXT DEFAULT '[]',
    importance REAL DEFAULT 0.3
);
CREATE VIRTUAL TABLE IF NOT EXISTS episodes_fts USING fts5(
    summary, content=episodes, content_rowid=id
);
CREATE TRIGGER IF NOT EXISTS episodes_ai AFTER INSERT ON episodes BEGIN
    INSERT INTO episodes_fts(rowid, summary) VALUES (new.id, new.summary);
END;
CREATE TRIGGER IF NOT EXISTS episodes_ad AFTER DELETE ON episodes BEGIN
    INSERT INTO episodes_fts(episodes_fts, rowid, summary) VALUES ('delete', old.id, old.summary);
END;

-- Raw chat log ("save the messages" box). Consolidation reads from here.
-- session_id tags each row with which conversation it belongs to, so the
-- dashboard can offer "New chat" and switch between past sessions (like a
-- chat app). Everything shares this one table — sessions are just a label.
CREATE TABLE IF NOT EXISTS chat_log (
    id INTEGER PRIMARY KEY,
    role TEXT NOT NULL,            -- 'user' | 'assistant'
    content TEXT NOT NULL,
    consolidated INTEGER DEFAULT 0,
    session_id TEXT DEFAULT 'default',
    created_at TEXT DEFAULT (datetime('now'))
);

-- Skill misses: turns where Vinay said "this skill should have fired". The
-- dashboard's skill trace writes here; nothing reads it back into a prompt.
-- It is a worklist for rewording a skill's name and description.
CREATE TABLE IF NOT EXISTS skill_miss (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id TEXT NOT NULL,
    skill TEXT NOT NULL,
    message TEXT NOT NULL,         -- what the user said that turn
    score INTEGER,                 -- the overlap the matcher counted
    terms TEXT,                    -- JSON list of the words that did match
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (turn_id, skill)
);

-- Who is behind each (channel, handle), set by a pairing code (decision 0017,
-- estate/gateway/door.py). The owner on the Mac, on a paired phone and on a
-- paired chat account is one person, "owner", to memory.
CREATE TABLE IF NOT EXISTS identities (
    channel TEXT NOT NULL,
    handle TEXT NOT NULL,
    person TEXT NOT NULL,
    paired_at TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (channel, handle)
);
-- Decision 0045: what `estate import` has written, one row per conversation
-- or memory file, so importing the same history twice adds nothing.
CREATE TABLE IF NOT EXISTS imported (
    source TEXT NOT NULL,          -- the importer, e.g. 'claude-import'
    key TEXT NOT NULL,             -- e.g. 'claude.ai:<uuid>', 'claude-code:<session>'
    episode_id INTEGER,
    imported_at TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (source, key)
);
-- Decision 0054: promises found in conversations: who owes whom what, by
-- when (due is YYYY-MM-DD or ''), and the episode it came from. origin names
-- the third-party source ('mail', 'web') when only someone else's text said
-- it; such a promise is 'waiting' until the owner keeps it. Status is open,
-- waiting, done or dropped. Nothing is deleted.
CREATE TABLE IF NOT EXISTS promises (
    id INTEGER PRIMARY KEY,
    owes TEXT NOT NULL,
    owed_to TEXT NOT NULL,
    what TEXT NOT NULL,
    due TEXT DEFAULT '',
    episode_id INTEGER,
    origin TEXT DEFAULT '',
    status TEXT DEFAULT 'open',
    created_at TEXT DEFAULT (datetime('now')),
    decided_at TEXT
);
-- A code `estate pair` printed, good once, until `expires` (Unix seconds).
CREATE TABLE IF NOT EXISTS pairing_codes (
    code TEXT PRIMARY KEY,
    person TEXT NOT NULL,
    expires REAL NOT NULL
);
"""


# Decision 0087: the provenance columns `facts` and `pending_facts` share, as
# (name, SQL type). Older rows read as blank: no sentence was kept for them.
PROVENANCE_COLUMNS = (("quote", "TEXT DEFAULT ''"), ("said_at", "TEXT DEFAULT ''"),
                      ("said_where", "TEXT DEFAULT ''"), ("said_by", "TEXT DEFAULT ''"),
                      ("source_rows", "TEXT DEFAULT '[]'"), ("ends_at", "TEXT"))


def _migrate(conn: sqlite3.Connection) -> None:
    """Additive, idempotent column upgrades for databases created before a
    column existed. SQLite has no 'ADD COLUMN IF NOT EXISTS', so we check."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(chat_log)").fetchall()}
    if "session_id" not in cols:
        conn.execute("ALTER TABLE chat_log ADD COLUMN session_id TEXT DEFAULT 'default'")
        conn.commit()
    if "source" not in cols:
        # which gateway a message came in through (cli / voice / discord / whatsapp / dashboard)
        conn.execute("ALTER TABLE chat_log ADD COLUMN source TEXT DEFAULT 'cli'")
        conn.commit()
    if "meta" not in cols:
        # per-turn telemetry as JSON on the assistant row (gate decision,
        # latency, iterations, tools) — so reopening a thread still shows how
        # each answer was produced, not just the plain text.
        conn.execute("ALTER TABLE chat_log ADD COLUMN meta TEXT")
        conn.commit()
    facts_cols = {r[1] for r in conn.execute("PRAGMA table_info(facts)").fetchall()}
    if "synced" not in facts_cols:
        # Spec 006. Existing rows default to 1, so the backlog is not re-sent
        # to Shared Memory: the capture shim imports that from memory/<id>.md.
        conn.execute("ALTER TABLE facts ADD COLUMN synced INTEGER DEFAULT 1")
        conn.commit()
    if "scope" not in facts_cols:
        conn.execute("ALTER TABLE facts ADD COLUMN scope TEXT DEFAULT 'global'")
        conn.commit()
    if "origin" not in facts_cols:
        conn.execute("ALTER TABLE facts ADD COLUMN origin TEXT DEFAULT ''")
        conn.commit()
    # Decision 0020: the bi-temporal columns. Older rows stay open (valid_to
    # NULL) and read their dates from created_at.
    for column, kind in (("valid_from", "TEXT"), ("valid_to", "TEXT"), ("learnt_at", "TEXT"),
                         ("superseded_by", "INTEGER"), ("used", "INTEGER DEFAULT 0"),
                         # decision 0021: provenance and the owner's confirm
                         ("episode_ids", "TEXT DEFAULT '[]'"), ("confirmed", "INTEGER DEFAULT 0"),
                         *PROVENANCE_COLUMNS,
                         # decision 0087: when the fact was last put in a prompt
                         ("last_used", "TEXT")):
        if column not in facts_cols:
            conn.execute(f"ALTER TABLE facts ADD COLUMN {column} {kind}")
            conn.commit()
    # Decision 0087: a waiting fact keeps the same provenance. Columns are
    # only ever added; no row is rewritten or deleted.
    pending_cols = {r[1] for r in conn.execute("PRAGMA table_info(pending_facts)").fetchall()}
    for column, kind in PROVENANCE_COLUMNS:
        if column not in pending_cols:
            conn.execute(f"ALTER TABLE pending_facts ADD COLUMN {column} {kind}")
            conn.commit()
    # Decision 0020: the index is rebuilt only when the text changes, not on
    # every use count or close. Older databases have the trigger that fires
    # on any update; CREATE ... IF NOT EXISTS would keep it, so it is replaced.
    trigger = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = 'facts_au'").fetchone()
    if trigger and "UPDATE OF" not in trigger[0]:
        conn.execute("DROP TRIGGER facts_au")
        conn.execute(
            "CREATE TRIGGER facts_au AFTER UPDATE OF subject, content ON facts BEGIN "
            "INSERT INTO facts_fts(facts_fts, rowid, subject, content) "
            "VALUES ('delete', old.id, old.subject, old.content); "
            "INSERT INTO facts_fts(rowid, subject, content) VALUES (new.id, new.subject, new.content); "
            "END")
        conn.commit()
    episode_cols = {r[1] for r in conn.execute("PRAGMA table_info(episodes)").fetchall()}
    for column, kind in (("channel", "TEXT DEFAULT ''"), ("fact_ids", "TEXT DEFAULT '[]'"),
                         ("importance", "REAL DEFAULT 0.3")):
        if column not in episode_cols:
            conn.execute(f"ALTER TABLE episodes ADD COLUMN {column} {kind}")
            conn.commit()


# Decision 0020: the size report. Each store's rows and the bytes of its text,
# and the rows each store gained in each of the last few weeks. It only reads.
SIZED = {"facts": ("subject", "content"), "episodes": ("summary",),
         "chat_log": ("content", "meta")}


def sizes(conn: sqlite3.Connection, today: str | None = None, weeks: int = 4) -> dict:
    """{stores: [{name, rows, bytes}], weekly: [{from, until, facts, episodes,
    chat_log}] newest first, file_bytes}. Bytes count the stored text, UTF-8."""
    today = today or date.today().isoformat()
    stores = []
    for table, columns in SIZED.items():
        text = " + ".join(f"COALESCE(length(CAST({c} AS BLOB)), 0)" for c in columns)
        rows, size = conn.execute(f"SELECT COUNT(*), COALESCE(SUM({text}), 0) FROM {table}").fetchone()
        entry = {"name": table, "rows": rows, "bytes": size}
        if table == "facts":
            entry["closed"] = conn.execute(
                "SELECT COUNT(*) FROM facts WHERE valid_to IS NOT NULL").fetchone()[0]
        stores.append(entry)
    end = date.fromisoformat(today) + timedelta(days=1)
    weekly = []
    for n in range(weeks):
        until, since = end - timedelta(days=7 * n), end - timedelta(days=7 * (n + 1))
        week = {"from": since.isoformat(), "until": until.isoformat()}
        for table in SIZED:
            week[table] = conn.execute(
                f"SELECT COUNT(*) FROM {table} WHERE created_at >= ? AND created_at < ?",
                (since.isoformat(), until.isoformat())).fetchone()[0]
        weekly.append(week)
    pages, page_size = (conn.execute("PRAGMA page_count").fetchone()[0],
                        conn.execute("PRAGMA page_size").fetchone()[0])
    return {"stores": stores, "weekly": weekly, "file_bytes": pages * page_size}


def connect(home: Path, check_same_thread: bool = True) -> sqlite3.Connection:
    # check_same_thread=False lets the dashboard's threaded HTTP server reuse
    # one agent connection across worker threads (guarded by a lock). busy_timeout
    # avoids "database is locked" when the dashboard reads while a chat writes.
    conn = sqlite3.connect(home / "state.db", check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=3000")
    # Decision 0075: Alfred and Fox write at the same time from two threads.
    # WAL lets one write while others read; it is a property of the file, so
    # this is a no-op after the first connection sets it.
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn
