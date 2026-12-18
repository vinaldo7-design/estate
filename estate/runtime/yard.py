"""Fox's yard: several jobs at once, each in its own worktree (decision 0211).

Until decision 0211 Fox built one job at a time: one lane (a lock), one
workshop copy, and the queue started the next job only when the last one
ended. Mr Nair approved several at once on 2026-12-11. This module holds
everything that takes, so the dashboard only calls it:

    Lanes        how many jobs build at once, and a gate a rebuild closes
    worktree     each job's own git worktree and branch, cut from the trunk
    footprint    the files a job will touch (from its brief) and did touch
                 (from its writes), so two jobs never change the same file
    startable    which queued jobs may start now, and why the rest wait
    Budget       one job's token and minute ceiling, polled like Stop
    hook         the workshop hook, plus the shared-file rule while it runs
    workers_for  how many parallel workers one job may use now

The limits and why each is what it is (measured on the Studio, 2026-12-12):

  JOBS = 3      A fourth lane would mostly wait. In the last 60 merges, 32
                touched dashboard.py, so two random jobs often share a file
                and queue behind each other anyway; three keeps the plan's
                weekly allowance spent at most three times as fast as before.
  WRITERS = 12  Every writer (Fox on a job, or one of his workers) runs the
                deterministic suite: 64 s on one core, 1.2 GB at its peak,
                beside a Claude Code process of about 350 MB. 12 of the 18
                cores leaves 6 for the dashboard, voice and local models,
                and 12 x 1.6 GB is under 20 of the 64 GB.
  WORKERS_MAX = 6   One job alone may use up to 6 workers (it was 3); with
                more jobs running each gets its share of WRITERS, and with
                three running that is back to 3 each.
  JOB_TOKENS = 3,000,000   Fresh tokens (input not read from cache, plus
                output) one job may spend. Opus builds on 2026-12-11 spent
                0.4 to 1.6 million; job 29, the runaway on Fable, spent 4.3.
  JOB_MINUTES = 60   Opus builds took 14 to 31 minutes; job 29 took 111.
  DAY_TOKENS = 25,000,000   No new job starts once Fox's jobs started today
                have spent this much. 2026-12-11, his busiest day, was 11.4.
  Steps stay workshop.MAX_TURNS (150) per job, as before.

Nothing here pushes, merges or touches main; the ship path is unchanged.
"""
from __future__ import annotations

import logging
import re
import sqlite3
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from estate.runtime import busy, jobs, ship

BRANCH_FROM = f"origin/{ship.BASE}"   # the trunk the live checkout runs, as fetched

log = logging.getLogger(__name__)

JOBS = 3
WRITERS = 12
WORKERS_MAX = 6
JOB_TOKENS = 3_000_000
JOB_MINUTES = 60
DAY_TOKENS = 25_000_000

# Docs nearly every job adds a line to. Two jobs editing different parts of
# them merge cleanly, so they never hold a job back (PORT_LOG.md was in 40 of
# the last 60 merges; counting it would make every job wait for every other).
SHARED_DOCS = ("docs/PORT_LOG.md", "docs/architecture.md", "docs/status.md",
               "docs/backlog.md", "estate/ops/static/views/README.md")
SHARED_FOLDERS = ("docs/journal/", "docs/decisions/")   # each job adds its own file

# A job holds its files while it is being worked on. A job in review has a PR
# that may still change, but holding its files until Mr Nair ships it would
# stall the yard for hours; its overlap is named in the next job's note.
HOLDING = (jobs.BUILDING, jobs.NEEDS_YOU)

PATH = re.compile(r"(?<![\w/.-])((?:estate|evals|docs|scripts|skills|examples)/[\w./-]*\w\.[a-z]{1,5})\b")
FOLDER_SUFFIX = "-jobs"     # the workshop copy's sibling that holds the job worktrees

