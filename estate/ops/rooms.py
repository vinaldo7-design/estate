"""The Overview page's data: the thirteen rooms, who is in each and today through them (decision 0091).

The Estate's Overview tab lists the rooms of the house in three groups, with
who is in each now, a few real lines about each, and how many times and for
how long a step was in each today. Everything is read here, from what the
house already keeps, and nothing here writes:

    estate     exactly what /api/command sends under 'estate' (command._estate)
    rooms      the thirteen rooms in the page's order: who is in each, up to
               three facts from the stores, and today's visits and seconds
               counted from the trace with command.room_of
    today      today's turns, jobs and approvals asked, when the server
               started, and the size of state.db

A visit is an unbroken run of one turn's events in one room. Its time runs
from the run's first event to the first event of the next run, and for the
last run to the turn's last event. Job board, Logbook and Workshop copy are
places no step is ever put in, so they have no visits; the in-tray's visits
are the approvals asked, and the time waited is not known.

The rule for every panel: a store that is missing or cannot be read gives
None, never a made-up figure, and never an exception. Every store is opened
read-only (command._ro), so reading this page cannot create or change a file.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from estate.ops import command, wiring
from estate.ops import observability as obs
from estate.runtime import jobs

# ---------------------------------------------------------------------------
# The rooms
# ---------------------------------------------------------------------------

# The corridor boxes and the copy of the Workshop: places on the plan that no
# trace step is put in.
JOB_BOARD, LOGBOOK, WORKSHOP_COPY = "Job board", "Logbook", "Workshop copy"

# The thirteen rooms in the page's order, with their group.
ROOMS = (
    (command.BRIEFING, "alfred"), (command.OFFICE, "alfred"), (command.SORTING, "alfred"),
    (command.STRONGROOM, "alfred"),
    (JOB_BOARD, "corridor"), (LOGBOOK, "corridor"), (command.IN_TRAY, "corridor"),
    (command.MASTER_SWITCH, "corridor"),
    (command.DRAFTING, "fox"), (command.WORKSHOP, "fox"), (WORKSHOP_COPY, "fox"),
    (command.INSPECTION, "fox"), (command.LIBRARY, "fox"),
)
# Rooms with no visits and no time, ever.
UNVISITED = frozenset({JOB_BOARD, LOGBOOK, WORKSHOP_COPY})
FACTS_MAX = 3


# ---------------------------------------------------------------------------
# Small readers
# ---------------------------------------------------------------------------

def _count(path: Path, sql: str, args: tuple = ()) -> int | None:
    """One COUNT(*) from a SQLite file opened read-only (command._count);
    None when the file or the table is missing."""
    return command._count(path, sql, args)


def _fact(label: str, value) -> dict | None:
    """One line ready to show, or None when its value is not known."""
    if value is None:
        return None
    return {"k": label, "v": f"{value:,}" if isinstance(value, int) else str(value)}


# ---------------------------------------------------------------------------
# Today's turns, and the visits in them
# ---------------------------------------------------------------------------

def _today_turns(turns: dict, order: list[str], now: datetime) -> list[dict]:
    """Today's turns, oldest first, each once."""
    return [turns[t] for t in dict.fromkeys(order) if command._today(turns[t]["start"], now)]


def _seconds(start, end) -> float | None:
    """The seconds between two trace times, or None when either cannot be read."""
    begun, ended = obs._ts(start), obs._ts(end)
    if begun is None or ended is None:
        return None
    return max(0.0, (ended - begun).total_seconds())


def _visits(today: list[dict]) -> dict[str, list]:
    """Each room's [visits, seconds] over today's turns. The in-tray's visits
    are its approval_queued events."""
    out: dict[str, list] = {}
    asked = 0
    for turn in today:
        events, agent = turn["events"], turn["agent"]
        runs: list[tuple[str, object]] = []
        for ev in events:
            if ev.get("type") == "approval_queued":
                asked += 1
            room = command.room_of(ev, agent)
            if not runs or runs[-1][0] != room:
                runs.append((room, ev.get("ts")))
        last = events[-1].get("ts") if events else None
        for i, (room, ts) in enumerate(runs):
            end = runs[i + 1][1] if i + 1 < len(runs) else last
            mine = out.setdefault(room, [0, None])
            mine[0] += 1
            # a visit whose times cannot be read adds none; a room with no
            # readable visit keeps None, which the page hides, never "0 s"
            inside = _seconds(ts, end)
            if inside is not None:
                mine[1] = (mine[1] or 0.0) + inside
    out[command.IN_TRAY] = [asked, None]
    return out


def _visit_of(name: str, visits: dict[str, list] | None) -> tuple[int | None, float | None]:
    if visits is None or name in UNVISITED:
        return None, None
    found = visits.get(name, [0, 0.0])
    seconds = found[1]
    return found[0], (round(seconds, 3) if seconds is not None else None)


# ---------------------------------------------------------------------------
# Each room's facts
# ---------------------------------------------------------------------------

def _doing(places: dict | None, agent: str) -> str | None:
    """The agent's doing word from the estate, when he is active."""
    where = ((places or {}).get("agents") or {}).get(agent) or {}
    return where.get("doing") if where.get("active") else None


