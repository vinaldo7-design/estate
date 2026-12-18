"""Fox's job board: one row per build, its status, its model (decision 0075).

Every message that reaches Fox's build lane becomes a job in state.db, table
`jobs`. The status moves along a fixed route, and a change the route does not
allow is refused, so the board never claims what did not happen:

    drafted -> confirmed -> queued -> building -> in_review -> awaiting_mr
            -> merging -> restarting -> live

A build Alfred passed on (decision 0078) starts as drafted, with its typed
brief in `contract`, and is queued only on the owner's go. Such a job cannot
enter in_review until every check in its brief has a test that passed and its
report is filed (`undone`); `checks` and `report` hold what the harness stored.

    building -> needs_you -> building      (Fox has a question)
    in_review -> queued                    (Gordon's check failed: back to Fox, 0247)
    building -> interrupted -> queued      (a restart caught it mid-build)
    any open status -> failed | cancelled

The ship path (estate/runtime/ship.py, decision 0076) moves a job from in_review
onward: the blind review's approve to awaiting_mr, Mr Nair's mr to merging and
restarting, and the supervisor's smoke check to live (or failed, rolled back).

Each job also carries the model Fox builds it on, picked from the brief by
`pick_model` (Mr Nair's split, 2026-12-10): Fable 5.2 for planning, design and
hard multi-file jobs, Opus 5.5 for normal builds, Sonnet 5.5 for mechanical
edits. A job that fails is tried once more one tier up (`step_up`).

A job Fox splits (estate/runtime/tree.py, decision 0085) also has one row per
slice in table `slices`: its model, steps, minutes, tier step-ups and verdict.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, datetime

BRIEF_COLUMNS = ("contract", "checks", "report")   # decision 0078, each JSON or empty
# Decision 0151, all nullable with no default: NULL means not recorded, never 0.
TOKEN_COLUMNS = ("tokens_in", "tokens_out", "tokens_cached")
SLICE_TIMES = ("started_at", "ended_at")
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL DEFAULT 'fox',
    brief TEXT NOT NULL,
    status TEXT NOT NULL,
    model TEXT NOT NULL DEFAULT '',
    steps INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    reply TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    pr INTEGER,
    card INTEGER,
    merge_commit TEXT NOT NULL DEFAULT '',
    restart_at TEXT,
    reopens INTEGER NOT NULL DEFAULT 0,
    contract TEXT NOT NULL DEFAULT '',
    checks TEXT NOT NULL DEFAULT '',
    report TEXT NOT NULL DEFAULT '',
    recipe_id INTEGER,                 -- decision 0084: the recipe this build was offered
    followed TEXT NOT NULL DEFAULT '', -- yes, partly or no, from Fox's report
    path TEXT NOT NULL DEFAULT '',     -- the steps the build took, blanked, as JSON
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    ended_at TEXT,
    tokens_in INTEGER,                 -- decision 0151: NULL means not recorded
    tokens_out INTEGER,
    tokens_cached INTEGER,
    title TEXT,                        -- decision 0218: NULL for a job made before it
    rounds INTEGER NOT NULL DEFAULT 0, -- decision 0247: times Gordon sent it back to Fox
    fix TEXT NOT NULL DEFAULT '',      -- decision 0247: what Gordon asked Fox to fix
    build_note TEXT NOT NULL DEFAULT '',      -- decision 0232: Fox's "What I built"
    build_note_key TEXT NOT NULL DEFAULT ''   -- the job and commit it was written for
);
-- Decision 0085: one row per slice of a job that Fox split and gave to workers.
CREATE TABLE IF NOT EXISTS slices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    files TEXT NOT NULL DEFAULT '[]',  -- the paths it may touch, as JSON
    done TEXT NOT NULL DEFAULT '',
    test TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',    -- the last model that tried it
    steps INTEGER NOT NULL DEFAULT 0,
    minutes REAL NOT NULL DEFAULT 0,
    step_ups INTEGER NOT NULL DEFAULT 0,
    verdict TEXT NOT NULL DEFAULT '',  -- merged, back_to_fox or not_merged
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    tokens_in INTEGER,                 -- decision 0151: NULL means not recorded
    tokens_out INTEGER,
    tokens_cached INTEGER,
    started_at TEXT,
    ended_at TEXT
);
"""
SLICE_COLUMNS = ("name", "files", "done", "test", "model", "steps", "minutes", "step_ups",
                 "verdict", "reason", *TOKEN_COLUMNS, *SLICE_TIMES)

DRAFTED, CONFIRMED, QUEUED, BUILDING = "drafted", "confirmed", "queued", "building"
IN_REVIEW, AWAITING_MR, MERGING, RESTARTING, LIVE = (
    "in_review", "awaiting_mr", "merging", "restarting", "live")
