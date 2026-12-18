"""How long each workshop turn took, read back from the trace.

    make workshop-stats

A workshop turn (estate/runtime/workshop.py) is the only kind that calls
Claude Code's own file tools, so a turn with any of them in the trace is one.
For each, this reports what made it slow or fast:

  steps        model calls, against the turn's step limit
  minutes      from turn_start to turn_end, or to the last event if it has
               not ended
  full evals   `make eval`, or pytest on the whole evals/deterministic
  quick evals  `make eval-changed`, or pytest on named test files
  edits, reads Edit and Write calls; Read, Grep and Glob calls
  subagents    explorer and reviewer runs
  commits      `git commit`

It writes nothing and calls no model: everything comes from the trace files
the turns already wrote (<home>/traces/*.jsonl). The first turn it can
measure is the 150-step training-record turn of 2026-12-08, the baseline the
speed-ups are compared against.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from datetime import datetime
from pathlib import Path

from estate.ops import observability

FILE_TOOLS = {"Read", "Edit", "Write", "Glob", "Grep", "Bash"}
SUBAGENTS = {"Agent", "Task"}
SUITE = "evals/deterministic"


def _when(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None


COMMAND = re.compile(r'"command":\s*"((?:[^"\\]|\\.)*)')


def command_of(args) -> str:
    """A Bash call's command. The trace keeps long arguments as a cut-off
    JSON string, so a string is read for its "command" field."""
    if isinstance(args, dict):
        return str(args.get("command", ""))
    if not isinstance(args, str):
        return ""
    try:
        parsed = json.loads(args)
        return str(parsed.get("command", "")) if isinstance(parsed, dict) else ""
    except ValueError:
        found = COMMAND.search(args)
        try:
            return json.loads(f'"{found.group(1)}"') if found else ""
        except ValueError:
            return found.group(1)


def eval_kind(command: str) -> str | None:
    """"full", "quick" or None for one Bash command."""
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    if words[:2] == ["make", "eval"]:
        return "full"
    if words[:2] == ["make", "eval-changed"]:
        return "quick"
    if "pytest" not in words:
        return None
    paths = [w for w in words[words.index("pytest") + 1:] if not w.startswith("-")]
    return "full" if not paths or [p.rstrip("/") for p in paths] == [SUITE] else "quick"


def summarize(events: list[dict]) -> list[dict]:
    """One row per workshop turn, oldest first."""
    turns: dict[str, dict] = {}
    order: list[str] = []
    current = None
    for ev in events:
        kind, turn = ev.get("type"), ev.get("turn_id") or current
        if kind == "turn_start":
            current = turn = ev.get("turn_id")
            task = " ".join((ev.get("user_message") or "").split())
            turns[turn] = {"turn_id": turn, "task": task[:80],
                           "start": ev.get("ts"), "end": None, "last": ev.get("ts"),
                           "steps": 0, "limit": None, "finished": False, "full_evals": 0,
                           "quick_evals": 0, "edits": 0, "reads": 0, "subagents": 0,
                           "commits": 0, "workshop": False, "api_usd": None,
                           # decision 0079: who built it, and on which model
                           "agent": ev.get("agent") or "alfred", "model": ev.get("model") or ""}
            order.append(turn)
            continue
        row = turns.get(turn)
        if row is None:
            continue
        row["last"] = ev.get("ts") or row["last"]
        if kind == "turn_end":
            row["end"], row["finished"] = ev.get("ts"), True
            current = None
        elif kind == "llm":
            row["steps"] += 1
        elif kind == "receipt" and isinstance(ev.get("api_equivalent"), dict):
            # decision 0026: what the turn would have cost on the API, est.
            row["api_usd"] = float(ev["api_equivalent"].get("usd") or 0)
        elif kind == "tool":
            name = ev.get("tool")
            if name in FILE_TOOLS:
                row["workshop"] = True
            if name in ("Edit", "Write"):
                row["edits"] += 1
            elif name in ("Read", "Grep", "Glob"):
                row["reads"] += 1
            elif name in SUBAGENTS:
                row["subagents"] += 1
            elif name == "Bash":
                command = command_of(ev.get("args"))
                which = eval_kind(command)
                if which:
                    row[f"{which}_evals"] += 1
                if command.startswith("git commit"):
                    row["commits"] += 1
    rows = []
    for turn in order:
        row = turns[turn]
        if not row["workshop"]:
            continue
        start, end = _when(row["start"]), _when(row["end"] or row["last"])
        row["minutes"] = round((end - start).total_seconds() / 60, 1) if start and end else None
        rows.append(row)
    return rows


def read(home: Path) -> list[dict]:
    """Every trace event under <home>/traces, in file order, through the
    shared incremental reader the dashboard uses (decision 0042). The events
    are shared with the next read: read them, never change them."""
    events, _, _ = observability.read_events(Path(home))
    return events


def today_api_usd(rows: list[dict], at: datetime | None = None) -> float:
    """The API-equivalent estimate of the workshop turns started on the
    owner's local day (decision 0026)."""
    at = at or datetime.now().astimezone()
    total = 0.0
    for row in rows:
        start = _when(row.get("start") or "")
        if start and row.get("api_usd") is not None and start.astimezone(at.tzinfo).date() == at.date():
            total += row["api_usd"]
    return round(total, 6)


