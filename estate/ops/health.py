"""Fox's view of the house: health in numbers, and the logs (decision 0078).

Fox improves Alfred, so he needs to see how Alfred runs. Two reads, both of
the trace files and the scoreboard, and neither writes to them:

    summary   numbers only: turns and latency by agent, errors by type, tool
              failures by tool, gate decisions, corrections, and the last
              eval run. No message text, no tool arguments, no tool output.
    logs      the trace with its text: the turns that match, or one turn
              whole. The owner decided on 2026-12-10 that Fox may read it.

`logs` returns the texts it showed beside its answer, and the tool records
them (estate/runtime/quotes.py), so that nothing read here can enter self.db
or a commit. Its answer is marked as data, since a trace holds mail and web
pages that other people wrote.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from estate.ops import observability as obs
from estate.ops import trace_search
from estate.runtime import quotes

WINDOWS = obs.WINDOWS
LOG_ROWS, LOG_MAX_ROWS = 10, 30
TEXT_CHARS, OUTPUT_CHARS = 1500, 400
_ERROR = re.compile(r"error: (\w+)")
DIAGNOSE_ONLY = ("Use this to diagnose only. Never copy it into a commit, a lesson or the "
                 "journal: the harness refuses a job or a record that repeats it.")


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    return round(values[min(len(values) - 1, int(p * len(values)))], 1)


def _scoreboard(home: Path) -> dict | None:
    path = Path(home) / "self" / "scoreboard.json"
    if not path.is_file():
        return None
    try:
        run = (json.loads(path.read_text(encoding="utf-8")) or {}).get("run")
    except (OSError, ValueError):
        return None
    if not isinstance(run, dict):
        return None
    return {k: run.get(k) for k in ("ran_at", "commit_sha", "passed", "failed", "skipped", "failing")}


def summary(home: Path, window: str = "7d") -> dict:
    """The house's health as numbers and names of code (agents, tools, error
    types, test ids). Nothing a person wrote is in it."""
    events, _, _ = obs.read_events(Path(home))
    start = obs.window_start(window if window in WINDOWS else "7d")
    agent_of = {ev.get("turn_id"): ev.get("agent") or "alfred"
                for ev in events if ev.get("type") == "turn_start"}
    by_agent: dict[str, dict] = {}
    errors, failures, calls, gates, notes = Counter(), Counter(), Counter(), Counter(), Counter()
    for turn in obs.group_turns(events):
        ts, end = obs._ts(turn.get("ts")), obs._ts(turn.get("end_ts"))
        if start is not None and (ts is None or ts < start):
            continue
        mine = by_agent.setdefault(agent_of.get(turn["turn_id"], "alfred"),
                                   {"turns": 0, "unfinished": 0, "seconds": []})
        mine["turns"] += 1
        if turn.get("unfinished"):
            mine["unfinished"] += 1
        elif ts and end:
            mine["seconds"].append((end - ts).total_seconds())
        if m := _ERROR.match(turn.get("reply") or ""):
            errors[m.group(1)] += 1
        for ev in turn["events"]:
            kind = ev.get("type")
            if kind == "tool":
                name = str(ev.get("tool") or "")
                calls[name] += 1
                if trace_search.failed(ev):
                    failures[name] += 1
            elif kind == "gate":
                gates[f"{ev.get('decision')} by {ev.get('by')}"] += 1
            elif kind in ("correction", "loop_guard", "retry", "fallback", "budget", "charter_block",
                          "secret_block"):
                notes[kind] += 1
    agents = {name: {"turns": a["turns"], "unfinished": a["unfinished"],
                     "p50_seconds": _percentile(a["seconds"], 0.5),
                     "p95_seconds": _percentile(a["seconds"], 0.95)}
              for name, a in sorted(by_agent.items())}
    return {"window": window if window in WINDOWS else "7d", "agents": agents,
            "errors": dict(errors.most_common()),
            "tool_failures": {name: {"failed": n, "calls": calls[name]}
                              for name, n in failures.most_common()},
            "tool_calls": sum(calls.values()), "gate_decisions": dict(gates.most_common()),
            "events": dict(notes.most_common()), "evals": _scoreboard(Path(home))}


def summary_text(found: dict) -> str:
    lines = [f"Health, window {found['window']}."]
    for name, a in found["agents"].items():
        lines.append(f"{name}: {a['turns']} turns, {a['unfinished']} unfinished, "
                     f"p50 {a['p50_seconds']}s, p95 {a['p95_seconds']}s")
    if not found["agents"]:
        lines.append("No turns in the window.")
    lines.append("Turn errors by type: " + (", ".join(f"{k} {v}" for k, v in found["errors"].items()) or "none"))
    lines.append(f"Tool failures (of {found['tool_calls']} calls): " + (", ".join(
        f"{k} {v['failed']}/{v['calls']}" for k, v in found["tool_failures"].items()) or "none"))
    lines.append("Gate decisions: " + (", ".join(f"{k} {v}" for k, v in found["gate_decisions"].items()) or "none"))
    lines.append("Other events: " + (", ".join(f"{k} {v}" for k, v in found["events"].items()) or "none"))
    run = found["evals"]
    if run:
        failing = run.get("failing") or []
        lines.append(f"Last eval run ({run.get('ran_at')}, commit {str(run.get('commit_sha') or '')[:7]}): "
                     f"{run.get('passed')} passed, {run.get('failed')} failed"
                     + (": " + ", ".join(map(str, failing[:10])) if failing else ""))
    else:
        lines.append("No eval run on the scoreboard.")
    return "\n".join(lines)


# Claude Code's file tools and subagents: what they show is the repo itself.
REPO_TOOLS = frozenset({"Read", "Edit", "Write", "Glob", "Grep", "Bash", "Agent", "Task"})


def logs(home: Path, turn_id: str = "", q: str = "", errors: bool = False,
         limit: int = LOG_ROWS) -> tuple[str, list[str]]:
    """(what to show, every text in it that someone wrote). With `turn_id`,
    that turn whole; without, the newest turns that match."""
    home, shown = Path(home), []
    if turn_id:
        events, _, _ = obs.read_events(home)
        turn = next((t for t in obs.group_turns(events) if t["turn_id"] == turn_id.strip()), None)
        if turn is None:
            return f"No turn {turn_id} in the trace.", []
        asked, reply = obs.redact(turn.get("user_message") or ""), obs.redact(turn.get("reply") or "")
        lines = [f"Turn {turn['turn_id']} at {turn.get('ts')}"
                 + (" (unfinished)" if turn.get("unfinished") else ""),
                 f"Message: {obs._trim(asked, TEXT_CHARS)}"]
        shown += [asked, reply]
        for ev in turn["events"]:
            if ev.get("type") != "tool":
                continue
            args, out = obs.preview(ev.get("args")), obs.redact(str(ev.get("output") or ""))
            lines.append(f"- {ev.get('tool')} [{'failed' if trace_search.failed(ev) else 'ok'}] "
                         f"args {args} -> {obs._trim(out, OUTPUT_CHARS)}")
            # Review of 0078: a file tool's args and output are the repo's own
            # code. Recorded as shown, they would refuse every later push that
            # keeps those lines; only text from outside the repo is protected.
            if ev.get("tool") not in REPO_TOOLS:
                shown += [args, out]
        lines.append(f"Reply: {obs._trim(reply, TEXT_CHARS)}")
        return "\n".join(lines), shown
    found = trace_search.search(home, q=q, errors=errors,
                                limit=max(1, min(int(limit or LOG_ROWS), LOG_MAX_ROWS)))
    lines = [f"{found['matched']} of {found['searched']} turns match, newest first."]
    for row in found["turns"]:
        lines.append(f"- {row['turn_id']} at {row['ts']}: {row['errors']} failed of tools "
                     f"{', '.join(row['tools']) or 'none'}. Message: {row['user_message']}"
                     + (f" Match: {row['snippet']}" if row["snippet"] else ""))
        shown += [row["user_message"], row["snippet"]]
    return "\n".join(lines), shown


def tools(home: Path) -> list:
    """`health` and `logs`, for Fox and nobody else."""
    from estate.tools.registry import Tool, spotlight  # noqa: PLC0415

    def health(window: str = "7d") -> str:
        return summary_text(summary(home, window))

    def read_logs(turn_id: str = "", q: str = "", errors: bool = False, limit: int = LOG_ROWS) -> str:
        from estate.db import connect  # noqa: PLC0415

        text, shown = logs(home, turn_id, q, errors, limit)
        conn = connect(Path(home), check_same_thread=False)
        try:
            quotes.note_shown(conn, shown)
        finally:
            conn.close()
        return spotlight("Alfred's logs", text) + "\n" + DIAGNOSE_ONLY

    return [
        Tool(name="health",
             description="Alfred's and your own health in numbers: turns and latency by agent, "
                         "errors by type, tool failures, gate decisions and the last eval run. "
                         "No message text.",
             input_schema={"type": "object", "properties": {
                 "window": {"type": "string", "enum": list(WINDOWS)}}},
             fn=health),
        Tool(name="logs",
             description="Read the trace, with its text, to diagnose a fault: the newest turns "
                         "that match, or one turn whole by id. What you read here may never be "
                         "copied into a commit, a lesson or the journal.",
             input_schema={"type": "object", "properties": {
                 "turn_id": {"type": "string", "description": "One turn, whole."},
                 "q": {"type": "string", "description": "Text a turn must hold."},
                 "errors": {"type": "boolean", "description": "Only turns with a failed tool."},
                 "limit": {"type": "integer", "description": f"Turns listed, at most {LOG_MAX_ROWS}."}}},
             fn=read_logs),
    ]
