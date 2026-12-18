"""The Estate log: one append-only table of what every agent did (decision 0215).

Rows live in state.db and are never changed or deleted (two triggers refuse
it); a correction is a new row that supersedes the old one. Rows from private
sources are always private, and Donna ('oracle') never reads a private row: the
wall is in the SQL of both reads. Stdlib only, no model call.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from estate import db

AGENTS = ("alfred", "fox", "oracle", "gordon", "claude-code", "owner")
KINDS = ("build", "research", "decision", "fact", "turn", "check", "handoff")
PUBLIC_SOURCES = ("trace", "journal", "port_log", "tool", "owner")
PRIVATE_SOURCES = ("mail", "diary", "messages", "contacts", "memory")
RAW_READERS = ("fox", "gordon", "claude-code", "owner")
DEFAULT_DATE = "2026-11-09"

SCHEMA = """
CREATE TABLE IF NOT EXISTS estate_log (
    id INTEGER PRIMARY KEY, ts TEXT NOT NULL, agent TEXT NOT NULL,
    kind TEXT NOT NULL, summary TEXT NOT NULL, links TEXT NOT NULL DEFAULT '{}',
    source TEXT NOT NULL, visibility TEXT NOT NULL, supersedes INTEGER,
    origin TEXT UNIQUE);
