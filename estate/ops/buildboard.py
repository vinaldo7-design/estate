"""The Builds page's data: the job board, this week, the builders and one job (decision 0090).

The Estate's Builds tab shows Fox's jobs and the one that most needs a look.
Everything on it is read here, from what the house already keeps, and nothing
here writes:

    board      the jobs in groups: Needs you, Building, Queued, Shipped today,
               Rolled back, Stopped (state.db, table jobs)
    week       the last seven local days in figures (state.db)
    builders   Fox and the job he is on, and how many workers he may run
    job        one job: its contract (the brief), its steps by room and its
               log (the trace), its slices and files (state.db, table
               slices), its checks, recipe, change and cost, and its merge
               card (approvals.db, self.db, usage.jsonl)
    suite      the newest full test run (the scoreboard)

The rule for every panel: a store that is missing or cannot be read gives
None, never a made-up figure, and never an exception. Every store is opened
read-only, so reading this page cannot create or change a file.
"""

from __future__ import annotations

import json
import sqlite3
import statistics
from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.ops import command, health, logbook
from estate.ops import observability as obs
from estate.runtime import approvals, brief, check_run, job_spend, jobs, ship, yard

# ---------------------------------------------------------------------------
# The groups and the steps
# ---------------------------------------------------------------------------

# (key, label, the statuses in it). Shipped, Rolled back and Stopped also
# depend on when the job ended, so `_group` decides them.
GROUPS = (
    ("needs_you", "Needs you", (jobs.DRAFTED, jobs.NEEDS_YOU, jobs.INTERRUPTED, jobs.AWAITING_MR)),
    ("building", "Building", (jobs.BUILDING, jobs.IN_REVIEW, jobs.MERGING, jobs.RESTARTING)),
    ("queued", "Queued", (jobs.CONFIRMED, jobs.QUEUED)),
    ("shipped", "Shipped today", (jobs.LIVE,)),
    ("rolled_back", "Rolled back", (jobs.FAILED,)),
    ("stopped", "Stopped", (jobs.FAILED, jobs.CANCELLED)),
)
ROLLED_BACK = "rolled back"
WEEK_DAYS = 7

# The four steps of a job, each a room of its own trace.
STEPS = (("Plan", command.DRAFTING), ("Build", command.WORKSHOP),
         ("Test and review", command.INSPECTION), ("Merge", command.MASTER_SWITCH))
DONE, RUNNING, WAITING, STOPPED = "done", "running", "waiting", "stopped"
TIMED = "done if timed"     # done when the step has time in the trace, else waiting
# Each step's state, by the job's status. A failed or cancelled job is not
# listed: its last step with time is stopped (`_states`).
STATES: dict[str, tuple[str, str, str, str]] = {
    jobs.DRAFTED: (WAITING, WAITING, WAITING, WAITING),
    jobs.CONFIRMED: (WAITING, WAITING, WAITING, WAITING),
    jobs.QUEUED: (WAITING, WAITING, WAITING, WAITING),
    jobs.INTERRUPTED: (TIMED, WAITING, WAITING, WAITING),
    jobs.BUILDING: (TIMED, RUNNING, WAITING, WAITING),
    jobs.NEEDS_YOU: (TIMED, WAITING, WAITING, WAITING),
    jobs.IN_REVIEW: (DONE, DONE, RUNNING, WAITING),
    jobs.AWAITING_MR: (DONE, DONE, DONE, WAITING),
    jobs.MERGING: (DONE, DONE, DONE, RUNNING),
    jobs.RESTARTING: (DONE, DONE, DONE, RUNNING),
    jobs.LIVE: (DONE, DONE, DONE, DONE),
}
LOG_MAX = 60   # decision 0247: the owner watches every step, not the last dozen
WAITING_PREFIX = "waiting: "   # how the scheduler words a queued job's reason


# ---------------------------------------------------------------------------
# Small readers
# ---------------------------------------------------------------------------

def _dicts(path: Path, sql: str, args: tuple = ()) -> list[dict] | None:
    """Rows as dicts from a SQLite file opened read-only (command._ro); None
    when the file or the table is missing."""
    conn = command._ro(path)
    if conn is None:
        return None
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, args)]
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _day(value):
    """The local date of an ISO time, or None."""
    when = command._local(value)
    return when.date() if when else None