SCHEMA = """
CREATE TABLE IF NOT EXISTS job_files (
    job_id INTEGER NOT NULL,
    path TEXT NOT NULL,
    how TEXT NOT NULL,             -- predicted (from the brief) or wrote (a write ran)
    at TEXT NOT NULL,
    PRIMARY KEY (job_id, path)
);
CREATE TABLE IF NOT EXISTS job_lanes (
    job_id INTEGER PRIMARY KEY,
    worktree TEXT NOT NULL,
    decision INTEGER,              -- the decision number kept for this job
    at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def ensure(conn: sqlite3.Connection) -> None:
    jobs.ensure(conn)
    conn.executescript(SCHEMA)


# ---- lanes -------------------------------------------------------------------

class Lanes:
    """Up to `limit` jobs at once. `take(job)` never waits: it says whether a
    lane was free. `locked()` is True while any job holds a lane, so the
    callers that asked "is Fox busy?" of the old single lock still read right.

    Used as a context manager it is the exclusive gate a rebuild needs: no new
    job takes a lane, and it waits until every running job has given its back.
    Each held lane raises a busy flag, so the restart supervisor waits too."""

    def __init__(self, limit: int = JOBS, home=None):
        self.limit = limit
        self._home = home
        self._cond = threading.Condition()
        self._held: dict[int, Path | None] = {}
        self._closed = 0

    def _where(self) -> Path | None:
        try:
            if self._home is not None:
                return Path(self._home())
            from estate.config import load_settings  # noqa: PLC0415

            return load_settings().home
        except Exception as exc:   # noqa: BLE001 -- a flag is never worth a failed job
            log.warning("busy flag skipped: %s", exc)
            return None

    def take(self, job_id: int) -> bool:
        with self._cond:
            if self._closed or job_id in self._held or len(self._held) >= self.limit:
                return False
            home = self._where()
            self._held[job_id] = busy.raise_flag(home, "turn") if home is not None else None
            return True

    def give_back(self, job_id: int) -> None:
        with self._cond:
            if job_id in self._held:
                busy.lower_flag(self._held.pop(job_id))
                self._cond.notify_all()

    def held(self) -> list[int]:
        with self._cond:
            return sorted(self._held)

    def locked(self) -> bool:
        with self._cond:
            return bool(self._held)

    def full(self) -> bool:
        with self._cond:
            return bool(self._closed) or len(self._held) >= self.limit

    def free(self) -> int:
        with self._cond:
            return 0 if self._closed else max(0, self.limit - len(self._held))

    def __enter__(self):
        with self._cond:
            self._closed += 1
            self._cond.wait_for(lambda: not self._held)
        return self

    def __exit__(self, *exc) -> None:
        with self._cond:
            self._closed -= 1
            self._cond.notify_all()


def workers_for(running: int) -> int:
    """Parallel workers one job may start now: its share of WRITERS, less
    itself, between 1 and WORKERS_MAX. 1 job: 6; 2 jobs: 5; 3 jobs: 3."""
    share = WRITERS // max(1, running) - 1
    return max(1, min(WORKERS_MAX, share))


# ---- footprints -------------------------------------------------------------

def shared(path: str) -> bool:
    """A file two jobs may both change: a shared doc, or a new file in a folder
    where each job adds its own (journal entries, decision records)."""
    return path in SHARED_DOCS or path.startswith(SHARED_FOLDERS)


def predicted(brief: str, contract: str = "") -> set[str]:
    """The repo paths a job's brief and contract name, less the shared ones."""
    found = {m.group(1).rstrip(".") for m in PATH.finditer(f"{brief}\n{contract}")}
    return {p for p in found if not shared(p)}


def note_predicted(conn: sqlite3.Connection, job: dict) -> set[str]:
    """Store the files a job's brief names, once; returns them."""
    ensure(conn)
    paths = predicted(job.get("brief") or "", job.get("contract") or "")
    conn.executemany("INSERT OR IGNORE INTO job_files (job_id, path, how, at) VALUES (?, ?, 'predicted', ?)",
                     [(job["id"], p, _now()) for p in sorted(paths)])
    conn.commit()
    return paths


def note_wrote(conn: sqlite3.Connection, job_id: int, path: str) -> None:
    ensure(conn)
    conn.execute("INSERT INTO job_files (job_id, path, how, at) VALUES (?, ?, 'wrote', ?) "
                 "ON CONFLICT(job_id, path) DO UPDATE SET how = 'wrote'", (job_id, path, _now()))
    conn.commit()


def files(conn: sqlite3.Connection, job_id: int) -> set[str]:
    ensure(conn)
    return {r[0] for r in conn.execute("SELECT path FROM job_files WHERE job_id = ?", (job_id,))}


def holders(conn: sqlite3.Connection) -> list[int]:
    """The jobs whose files are held: building, or paused on a question."""
    ensure(conn)
    marks = ",".join("?" * len(HOLDING))
    return [r[0] for r in conn.execute(
        f"SELECT id FROM jobs WHERE agent = 'fox' AND status IN ({marks}) ORDER BY id", HOLDING)]


def held_by(conn: sqlite3.Connection, path: str, job_id: int) -> int | None:
    """Another holding job that has `path`, or None. Shared files are never held."""
    if shared(path):
        return None
    for other in holders(conn):
        if other != job_id and path in files(conn, other):
            return other
    return None


def clash(conn: sqlite3.Connection, job: dict) -> tuple[int, str] | None:
    """The first holding job that shares a file with `job`'s brief, and the file."""
    mine = note_predicted(conn, job)
    for other in holders(conn):
        if other == job["id"]:
            continue
        common = sorted(mine & files(conn, other))
        if common:
            return other, common[0]
    return None


