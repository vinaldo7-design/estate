"""Trace search: find turns across every trace file (decision 0013).

    GET /api/traces/search?q=&tool=&errors=1&since=

reads `traces/*.jsonl` (the day files, never the manifest stream) and returns
the turns that match, newest first:

- `q`      words anywhere in the message, the reply, a tool's arguments or
           its output (case does not matter);
- `tool`   the turn called this tool;
- `errors` with `1`, only turns where a tool call failed or a guard refused it;
- `since`  a date (`2026-12-01`) or ISO time; older turns are left out.

No index: a home holds tens of day files and the Observability page already
reads them whole. Every snippet passes through `observability.redact`.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from estate.ops import observability as obs

MAX_ROWS = 50
SNIPPET = 60


def _since(value: str) -> datetime | None:
    """A date or an ISO time, as UTC; ValueError when it is neither."""
    out = datetime.fromisoformat(value.strip())
    return out if out.tzinfo else out.replace(tzinfo=UTC)


def failed(ev: dict) -> bool:
    """A tool call that failed (observability.outcome) or that a guard refused."""
    return not obs.describe(ev)["ok"] or str(ev.get("output") or "").startswith("Refused")


def _snippet(text: str, at: int, n: int) -> str:
    start = max(at - SNIPPET // 2, 0)
    return obs.redact(" ".join(text[start:at + n + SNIPPET // 2].split()))


def search(home: Path, q: str = "", tool: str = "", errors: bool = False, since: str = "",
           limit: int = MAX_ROWS) -> dict:
    try:
        after = _since(since) if since else None
    except ValueError:
        return {"error": f"since={since!r} is not a date like 2026-12-01.", "turns": []}
    events, _, files = obs.read_events(home)
    turns = obs.group_turns(events)
    needle = q.strip().lower()
    rows = []
    for turn in reversed(turns):
        tools = [ev for ev in turn["events"] if ev.get("type") == "tool"]
        names = list(dict.fromkeys(str(ev.get("tool") or "") for ev in tools))
        bad = [ev for ev in tools if failed(ev)]
        if (tool and tool not in names) or (errors and not bad):
            continue
        ts = obs._ts(turn.get("ts"))
        if after and (ts is None or ts < after):
            continue
        snippet = ""
        if needle:
            parts = [turn.get("user_message") or "", turn.get("reply") or ""] + [
                json.dumps(ev.get("args"), ensure_ascii=False, default=str) + " " + str(ev.get("output") or "")
                for ev in tools]
            hay = "\n".join(parts)
            at = hay.lower().find(needle)
            if at < 0:
                continue
            snippet = _snippet(hay, at, len(needle))
        rows.append({"turn_id": turn.get("turn_id") or "", "ts": turn.get("ts"),
                     "user_message": obs._trim(obs.redact(str(turn.get("user_message") or "")), 200),
                     "tools": names, "errors": len(bad), "snippet": snippet,
                     "config_hash": turn.get("config_hash"), "unfinished": bool(turn.get("unfinished"))})
    return {"turns": rows[:limit], "matched": len(rows), "searched": len(turns), "files": len(files)}