def _closed_at(job: dict):
    """When a closed job ended; None for an open one. A closed row with no
    end time falls back to its last update, as command.pipeline does."""
    return (job.get("ended_at") or job.get("updated_at")) if job["status"] in jobs.CLOSED else None


def _rolled_back(job: dict) -> bool:
    return job["status"] == jobs.FAILED and ROLLED_BACK in str(job.get("reason") or "").lower()


def _brief(job: dict):
    """The job's brief, or None when it has none or it cannot be read."""
    return command._safe(lambda: brief.of(job))


# ---------------------------------------------------------------------------
# The board, the week and the builders
# ---------------------------------------------------------------------------

def _group(job: dict, today, week_start) -> str | None:
    """The key of the group a job is drawn in, or None when it is in none."""
    status, ended = job["status"], _day(_closed_at(job))
    if _rolled_back(job):
        return "rolled_back" if ended and week_start <= ended <= today else None
    if status in (jobs.LIVE, jobs.FAILED, jobs.CANCELLED):
        if ended != today:
            return None
        return "shipped" if status == jobs.LIVE else "stopped"
    return next((key for key, _, statuses in GROUPS if status in statuses), None)


def _card_job(job: dict) -> dict:
    """One job on the board: JOB in the decision's shape."""
    status = job["status"]
    if status in (jobs.FAILED, jobs.CANCELLED):
        note = str(job.get("reason") or "") or None
    else:
        note = jobs.WORDS.get(status, status)
    # Decision 0218: the title made when the job was created, else the cut brief
    title = job.get("title") or command._title(job.get("brief") or "", job.get("contract") or "")
    return {"id": job["id"], "title": title,
            "status": status, "word": jobs.WORDS.get(status, status), "note": note,
            "at": logbook._iso(_closed_at(job) or job.get("updated_at"))}


def _board(rows: list[dict], now: datetime) -> dict:
    """The groups in their fixed order, empty ones left out, newest first in each."""
    today = now.astimezone().date()
    week_start = today - timedelta(days=WEEK_DAYS - 1)
    found: dict[str, list[dict]] = {key: [] for key, _, _ in GROUPS}
    for job in rows:
        key = _group(job, today, week_start)
        if key:
            found[key].append(_card_job(job))
    counted = sum(1 for j in rows if _day(j.get("created_at")) == today
                  or _day(_closed_at(j)) == today)
    return {"today": counted,
            "groups": [{"key": key, "label": label, "jobs": found[key]}
                       for key, label, _ in GROUPS if found[key]]}


def _week(rows: list[dict], now: datetime) -> dict:
    """The last seven local days ending today, oldest first, in figures."""
    today = now.astimezone().date()
    days = [today - timedelta(days=n) for n in range(WEEK_DAYS - 1, -1, -1)]
    shipped = [j for j in rows if j["status"] == jobs.LIVE and _day(j.get("ended_at")) in days]
    rolled = [j for j in rows if _rolled_back(j) and _day(j.get("ended_at")) in days]
    first = [j for j in shipped if not j.get("reopens") and (j.get("attempts") or 0) <= 1]
    minutes = [(command._local(j["ended_at"]) - command._local(j["created_at"])).total_seconds() / 60
               for j in shipped if command._local(j.get("created_at"))]
    return {"shipped": len(shipped), "rolled_back": len(rolled),
            "first_time_pct": round(100 * len(first) / len(shipped)) if shipped else None,
            "days": [{"day": d.strftime("%a"), "date": d.isoformat(),
                      "jobs": sum(1 for j in shipped if _day(j["ended_at"]) == d)} for d in days],
            "typical_min": round(statistics.median(minutes)) if minutes else None}


def _builders(rows: list[dict]) -> dict:
    """The jobs Fox is building (oldest first), then the queued jobs waiting
    their turn with the reason, and how many jobs and workers he may run."""
    def row(job: dict, who: str, **more) -> dict:
        return {"who": who, "job": job["id"], "title": _card_job(job)["title"],
                "model": job.get("model") or None, **more}

    ordered = sorted(rows, key=lambda j: j["id"])
    building = [row(j, "Fox") for j in ordered if j["status"] == jobs.BUILDING]
    waiting = [row(j, "Queued", note=str(j["reason"])[len(WAITING_PREFIX):])
               for j in ordered if j["status"] == jobs.QUEUED
               and str(j.get("reason") or "").startswith(WAITING_PREFIX)]
    return {"limit": yard.JOBS, "workers": yard.workers_for(max(1, len(building))),
            "rows": building + waiting}