# ---- the day's spend --------------------------------------------------------

def fresh(usage: dict | None) -> int:
    """Fresh tokens of one model call: input not read from cache, plus output."""
    usage = usage or {}
    return max(0, int(usage.get("in") or 0) - int(usage.get("cached") or 0)) + int(usage.get("out") or 0)


def day_spent(conn: sqlite3.Connection, now: datetime | None = None) -> int:
    """Fresh tokens of Fox's jobs that started today (local day), as stored."""
    ensure(conn)
    today = (now or datetime.now(UTC)).astimezone().date()
    total = 0
    for started, t_in, t_cached, t_out in conn.execute(
            "SELECT started_at, tokens_in, tokens_cached, tokens_out FROM jobs "
            "WHERE agent = 'fox' AND started_at IS NOT NULL AND tokens_in IS NOT NULL"):
        try:
            day = datetime.fromisoformat(started).astimezone().date()
        except ValueError:
            continue
        if day == today:
            total += fresh({"in": t_in, "cached": t_cached, "out": t_out})
    return total


def startable(conn: sqlite3.Connection, free: int, *, running_tokens: int = 0,
              now: datetime | None = None) -> tuple[list[dict], dict[int, str]]:
    """Queued jobs that may start now, oldest first, at most `free` of them,
    and for each one that waits, why. A job whose files a holding job has
    waits behind it; a later job that clashes with nothing may go first."""
    waiting = jobs.queued(conn)
    why: dict[int, str] = {}
    if not waiting:
        return [], why
    spent = day_spent(conn, now) + running_tokens
    if spent >= DAY_TOKENS:
        said = f"Fox's jobs have spent {spent:,} fresh tokens today, at the day's ceiling of {DAY_TOKENS:,}."
        return [], {j["id"]: said for j in waiting}
    go: list[dict] = []
    for job in waiting:
        if len(go) >= free:
            why[job["id"]] = "every lane is busy"
            continue
        if (hit := clash(conn, job)) is not None:
            why[job["id"]] = f"job {hit[0]} is changing {hit[1]}"
            continue
        go.append(job)
    return go, why


# ---- one job's worktree -----------------------------------------------------

def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          timeout=120, check=False)


def folder(workshop_root: Path) -> Path:
    workshop_root = Path(workshop_root)
    return workshop_root.parent / f"{workshop_root.name}{FOLDER_SUFFIX}"


def path_for(workshop_root: Path, job_id: int) -> Path:
    return folder(workshop_root) / f"job-{int(job_id)}"


def worktree(conn: sqlite3.Connection, workshop_root: Path, job_id: int, branch: str) -> Path:
    """The job's own worktree, on `branch`: kept if it is already there (a
    restart caught the job, and its work is still on the desk), else made
    fresh from the trunk as fetched now, or from the workshop copy's tip
    when the fetch fails. Raises RuntimeError with git's words on failure."""
    path = path_for(workshop_root, job_id)
    if not (path / ".git").exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        _git(Path(workshop_root), "worktree", "prune")
        fetched = _git(Path(workshop_root), "fetch", "-q", "origin", BRANCH_FROM.removeprefix("origin/"))
        start = BRANCH_FROM if fetched.returncode == 0 else "HEAD"
        known = _git(Path(workshop_root), "rev-parse", "--verify", "-q", f"refs/heads/{branch}")
        args = (["worktree", "add", str(path), branch] if known.returncode == 0
                else ["worktree", "add", "-b", branch, str(path), start])
        out = _git(Path(workshop_root), *args)
        if out.returncode:
            raise RuntimeError(f"git {' '.join(args[:2])} failed: {(out.stderr or out.stdout).strip()[:300]}")
    ensure(conn)
    conn.execute("INSERT INTO job_lanes (job_id, worktree, at) VALUES (?, ?, ?) "
                 "ON CONFLICT(job_id) DO UPDATE SET worktree = excluded.worktree",
                 (job_id, str(path), _now()))
    conn.commit()
    return path


def root_of(conn: sqlite3.Connection, job_id: int) -> Path | None:
    """The job's own worktree, if it has one that is still there."""
    ensure(conn)
    row = conn.execute("SELECT worktree FROM job_lanes WHERE job_id = ?", (job_id,)).fetchone()
    return Path(row[0]) if row and Path(row[0]).is_dir() else None


def changed(path: Path, base: str = BRANCH_FROM) -> list[str]:
    """The files a job's branch changed against the trunk, for its footprint."""
    out = _git(path, "diff", "--name-only", f"{base}...HEAD")
    return [line for line in out.stdout.splitlines() if line] if out.returncode == 0 else []


