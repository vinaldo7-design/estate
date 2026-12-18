"""The Manor's command centre: Alfred (decision 0201).

Option A, conversation with instruments: on the left today's threads with
him and a search over what he said; in the centre one thread; on the right
Now (what he is doing), Needs you (the in-tray, Fox's merges among it), Next
(the calendar and the scheduled checks), and four numbers with a 7-day line.

Everything is read from the stores the Command page already reads
(estate/ops/command.py) and from chat_log, approvals.db and inbox.db, opened
read-only. A value that cannot be read is None; the page says "not recorded".
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.ops import centre, command
from estate.runtime import approvals, ship

THREADS_MAX = 12
SEARCH_MAX = 20
DAYS = 7


def _alfred_where() -> tuple[str, list]:
    marks = ",".join("?" * len(centre.NOT_ALFRED))
    return f"COALESCE(source, '') NOT IN ({marks})", list(centre.NOT_ALFRED)


def threads(home: Path, now: datetime) -> dict | None:
    """Today's threads with Alfred, newest first, and how many older ones exist.
    A thread is a chat_log session_id; its title is its first thing you said."""
    where, args = _alfred_where()
    got = centre.rows(home / "state.db",
                      f"SELECT session_id, COUNT(*), MIN(created_at), MAX(created_at), "
                      f"GROUP_CONCAT(DISTINCT COALESCE(source, '')) FROM chat_log WHERE {where} "
                      f"GROUP BY session_id ORDER BY MAX(created_at) DESC, MAX(id) DESC", tuple(args))
    if got is None:
        return None
    start = (now - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    today, older = [], 0
    for sid, n, first, last, sources in got:
        if str(last or "") < start or len(today) >= THREADS_MAX:
            older += 1
            continue
        title = centre.rows(home / "state.db",
                            "SELECT content FROM chat_log WHERE session_id = ? AND role = 'user' "
                            "ORDER BY id LIMIT 1", (sid,))
        today.append({"id": sid, "title": " ".join(str(title[0][0]).split())[:70] if title else None,
                      "lines": n, "first_at": first, "last_at": last,
                      "sources": [s for s in str(sources or "").split(",") if s]})
    return {"today": today, "older": older}


def search(home: Path, q: str) -> list[dict] | None:
    """What he or you said, matching q, newest first."""
    where, args = _alfred_where()
    got = centre.rows(home / "state.db",
                      f"SELECT session_id, role, content, created_at FROM chat_log WHERE {where} "
                      f"AND content LIKE ? ORDER BY id DESC LIMIT ?", (*args, f"%{q}%", SEARCH_MAX))
    if got is None:
        return None
    out = []
    for sid, role, text, at in got:
        flat = " ".join(str(text or "").split())
        i = max(0, flat.lower().find(q.lower()) - 40)
        out.append({"thread": sid, "who": "you" if role == "user" else "alfred",
                    "text": flat[i:i + 140], "at": at})
    return out


def _series(home: Path, file: str, sql: str, args: tuple, now: datetime) -> list | None:
    """Counts per day for the last DAYS days, oldest first, from rows of (day, n)."""
    got = centre.rows(home / file, sql, args)
    if got is None:
        return None
    by = {str(d): n for d, n in got}
    days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(DAYS - 1, -1, -1)]
    return [by.get(d, 0) for d in days]


def numbers(home: Path, now: datetime) -> list[dict]:
    """Four numbers, each with a 7-day line; series None means not recorded."""
    since = (now - timedelta(days=DAYS)).strftime("%Y-%m-%d")
    where, args = _alfred_where()
    from estate.runtime import inbox_sorter  # noqa: PLC0415

    turns = _series(home, "state.db",
                    f"SELECT substr(created_at, 1, 10), COUNT(*) FROM chat_log WHERE role = 'user' AND {where} "
                    f"AND created_at >= ? GROUP BY 1", (*args, since), now)
    mail = _series(home, inbox_sorter.FILE,
                   "SELECT substr(sorted_at, 1, 10), COUNT(*) FROM sorted WHERE sorted_at >= ? GROUP BY 1",
                   (since,), now)
    # Decision 0273: Fox's builds are counted in the Wing, not here.
    asked = _series(home, approvals.FILE,
                    "SELECT substr(created_at, 1, 10), COUNT(*) FROM requests WHERE created_at >= ? "
                    "AND tool NOT IN ('merge_pr', 'pass_to_fox') GROUP BY 1", (since,), now)
    approved = _series(home, approvals.FILE,
                       "SELECT substr(decided_at, 1, 10), COUNT(*) FROM requests WHERE decided_at >= ? "
                       "AND tool NOT IN ('merge_pr', 'pass_to_fox') "
                       "AND status IN ('approved', 'edited') GROUP BY 1", (since,), now)
    return [{"label": "Turns a day", "unit": "today", "series": turns},
            {"label": "Mail sorted", "unit": "today", "series": mail},
            {"label": "Asked for your word", "unit": "today", "series": asked},
            {"label": "You approved", "unit": "today", "series": approved}]


def _line(waiting: list | None, desk: dict | None) -> str | None:
    """The head's sentence, from counts that were read; None when none were."""
    said = []
    if waiting is not None:
        mine = [w for w in waiting if w.get("tool") != ship.MERGE_TOOL]
        merges = len(waiting) - len(mine)
        said.append(f"{len(mine)} for your word" if mine else "Nothing waits for your word")
        if merges:
            said.append(f"{merges} of Fox's merges waiting")
    if desk and desk.get("sorted") is not None:
        said.append(f"{desk['sorted']} mails sorted")
    return ("On duty, Master Nair. " + ", ".join(said) + ".") if said else None


def build(home: Path, query: dict) -> dict:
    now = datetime.now(UTC)
    cmd = command.payload(home, now=now)
    waiting = cmd.get("waiting")
    for w in waiting or []:
        w["merge"] = w.get("tool") == ship.MERGE_TOOL
    alfred = (((cmd.get("estate") or {}).get("agents") or {}).get("alfred")) or None
    rail = threads(home, now)
    picked = query.get("thread") or ""
    if not picked and rail and rail["today"]:
        picked = rail["today"][0]["id"]
    q = (query.get("q") or "").strip()
    picked_row = next((t for t in (rail or {}).get("today", []) if t["id"] == picked), None)
    return {
        "line": _line(waiting, cmd.get("desk")),
        "chat": {"rows": centre.chat_for(home, "alfred", session=picked) if picked else [],
                 "thread": picked or None,
                 "title": (picked_row or {}).get("title") or ("Thread " + picked if picked else None),
                 "model": None},
        "threads": rail,
        "search": {"q": q, "hits": search(home, q)} if q else None,
        "now": {"where": alfred, "desk": cmd.get("desk")},
        "waiting": waiting,
        "next": cmd.get("day"),
        "numbers": numbers(home, now),
    }
