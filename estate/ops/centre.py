"""Each room's command centre (decisions 0200 to 0204).

The landing page of a room: a direct chat with its agent, and around it the
instruments that agent works with. `/#centre/<room>` draws it, and this module
answers `GET /api/centre/<room>` with what it draws. Every room shares the
frame built here (who, the room, the chat with its agent, and `talk`, the
talk-model picker's data from talk_models.payload); each room adds its
own panels from its own module, so two rooms never edit the same function:

- the Manor (Alfred): `estate/ops/centre_manor.py`
- the Wing (Fox): `estate/ops/centre_wing.py`
- the Library (Donna) and the Precinct (Gordon): `centre_library.py` and
  `centre_precinct.py`, each exposing `build(home, query) -> dict`, imported
  lazily so a room whose module is not there yet answers with the frame alone.

Every value comes from a store; a value that is not there is `None`, and the
page draws it as "not recorded". Nothing here writes.
"""

from __future__ import annotations

import importlib
import logging
import sqlite3
from pathlib import Path

from estate.memory import tool_note
from estate.runtime import talk_models

log = logging.getLogger(__name__)

# room -> (agent id, the agent's name, the room's name, the module with its panels)
ROOMS = {
    "manor": ("alfred", "Alfred", "The Manor", "estate.ops.centre_manor"),
    "wing": ("fox", "Lucius Fox", "The Wing", "estate.ops.centre_wing"),
    "library": ("oracle", "Donna", "The Library", "estate.ops.centre_library"),
    "precinct": ("gordon", "Gordon", "The Precinct", "estate.ops.centre_precinct"),
}
# chat_log sources that are not the owner talking with Alfred (log_chat_row)
NOT_ALFRED = ("workshop", "fox", "fox_shipped", "oracle", "gordon")
CHAT_ROWS = 80


def ro(path: Path) -> sqlite3.Connection | None:
    """A read-only connection, or None when the file is not there."""
    if not Path(path).is_file():
        return None
    try:
        return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    except sqlite3.Error:
        return None


def rows(path: Path, sql: str, args: tuple = ()) -> list[tuple] | None:
    """Rows from a SQLite file opened read-only; None when the file or the
    table is missing or cannot be read."""
    conn = ro(path)
    if conn is None:
        return None
    try:
        return conn.execute(sql, args).fetchall()
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def chat_row(role: str, text: str, at, source: str = "", session: str = "") -> dict:
    """One line of a chat as the page draws it."""
    said = tool_note.strip(text or "") if role == "assistant" else (text or "")
    return {"role": "you" if role == "user" else "agent", "text": said, "at": at,
            "source": source or None, "thread": session or None}


def chat_for(home: Path, agent: str, *, session: str = "", limit: int = CHAT_ROWS) -> list[dict] | None:
    """The newest lines of the owner's chat with one agent, oldest first.
    Alfred's are every row no other agent owns, in one thread when `session`
    is given; the others' are the rows with their source."""
    if agent == "alfred":
        marks = ",".join("?" * len(NOT_ALFRED))
        where, args = f"COALESCE(source, '') NOT IN ({marks})", list(NOT_ALFRED)
        if session:
            where += " AND session_id = ?"
            args.append(session)
    else:
        where, args = "source = ?", [agent]
    got = rows(Path(home) / "state.db",
               f"SELECT role, content, created_at, COALESCE(source, ''), COALESCE(session_id, '') "
               f"FROM chat_log WHERE {where} ORDER BY id DESC LIMIT ?", (*args, limit))
    if got is None:
        return None
    return [chat_row(*r) for r in reversed(got)]


def _extra(room: str, home: Path, query: dict) -> dict:
    """The room's own panels, or nothing when its module is not there yet."""
    try:
        mod = importlib.import_module(ROOMS[room][3])
    except ModuleNotFoundError:
        return {}
    try:
        return mod.build(Path(home), query) or {}
    except Exception:
        log.exception("the %s command centre could not be read", room)
        return {"error": "This room's panels could not be read. The log has the reason."}


def payload(home: Path, room: str, query: dict | None = None) -> dict:
    """GET /api/centre/<room>: the frame every room shares, then its own panels.
    A room module may replace `chat` (the Manor reads one thread at a time)."""
    agent, who, name, _ = ROOMS[room]
    query = {k: str(v) for k, v in (query or {}).items()}
    out = {"room": room, "agent": agent, "who": who, "name": name, "line": None,
           "chat": {"rows": chat_for(home, agent), "model": None},
           "talk": _talk(home)}
    out.update(_extra(room, home, query))
    return out


def _talk(home: Path) -> dict | None:
    """The talk-model picker's data (talk_models.payload), or None when it
    cannot be read (decision 0229)."""
    try:
        return talk_models.payload(home)
    except Exception:
        log.exception("the talk models could not be read")
        return None