NEEDS_YOU, INTERRUPTED, FAILED, CANCELLED = "needs_you", "interrupted", "failed", "cancelled"

CLOSED = frozenset({LIVE, FAILED, CANCELLED})
# Every status in the order a job meets it, with the words the Builds page
# and the phone show (decision 0079).
WORDS: dict[str, str] = {
    DRAFTED: "Drafted", CONFIRMED: "Confirmed", QUEUED: "Queued", BUILDING: "Building",
    NEEDS_YOU: "Needs you", INTERRUPTED: "Interrupted", IN_REVIEW: "Gordon checking",
    AWAITING_MR: "Awaits your ship", MERGING: "Merging", RESTARTING: "Restarting",
    LIVE: "Live", FAILED: "Failed", CANCELLED: "Cancelled",
}
ROUTE: dict[str, frozenset[str]] = {
    DRAFTED: frozenset({CONFIRMED, QUEUED}),
    CONFIRMED: frozenset({QUEUED}),
    QUEUED: frozenset({BUILDING}),
    BUILDING: frozenset({IN_REVIEW, NEEDS_YOU, INTERRUPTED}),
    NEEDS_YOU: frozenset({BUILDING}),
    INTERRUPTED: frozenset({QUEUED}),
    IN_REVIEW: frozenset({AWAITING_MR, BUILDING, QUEUED}),   # QUEUED: Gordon sent it back (0247)
    AWAITING_MR: frozenset({MERGING}),
    MERGING: frozenset({RESTARTING, IN_REVIEW}),   # a merge GitHub refused goes back to review
    RESTARTING: frozenset({LIVE}),
}

# Models, weakest first: a failed job steps up one place.
SONNET, OPUS, FABLE = "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"
# Stopgap (Mr Nair, 2026-12-11 19:22 SGT, decision 0192): Fable is off the step-up ladder.
# Job 29 stepped up whole to Fable and ran 180 steps; Opus is now the top rung.
TIERS = (SONNET, OPUS)
_LIGHT = re.compile(r"\b(typo|rename|reword|wording|comment|docstring|format\w*|lint|"
                    r"spelling|bump|one[- ]line)\b", re.IGNORECASE)


