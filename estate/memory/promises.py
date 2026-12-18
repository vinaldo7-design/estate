"""Promises: who owes whom what, and by when (decision 0054).

Consolidation finds them (one more key in the summariser's JSON) and `record`
keeps them in the `promises` table of state.db, each naming the episode it
came from. A promise only someone else's text said (mail, the web) is kept as
`waiting`, with that source in `origin`, until the owner keeps it, as facts
are (decision 0021).

The owner reads and closes them with `/promises` in the dashboard chat:

    /promises            the open ones, then the waiting ones
    /promises done 3     he kept it
    /promises drop 3     it no longer holds
    /promises keep 3     a waiting one is real: open it

Nothing is deleted, and nothing here leaves the Mac. The scheduler's
`promises_due` built-in nudges once on a promise's due day.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date

# How the summariser names the owner, and the other words that mean him
OWNER = "user"
_OWNER_WORDS = {"user", "the user", "me", "i", "you", "owner", "the owner"}
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
STATUSES = ("open", "waiting", "done", "dropped")
USAGE = "Type `/promises`, or `/promises done N`, `/promises drop N` or `/promises keep N`."


def _text(value, limit: int = 300) -> str:
    return " ".join(str(value or "").split())[:limit]


def clean(items) -> list[dict]:
    """The summariser's promises that have someone who owes and a what, as
    {owes, to, what, due}. A due that is not YYYY-MM-DD becomes ''."""
    out = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        owes, what = _text(item.get("owes"), 80), _text(item.get("what"))
        if not owes or not what:
            continue
        due = str(item.get("due") or "").strip()
        out.append({"owes": owes, "to": _text(item.get("to"), 80) or OWNER, "what": what,
                    "due": due if _DATE.match(due) else ""})
    return out


def is_owner(name: str) -> bool:
    return str(name or "").strip().lower() in _OWNER_WORDS


def add(conn: sqlite3.Connection, promise: dict, episode_id: int | None = None) -> int | None:
    """Keep one promise; its id, or None when the same one is already open
    or waiting (same people, words and due date)."""
    owes, to, what, due = (promise.get("owes", ""), promise.get("to") or OWNER,
                           promise.get("what", ""), promise.get("due") or "")
    if conn.execute(
            "SELECT id FROM promises WHERE lower(owes) = lower(?) AND lower(owed_to) = lower(?) "
            "AND lower(what) = lower(?) AND due = ? AND status IN ('open', 'waiting')",
            (owes, to, what, due)).fetchone():
        return None
    status = promise.get("status") or ("waiting" if promise.get("origin") else "open")
    cur = conn.execute(
        "INSERT INTO promises (owes, owed_to, what, due, episode_id, origin, status) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (owes, to, what, due, episode_id, promise.get("origin") or "", status))
    conn.commit()
    return int(cur.lastrowid)


def record(conn: sqlite3.Connection, found: list[dict], episode_id: int | None) -> list[dict]:
    """Keep each cleaned promise (with its `origin`); the ones added, with ids."""
    kept = []
    for promise in found:
        promise_id = add(conn, promise, episode_id)
        if promise_id is not None:
            kept.append({**promise, "id": promise_id, "episode_id": episode_id})
    return kept


def line(owes: str, to: str, what: str) -> str:
    """'You owe Sam: send the deck' or 'Priya owes you: the contract'."""
    if is_owner(owes):
        return f"You owe {to}: {what}" if not is_owner(to) else f"You promised yourself: {what}"
    return f"{owes} owes {'you' if is_owner(to) else to}: {what}"


def _row_line(row, today: str) -> str:
    text = f"{row['id']}. {line(row['owes'], row['owed_to'], row['what'])}"
    if row["due"]:
        text += f" (due {row['due']}{', overdue' if row['due'] < today else ''})"
    if row["origin"]:
        text += f", from {row['origin']}"
    return text


def reply(conn: sqlite3.Connection, arg: str = "", today: str | None = None) -> str:
    """The /promises reply. Only Alfred's own state.db is read or changed.
    `today` (YYYY-MM-DD, local) marks the overdue ones."""
    verb, _, rest = (arg or "").strip().lower().partition(" ")
    if verb in ("", "list"):
        return _listing(conn, today or date.today().isoformat())
    if verb not in ("done", "drop", "keep") or not rest.strip().isdigit():
        return USAGE
    promise_id = int(rest.strip())
    if verb == "keep":
        changed = _set(conn, promise_id, "open", ("waiting",))
        return (f"Promise {promise_id} is open now." if changed
                else f"No promise waiting with number {promise_id}. {USAGE}")
    status = "done" if verb == "done" else "dropped"
    if _set(conn, promise_id, status, ("open", "waiting")):
        return f"Promise {promise_id} is {status}."
    return f"No open promise with number {promise_id}. {USAGE}"


def _set(conn: sqlite3.Connection, promise_id: int, status: str, was: tuple[str, ...]) -> bool:
    # datetime('now'), UTC, like created_at
    cur = conn.execute(
        f"UPDATE promises SET status = ?, decided_at = datetime('now') WHERE id = ? "
        f"AND status IN ({','.join('?' * len(was))})",
        (status, promise_id, *was))
    conn.commit()
    return cur.rowcount == 1


def _listing(conn: sqlite3.Connection, today: str) -> str:
    rows = conn.execute(
        "SELECT * FROM promises WHERE status IN ('open', 'waiting') "
        "ORDER BY status = 'waiting', due = '', due, id").fetchall()
    open_ = [r for r in rows if r["status"] == "open"]
    waiting = [r for r in rows if r["status"] == "waiting"]
    if not rows:
        return "No open promises. Alfred notes them from your conversations as they consolidate."
    lines = [f"{len(open_)} open promise{'s' if len(open_) != 1 else ''}:"] if open_ else []
    lines += [f"- {_row_line(r, today)}" for r in open_]
    if waiting:
        lines.append("Waiting for you (only someone else's text said these; keep or drop):")
        lines += [f"- {_row_line(r, today)}" for r in waiting]
    lines.append(USAGE)
    return "\n".join(lines)
