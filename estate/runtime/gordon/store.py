"""Gordon's own store: <home>/gordon/, the one place he may write (decision 0111).

    gordon.db       one row per verdict (the table `verdicts`, below), and one
                    row per case a check opened (the table `cases`, decision 0218)
    scorecards/     the scorecards he files (step 2 onward)
    reports/        his nightly and review reports

The verdict record follows the build spec:

    check           review, eval, claim, drill, ladder, citation or estate
    subject         what was inspected: "PR 41", a turn id, an agent
    item            which part of the subject: "overall", "done 2", a flag
    verdict         pass, fail or cannot_tell
    evidence        a JSON list: trace ids, file and line, test names
    reason          one or two sentences
    deterministic   1 when code decided, 0 when a model judged

`cannot_tell` is a first-class answer: `record` stores it as given and never
rounds it to pass; any other value is refused. `path` resolves a name inside
the store and refuses anything outside it, so his store tool cannot reach
Alfred's memory, Fox's self.db or the repo.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

FOLDER = "gordon"
DB = "gordon.db"
FOLDERS = ("scorecards", "reports")
# His own tools may never write the database: verdicts are written by the
# harness code that decided them, through `record`.
SEALED = frozenset({DB})

CHECKS = ("review", "eval", "claim", "drill", "ladder", "citation", "estate")
PASS, FAIL, CANNOT_TELL = "pass", "fail", "cannot_tell"
VERDICTS = (PASS, FAIL, CANNOT_TELL)

SCHEMA = """
CREATE TABLE IF NOT EXISTS verdicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    "check" TEXT NOT NULL,
    subject TEXT NOT NULL,
    item TEXT NOT NULL DEFAULT 'overall',
    verdict TEXT NOT NULL,
    evidence TEXT NOT NULL DEFAULT '[]',
    reason TEXT NOT NULL DEFAULT '',
    deterministic INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''   -- decision 0232: his "What I checked", on the overall row
);
CREATE INDEX IF NOT EXISTS verdicts_subject ON verdicts ("check", subject);
-- Decision 0218: a fail or cannot_tell opens a case; a later pass closes it.
CREATE TABLE IF NOT EXISTS cases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    "check" TEXT NOT NULL,
    subject TEXT NOT NULL,
    item TEXT NOT NULL DEFAULT 'overall',
    status TEXT NOT NULL DEFAULT 'open',     -- open or closed
    opened_by INTEGER NOT NULL,              -- the verdict that opened it
    closed_by INTEGER,
    opened_at TEXT NOT NULL,
    closed_at TEXT
);
CREATE INDEX IF NOT EXISTS cases_open ON cases ("check", subject, item, status);
"""
OPEN, CLOSED = "open", "closed"


class OutsideStore(ValueError):
    """A path that is not inside Gordon's store, or one he may not write."""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def folder(home: Path) -> Path:
    """<home>/gordon/. Not created here."""
    return Path(home) / FOLDER


def path(home: Path, name: str, *, writing: bool = False) -> Path:
    """`name` resolved inside his store. Anything that leaves it is refused,
    and so is a write to the sealed database."""
    base = folder(home).resolve()
    raw = str(name or "").strip()
    if not raw or raw.startswith(("/", "~")):
        raise OutsideStore(f"{raw or 'an empty name'} is not a name inside Gordon's store.")
    target = (base / raw).resolve()
    if target != base and base not in target.parents:
        raise OutsideStore(f"{raw} is outside Gordon's store.")
    if writing and (target == base or target.relative_to(base).as_posix() in SEALED):
        raise OutsideStore(f"{raw} is sealed: the harness writes it, never his tools.")
    return target


def connect(home: Path) -> sqlite3.Connection:
    """His database, created on first use, with his two folders beside it."""
    base = folder(home)
    for sub in FOLDERS:
        (base / sub).mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(base / DB, timeout=10)
    conn.row_factory = sqlite3.Row
    with conn:
        conn.executescript(SCHEMA)
        if "note" not in {r[1] for r in conn.execute("PRAGMA table_info(verdicts)")}:
            conn.execute("ALTER TABLE verdicts ADD COLUMN note TEXT NOT NULL DEFAULT ''")
    return conn