def sweep(conn: sqlite3.Connection, workshop_root: Path) -> list[int]:
    """Remove the worktrees of jobs that are closed and left nothing
    uncommitted. Branches stay: a shipped one is on the code host."""
    ensure(conn)
    gone = []
    rows = conn.execute("SELECT l.job_id, l.worktree, j.status FROM job_lanes l "
                        "JOIN jobs j ON j.id = l.job_id").fetchall()
    for job_id, where, status in rows:
        if status not in jobs.CLOSED:
            continue
        path = Path(where)
        if path.exists():
            if _git(path, "status", "--porcelain").stdout.strip():
                continue   # something of his is not committed: leave it for him
            _git(Path(workshop_root), "worktree", "remove", str(path))
            if path.exists():
                continue
        conn.execute("DELETE FROM job_lanes WHERE job_id = ?", (job_id,))
        gone.append(job_id)
    conn.commit()
    return gone


# ---- decision numbers -------------------------------------------------------

DECISION = re.compile(r"^(\d{4})-")


def keep_decision(conn: sqlite3.Connection, job_id: int, root: Path) -> int:
    """A decision number for this job that no other open job holds, so two
    jobs that each write a decision record never pick the same one."""
    ensure(conn)
    row = conn.execute("SELECT decision FROM job_lanes WHERE job_id = ?", (job_id,)).fetchone()
    if row and row[0]:
        return int(row[0])
    on_disk = [int(m.group(1)) for p in (Path(root) / "docs" / "decisions").glob("*.md")
               if (m := DECISION.match(p.name))]
    kept = [r[0] for r in conn.execute("SELECT decision FROM job_lanes WHERE decision IS NOT NULL")]
    number = max([0, *on_disk, *kept]) + 1
    conn.execute("INSERT INTO job_lanes (job_id, worktree, decision, at) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT(job_id) DO UPDATE SET decision = excluded.decision",
                 (job_id, str(root), number, _now()))
    conn.commit()
    return number


def note(conn: sqlite3.Connection, job_id: int, root: Path) -> str:
    """What a job's first message adds: the other jobs at work, the files they
    hold, and the decision number kept for it."""
    lines = [f"\n\n## Beside you\n\nYou build job {job_id} in your own worktree, {root}."]
    for other in holders(conn):
        if other == job_id:
            continue
        held = sorted(p for p in files(conn, other) if not shared(p))
        lines.append(f"Job {other} is building beside you" + (
            f" and holds {', '.join(held[:6])}." if held else "."))
    lines.append("A file another job holds is refused to you: finish what does not need it, "
                 "and say in your report what is left.")
    lines.append(f"If you write a decision record, its number is {keep_decision(conn, job_id, root):04d}.")
    return "\n".join(lines)


# ---- one job's budget -------------------------------------------------------

class Budget:
    """One job's ceiling: fresh tokens and wall minutes. `add` takes each
    observer event; `spent()` says why the job must stop, or None."""

    def __init__(self, tokens: int = JOB_TOKENS, minutes: int = JOB_MINUTES, clock=time.monotonic):
        self.tokens, self.minutes, self._clock = tokens, minutes, clock
        self.used = 0
        self._start = clock()

    def add(self, kind: str, event: dict) -> None:
        if kind in ("llm", "subagent") and isinstance(event, dict):
            self.used += fresh(event.get("usage"))

    def spent(self) -> str | None:
        if self.tokens and self.used >= self.tokens:
            return f"it spent {self.used:,} fresh tokens, its ceiling is {self.tokens:,}"
        if self.minutes and self._clock() - self._start >= self.minutes * 60:
            return f"it ran {self.minutes} minutes, its ceiling"
        return None


# ---- the shared-file rule ---------------------------------------------------

WRITE_TOOLS = ("Edit", "Write")


def hook(base: Path, job_id: int, home: Path, inner):
    """The workshop hook first; then, for a write, the shared-file rule: a
    file another job holds is refused, and any other write is recorded as
    this job's, so a job queued later waits for it."""
    from estate.db import connect  # noqa: PLC0415

    async def run(input_data: dict, tool_use_id, context) -> dict:
        said = await inner(input_data, tool_use_id, context)
        if said or input_data.get("tool_name") not in WRITE_TOOLS:
            return said
        raw = (input_data.get("tool_input") or {}).get("file_path") or ""
        try:
            rel = (Path(base) / raw).resolve().relative_to(Path(base).resolve()).as_posix()
        except (ValueError, OSError):
            return said
        conn = connect(Path(home))
        try:
            other = held_by(conn, rel, job_id)
            if other is None:
                note_wrote(conn, job_id, rel)
                return said
        finally:
            conn.close()
        reason = (f"{rel} refused: job {other} is changing it beside you. Leave it, finish "
                  "what does not need it, and say in your report what is left.")
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                       "permissionDecision": "deny",
                                       "permissionDecisionReason": reason}}
    return run