CREATE INDEX IF NOT EXISTS estate_log_agent_kind ON estate_log (agent, kind);
CREATE INDEX IF NOT EXISTS estate_log_supersedes ON estate_log (supersedes);
CREATE TRIGGER IF NOT EXISTS estate_log_no_update BEFORE UPDATE ON estate_log
BEGIN SELECT RAISE(ABORT, 'estate_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS estate_log_no_delete BEFORE DELETE ON estate_log
BEGIN SELECT RAISE(ABORT, 'estate_log is append-only'); END;
"""

_COLUMNS = "id, ts, agent, kind, summary, links, source, visibility, supersedes"


def ensure(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def connect(home: Path) -> sqlite3.Connection:
    conn = db.connect(home)
    ensure(conn)
    return conn


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _insert(conn, agent, kind, summary, links, source, visibility, supersedes,
            origin, ts) -> int | None:
    """Validate and insert one row without committing. None if origin is known."""
    if agent not in AGENTS:
        raise ValueError(f"unknown agent: {agent!r}")
    if kind not in KINDS:
        raise ValueError(f"unknown kind: {kind!r}")
    if source not in PUBLIC_SOURCES + PRIVATE_SOURCES:
        raise ValueError(f"unknown source: {source!r}")
    if visibility not in ("public", "private"):
        raise ValueError(f"unknown visibility: {visibility!r}")
    summary = " ".join(str(summary or "").split())[:300]
    if not summary:
        raise ValueError("summary is empty")
    if source in PRIVATE_SOURCES:
        visibility = "private"
    if supersedes is not None and not conn.execute(
            "SELECT 1 FROM estate_log WHERE id = ?", (supersedes,)).fetchone():
        raise ValueError(f"supersedes names no row: {supersedes!r}")
    cur = conn.execute(
        "INSERT OR IGNORE INTO estate_log (ts, agent, kind, summary, links, source, "
        "visibility, supersedes, origin) VALUES (?,?,?,?,?,?,?,?,?)",
        (ts or _now(), agent, kind, summary, json.dumps(links or {}, sort_keys=True),
         source, visibility, supersedes, origin))
    return cur.lastrowid if cur.rowcount else None


def append(home: Path, agent: str, kind: str, summary: str, links: dict | None = None,
           source: str = "tool", visibility: str = "public", supersedes: int | None = None,
           origin: str | None = None, ts: str | None = None) -> int | None:
    # Gordon writes only his own store (decision 0111): his rows arrive by
    # import_checks, read from it, and a direct write is refused before
    # state.db is even opened. This is a tripwire for a stray hook, not a
    # lock: a caller that forges a "gordon:" origin is not stopped.
    if agent == "gordon" and not str(origin or "").startswith("gordon:"):
        raise ValueError("Gordon's rows come only from his own store, by import_checks")
    conn = connect(home)
    try:
        new_id = _insert(conn, agent, kind, summary, links, source, visibility,
                         supersedes, origin, ts)
        conn.commit()
        return new_id
    finally:
        conn.close()


def record(home: Path, *args, **kwargs) -> int | None:
    """append, best effort: a failure here never breaks the thing it records."""
    try:
        return append(home, *args, **kwargs)
    except Exception:
        return None


def record_conn(conn: sqlite3.Connection, agent: str, kind: str, summary: str,
                **kw) -> int | None:
    """record, finding the home from an open connection. None for an in-memory one."""
    try:
        for row in conn.execute("PRAGMA database_list").fetchall():
            if row[1] == "main":
                if not row[2]:
                    return None
                return record(Path(row[2]).parent, agent, kind, summary, **kw)
    except Exception:
        return None
    return None


def supersede(home: Path, old_id: int, agent: str, kind: str, summary: str, **kw) -> int:
    return append(home, agent, kind, summary, supersedes=old_id, **kw)


def _wall(agent: str) -> str:
    """The SQL clause that keeps private rows from Donna."""
    return "visibility = 'public'" if agent == "oracle" else "1 = 1"


def _query(home, agent, current, filter_agent, kind, limit) -> list[dict]:
    where, args = [_wall(agent)], []
    if current:
        where.append("NOT EXISTS (SELECT 1 FROM estate_log s WHERE s.supersedes = estate_log.id)")
    for column, value in (("agent", filter_agent), ("kind", kind)):
        if value:
            where.append(f"{column} = ?")
            args.append(value)
    sql = (f"SELECT {_COLUMNS}, (SELECT MAX(s.id) FROM estate_log s "
           "WHERE s.supersedes = estate_log.id) AS replaced_by FROM estate_log "
           f"WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?")
    conn = connect(home)
    try:
        rows = conn.execute(sql, (*args, int(limit))).fetchall()
    finally:
        conn.close()
    out = []
    for row in rows:
        item = dict(row)
        item["links"] = json.loads(item["links"] or "{}")
        out.append(item)
    return out


def stream(home: Path, agent: str, *, filter_agent: str | None = None,
           kind: str | None = None, limit: int = 200) -> list[dict]:
    """Every row, newest first, superseded ones marked replaced_by."""
    if agent not in RAW_READERS:
        raise PermissionError(f"{agent!r} may not read the raw stream")
    return _query(home, agent, False, filter_agent, kind, limit)


def read(home: Path, agent: str, *, filter_agent: str | None = None,
         kind: str | None = None, limit: int = 50) -> list[dict]:
    """Current facts: rows nothing supersedes, newest first."""
    if agent not in AGENTS:
        raise ValueError(f"unknown agent: {agent!r}")
    return _query(home, agent, True, filter_agent, kind, limit)


def summarise(rows: list[dict]) -> str:
    if not rows:
        return "The Estate log is empty."
    return "\n".join(f"{r['ts'][:10]} {r['ts'][11:16]} {r['agent']} {r['kind']}: {r['summary']}"
                     for r in rows)


def rows_for_view(home: Path, *, agent: str | None = None, kind: str | None = None,
                  limit: int = 200) -> dict:
    conn = connect(home)
    try:
        counts = {a: n for a, n in conn.execute(
            "SELECT agent, COUNT(*) FROM estate_log GROUP BY agent")}
    finally:
        conn.close()
    return {"rows": stream(home, "owner", filter_agent=agent, kind=kind, limit=limit),
            "agents": AGENTS, "kinds": KINDS, "counts": counts}


def _first_sentence(text: str) -> str:
    text = " ".join(text.split())
    match = re.search(r"[.!?](\s|$)", text)
    return text[:match.start() + 1] if match else text


def _journal_rows(repo: Path):
    for path in sorted((repo / "docs" / "journal").glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            changed = str(data["changed"])
            date = str(data.get("date") or DEFAULT_DATE)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        links = {"file": f"docs/journal/{path.name}",
                 "relates_to": list(data.get("relates_to") or [])}
        for key in ("commit", "branch"):
            if data.get(key):
                links[key] = data[key]
        agent = "claude-code" if "Written by Claude Code" in changed else "fox"
        yield (agent, "build", _first_sentence(changed), links, "journal",
               f"journal:{path.name}", f"{date}T00:00:00Z")


def _port_log_rows(repo: Path):
    path = repo / "docs" / "PORT_LOG.md"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    heading = ""
    for i, line in enumerate(lines):
        if line.startswith("## "):
            heading = line[3:].strip()
        if not line.startswith("|") or re.fullmatch(r"\|[\s:|-]+\|?", line.strip()):
            continue
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if re.fullmatch(r"\|[\s:|-]+\|?", nxt) and "-" in nxt:
            continue  # header row of a table
        cells = [c.strip().replace("`", "") for c in line.strip().strip("|").split("|")]
        found = re.search(r"\d{4}-\d{2}-\d{2}", heading)
        digest = hashlib.sha1((heading + "\n" + line).encode()).hexdigest()[:16]
        yield ("claude-code", "decision", " / ".join(cells)[:300],
               {"file": "docs/PORT_LOG.md", "heading": heading}, "port_log",
               f"port_log:{digest}", f"{found.group(0) if found else DEFAULT_DATE}T00:00:00Z")


def _decision_rows(repo: Path):
    for path in sorted((repo / "docs" / "decisions").glob("[0-9][0-9][0-9][0-9]-*.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        title = re.search(r"^# (.+)$", text, re.MULTILINE)
        date = re.search(r"^Date: (\d{4}-\d{2}-\d{2})", text, re.MULTILINE)
        agent = "fox" if re.search(r"Written by\s+Fox", text) else "claude-code"
        yield (agent, "decision", title.group(1) if title else path.stem,
               {"decision": path.name[:4], "file": f"docs/decisions/{path.name}"}, "journal",
               f"decision:{path.name}", f"{date.group(1) if date else DEFAULT_DATE}T00:00:00Z")


def import_checks(home: Path) -> int:
    """Gordon's verdicts, pulled read-only from <home>/gordon/gordon.db, once each.

    Gordon writes only his own store (decision 0111), so his code never calls
    this log; the log reads his verdicts instead, keyed `gordon:<id>`."""
    verdict_db = Path(home) / "gordon" / "gordon.db"
    if not verdict_db.exists():
        return 0
    try:
        src = sqlite3.connect(f"file:{verdict_db}?mode=ro", uri=True)
        try:
            found = src.execute('SELECT id, "check", subject, item, verdict, created_at '
                                "FROM verdicts ORDER BY id").fetchall()
        finally:
            src.close()
    except sqlite3.Error:
        return 0
    added = 0
    conn = connect(home)
    try:
        for vid, check, subject, item, verdict, created in found:
            ts = str(created or "")[:19] + "Z" if created else None
            try:
                added += _insert(conn, "gordon", "check", f"{check} on {subject}: {verdict}.",
                                 {"check": check, "subject": subject, "item": item}, "tool",
                                 "public", None, f"gordon:{vid}", ts) is not None
            except ValueError:
                continue
        conn.commit()
    finally:
        conn.close()
    return added


def import_docs(home: Path, repo: Path) -> dict:
    """Absorb the journal, port log and decisions once each; a second run adds nothing."""
    counts = {}
    conn = connect(home)
    try:
        for name, rows in (("journal", _journal_rows), ("port_log", _port_log_rows),
                           ("decisions", _decision_rows)):
            added = 0
            for agent, kind, summary, links, source, origin, ts in rows(Path(repo)):
                try:
                    added += _insert(conn, agent, kind, summary, links, source, "public",
                                     None, origin, ts) is not None
                except ValueError:
                    continue
            conn.commit()
            counts[name] = added
    finally:
        conn.close()
    return counts