def set_note(home: Path, vid: int, text: str) -> None:
    """Keep Gordon's plain paragraph on verdict `vid` (decision 0232). The
    verdict itself is never changed."""
    with closing(connect(home)) as conn, conn:
        conn.execute("UPDATE verdicts SET note = ? WHERE id = ?", (str(text or ""), int(vid)))


def record(home: Path, check: str, subject: str, verdict: str, *, evidence=(), reason: str = "",
           deterministic: bool, item: str = "overall") -> int:
    """Store one verdict and return its id. A check or verdict outside the
    spec's lists is refused, never coerced: cannot_tell stays cannot_tell."""
    if check not in CHECKS:
        raise ValueError(f"check {check!r} is not one of {', '.join(CHECKS)}")
    if verdict not in VERDICTS:
        raise ValueError(f"verdict {verdict!r} is not one of {', '.join(VERDICTS)}")
    if not str(subject or "").strip():
        raise ValueError("a verdict needs a subject")
    at = now()
    with closing(connect(home)) as conn, conn:
        cur = conn.execute(
            'INSERT INTO verdicts ("check", subject, item, verdict, evidence, reason, deterministic, '
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (check, str(subject), item, verdict, json.dumps([str(e) for e in evidence]),
             str(reason or "").strip(), 1 if deterministic else 0, at))
        vid = int(cur.lastrowid)
        _track(conn, check, str(subject), item, verdict, vid, at)
    from estate.runtime import estate_log  # noqa: PLC0415
    estate_log.record(home, "gordon", "check", f"{check} on {subject}: {verdict}.",
                      links={"check": check, "subject": str(subject), "item": item},
                      source="tool")
    return vid


def _track(conn: sqlite3.Connection, check: str, subject: str, item: str, verdict: str,
           vid: int, at: str) -> None:
    """Open or close the case for this check, subject and item, in the
    verdict's own write: a pass closes an open case, a fail or cannot_tell
    opens one when none is open. The Precinct derives the same rule."""
    key = (check, subject, item)
    open_id = conn.execute(
        'SELECT id FROM cases WHERE "check" = ? AND subject = ? AND item = ? AND status = ?',
        (*key, OPEN)).fetchone()
    if verdict == PASS and open_id:
        conn.execute("UPDATE cases SET status = ?, closed_by = ?, closed_at = ? WHERE id = ?",
                     (CLOSED, vid, at, open_id[0]))
    elif verdict != PASS and not open_id:
        conn.execute('INSERT INTO cases ("check", subject, item, status, opened_by, opened_at) '
                     "VALUES (?, ?, ?, ?, ?, ?)", (*key, OPEN, vid, at))


def cases(home: Path, status: str = "", limit: int = 500) -> list[dict]:
    """Recorded cases, oldest first, optionally only the open or the closed."""
    sql, args = "SELECT * FROM cases", []
    if status:
        sql, args = sql + " WHERE status = ?", [status]
    with closing(connect(home)) as conn:
        rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
    return [dict(r) for r in reversed(rows)]


def average_minutes_to_close(rows: list[dict]) -> float | None:
    """The mean minutes from open to close over the closed cases, or None."""
    spans = [(datetime.fromisoformat(r["closed_at"]) - datetime.fromisoformat(r["opened_at"]))
             .total_seconds() / 60 for r in rows if r.get("status") == CLOSED and r.get("closed_at")]
    return round(sum(spans) / len(spans), 1) if spans else None


def _out(row: sqlite3.Row) -> dict:
    out = dict(row)
    out["evidence"] = json.loads(out["evidence"] or "[]")
    out["deterministic"] = bool(out["deterministic"])
    return out


def verdicts(home: Path, check: str = "", subject: str = "", limit: int = 200) -> list[dict]:
    """Stored verdicts, oldest first, optionally for one check and subject."""
    sql, args = "SELECT * FROM verdicts WHERE 1=1", []
    if check:
        sql, args = sql + ' AND "check" = ?', [*args, check]
    if subject:
        sql, args = sql + " AND subject = ?", [*args, str(subject)]
    sql += " ORDER BY id DESC LIMIT ?"
    with closing(connect(home)) as conn:
        return [_out(r) for r in reversed(conn.execute(sql, (*args, limit)).fetchall())]