def _pick(rows: list[dict], job_id) -> dict | None:
    """The job to show: the one asked for, else the newest that needs the
    owner, else the one building, else the newest."""
    if job_id is not None:
        return next((j for j in rows if str(j["id"]) == str(job_id)), None)
    needs = GROUPS[0][2]
    return (next((j for j in rows if j["status"] in needs), None)
            or next((j for j in rows if j["status"] == jobs.BUILDING), None)
            or (rows[0] if rows else None))


# ---------------------------------------------------------------------------
# One job's trace: its turns, steps, log and cost
# ---------------------------------------------------------------------------

def _job_turns(home: Path, job_id: int) -> list[dict]:
    """Fox's own turns on the job, oldest first: those whose turn_start
    carries the job. Build-tree workers' lines are left out (logbook._split)."""
    if not (home / "traces").is_dir():
        return []
    own, _ = logbook._split(obs.read_events(home)[0])
    turns, order = command._turns(own)
    mine = [turns[t] for t in dict.fromkeys(order) if str(turns[t]["events"][0].get("job")) == str(job_id)]
    return [{**t, "rows": logbook._rows(t)} for t in mine]


def _states(status: str, minutes: list) -> list[str]:
    """Each step's state, from STATES; a failed or cancelled job's last step
    with time is stopped, those before it done and those after it waiting."""
    if status in STATES:
        return [(DONE if m is not None else WAITING) if s == TIMED else s
                for s, m in zip(STATES[status], minutes)]
    timed = [i for i, m in enumerate(minutes) if m is not None]
    last = timed[-1] if timed else -1
    return [DONE if i < last else STOPPED if i == last else WAITING for i in range(len(minutes))]


def _steps(job: dict, turns: list[dict]) -> dict:
    """The four steps with their time in the trace and their state."""
    rows = [r for t in turns for r in t["rows"]]
    minutes = []
    for _, room in STEPS:
        mine = [r["ms"] or 0 for r in rows if r["room"] == room]
        minutes.append(round(sum(mine) / 60000, 1) if mine else None)
    states = _states(job["status"], minutes)
    known = [m for m in minutes if m is not None]
    return {"minutes": round(sum(known), 1) if known else None,
            "rows": [{"name": name, "room": room, "model": job.get("model") or None,
                      "minutes": m, "state": s}
                     for (name, room), m, s in zip(STEPS, minutes, states)]}


def _row_at(turn: dict, row: dict) -> str | None:
    """When a trace row's step began: its turn's start plus where its bar
    starts (logbook._timing), or the turn's start when that is not known."""
    start = command._local(turn["start"])
    if start is None:
        return None
    return (start + timedelta(milliseconds=row["at_ms"] or 0)).isoformat(timespec="seconds")


def _log(job: dict, turns: list[dict]) -> dict | None:
    """The job's last LOG_MAX trace rows, oldest first. Labels are the names
    of rooms, models and tools only, never what anyone said."""
    rows = [{"at": _row_at(t, r), "label": r["label"], "room": r["room"], "ok": r["ok"]}
            for t in turns for r in t["rows"]]
    return {"live": job["status"] == jobs.BUILDING, "rows": rows[-LOG_MAX:]} if rows else None


def _stored(row: dict) -> dict | None:
    """The tokens the job store holds on a job or slice row (decision 0151),
    or None when none were recorded. `used` needs both in and out."""
    if row.get("tokens_in") is None:
        return None
    tokens = {"in": row["tokens_in"], "out": row.get("tokens_out"),
              "cached": row.get("tokens_cached")}
    return {**tokens, "used": None if tokens["out"] is None else job_spend.used(tokens)}


