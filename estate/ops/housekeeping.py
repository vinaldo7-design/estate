"""The Estate's top bar: each agent's state, and the model that really served him (decision 0086).

The dashboard is being rebuilt as The Estate, one page per step. Step 1 is the
shell, and its top bar says two things about each agent:

    state   Alfred is "working" while his newest turn is open, else "ready".
            Fox's state is his newest job in hand ("building", "in review",
            "merging", "restarting") with its number and the steps it has
            taken, else "working" while his lane is held, else "ready".
    model   the model of the agent's newest loop call, read from the trace.
            Never the configured model: a call can be sent one size down
            (estate/runtime/model_retry.py) and a job can step up a tier, so
            only the trace knows. An agent with no recorded call has no model.

Everything here is read-only, and a value that is not known is None, so the
page hides it rather than showing a guess.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from estate.ops import observability as obs
from estate.runtime import jobs

# The seven tabs, in the owner's order. index.html holds the same list.
TABS = ("command", "builds", "traces", "memory", "overview", "graph", "settings")
# Donna (the `oracle` profile) and Gordon run on the scheduler; the bar shows
# each one's state and the model of his or her newest turn, like the others.
AGENTS = (("alfred", "Alfred"), ("fox", "Fox"), ("oracle", "Donna"), ("gordon", "Gordon"))
# A turn_start this old with no turn_end is a turn that crashed (decision 0027).
OPEN_STALE_S = 600
# An `llm` line's `kind` when the call is the agent's own answer, not a side
# call (the gate, consolidation) on a smaller model.
LOOP_CALLS = (None, "", "loop", "final")
# The job statuses that mean Fox has work in hand, and the word shown for each.
FOX_IN_HAND = {jobs.BUILDING: "building", jobs.IN_REVIEW: "in review",
               jobs.MERGING: "merging", jobs.RESTARTING: "restarting"}

_DATED = re.compile(r"-\d{8}$")
_FAMILY = re.compile(r"([a-z]+)-(\d+)(?:-(\d+))?")


def model_tag(model: str) -> str:
    """A Claude model id as its short name: "claude-fable-5-2" is "Fable 5.2".
    Any other id is returned as it is, so nothing is made up."""
    model = model or ""
    if not model.startswith("claude-"):
        return model
    m = _FAMILY.fullmatch(_DATED.sub("", model.removeprefix("claude-")))
    if not m:
        return model
    family, major, minor = m.groups()
    return f"{family.capitalize()} {major}" + (f".{minor}" if minor else "")


def last_seen(events: list[dict]) -> dict[str, dict]:
    """Per agent: `model`, the model of his newest loop call, and `open_ts`,
    the start of his newest turn while it has no turn_end (else None).

    Turns are matched by turn_id, not by their order in the file, because
    Alfred and Fox write to the same trace at the same time."""
    seen: dict[str, dict] = {}
    turns: dict[str, dict] = {}
    current = ""
    for ev in events:
        kind = ev.get("type")
        if kind == "turn_start":
            current = ev.get("turn_id") or ""
            agent = ev.get("agent") or "alfred"
            turns[current] = {"agent": agent, "sent_down": ""}
            seen.setdefault(agent, {"model": None})["open_ts"] = ev.get("ts")
            seen[agent]["open_turn"] = current
            continue
        turn_id = ev.get("turn_id") or current
        turn = turns.get(turn_id)
        if turn is None:
            continue
        mine = seen[turn["agent"]]
        if kind == "turn_end":
            if mine.get("open_turn") == turn_id:
                mine["open_ts"] = None
        elif kind == "fallback":
            turn["sent_down"] = str(ev.get("to") or "")
        elif kind == "llm" and ev.get("kind") in LOOP_CALLS:
            model = turn["sent_down"] or str(ev.get("model") or "")
            turn["sent_down"] = ""
            if model:
                mine["model"] = model
    return seen


def _fox_job(home: Path) -> dict | None:
    """Fox's newest job in hand, from the job board, or None."""
    db_path = Path(home) / "state.db"
    if not db_path.is_file():
        return None
    try:
        conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    except sqlite3.Error:
        return None
    try:
        marks = ",".join("?" for _ in FOX_IN_HAND)
        row = conn.execute(f"SELECT id, status, steps, "  # noqa: S608 -- marks only
                           f"(SELECT COUNT(*) FROM jobs WHERE status = '{jobs.BUILDING}') "
                           f"FROM jobs WHERE status IN ({marks}) "
                           "ORDER BY id DESC LIMIT 1", tuple(FOX_IN_HAND)).fetchone()
    except sqlite3.Error:   # no job yet, so no table yet; or a file that cannot be read
        return None         # the bar is polled, so it says "ready" rather than failing
    finally:
        conn.close()
    return {"id": row[0], "status": row[1], "steps": row[2], "building": row[3]} if row else None


def _fresh(ts, now: datetime) -> bool:
    started = obs._ts(ts)
    return started is not None and (now - started).total_seconds() < OPEN_STALE_S


def agents_state(home: Path, *, fox_busy: bool = False, now: datetime | None = None) -> dict:
    """GET /api/estate: what the top bar shows for Alfred and for Fox.
    `fox_busy` is whether Fox's lane is held, which only the server knows."""
    now = now or datetime.now(UTC)
    events, _, _ = obs.read_events(Path(home))
    seen = last_seen(events)
    job = _fox_job(Path(home))
    out = []
    for agent, name in AGENTS:
        mine = seen.get(agent, {})
        row = {"agent": agent, "name": name, "state": "ready", "job": None, "step": None,
               "model": mine.get("model") or None}
        row["model_tag"] = model_tag(row["model"]) if row["model"] else None
        if agent == "fox" and job:
            row["state"] = FOX_IN_HAND[job["status"]]
            row["job"] = job["id"]
            row["jobs"] = job["building"]
            row["step"] = job["steps"] if job["status"] == jobs.BUILDING and job["steps"] else None
        elif _fresh(mine.get("open_ts"), now) or (agent == "fox" and fox_busy):
            row["state"] = "working"
        out.append(row)
    return {"agents": out}
