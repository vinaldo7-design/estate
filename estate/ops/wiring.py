"""The Graph page's data: how work moved through the house today (decision 0091).

The Estate's Graph tab draws the wiring: the owner, the Front door, Alfred's
wing, Fox's wing and the corridor between them, with today's counts on the
lines and each store with its size. Everything on it is read here, from what
the house already keeps, and nothing here writes:

    flow     today's turns: those the owner started, every one, by agent,
             and the work Alfred passed to Fox (the trace)
    gate     today's memory check: how often it looked and how often it
             skipped (the trace's `gate` events)
    counts   today's approvals and merge cards (approvals.db), the job board
             (state.db, table jobs), chat lines kept (state.db, table
             chat_log) and Fox's tool calls (the trace)
    stores   each store's size: Alfred's profile file, facts, events and
             skills; Fox's lessons and recipes (self.db), and the decisions
             and journal entries in the repository
    health   the memory job's own numbers (memory_health), as they are

The rule for every panel: a store that is missing or cannot be read gives
None, never a made-up figure, and never an exception. Every database is
opened read-only, so reading this page cannot create or change a file.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from estate.memory.procedural.loader import SkillLoader
from estate.ops import buildboard, command, memory_health
from estate.ops import observability as obs
from estate.runtime import approvals, jobs, ship
from estate.runtime.selfmem import REPO

PASS_TOOL = "pass_to_fox"
RETRIEVE, SKIP = "retrieve", "skip"
# A merge card counts as approved when the owner said yes to it, as it was
# or edited (approvals.VERBS), and while the merge he approved is running.
APPROVED = (approvals.VERBS["approve"], approvals.VERBS["edit"], approvals.RUNNING)
PROFILE = "YOU.md"     # the owner's always-loaded profile (runtime/session.py)


# ---------------------------------------------------------------------------
# Small readers
# ---------------------------------------------------------------------------

def _today_rows(path: Path, sql: str, now: datetime, args: tuple = ()) -> int | None:
    """How many rows of `sql` (whose first column is a time) fall on today's
    local date; None when the file, table or column is missing."""
    rows = command._rows(path, sql, args)
    if rows is None:
        return None
    return sum(1 for row in rows if command._today(row[0], now))


def _files(folder: Path, pattern: str) -> int | None:
    """How many files in `folder` match `pattern`; None when it is missing."""
    if not folder.is_dir():
        return None
    return sum(1 for p in folder.glob(pattern) if p.is_file())


def _today_events(events: list[dict], now: datetime) -> list[dict]:
    return [ev for ev in events if command._today(ev.get("ts"), now)]


# ---------------------------------------------------------------------------
# The panels
# ---------------------------------------------------------------------------

def _flow(turns: dict, order: list[str], events: list[dict], now: datetime) -> dict:
    """Today's turns, those the owner started, by agent, and the passes to Fox."""
    today = [turns[t] for t in dict.fromkeys(order) if command._today(turns[t]["start"], now)]
    return {"messages": sum(1 for t in today if command._owner_turn(t)),
            "turns": len(today),
            "to_alfred": sum(1 for t in today if t["agent"] == "alfred"),
            "to_fox": sum(1 for t in today if t["agent"] == "fox"),
            "alfred_asked_fox": sum(1 for ev in events
                                    if ev.get("type") == "tool" and ev.get("tool") == PASS_TOOL)}


def _gate(events: list[dict]) -> dict | None:
    """Today's memory check: how often it looked and how often it skipped."""
    said = [ev.get("decision") for ev in events if ev.get("type") == "gate"]
    if not said:
        return None
    return {"looked": said.count(RETRIEVE), "skipped": said.count(SKIP)}


def _jobs_today(home: Path, now: datetime) -> int | None:
    """Jobs created or closed today, counted as the Builds board counts them."""
    rows = buildboard._dicts(home / "state.db", "SELECT * FROM jobs")
    if rows is None:
        return None
    today = now.astimezone().date()
    return sum(1 for j in rows if buildboard._day(j.get("created_at")) == today
               or buildboard._day(buildboard._closed_at(j)) == today)