def _cost(home: Path, job: dict, turns: list[dict], has_slices: bool) -> dict | None:
    """Fox's tokens on the job by room, their dollars at API rates, and the
    tokens the job store holds. None when there is neither."""
    stored = _stored(job)
    if not turns:
        return {"tokens": None, "api_usd": None, "partial": False, "rooms": [],
                "stored": stored} if stored else None
    rooms: dict[str, int] = {}
    for turn in turns:
        for event in turn["events"]:
            if event.get("type") == "llm":
                tokens_in, tokens_out = logbook._usage(event)
                room = command.room_of(event, turn["agent"])
                rooms[room] = rooms.get(room, 0) + (tokens_in or 0) + (tokens_out or 0)
    ids = {t["id"] for t in turns}
    ledger = [r for r in command._ledger(home) or [] if str(r.get("turn_id") or "") in ids]
    return {"tokens": sum(rooms.values()),
            "api_usd": round(sum(command._api_usd(r) for r in ledger), 6) if ledger else None,
            "partial": has_slices,
            "rooms": [{"room": room, "tokens": n} for room, n in
                      sorted(rooms.items(), key=lambda item: -item[1])],
            "stored": stored}


# ---------------------------------------------------------------------------
# One job's other panels
# ---------------------------------------------------------------------------

def _slices(home: Path, job_id: int) -> list[dict]:
    """The job's slices in the order Fox listed them, each with its files."""
    rows = _dicts(home / "state.db", "SELECT * FROM slices WHERE job_id = ? ORDER BY id", (job_id,))
    for row in rows or []:
        row["files"] = command._safe(lambda row=row: list(json.loads(row["files"] or "[]")), [])
    return rows or []


def _cards(home: Path, job_id: int) -> list[dict]:
    """Every merge card for the job, newest first (approvals.db, read-only:
    approvals.Store would write its schema on open)."""
    rows = command._rows(home / approvals.FILE, "SELECT id, status, args FROM requests "
                         "WHERE tool = ? ORDER BY id DESC", (ship.MERGE_TOOL,))
    out = []
    for request_id, status, args in rows or []:
        card = command._safe(lambda args=args: json.loads(args or "{}"), {})
        if isinstance(card, dict) and card.get("job") == job_id:
            out.append({"id": request_id, "pending": status == approvals.PENDING, **card})
    return out


def _card(cards: list[dict]) -> dict | None:
    """The job's newest merge card on the owner's page. Since decision 0247 a
    card reaches it only once Gordon passed it, or Fox ran out of fixes
    (`stuck`), so it is always ready: the owner's approve merges."""
    card = next((c for c in cards if c["pending"]), None)
    if card is None:
        return None
    review = card.get("review")
    return {"id": card["id"], "pr": card.get("pr"), "review": review, "ready": True,
            "stuck": card.get("gate") == "block", "notes": card.get("notes") or None}


def _gordon(home: Path, job: dict) -> dict | None:
    """Gordon's check of the job, step by step as he logs it (check_run.py):
    what he ran and read, each Done means line, and his verdict. Live while
    the job is in review. None when he has not checked it."""
    rows = check_run.steps(home, job["id"])
    if not rows:
        return None
    return {"live": job["status"] == jobs.IN_REVIEW, "rounds": job.get("rounds") or 0,
            "max": _max_fixes(),
            "steps": [{"at": logbook._iso(r.get("at")), "round": r.get("round"), "step": r.get("step"),
                       "said": r.get("said"), "ok": r.get("ok")} for r in rows[-80:]]}


def _max_fixes() -> int:
    from estate.runtime import review_gate  # noqa: PLC0415  (review_gate imports ship)
    return review_gate.MAX_FIXES


def _checks(job: dict, cards: list[dict]) -> dict | None:
    """The contract's checks that are clear, and the newest card's review and tests."""
    contract = _brief(job)
    if contract is None and not cards:
        return None
    rows = brief.checks(job) if contract else []
    card = cards[0] if cards else {}
    tests = card.get("tests") if isinstance(card.get("tests"), dict) else None
    # with no contract there is no count to show: null, and the page hides it
    return {"clear": sum(1 for r in rows if r["passed"] is True) if contract else None,
            "total": len(contract.done_means) if contract else None,
            "review": card.get("review"),
            "tests": {k: tests.get(k) for k in ("passed", "failed", "skipped")} if tests else None}