def payload(home: Path, at: datetime | None = None) -> dict:
    """GET /api/workshop-stats: the same rows as the table, oldest first, each
    with its steps per minute (None while a turn has no measured minutes), for
    the Workshop stats page and its trend line (decision 0022), and today's
    API-equivalent total (decision 0026)."""
    rows = summarize(read(home))
    for row in rows:
        row["steps_per_minute"] = (round(row["steps"] / row["minutes"], 2)
                                   if row["minutes"] else None)
    return {"rows": rows, "today_api_usd": today_api_usd(rows, at),
            "by_agent": split(rows, "agent"), "by_model": split(rows, "model")}


def split(rows: list[dict], key: str) -> list[dict]:
    """Finished turns grouped by agent or model (decision 0079): how many,
    their median minutes and steps per minute, so Fox's speed on each model
    can be compared turn for turn."""
    groups: dict[str, list[dict]] = {}
    for row in rows:
        if row.get("finished") and row.get("minutes") is not None:
            groups.setdefault(row.get(key) or "unknown", []).append(row)

    def median(values: list[float]) -> float | None:
        values = sorted(v for v in values if v is not None)
        if not values:
            return None
        mid = len(values) // 2
        return values[mid] if len(values) % 2 else round((values[mid - 1] + values[mid]) / 2, 2)

    return [{key: name, "turns": len(group),
             "median_minutes": median([r["minutes"] for r in group]),
             "median_steps_per_minute": median([r.get("steps_per_minute") for r in group])}
            for name, group in sorted(groups.items())]


# Decision 0081: the release gate on Fox's builds. Over his last BUILDS_READ
# finished turns, the median must stay under these, once he has MIN_BUILDS.
BUILD_MINUTES, BUILD_STEPS, BUILD_FULL_EVALS = 8.0, 80, 1
BUILDS_READ, MIN_BUILDS = 10, 3
# The plan's own phases (decision 0070 to 0081) were multi-feature builds of
# 15 to 20 minutes, not the single-feature jobs the bar is for; the gate
# reads builds started from this day on.
BUILDS_FROM = "2026-12-11"


def build_gate(rows: list[dict]) -> dict:
    """Fox's speed gate: the median minutes, steps and full eval runs of his
    last finished builds. `ok` is None until there are MIN_BUILDS of them,
    so a new install never closes the gate on no evidence."""
    mine = [r for r in rows if r.get("agent") == "fox" and r.get("finished")
            and str(r.get("start") or BUILDS_FROM) >= BUILDS_FROM][-BUILDS_READ:]
    if len(mine) < MIN_BUILDS:
        return {"ok": None, "builds": len(mine), "reasons": [
            f"only {len(mine)} finished Fox build(s); the gate reads from {MIN_BUILDS}"]}

    def median(key):
        values = sorted(r.get(key) or 0 for r in mine)
        return values[len(values) // 2]
    got = {"minutes": median("minutes"), "steps": median("steps"), "full_evals": median("full_evals")}
    reasons = []
    if got["minutes"] >= BUILD_MINUTES:
        reasons.append(f"median build {got['minutes']} min, the bar is under {BUILD_MINUTES:g}")
    if got["steps"] >= BUILD_STEPS:
        reasons.append(f"median build {got['steps']} steps, the bar is under {BUILD_STEPS}")
    if got["full_evals"] > BUILD_FULL_EVALS:
        reasons.append(f"median {got['full_evals']} full eval runs a build, the bar is {BUILD_FULL_EVALS}")
    return {"ok": not reasons, "builds": len(mine), **got, "reasons": reasons}


COLUMNS = (("started", 16), ("steps", 5), ("min", 5), ("full", 4), ("quick", 5),
           ("edits", 5), ("reads", 5), ("subs", 4), ("commits", 7), ("api $", 7), ("task", 0))


def table(rows: list[dict]) -> str:
    if not rows:
        return "No workshop turns in the trace yet."
    lines = ["  ".join(name.ljust(width) for name, width in COLUMNS).rstrip()]
    for r in rows:
        cells = [(r["start"] or "")[:16].replace("T", " "), str(r["steps"]),
                 "" if r["minutes"] is None else str(r["minutes"]), str(r["full_evals"]),
                 str(r["quick_evals"]), str(r["edits"]), str(r["reads"]), str(r["subagents"]),
                 str(r["commits"]), "" if r.get("api_usd") is None else f"{r['api_usd']:.3f}",
                 r["task"] + ("" if r["finished"] else " (running)")]
        lines.append("  ".join(c.ljust(w) for c, (_, w) in zip(cells, COLUMNS, strict=True)).rstrip())
    return ("\n".join(lines) + "\n\nTimes are UTC. full = whole-suite evals, quick = make eval-changed or pytest on named files."
            f"\napi $ = API-equivalent at list price, est., never spend. Today: ${today_api_usd(rows):.3f}.")


def main() -> int:
    from estate.config import resolve_home  # noqa: PLC0415

    print(table(summarize(read(resolve_home().path))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