class IllegalMove(ValueError):
    """A status change the route does not allow."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class DoneRefused(IllegalMove):
    """A job with a brief asked for in_review before its checks passed."""


def ensure(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    # A jobs table made before decision 0078 has no brief contract columns.
    have = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
    for column in BRIEF_COLUMNS:
        if column not in have:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    if "reopens" not in have:   # decision 0079: a jobs table made before it
        conn.execute("ALTER TABLE jobs ADD COLUMN reopens INTEGER NOT NULL DEFAULT 0")
    if "recipe_id" not in have:   # decision 0084: a jobs table made before it
        conn.execute("ALTER TABLE jobs ADD COLUMN recipe_id INTEGER")
    for column in ("followed", "path"):
        if column not in have:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    for column in TOKEN_COLUMNS:   # decision 0151: a jobs table made before it
        if column not in have:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {column} INTEGER")
    if "title" not in have:   # decision 0218: a jobs table made before it
        conn.execute("ALTER TABLE jobs ADD COLUMN title TEXT")
    if "rounds" not in have:   # decision 0247: a jobs table made before it
        conn.execute("ALTER TABLE jobs ADD COLUMN rounds INTEGER NOT NULL DEFAULT 0")
    if "fix" not in have:
        conn.execute("ALTER TABLE jobs ADD COLUMN fix TEXT NOT NULL DEFAULT ''")
    for column in ("build_note", "build_note_key"):   # decision 0232: a jobs table made before it
        if column not in have:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    have = {r[1] for r in conn.execute("PRAGMA table_info(slices)")}
    for column in TOKEN_COLUMNS:   # decision 0151: a slices table made before it
        if column not in have:
            conn.execute(f"ALTER TABLE slices ADD COLUMN {column} INTEGER")
    for column in SLICE_TIMES:
        if column not in have:
            conn.execute(f"ALTER TABLE slices ADD COLUMN {column} TEXT")


def undone(job: dict) -> str | None:
    """Why a job with a brief is not done yet, in a sentence, or None. Read
    from what the harness stored (estate/runtime/brief.py `verify`): every
    check needs a test that passed, and the report must be filed. A job with
    no contract has no checks and is never held."""
    if not job.get("contract"):
        return None
    wanted = len(json.loads(job["contract"]).get("done_means", []))
    stored = {c.get("n"): c for c in json.loads(job.get("checks") or "[]")}
    unbound = [n for n in range(1, wanted + 1) if not stored.get(n, {}).get("test")]
    failing = [n for n in range(1, wanted + 1)
               if stored.get(n, {}).get("test") and stored[n].get("passed") is not True]
    said = []
    if unbound:
        said.append(f"check {', '.join(map(str, unbound))} has no test bound")
    if failing:
        said.append(f"check {', '.join(map(str, failing))} does not pass")
    if not job.get("report"):
        said.append("no report is filed")
    return ("Done refused: " + "; ".join(said) + ".") if said else None


def pick_model(brief: str) -> str:
    """The model a brief is built on: Sonnet for a short mechanical edit,
    Opus for everything else. Fable is never reached by a build: a failed
    build on Opus fails and waits for Mr Nair (decision 0192)."""
    if _LIGHT.search(brief) and len(brief) < 400:
        return SONNET
    return OPUS


def step_up(model: str) -> str | None:
    """The next tier up, or None at the top (or for a model not on the ladder)."""
    if model not in TIERS:
        return None
    i = TIERS.index(model)
    return TIERS[i + 1] if i + 1 < len(TIERS) else None


TITLE_WORDS = 8
# The house preamble some briefs open with, and a "Job 41:" label: neither names the job.
_PREAMBLE = re.compile(r"^names since the estate rename", re.IGNORECASE)
_JOB_LABEL = re.compile(r"^\s*job\s*#?\d+\s*[:.)-]\s*", re.IGNORECASE)


def make_title(brief: str, contract: str = "") -> str | None:
    """A job's short name, made once when it is created (decision 0218): the
    contract's goal, else the brief, cut to the first sentence of its first
    real line and at most eight words. None when there is nothing to name."""
    goal = ""
    if contract:
        try:
            goal = str(json.loads(contract).get("goal") or "")
        except (ValueError, AttributeError):
            goal = ""
    skipping = False
    for raw in (goal or brief or "").splitlines():
        line = _JOB_LABEL.sub("", " ".join(raw.split()))
        if not line:
            skipping = False   # a blank line ends the preamble's paragraph
            continue
        if skipping or _PREAMBLE.match(line):
            skipping = True
            continue
        first = re.split(r"(?<=[.!?])\s", line, maxsplit=1)[0].rstrip(".!?")
        words = first.split()
        return " ".join(words[:TITLE_WORDS]) if words else None
    return None


def create(conn: sqlite3.Connection, brief: str, status: str = QUEUED,
           model: str = "", agent: str = "fox", contract: str = "") -> int:
    """A new job. `contract` is the typed brief as JSON, for a build that was
    passed on (estate/runtime/brief.py); empty for one typed straight to Fox."""
    ensure(conn)
    now = _now()
    row = conn.execute(
        "INSERT INTO jobs (agent, brief, status, model, contract, title, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (agent, brief, status, model or pick_model(brief), contract, make_title(brief, contract),
         now, now))
    conn.commit()
    return row.lastrowid


def update(conn: sqlite3.Connection, job_id: int, **fields) -> None:
    """Set fields on a job without moving it. The status is `move`'s alone."""
    if "status" in fields:
        raise IllegalMove("a status changes only through move")
    sets = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE jobs SET {sets}, updated_at = ? WHERE id = ?",
                 (*fields.values(), _now(), job_id))
    conn.commit()


def set_tokens(conn: sqlite3.Connection, job_id: int, tokens: dict | None) -> None:
    """A job's tokens in, out and cached (decision 0151), from keys `in`, `out`
    and `cached`. A figure that is absent is stored as NULL; no dict at all
    changes nothing."""
    if tokens is None:
        return
    ensure(conn)
    update(conn, job_id, tokens_in=tokens.get("in"), tokens_out=tokens.get("out"),
           tokens_cached=tokens.get("cached"))


def newest(conn: sqlite3.Connection, status: str, agent: str = "fox") -> dict | None:
    ensure(conn)
    row = conn.execute("SELECT * FROM jobs WHERE agent = ? AND status = ? ORDER BY id DESC LIMIT 1",
                       (agent, status)).fetchone()
    return dict(row) if row else None


def get(conn: sqlite3.Connection, job_id: int) -> dict | None:
    ensure(conn)
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(row) if row else None