def _recipe(home: Path, job: dict) -> dict | None:
    """The recipe the job was offered (self.db, table skills), and whether
    Fox says he followed it."""
    if job.get("recipe_id") is None:
        return None
    rows = _dicts(home / "self" / "self.db", "SELECT name, status, jobs FROM skills WHERE id = ?",
                  (job["recipe_id"],))
    if not rows:
        return None
    return {"name": rows[0]["name"], "status": rows[0]["status"] or None,
            "jobs": len(json.loads(rows[0]["jobs"] or "[]")), "followed": job.get("followed") or None}


def _change(job: dict, cut: list[dict]) -> dict | None:
    """How many files and slices, and Fox's own report of what changed."""
    report = json.loads(job["report"]).get("changed") if job.get("report") else None
    if not cut and not job.get("report"):
        return None
    return {"files": len({f for s in cut for f in s["files"]}), "slices": len(cut),
            "report": str(report) if report else None}


def _job(home: Path, job: dict) -> dict:
    """The selected job, whole. Each panel that fails is None on its own."""
    safe = command._safe
    contract = _brief(job)
    turns = safe(lambda: _job_turns(home, job["id"]), [])
    cut = safe(lambda: _slices(home, job["id"]), [])
    cards = safe(lambda: _cards(home, job["id"]), [])
    checks = safe(lambda: brief.checks(job), []) if contract else []
    return {
        "id": job["id"], "title": _card_job(job)["title"], "status": job["status"],
        "word": jobs.WORDS.get(job["status"], job["status"]),
        "asked_at": logbook._iso(job.get("created_at")),
        "confirmed_at": (contract.confirmed_at or None) if contract else None,
        "must": [contract.goal] if contract else [],
        "must_not": [contract.out_of_scope] if contract and contract.out_of_scope else [],
        "done_when": [{"n": c["n"], "says": c["says"], "test": c["test"] or None,
                       "passed": c["passed"]} for c in checks],
        "reason": job.get("reason") or None, "pr": job.get("pr"),
        "steps": safe(lambda: _steps(job, turns)),
        "log": safe(lambda: _log(job, turns)),
        "gordon": safe(lambda: _gordon(home, job)),
        "files": [{"path": f, "slice": s["name"]} for s in cut for f in s["files"]] if cut else None,
        "slices": [{"name": s["name"], "model": s["model"] or None, "steps": s["steps"],
                    "minutes": s["minutes"], "step_ups": s["step_ups"],
                    "verdict": s["verdict"] or None, "reason": s["reason"] or None,
                    "files": len(s["files"]), "tokens": _stored(s),
                    "started_at": logbook._iso(s.get("started_at")),
                    "ended_at": logbook._iso(s.get("ended_at"))} for s in cut] if cut else None,
        "checks": safe(lambda: _checks(job, cards)),
        "recipe": safe(lambda: _recipe(home, job)),
        "change": safe(lambda: _change(job, cut)),
        "cost": safe(lambda: _cost(home, job, turns, bool(cut))),
        "card": safe(lambda: _card(cards)),
    }


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------

def _suite(home: Path) -> dict | None:
    """The newest full test run, from the scoreboard."""
    run = health._scoreboard(home)
    return {k: run.get(k) for k in ("ran_at", "passed", "failed", "skipped")} if run else None


def payload(home: Path, *, job_id=None, now: datetime | None = None) -> dict:
    """GET /api/buildboard: everything the Builds page draws. With `job_id`
    the job is that one; without, the one that most needs a look."""
    home = Path(home)
    now = now or datetime.now(UTC)
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    safe = command._safe
    rows = safe(lambda: _dicts(home / "state.db",
                               "SELECT * FROM jobs WHERE agent = 'fox' ORDER BY id DESC")) or []
    chosen = safe(lambda: _pick(rows, job_id)) if rows else None
    return {
        "now": now.isoformat(timespec="seconds"),
        "board": safe(lambda: _board(rows, now)) if rows else None,
        "week": safe(lambda: _week(rows, now)) if rows else None,
        "builders": safe(lambda: _builders(rows)) if rows else None,
        "job": safe(lambda: _job(home, chosen)) if chosen else None,
        "suite": safe(lambda: _suite(home)),
    }