def _counts(home: Path, today_events: list[dict] | None, now: datetime) -> dict:
    """Today's figures on the lines. Each is None when its store is missing.
    The Overview page (rooms.py) takes its jobs, asks and merges from here, so
    the two pages cannot disagree."""
    safe = command._safe
    asks, state = home / approvals.FILE, home / "state.db"
    unasked = ", ".join("?" * len(approvals.RAN_UNASKED))
    return {
        "asked": safe(lambda: _today_rows(
            asks, f"SELECT created_at FROM requests WHERE status NOT IN ({unasked})", now,
            approvals.RAN_UNASKED)),
        "waiting": safe(lambda: command._count(
            asks, "SELECT COUNT(*) FROM requests WHERE status = ?", (approvals.PENDING,))),
        "merge_asks": safe(lambda: _today_rows(
            asks, "SELECT created_at FROM requests WHERE tool = ?", now, (ship.MERGE_TOOL,))),
        "merges": safe(lambda: _today_rows(
            asks, "SELECT decided_at FROM requests WHERE tool = ? AND status IN (?, ?, ?)", now,
            (ship.MERGE_TOOL, *APPROVED))),
        "jobs_today": safe(lambda: _jobs_today(home, now)),
        "queued": safe(lambda: command._count(
            state, "SELECT COUNT(*) FROM jobs WHERE status = ?", (jobs.QUEUED,))),
        "chats_saved": safe(lambda: _today_rows(state, "SELECT created_at FROM chat_log", now)),
        "fox_tools": None if today_events is None else safe(lambda: sum(
            1 for ev in today_events
            if ev.get("type") == "tool" and command._agent(ev.get("agent")) == "fox")),
    }


def _skills(home: Path) -> int | None:
    """The owner's own skills under the home, as the skill loader finds them."""
    folder = home / "skills"
    return len(SkillLoader([folder]).skills) if folder.is_dir() else None


def _facts(state: Path) -> int | None:
    """Open facts; every fact on a database older than the closing column."""
    found = command._count(state, "SELECT COUNT(*) FROM facts WHERE valid_to IS NULL")
    return found if found is not None else command._count(state, "SELECT COUNT(*) FROM facts")


def _stores(home: Path, repo: Path) -> dict:
    """Each store with its size. Each is None when its store is missing."""
    safe = command._safe
    state, own = home / "state.db", home / "self" / "self.db"
    return {
        "alfred": {"who": safe(lambda: 1 if (home / PROFILE).is_file() else None),
                   "facts": safe(lambda: _facts(state)),
                   "events": safe(lambda: command._count(state, "SELECT COUNT(*) FROM episodes")),
                   "skills": safe(lambda: _skills(home))},
        "fox": {"lessons": safe(lambda: command._count(own, "SELECT COUNT(*) FROM lessons")),
                "recipes": safe(lambda: command._count(
                    own, "SELECT COUNT(*) FROM skills WHERE status != ''")),
                "decisions": safe(lambda: _files(repo / "docs" / "decisions", "[0-9]*.md")),
                "journal": safe(lambda: _files(repo / "docs" / "journal", "*.json"))},
    }


def _health(home: Path, now: datetime) -> dict | None:
    """The memory job's numbers, as they are; None with neither database."""
    if not ((home / "state.db").is_file() or (home / "self" / "self.db").is_file()):
        return None
    return memory_health.memory_health(home, now)


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------

def payload(home: Path, *, now: datetime | None = None, repo: Path = REPO) -> dict:
    """GET /api/wiring: everything the Graph page draws. `repo` is where the
    decisions and the journal are counted."""
    home, repo = Path(home), Path(repo)
    now = now or datetime.now(UTC)
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    safe = command._safe
    # one read of the trace; its third part is the files it found
    read = safe(lambda: obs.read_events(home))
    traced = bool(read and read[2])
    events = read[0] if traced else []
    today = safe(lambda: _today_events(events, now)) if traced else None
    turns, order = safe(lambda: command._turns(events), ({}, []))
    return {
        "now": now.isoformat(timespec="seconds"),
        "flow": safe(lambda: _flow(turns, order, today, now)) if today is not None else None,
        "gate": safe(lambda: _gate(today)) if today is not None else None,
        "counts": _counts(home, today, now),
        "stores": _stores(home, repo),
        "health": safe(lambda: _health(home, now)),
    }