def move(conn: sqlite3.Connection, job_id: int, to: str, **fields) -> dict:
    """Change a job's status along the route, with any other fields. Refuses
    a move the route does not allow, so the board cannot lie."""
    job = get(conn, job_id)
    if job is None:
        raise IllegalMove(f"no job {job_id}")
    frm = job["status"]
    allowed = to in ROUTE.get(frm, frozenset()) or (
        to in (FAILED, CANCELLED) and frm not in CLOSED)
    if not allowed:
        raise IllegalMove(f"job {job_id} cannot go from {frm} to {to}")
    if to == IN_REVIEW and (why := undone(job)) is not None:
        raise DoneRefused(why)     # decision 0078: no caller can skip the brief's checks
    now = _now()
    extra = {"updated_at": now, **fields}
    if to == BUILDING and not job["started_at"]:
        extra["started_at"] = now
    if to in (BUILDING, QUEUED) and frm == IN_REVIEW:   # sent back after review: rework (0079, 0247)
        extra["reopens"] = job.get("reopens", 0) + 1
    if to in CLOSED or to == IN_REVIEW:
        extra["ended_at"] = now
    sets = ", ".join(f"{k} = ?" for k in extra)
    conn.execute(f"UPDATE jobs SET status = ?, {sets} WHERE id = ?",
                 (to, *extra.values(), job_id))
    conn.commit()
    from estate.runtime import estate_log  # noqa: PLC0415
    estate_log.record_conn(conn, "fox", "build", f"Job {job_id} moved from {frm} to {to}.",
                           links={"job": job_id}, source="trace")
    return get(conn, job_id)


def note_step(conn: sqlite3.Connection, job_id: int) -> None:
    """One more step taken, so "how's it going?" can say how far along it is."""
    conn.execute("UPDATE jobs SET steps = steps + 1, updated_at = ? WHERE id = ?", (_now(), job_id))
    conn.commit()


def running(conn: sqlite3.Connection, agent: str = "fox") -> dict | None:
    ensure(conn)
    row = conn.execute("SELECT * FROM jobs WHERE agent = ? AND status = ? ORDER BY id DESC LIMIT 1",
                       (agent, BUILDING)).fetchone()
    return dict(row) if row else None


def recent(conn: sqlite3.Connection, limit: int = 20, agent: str = "fox") -> list[dict]:
    ensure(conn)
    return [dict(r) for r in conn.execute(
        "SELECT * FROM jobs WHERE agent = ? ORDER BY id DESC LIMIT ?", (agent, limit))]


def recover(conn: sqlite3.Connection, agent: str = "fox") -> list[int]:
    """At startup: a job still marked building was caught by a restart. Mark
    it interrupted, then queued again, and return the ids to resume."""
    ensure(conn)
    ids = [r["id"] for r in conn.execute(
        "SELECT id FROM jobs WHERE agent = ? AND status = ?", (agent, BUILDING))]
    for job_id in ids:
        move(conn, job_id, INTERRUPTED, reason="a restart caught it mid-build")
        move(conn, job_id, QUEUED)
    return ids


def queued(conn: sqlite3.Connection, agent: str = "fox") -> list[dict]:
    ensure(conn)
    return [dict(r) for r in conn.execute(
        "SELECT * FROM jobs WHERE agent = ? AND status = ? ORDER BY id", (agent, QUEUED))]


def record_slice(conn: sqlite3.Connection, job_id: int, record: dict) -> int:
    """One slice of a job, as the build tree left it (decision 0085): its
    model, steps, minutes, tier step-ups and verdict, and its tokens and times
    where recorded (decision 0151)."""
    ensure(conn)
    nullable = TOKEN_COLUMNS + SLICE_TIMES
    values = [json.dumps(list(record.get("files") or [])) if c == "files"
              else record.get(c, None if c in nullable else "")
              for c in SLICE_COLUMNS]
    row = conn.execute(
        f"INSERT INTO slices (job_id, {', '.join(SLICE_COLUMNS)}, created_at) "
        f"VALUES (?, {', '.join('?' for _ in SLICE_COLUMNS)}, ?)", (job_id, *values, _now()))
    conn.commit()
    return row.lastrowid


def slices(conn: sqlite3.Connection, job_id: int) -> list[dict]:
    """A job's slices, in the order Fox listed them."""
    ensure(conn)
    return [{**dict(r), "files": json.loads(r["files"] or "[]")} for r in conn.execute(
        "SELECT * FROM slices WHERE job_id = ? ORDER BY id", (job_id,))]


def status_line(job: dict | None, now: datetime | None = None) -> str:
    """What Fox says to "how's it going?" while he builds: read from the
    board, never from a model, so it costs nothing and cannot be wrong."""
    if job is None:
        return "Nothing on the bench, Mr Nair. Give me a job with /fox."
    start = job.get("started_at") or job.get("created_at")
    mins = ""
    if start:
        now = now or datetime.now(UTC)
        elapsed = max(0, int((now - datetime.fromisoformat(start)).total_seconds() // 60))
        mins = f", {elapsed} min in"
    brief = " ".join(job["brief"].split())
    brief = brief if len(brief) <= 80 else brief[:77] + "..."
    model = {FABLE: "Fable", OPUS: "Opus", SONNET: "Sonnet"}.get(job.get("model", ""), job.get("model", ""))
    return (f"On job {job['id']}, building{mins}, step {job.get('steps', 0)}, on {model}: "
            f"\"{brief}\". I'll report when it is done.")