def _facts(home: Path, now: datetime, places: dict | None, today: list[dict] | None,
           waiting: list[dict] | None, counts: dict) -> dict[str, list[dict]]:
    """Up to FACTS_MAX real lines for each room, each from a store that is
    there. `counts` is the Graph page's own (wiring._counts)."""
    state, own = home / "state.db", home / "self" / "self.db"
    safe = command._safe
    replies = (sum(1 for t in today if t["agent"] == "alfred" and command._today(t["end"], now))
               if today is not None else None)
    unsorted = safe(lambda: _count(state, "SELECT COUNT(*) FROM chat_log WHERE consolidated = 0"))
    found = {
        command.BRIEFING: [],
        command.OFFICE: [_fact("Replies today", replies), _fact("Now", _doing(places, "alfred"))],
        command.SORTING: [_fact("Waiting", f"{unsorted:,} lines" if unsorted is not None else None)],
        command.STRONGROOM: [_fact("Facts kept", safe(lambda: wiring._facts(state)))],
        JOB_BOARD: [_fact("Jobs today", counts.get("jobs_today"))],
        LOGBOOK: [_fact("Turns today", len(today) if today is not None else None)],
        command.IN_TRAY: [_fact("Waiting", len(waiting) if waiting is not None else None)],
        command.MASTER_SWITCH: [_fact("Merges today", counts.get("merges"))],
        command.DRAFTING: [
            _fact("Drafted", safe(lambda: _count(state, "SELECT COUNT(*) FROM jobs WHERE status = ?",
                                                 (jobs.DRAFTED,)))),
            _fact("Queued", safe(lambda: _count(state, "SELECT COUNT(*) FROM jobs WHERE status = ?",
                                                (jobs.QUEUED,))))],
        command.WORKSHOP: [_fact("Now", _doing(places, "fox"))],
        # The pool cannot count its worktrees without running git, so no fact.
        WORKSHOP_COPY: [],
        command.INSPECTION: [_fact("Tests passing", safe(lambda: command._tests_passing(home)))],
        command.LIBRARY: [
            _fact("Recipes", safe(lambda: _count(own, "SELECT COUNT(*) FROM skills WHERE status != ''"))),
            _fact("Lessons", safe(lambda: _count(own, "SELECT COUNT(*) FROM lessons")))],
    }
    return {name: [f for f in lines if f is not None][:FACTS_MAX] for name, lines in found.items()}


# ---------------------------------------------------------------------------
# The rooms and today
# ---------------------------------------------------------------------------

def _rooms(places: dict | None, facts: dict[str, list[dict]],
           visits: dict[str, list] | None) -> list[dict]:
    agents = (places or {}).get("agents") or {}
    out = []
    for name, group in ROOMS:
        who = [a for a in command.AGENT_NAMES if (agents.get(a) or {}).get("room") == name]
        count, seconds = _visit_of(name, visits)
        out.append({"name": name, "group": group, "who": who, "facts": facts.get(name, []),
                    "visits": count, "seconds": seconds})
    return out


def _records(home: Path) -> dict | None:
    """How many tables state.db holds and its size in bytes; None without it."""
    path = home / "state.db"
    if not path.is_file():
        return None
    tables = _count(path, "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'")
    if tables is None:
        return None
    return {"tables": tables, "bytes": path.stat().st_size}


def _today_figures(home: Path, started: datetime | None, today: list[dict] | None,
                   counts: dict) -> dict | None:
    """Today in figures; None when not one of them is known."""
    safe = command._safe
    up = None
    if started is not None:
        up = (started if started.tzinfo else started.replace(tzinfo=UTC)).isoformat(timespec="seconds")
    out = {"turns": len(today) if today is not None else None,
           "jobs": counts.get("jobs_today"),
           "asked": counts.get("asked"),
           "up_since": up,
           "records": safe(lambda: _records(home))}
    return out if any(v is not None for v in out.values()) else None


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------

def payload(home: Path, *, fox_busy: bool = False, now: datetime | None = None,
            started: datetime | None = None) -> dict:
    """GET /api/rooms: everything the Overview page draws. `fox_busy` is
    whether Fox's lane is held and `started` when the server started, which
    only the server knows."""
    home = Path(home)
    now = now or datetime.now(UTC)
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    safe = command._safe
    events, _, files = safe(lambda: obs.read_events(home), ([], [], []))
    turns, order = safe(lambda: command._turns(events), ({}, []))
    waiting = safe(lambda: command.waiting_list(home, turns))
    places = safe(lambda: command._estate(home, turns, order, events, now, fox_busy, waiting))
    today = safe(lambda: _today_turns(turns, order, now)) if files else None
    visits = safe(lambda: _visits(today)) if today is not None else None
    # Jobs, asks and merges are the Graph page's own counts, so the two agree.
    counts = safe(lambda: wiring._counts(home, None, now), {})
    facts = safe(lambda: _facts(home, now, places, today, waiting, counts), {})
    return {
        "now": now.isoformat(timespec="seconds"),
        "estate": places,
        "rooms": safe(lambda: _rooms(places, facts, visits),
                      [{"name": n, "group": g, "who": [], "facts": [], "visits": None, "seconds": None}
                       for n, g in ROOMS]),
        "today": safe(lambda: _today_figures(home, started, today, counts)),
    }
