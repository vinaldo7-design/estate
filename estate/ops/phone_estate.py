"""The phone's Estate page: its data (decision 0161).

`estate(home)` is the phone's window on the Command page's own functions, so
the group chat, the approvals and the agents' rooms are the same data, not a
copy of its logic. It only reads: state.db and the other stores are opened
read-only, and a source the Mac does not have gives None, never a number made
up. `post` and `dome` have no source on the Mac and are always None."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from estate.ops import command, phone
from estate.ops import observability as obs

LINES = 60
AGENT_KEYS = {"alfred": "alfred", "fox": "fox", "donna": "oracle", "gordon": "gordon"}
_RESTING = {"room": None, "active": False, "doing": None}


def _agents(places: dict | None) -> dict:
    """Each of the four agents as {room, active, doing}; one that is missing
    or not active rests with nothing."""
    found = (places or {}).get("agents") or {}
    out = {}
    for name, key in AGENT_KEYS.items():
        a = found.get(key) or {}
        out[name] = ({"room": a.get("room"), "active": True, "doing": a.get("doing")}
                     if a.get("active") else dict(_RESTING))
    return out


def _cards(waiting: list[dict] | None) -> list[dict]:
    return [{"id": w["id"], "tool": w["tool"], "summary": w["summary"], "who": w["from"],
             "created_at": w["asked_at"]} for w in waiting or []]


def _facts(home: Path) -> int | None:
    return command._count(home / "state.db", "SELECT COUNT(*) FROM facts")


def _schedule(home: Path, now: datetime) -> str | None:
    nxt = command._next_check(home, now)
    if not nxt:
        return None
    return f"{nxt['name']} {str(nxt['at'])[11:16]}".strip()


def _calendar(home: Path, now: datetime) -> int | None:
    """Events today, local calendar and Google's when signed in. None when
    the Mac keeps no calendar."""
    conn = command._ro(home / "state.db")
    if conn is None:
        return None
    local = now.astimezone().replace(tzinfo=None)   # the Mac's own day, as the phone's Today reads it, not UTC's
    try:
        events = phone._local_events(conn, local)
    finally:
        conn.close()
    events += phone._or([], lambda: phone._google_events(home, local))
    today = local.date().isoformat()
    return sum(1 for e in events if str(e["start"])[:10] == today)


def _recipes(home: Path) -> int | None:
    """Recipes are the skills rows on the trust ladder (selfmem.recipes)."""
    return command._count(home / "self" / "self.db", "SELECT COUNT(*) FROM skills WHERE status != ''")


def _worktrees() -> dict | None:
    return phone._builders()


def _brief(home: Path) -> int | None:
    """The items in Donna's newest brief, read straight from oracle.db."""
    from estate.runtime.oracle import store

    db = store.folder(home) / store.DB
    return command._count(db, "SELECT COUNT(*) FROM brief_items WHERE day = (SELECT MAX(day) FROM brief_items)")


def _failing(home: Path) -> int | None:
    suite = phone._suite(home)
    return None if suite is None else suite["failed"]


def _tokens(home: Path) -> int | None:
    used = phone._tokens(home)
    return None if used is None else used["used"]


def _ground(read):
    """One ground's read: None on any missing or failing source."""
    try:
        return read()
    except Exception:
        return None


def _grounds(home: Path, now: datetime, waiting: int | None) -> dict:
    return {"approvals": waiting,
            "facts": _ground(lambda: _facts(home)),
            "schedule": _ground(lambda: _schedule(home, now)),
            "calendar": _ground(lambda: _calendar(home, now)),
            "recipes": _ground(lambda: _recipes(home)),
            "worktrees": _ground(_worktrees),
            "brief": _ground(lambda: _brief(home)),
            "failing": _ground(lambda: _failing(home)),
            "tokens": _ground(lambda: _tokens(home)),
            "post": None,
            "dome": None}


def estate(home: Path, now: datetime | None = None) -> dict:
    """GET /phone/api/estate: the Estate page's data. Read-only."""
    home = Path(home)
    now = now or datetime.now(UTC)
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    events = command._safe(lambda: obs.read_events(home)[0], [])
    turns, order = command._safe(lambda: command._turns(events), ({}, []))
    waiting = command._safe(lambda: command.waiting_list(home, turns))
    places = command._safe(lambda: command._estate(home, turns, order, events, now, False, waiting))
    chat = command._safe(lambda: command.channel(home, turns, order, waiting, now), {}) or {}
    count = None if waiting is None else len(waiting)   # a failed read rests the fountain, never "in-tray clear"
    return {"waiting": count,
            "lines": list(chat.get("lines") or [])[-LINES:],
            "routing": chat.get("routing"), "models": chat.get("models"),
            "approvals": _cards(waiting),
            "agents": _agents(places),
            "grounds": _grounds(home, now, count)}
