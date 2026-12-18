"""Interchange: the harness as used (docs/interchange.md).

The architecture chart shows Alfred as designed. This module draws the map of
what Alfred did: every turn's path through the harness, read from the trace.

- A **station** is one harness component (the retrieval gate, a tool).
- A turn's **signature** is its route: triage, the gate's decision, the skills
  that loaded, the tools it used and why the loop ended.
- A **line** is a signature at least `LINE_MIN_TURNS` turns share.
- A **charter** is a line saved as a file: a name, the route and the tools it
  may use. Every turn is then checked against it. Nothing is blocked.

Three rules this module keeps:

1. **Derive, never instrument.** Everything here is computed at read time from
   events the trace already holds. No function adds a trace event or calls a
   model.
2. **Nothing is dropped.** Every event kind is in `EVENT_STATION`,
   `LLM_STATION` or `NO_STATION`. A kind in none of them becomes a station of
   its own, and so does a tool this module has never seen.
3. **One kind of write.** `charter_action` writes, renames or deletes a file
   under `<home>/charters/`, and only when the request says `confirm`.
"""

from __future__ import annotations

import json
import math
import os
import re
import statistics
from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path

from estate.ops import observability

WINDOWS = ("7d", "30d", "all")
LINE_MIN_TURNS = 3      # a route this many turns share is drawn as a line
MAX_LINES = 8           # the rest fold into one thin "other" line
CHARTER_MIN_TURNS = 5   # a line needs this many turns before it can be a charter
CHARTER_SCHEMA = 1

# ---------------------------------------------------------------------------
# Stations
# ---------------------------------------------------------------------------

# Who decides at a station, cheapest first. A station sits in its decider's
# fare zone, and its shape on the map says which one it is.
DECIDERS = ("code", "decision", "small", "main")
DECIDER_LABEL = {"code": "code", "decision": "decision model", "small": "small model",
                 "main": "main model"}

# The fixed stations, in the order the code reaches them. The tool stations
# sit between `model` and `trim`.
BEFORE_TOOLS = (
    ("gateway", "gateway", "code"),
    ("triage", "triage", "small"),
    ("quick_reply", "quick reply", "small"),
    ("retrieval_gate", "retrieval gate", "small"),
    ("memory_search", "memory search", "code"),
    ("slot_gate", "slot gate", "decision"),
    ("skill_matcher", "skill matcher", "code"),
    ("prompt_assembly", "prompt assembly", "code"),
    ("model", "model", "main"),
)
AFTER_TOOLS = (
    ("trim", "trim", "code"),
    ("step_limit", "step limit", "code"),
    ("reply", "reply", "code"),
    ("report", "report", "small"),
    ("consolidation", "consolidation", "small"),
)

# A station that is switched off names the flag that turns it on.
STATION_FLAG = {"triage": "ESTATE_GRAPH_WORKFLOWS", "quick_reply": "ESTATE_GRAPH_WORKFLOWS",
                "slot_gate": "ESTATE_SLOT_GATE", "report": "shared_memory",
                "trim": "ESTATE_CONTEXT_MANIFEST"}
FLAG_TEXT = {"ESTATE_GRAPH_WORKFLOWS": "ESTATE_GRAPH_WORKFLOWS=1",
             "ESTATE_SLOT_GATE": "ESTATE_SLOT_GATE=jev and TYPESAFE_API_KEY",
             "ESTATE_EXPERIMENTAL": "ESTATE_EXPERIMENTAL=1", "ESTATE_APPLE_TOOLS": "ESTATE_APPLE_TOOLS=1",
             "ESTATE_GH_TOOL": "ESTATE_GH_TOOL=1", "shared_memory": "estate connect shared-memory",
             "ESTATE_CONTEXT_MANIFEST": "ESTATE_CONTEXT_MANIFEST=1"}

# Every tool `build_registry` can register, in its order, with the flag that
# registers it ("" for always). test_interchange.py pins this to the registry.
TOOLS = (
    ("create_event", ""), ("list_events", ""), ("save_note", ""), ("send_message", ""),
    ("search_web", ""), ("get_weather", ""), ("read_page", ""), ("switch_route", ""), ("choose_model", ""), ("read_result", ""), ("own_work", ""), ("pass_to_fox", ""), ("forward", ""), ("builds", ""), ("oracle_brief", ""), ("ask_oracle", ""), ("oracle_results", ""), ("gordon_verdicts", ""), ("estate_log", ""), ("disk_report", ""), ("move_to_trash", ""), ("manage_memory", ""), ("search_memory", ""), ("update_soul", ""), ("create_skill", ""), ("edit_skill", ""),
    ("run_command", "ESTATE_EXPERIMENTAL"),
    ("browse_web", "ESTATE_EXPERIMENTAL"), ("schedule_task", "ESTATE_EXPERIMENTAL"),
    ("read_apple_calendar", "ESTATE_APPLE_TOOLS"), ("read_apple_mail", "ESTATE_APPLE_TOOLS"),
    ("create_reminder", "ESTATE_APPLE_TOOLS"), ("create_note", "ESTATE_APPLE_TOOLS"),
    ("github_read", "ESTATE_GH_TOOL"),
    # registered while Gmail, iMessage or WhatsApp cannot run here (decision 0172)
    ("gmail_setup", ""), ("imessage_setup", ""), ("whatsapp_setup", ""),
)
# Registered but not wired in: each returns one "coming soon" sentence
# (estate/tools/experimental.py PLANNED).
STUBS = ("browse_web", "schedule_task")

# Which station an event is evidence of. `llm` and `tool` are handled apart.
EVENT_STATION = {"turn_start": "gateway", "triage": "triage", "gate": "retrieval_gate",
                 "gate_retrieved": "memory_search", "slot": "slot_gate",
                 "skill_match": "skill_matcher", "report": "report",
                 "consolidation": "consolidation", "turn_end": "reply"}
# Which station a model call is evidence of, by the call's `kind`.
LLM_STATION = {"loop": "model", "final": "step_limit", "gate": "retrieval_gate",
               "triage": "triage", "quick": "quick_reply", "report": "report",
               "consolidation": "consolidation"}
# Kinds that are deliberately no station, with the reason.
NO_STATION = {
    "receipt": "the turn's cost summary; it feeds the fares",
    "correction": "a claim the reply made with no write behind it (decision 0021's skill usage log)",
    "gate_shadow": "a search the model never saw",
    "memory_query": "one store's search by hit id (decision 0013); the gate's yes is the station",
    "memory_injected": "the hit ids that entered the prompt (decision 0013), for tracing a bad answer",
    "search_route": "which backend answered, inside search_web",
    "subagent": "a sub-agent's progress, in traces from before decision 0072",
    "subagent_llm": "a subagent's model call: its tokens go to usage.jsonl only (decision 0080)",
    "graph_start": "graph bookkeeping", "node_start": "graph bookkeeping",
    "node_end": "graph bookkeeping", "route": "graph bookkeeping",
    "graph_end": "graph bookkeeping",
    "score": "a judge's verdict, written after the turn",
    "config": "a provider switch, between turns",
    "wake_scan": "a voice wake-word near miss, between turns",
    "text": "a streamed token, never written to the trace",
    "step": "a tool starting on the plan, for the live chat; never written to the trace",
    "compact": "Claude Code summarised a long build turn to clear its desk (decision 0121)",
    "tool_search": "the model loading a deferred tool's definition on the plan (tools on demand)",
    "stopped": "the person pressed Stop; the turn ends at the next event",
    "charter_block": "a tool call an enforced charter refused; the tool event shows the attempt",
    "approval_queued": "a write held for the owner's verdict (decision 0005); the tool event shows the attempt",
    "loop_guard": "an identical tool call warned or refused (decision 0010); the tool event shows it",
    "secret_block": "a tool call carrying a key, refused (decision 0010); the tool event shows the attempt",
    "taint": "the turn read untrusted text (decision 0015); the read's tool event is the station",
    "retry": "an overloaded model call tried again (decision 0016); the llm event is the station",
    "fallback": "one model call sent a size down (decision 0016); the llm event is the station",
    "channel": "the gateway a turn came through and its trust (decision 0017); a tag, not a step",
    "tool_start": "a tool about to run (decision 0017); its tool event is the station",
    "budget": "the turn reached its token or time budget (decision 0016); the reply says so",
}

# ---------------------------------------------------------------------------
# Legs: what a station can touch. A line or charter that touches all three is
# flagged. Vinay confirmed this table on 2026-11-12.
# ---------------------------------------------------------------------------

PRIVATE, UNTRUSTED, OUTBOUND = "private_data", "untrusted_content", "outbound_channel"
LEGS = (PRIVATE, UNTRUSTED, OUTBOUND)
LEG_LABEL = {PRIVATE: "private data", UNTRUSTED: "untrusted content", OUTBOUND: "outbound channel"}

# tool -> ((leg, condition), ...). A condition is a key of `flags`; None means
# always. Outbound means the tool can put model-chosen text where someone
# other than Vinay can read it, or send it to a third-party service.
TOOL_LEGS = {
    "create_event": ((OUTBOUND, "ESTATE_GOOGLE_CALENDAR"),),
    "list_events": ((PRIVATE, None), (UNTRUSTED, "google_connected")),
    "save_note": ((OUTBOUND, "shared_memory"),),
    "send_message": (),      # writes a file in the outbox; nothing is sent
    "search_web": ((UNTRUSTED, None), (OUTBOUND, None)),
    # sends a place name or rounded coordinates to Open-Meteo; returns its place name
    "get_weather": ((UNTRUSTED, None), (OUTBOUND, None)),
    # opens an address on the web and returns the page's text
    "read_page": ((UNTRUSTED, None), (OUTBOUND, None)),
    "manage_memory": ((PRIVATE, None), (OUTBOUND, "hosted_store")),
    "search_memory": ((PRIVATE, None), (OUTBOUND, "hosted_store")),
    "update_soul": (), "create_skill": (), "edit_skill": (),
    "own_work": (),          # Alfred's own journal and decisions (decision 0027)
    # Decision 0078: the owner's own words go to Fox's job board on this Mac,
    # and a brief or a report holds them when it comes back
    # comes back. A report may quote what Fox read in the logs, so it is untrusted.
    "pass_to_fox": ((PRIVATE, None),),
    "forward": ((PRIVATE, None), (UNTRUSTED, None)), "builds": ((PRIVATE, None), (UNTRUSTED, None)),
    # Decision 0105: Donna's brief and reports are read from the web, so
    # untrusted; a request is text she may search for, after her privacy check
    "oracle_brief": ((UNTRUSTED, None),), "oracle_results": ((UNTRUSTED, None),),
    "ask_oracle": ((OUTBOUND, None),),
    # Decision 0120: a verdict may quote a diff, a log or a page, and his own day
    "gordon_verdicts": ((PRIVATE, None), (UNTRUSTED, None)),
    # Decision 0215: rows may come from private sources and hold other agents'
    # words (Donna's from the web); an append stays in state.db on this Mac
    "estate_log": ((PRIVATE, None), (UNTRUSTED, None)),
    # sizes and names of the owner's files (decision 0064); the move stays on the Mac
    "disk_report": ((PRIVATE, None), (UNTRUSTED, None)),
    "move_to_trash": (),
    "switch_route": (),      # writes ESTATE_PROVIDER to the local .env
    "choose_model": (),      # reads a model list, writes ESTATE_MODEL to the local .env
    # pages through a long result another tool returned this turn (decision 0010)
    "read_result": ((PRIVATE, None), (UNTRUSTED, None)),
    # run_command runs in a container with no network and only its own folder
    # mounted (estate/tools/sandbox.py). With ESTATE_SANDBOX_NETWORK=1 it can
    # fetch from the web and send to it.
    "run_command": ((UNTRUSTED, "ESTATE_SANDBOX_NETWORK"), (OUTBOUND, "ESTATE_SANDBOX_NETWORK")),
    "browse_web": (), "schedule_task": (),
    "read_apple_calendar": ((PRIVATE, None), (UNTRUSTED, None)),
    "read_apple_mail": ((PRIVATE, None), (UNTRUSTED, None)),
    "create_reminder": (), "create_note": (),
    "github_read": ((PRIVATE, None), (UNTRUSTED, None)),
    "shared_memory_memory_remember": ((OUTBOUND, None),),
    # fixed text naming the owner's setup step (decision 0172)
    "gmail_setup": (), "imessage_setup": (), "whatsapp_setup": (),
}
PREFIX_LEGS = (("shared_memory_", ((PRIVATE, None), (UNTRUSTED, None))),
               ("treg_", ((UNTRUSTED, None), (OUTBOUND, None))))
STATION_LEGS = {"memory_search": ((PRIVATE, None),), "report": ((OUTBOUND, None),),
                "consolidation": ((OUTBOUND, "shared_memory"),)}


def _legs(rows, flags: dict) -> list[str]:
    return [leg for leg in LEGS if any(r[0] == leg and (r[1] is None or flags.get(r[1])) for r in rows)]


def tool_legs(name: str, flags: dict) -> list[str] | None:
    """The legs one tool touches, or None for a tool the table does not know.
    None is shown as "legs unknown"; it is never read as "no legs"."""
    if name in TOOL_LEGS:
        return _legs(TOOL_LEGS[name], flags)
    for prefix, rows in PREFIX_LEGS:
        if name.startswith(prefix):
            return _legs(rows, flags)
    return None


def flags_from(settings) -> dict:
    """The switches the map reads, from the running settings. It reads the
    environment the way the harness does and writes nothing."""
    from estate.memory import slot_gate  # noqa: PLC0415 -- its own flag reader

    home = Path(settings.home)
    return {
        "ESTATE_GRAPH_WORKFLOWS": bool(settings.graph_workflows),
        "ESTATE_SLOT_GATE": slot_gate.enabled(),
        "ESTATE_EXPERIMENTAL": bool(settings.experimental),
        "ESTATE_APPLE_TOOLS": bool(settings.apple_tools),
        "ESTATE_GH_TOOL": bool(getattr(settings, "gh_tool", False)),
        "ESTATE_GOOGLE_CALENDAR": bool(settings.google_calendar),
        "ESTATE_CONTEXT_MANIFEST": bool(settings.context_manifest),
        "ESTATE_SANDBOX_NETWORK": os.getenv("ESTATE_SANDBOX_NETWORK", "").strip().lower() in ("1", "true", "yes", "on"),
        "google_connected": (home / "google-token.json").exists(),
        "shared_memory": "shared_memory" in _mcp_names(home),
        # Facts are always local (decision 0052); episodes can live in Notion.
        "hosted_store": settings.episodic_store != "sqlite",
    }


def _mcp_names(home: Path) -> list[str]:
    """The server names in mcp.json, in the file's order."""
    try:
        data = json.loads((Path(home) / "mcp.json").read_text(encoding="utf-8"))
        names = [s.get("name") for s in data.get("servers", []) if isinstance(s, dict)]
    except (OSError, ValueError, AttributeError):
        return []
    out: list[str] = []
    for name in names:
        if isinstance(name, str) and name and name not in out:
            out.append(name)
    return out


def tool_station(name: str, source: str | None) -> str:
    """One station per local tool, one per MCP server (`mcp:<server>`)."""
    if not source or source == "local":
        return name
    return source if source.startswith("mcp:") else f"mcp:{source}"


# ---------------------------------------------------------------------------
# One turn
# ---------------------------------------------------------------------------


def signature_key(parts: dict) -> str:
    """The route as one string. A `full` triage verdict means the normal loop
    ran, so it is left out; `quick` stays. `parts` keeps the raw triage route,
    so a stricter rule can be recomputed from the API answer."""
    return " | ".join([
        "quick" if parts.get("triage") == "quick" else "-",
        parts.get("gate") or "-",
        ",".join(parts.get("skills") or []) or "-",
        ">".join(parts.get("tools") or []) or "-",
        parts.get("exit") or "unknown",
    ])


def turn_head(parts: dict) -> dict:
    """What a trace knows about a turn before any tool runs. The audit binds a
    turn to a charter by this, because nothing declares a turn's purpose."""
    return {"triage": "quick" if parts.get("triage") == "quick" else None,
            "gate": parts.get("gate"), "skills": list(parts.get("skills") or [])}


def derive(turn: dict, servers=(), trims=frozenset(), provider: str = "", model: str = "") -> dict:
    """One turn's path: the stations it reached in order, its signature and its
    fare. `turn` is one of `observability.group_turns`'s dicts."""
    built = observability.build_turn(turn, servers, provider, model)
    order: list[str] = []
    steps: dict[str, dict] = {}
    tools: list[str] = []
    tool_at: dict[str, str] = {}
    no_station: Counter = Counter()
    unknown: Counter = Counter()
    anomalies: list[str] = []
    state = {"triage": None, "gate": None, "skills": [], "loop": False, "gates": 0, "placed": 0,
             "shadow": None}
    blocked: list[str] = []

    def visit(station: str, ms=None, ok: bool = True, timed: bool = False) -> None:
        if station not in order:
            order.append(station)
        step = steps.setdefault(station, {"calls": 0, "ms": [], "fail": 0})
        if timed:
            step["calls"] += 1
            if isinstance(ms, int) and ms >= 0:
                step["ms"].append(ms)
        if not ok:
            step["fail"] += 1

    visit("gateway")
    previous = observability._ts(turn.get("ts"))
    for ev in turn["events"]:
        kind = ev.get("type")
        at = observability._ts(ev.get("ts"))
        span = int((at - previous).total_seconds() * 1000) if at and previous else None
        previous = at or previous
        if kind == "llm":
            call = ev.get("kind") or "loop"
            if call in ("loop", "final") and not state["loop"]:
                state["loop"] = True
                visit("prompt_assembly")
            if call not in LLM_STATION:   # a model call this module has no station for
                unknown[f"llm:{call}"] += 1
                visit(f"call:{call}", ms=span, timed=True)
                continue
            visit(LLM_STATION[call], ms=span, timed=True)
        elif kind == "tool":
            info = observability.describe(ev, servers)
            name = ev.get("tool") if isinstance(ev.get("tool"), str) and ev.get("tool") else "?"
            station = tool_station(name, info.get("source"))
            ms = ev.get("duration_ms") if isinstance(ev.get("duration_ms"), int) else span
            visit(station, ms=ms, ok=bool(info.get("ok")), timed=True)
            if name not in tools:
                tools.append(name)
                tool_at[name] = station
        elif kind == "gate":
            state["gate"] = ev.get("decision") if isinstance(ev.get("decision"), str) else None
            state["gates"] += 1
            visit("retrieval_gate")
            if state["gate"] == "retrieve":
                visit("memory_search")   # the search runs on every retrieve
        elif kind == "triage":
            state["triage"] = ev.get("route") if isinstance(ev.get("route"), str) else None
            visit("triage")
        elif kind == "skill_match":
            state["skills"] = sorted(str(s.get("name")) for s in ev.get("skills") or []
                                     if isinstance(s, dict) and s.get("loaded") and s.get("name"))
            visit("skill_matcher")
        elif kind in EVENT_STATION:
            visit(EVENT_STATION[kind])
        elif kind == "graph_start" and ev.get("workflow") not in (None, "", "triage"):
            unknown[f"graph:{ev.get('workflow')}"] += 1
            visit(f"graph:{ev.get('workflow')}")
            continue
        elif kind == "graph_end" and ev.get("error"):
            visit("triage", ok=False)
            anomalies.append("the triage graph failed and the plain loop answered")
            no_station[kind] += 1
            continue
        elif kind in NO_STATION:
            if kind == "charter_block" and isinstance(ev.get("tool"), str) and ev["tool"] not in blocked:
                blocked.append(ev["tool"])
            elif kind == "gate_shadow" and ev.get("ran"):
                # what a retrieve would have put in the prompt: the ghost line's evidence
                state["shadow"] = len(ev.get("facts") or []) + len(ev.get("episodes") or [])
            no_station[kind] += 1
            continue
        else:
            unknown[str(kind)] += 1
            visit(f"event:{kind}")
            continue
        state["placed"] += 1
    exit_reason = built["exit"]["reason"]
    if (turn.get("turn_id") or "") in trims:
        visit("trim")
    if exit_reason.startswith("max_iterations"):
        visit("step_limit")
    if not turn.get("unfinished"):
        visit("reply")
    if state["gates"] > 1:
        anomalies.append("the loop ran twice in this turn")
    tool_stations: list[str] = []
    for name in tools:
        if tool_at[name] not in tool_stations:
            tool_stations.append(tool_at[name])
    parts = {"triage": state["triage"], "gate": state["gate"], "skills": state["skills"],
             "tools": tool_stations, "exit": exit_reason}
    return {
        "turn_id": turn.get("turn_id") or "", "ts": turn.get("ts"),
        "message": observability._trim(str(turn.get("user_message") or ""), 160),
        "order": order, "tools": tools, "tool_at": tool_at, "blocked": blocked,
        "shadow_hits": state["shadow"],
        "signature": {**parts, "key": signature_key(parts)},
        "exit": exit_reason, "unfinished": bool(turn.get("unfinished")),
        "usd": built["usd"], "latency_ms": built["latency_ms"],
        "tokens_in": built["tokens_in"], "tokens_out": built["tokens_out"],
        "anomalies": anomalies,
        "_steps": steps, "_no_station": no_station, "_unknown": unknown,
        "_events": len(turn["events"]) + 1 + (0 if turn.get("unfinished") else 1),
        "_placed": state["placed"] + 1 + (0 if turn.get("unfinished") else 1),
    }


# ---------------------------------------------------------------------------
# The station list: fixed, then tools, then whatever the traces add
# ---------------------------------------------------------------------------


def _first_seen(turns: list[dict]) -> list[str]:
    """Every station any turn reached, in the order the traces first show it."""
    seen: list[str] = []
    for turn in sorted(turns, key=lambda t: str(t.get("ts") or "")):
        for station in turn["order"]:
            if station not in seen:
                seen.append(station)
    return seen


def station_list(all_turns: list[dict], mcp: list[str]) -> list[dict]:
    """Every station, in map order. A station's place comes from this order
    and never from traffic: the fixed stations, the registry's tools, the
    mcp.json servers, then what the traces add in the order it first appeared.
    More traffic can only append."""
    fixed = {s[0] for s in BEFORE_TOOLS + AFTER_TOOLS}
    out = [{"id": sid, "label": label, "kind": "spine", "decider": who, "part": "before"}
           for sid, label, who in BEFORE_TOOLS]
    tool_ids = [name for name, _ in TOOLS] + [f"mcp:{name}" for name in mcp]
    extra_tools, extra_other = [], []
    seen: dict[str, int] = {}     # when the traces first showed each added station
    for rank, station in enumerate(_first_seen(all_turns)):
        if station in fixed or station in tool_ids:
            continue
        seen[station] = rank
        is_other = station.startswith(("call:", "event:", "graph:"))
        (extra_other if is_other else extra_tools).append(station)
    known = dict(TOOLS)
    for station in tool_ids + extra_tools:
        out.append({"id": station, "label": station, "kind": "tool", "decider": "code",
                    "part": "tools", "flag": known.get(station) or None,
                    "census": station in tool_ids, "seen": seen.get(station)})
    out += [{"id": sid, "label": label, "kind": "spine", "decider": who, "part": "after"}
            for sid, label, who in AFTER_TOOLS]
    for station in extra_other:
        out.append({"id": station, "label": station, "kind": "dynamic", "decider": "code",
                    "part": "after", "census": False, "seen": seen.get(station)})
    return out


# ---------------------------------------------------------------------------
# Lines
# ---------------------------------------------------------------------------


def _letter(index: int) -> str:
    """A, B, ..., Z, AA, AB, ..."""
    out = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        out = chr(65 + rem) + out
    return out


def line_letters(all_turns: list[dict]) -> dict[str, str]:
    """A letter per route, in the order routes first reached LINE_MIN_TURNS
    turns over the whole trace, so a route keeps its letter in every window."""
    counts: Counter = Counter()
    reached: list[str] = []
    for turn in sorted(all_turns, key=lambda t: str(t.get("ts") or "")):
        key = turn["signature"]["key"]
        counts[key] += 1
        if counts[key] == LINE_MIN_TURNS:
            reached.append(key)
    return {key: _letter(i) for i, key in enumerate(reached)}


def _median(values) -> float | None:
    values = [v for v in values if isinstance(v, int | float) and not isinstance(v, bool)]
    return statistics.median(values) if values else None


def _group(turns: list[dict], stations: list[dict], flags: dict) -> dict:
    """What a set of turns shares: where they stop, what they cost, what they
    touch. Used for a line and for "other"."""
    n = len(turns)
    reached: Counter = Counter()
    for turn in turns:
        reached.update(turn["order"])
    tool_ids = {s["id"] for s in stations if s["kind"] == "tool"}
    # a line stops where at least half of its turns did
    stops = [s["id"] for s in stations if reached[s["id"]] * 2 >= n and reached[s["id"]]]
    tools: list[str] = []
    for turn in turns:
        for name in turn["tools"]:
            if name not in tools:
                tools.append(name)
    legs, unknown = set(), []
    for name in tools:
        found = tool_legs(name, flags)
        if found is None:
            unknown.append(name)
        else:
            legs.update(found)
    for station in stops:
        legs.update(_legs(STATION_LEGS.get(station, ()), flags))
    exits = Counter(t["exit"] for t in turns)
    latency = _median(t["latency_ms"] for t in turns)
    return {
        "turns": n, "turn_ids": [t["turn_id"] for t in sorted(turns, key=lambda t: str(t["ts"] or ""),
                                                             reverse=True)],
        "stops": stops, "stop_turns": {s: reached[s] for s in stops},
        "tool_stops": [s for s in stops if s in tool_ids],
        "tools": tools,
        "fare": {"usd": _median(t["usd"] for t in turns),
                 "seconds": round(latency / 1000, 1) if latency is not None else None,
                 "tokens_in": _median(t["tokens_in"] for t in turns),
                 "tokens_out": _median(t["tokens_out"] for t in turns),
                 "exits": dict(exits)},
        "legs": [leg for leg in LEGS if leg in legs], "legs_unknown": unknown,
        "three_legs": all(leg in legs for leg in LEGS),
    }


def build_lines(turns: list[dict], stations: list[dict], letters: dict[str, str],
                flags: dict) -> tuple[list[dict], dict, list[dict]]:
    """(lines, other, routes) for the turns of one window. A route with
    LINE_MIN_TURNS turns is a line; the MAX_LINES busiest are drawn, and every
    other turn is in `other`. `routes` lists every route, drawn or not."""
    groups: dict[str, list[dict]] = {}
    for turn in turns:
        groups.setdefault(turn["signature"]["key"], []).append(turn)

    def first(key: str) -> str:
        return min(str(t["ts"] or "") for t in groups[key])

    ranked = sorted(groups, key=lambda k: (-len(groups[k]), first(k), k))
    drawn = [k for k in ranked if len(groups[k]) >= LINE_MIN_TURNS][:MAX_LINES]
    top = max((len(groups[k]) for k in drawn), default=0)
    lines = []
    for slot, key in enumerate(drawn):
        members = groups[key]
        parts = {k: v for k, v in members[0]["signature"].items() if k != "key"}
        lines.append({"id": letters.get(key) or _letter(slot), "letter": letters.get(key) or _letter(slot),
                      "key": key, "signature": {**parts, "triage": turn_head(parts)["triage"]},
                      "colour": slot + 1, "weight": round(1.6 + 1.9 * len(members) / top, 2),
                      "charter_ready": len(members) >= CHARTER_MIN_TURNS,
                      **_group(members, stations, flags)})
    rest = [t for key in ranked if key not in drawn for t in groups[key]]
    other = {"id": "other", "letter": "", "key": "other", "colour": 9, "weight": 1.4,
             "charter_ready": False, **_group(rest, stations, flags)} if rest else None
    if other:
        other["three_legs"] = False   # "other" is many routes; a leg flag is a claim about one
    routes = [{"key": key, "turns": len(groups[key]), "line": letters.get(key) if key in drawn else None,
               "drawn": key in drawn, "turn_ids": [t["turn_id"] for t in groups[key]],
               "charter_ready": len(groups[key]) >= CHARTER_MIN_TURNS} for key in ranked]
    return lines, other, routes


# ---------------------------------------------------------------------------
# Layout. Station places are a function of the station list alone. Lines are
# polylines of horizontal, vertical and 45-degree segments, each in its own
# lane, so lines that share track run parallel.
# ---------------------------------------------------------------------------

LANDSCAPE = {"pitch": 50, "x0": 46, "head": 144, "band": 58, "lane": 5, "corner": 13,
             "row": 24, "ladder": 130, "tools_top": 46, "platform": 40, "min_width": 760}
PORTRAIT = {"pitch": 42, "y0": 44, "col": 50, "x0": 36, "lane": 4, "corner": 10,
            "label_x": 226, "width": 340}


def _clean(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Drop repeated points and the middle point of a straight run."""
    out: list[tuple[float, float]] = []
    for p in points:
        if out and abs(p[0] - out[-1][0]) < 1e-6 and abs(p[1] - out[-1][1]) < 1e-6:
            continue
        if len(out) >= 2:
            (ax, ay), (bx, by) = out[-2], out[-1]
            if abs((bx - ax) * (p[1] - by) - (by - ay) * (p[0] - bx)) < 1e-6:
                out[-1] = p
                continue
        out.append(p)
    return out


def _offset(points: list[tuple[float, float]], d: float) -> list[tuple[float, float]]:
    """The polyline moved `d` to its left, corners joined where the moved
    segments meet. Every segment keeps its direction, so angles are kept."""
    points = _clean(points)
    if len(points) < 2 or abs(d) < 1e-9:
        return points
    segs = []
    for (x1, y1), (x2, y2) in pairwise(points):
        length = math.hypot(x2 - x1, y2 - y1)
        nx, ny = (y2 - y1) / length, -(x2 - x1) / length
        segs.append(((x1 + nx * d, y1 + ny * d), (x2 + nx * d, y2 + ny * d)))
    out = [segs[0][0]]
    for (a1, a2), (b1, b2) in pairwise(segs):
        r = (a2[0] - a1[0], a2[1] - a1[1])
        s = (b2[0] - b1[0], b2[1] - b1[1])
        cross = r[0] * s[1] - r[1] * s[0]
        if abs(cross) < 1e-9:
            out.append(a2)
            continue
        t = ((b1[0] - a1[0]) * s[1] - (b1[1] - a1[1]) * s[0]) / cross
        out.append((a1[0] + r[0] * t, a1[1] + r[1] * t))
    out.append(segs[-1][1])
    return out


def _round(points) -> list[list[float]]:
    return [[round(x, 1), round(y, 1)] for x, y in points]


def _snap(point: tuple[float, float], path: list[tuple[float, float]]) -> list[float]:
    """The point of `path` nearest to `point`. A stop mark is placed with it,
    so the mark sits on its own line where a corner shortens the lane."""
    best, best_d = point, math.inf
    for (ax, ay), (bx, by) in pairwise(path):
        length2 = (bx - ax) ** 2 + (by - ay) ** 2
        t = 0.0 if not length2 else max(0.0, min(1.0, ((point[0] - ax) * (bx - ax)
                                                         + (point[1] - ay) * (by - ay)) / length2))
        x, y = ax + t * (bx - ax), ay + t * (by - ay)
        d = math.hypot(point[0] - x, point[1] - y)
        if d < best_d:
            best, best_d = (x, y), d
    return [round(best[0], 1), round(best[1], 1)]


def _lanes(lines: list[dict], rows: dict[str, int], pitch: float) -> dict[str, float]:
    """One lane per line for the whole map. A line with deeper tools gets a
    lane further out, and lines with no tool sit innermost, so no line
    crosses another where the tools branch off."""
    def depth(line: dict) -> int:
        return max((rows[s] for s in line.get("tool_stops", []) if s in rows), default=-1)

    ordered = sorted(lines, key=lambda ln: (0 if depth(ln) >= 0 else 1, -depth(ln),
                                            -ln["turns"], ln["key"]))
    n = len(ordered)
    return {ln["id"]: (i - (n - 1) / 2) * pitch for i, ln in enumerate(ordered)}


def _hop_east(a, b, corner: float, half: float) -> list[tuple[float, float]]:
    """From a to b heading east: flat, a 45-degree corner, a vertical, a
    45-degree corner, flat."""
    (x1, y1), (_, y2) = a, b
    if abs(y1 - y2) < 1e-6:
        return [b]
    s = 1 if y2 > y1 else -1
    xm = x1 + half
    return [(xm - corner, y1), (xm, y1 + s * corner), (xm, y2 - s * corner), (xm + corner, y2), b]


def _hop_south(a, b, corner: float, half: float) -> list[tuple[float, float]]:
    """The same hop heading south, for the portrait layout."""
    (x1, y1), (x2, _) = a, b
    if abs(x1 - x2) < 1e-6:
        return [b]
    s = 1 if x2 > x1 else -1
    ym = y1 + half
    return [(x1, ym - corner), (x1 + s * corner, ym), (x2 - s * corner, ym), (x2, ym + corner), b]


def _last_stop(line: dict, index: dict[str, int]) -> int:
    return max((index[s] for s in line["stops"] if s in index), default=0)


def layout_landscape(stations: list[dict], lines: list[dict]) -> dict:
    """The wide map: the fixed stations run left to right through four fare
    zones, and the tools hang below the model as a ladder. A line that uses
    tools goes down to its deepest one, across and back up."""
    k = LANDSCAPE
    pitch, corner, band = k["pitch"], k["corner"], k["band"]
    zone_y = {who: k["head"] + 30 + (len(DECIDERS) - 1 - i) * band for i, who in enumerate(DECIDERS)}
    code_y, main_y = zone_y["code"], zone_y["main"]
    before = [s for s in stations if s["part"] == "before"]
    tools = [s for s in stations if s["part"] == "tools"]
    after = [s for s in stations if s["part"] == "after"]
    pos: dict[str, tuple[float, float]] = {}
    for i, s in enumerate(before):
        pos[s["id"]] = (k["x0"] + i * pitch, zone_y[s["decider"]])
    model_x = pos[before[-1]["id"]][0]
    drop_x = model_x + pitch / 2
    down_x = model_x + 80
    up_x = down_x + k["ladder"]
    # A tool's mark stands on a platform beside the riser, not on it, so a
    # line going down to a deeper tool never runs through a tool it skips.
    platform_x = down_x - k["platform"]
    rows: dict[str, int] = {}
    for r, s in enumerate(tools):
        rows[s["id"]] = r
        pos[s["id"]] = (platform_x, code_y + k["tools_top"] + r * k["row"])
    for j, s in enumerate(after):
        pos[s["id"]] = (up_x + 44 + j * pitch, zone_y[s["decider"]])
    index = {s["id"]: i for i, s in enumerate(stations)}
    model_i = index[before[-1]["id"]]
    width = max(x for x, _ in pos.values()) + 136   # room for the last rotated name
    # room under the last tool row for the rung of a line that turns there
    height = max(max(y for _, y in pos.values()) + 48, code_y + 60)
    lanes = _lanes(lines, rows, k["lane"])

    def centre(line: dict) -> list[tuple[float, float]]:
        last = _last_stop(line, index)
        pts = [pos[before[0]["id"]]]
        for s in before[1:]:
            if index[s["id"]] > last:
                break
            pts += _hop_east(pts[-1], pos[s["id"]], corner, pitch / 2)
        if last <= model_i:
            return pts
        deep = max((pos[s][1] for s in line["tool_stops"] if s in rows), default=None)
        beyond = [s for s in after if index[s["id"]] <= last]
        pts += [(drop_x - corner, main_y), (drop_x, main_y + corner),
                (drop_x, code_y - corner), (drop_x + corner, code_y)]
        if deep is not None:
            pts += [(down_x - corner, code_y), (down_x, code_y + corner)]
            if not beyond:
                return pts + [(down_x, deep)]
            # the riser runs past the deepest tool's platform and turns under
            # it, so the rung sits one corner below that row
            pts += [(down_x, deep), (down_x + corner, deep + corner), (up_x - corner, deep + corner),
                    (up_x, deep), (up_x, code_y + corner), (up_x + corner, code_y)]
        for s in beyond:
            pts += _hop_east(pts[-1], pos[s["id"]], corner, pitch / 2)
        return pts

    drawn = []
    for line in lines:
        d = lanes[line["id"]]
        path = _offset(centre(line), d)
        # a stop mark sits on the line: on the riser for a tool, on the flat run otherwise
        dots = {s: _snap((down_x + d, pos[s][1]) if s in rows else (pos[s][0], pos[s][1] - d), path)
                for s in line["stops"] if s in pos}
        drawn.append({"id": line["id"], "lane": d, "path": _round(path), "dots": dots})
    rail_a = [pos[before[0]["id"]]]
    for s in before[1:]:
        rail_a += _hop_east(rail_a[-1], pos[s["id"]], corner, pitch / 2)
    rail_a += [(drop_x - corner, main_y), (drop_x, main_y + corner), (drop_x, code_y - corner),
               (drop_x + corner, code_y), (down_x - corner, code_y), (down_x, code_y + corner)]
    if tools:
        rail_a.append((down_x, pos[tools[-1]["id"]][1]))
    rail_b = [(down_x - corner, code_y)]
    for s in after:
        rail_b += _hop_east(rail_b[-1], pos[s["id"]], corner, pitch / 2)
    labels = {}
    for s in stations:
        x, y = pos[s["id"]]
        if s["part"] == "tools":
            labels[s["id"]] = {"x": round(platform_x - 15, 1), "y": round(y, 1), "angle": 0, "anchor": "end"}
        else:
            labels[s["id"]] = {"x": round(x + 4, 1), "y": k["head"] - 10, "angle": -45,
                               "anchor": "start", "leader": [[x, k["head"] - 4], [x, y]]}
    zones = []
    for i, who in enumerate(DECIDERS):
        top = zone_y[who] - band / 2
        zones.append({"id": who, "label": DECIDER_LABEL[who], "zone": i + 1, "x": 0, "y": round(top, 1),
                      "w": round(width, 1),
                      "h": round(height - top if who == "code" else band, 1)})
    return {"orientation": "landscape", "width": round(width, 1), "height": round(height, 1),
            "stations": {sid: [round(x, 1), round(y, 1)] for sid, (x, y) in pos.items()},
            "labels": labels, "zones": zones, "lines": drawn,
            "rails": {"a": _round(_clean(rail_a)), "b": _round(_clean(rail_b)),
                      "junction": [down_x - corner, code_y],
                      "on_b": [s["id"] for s in after]}}


def layout_portrait(stations: list[dict], lines: list[dict]) -> dict:
    """The narrow map: every station on its own row, top to bottom, with the
    fare zones as columns and the names in a column on the right.

    The fixed stations and the census tools keep their rows whatever the
    traces add. A station the traces add takes the next row below them all,
    in the order it first appeared, so it never pushes `trim` or `reply` down."""
    k = PORTRAIT
    pitch, corner = k["pitch"], k["corner"]
    stations = ([s for s in stations if s.get("census", True)]
                + sorted((s for s in stations if not s.get("census", True)),
                         key=lambda s: s.get("seen") or 0))
    zone_x = {who: k["x0"] + i * k["col"] for i, who in enumerate(DECIDERS)}
    pos = {s["id"]: (zone_x[s["decider"]], k["y0"] + i * pitch) for i, s in enumerate(stations)}
    index = {s["id"]: i for i, s in enumerate(stations)}
    height = k["y0"] + len(stations) * pitch
    lanes = _lanes(lines, {}, k["lane"])

    def centre(upto: int) -> list[tuple[float, float]]:
        pts = [pos[stations[0]["id"]]]
        for s in stations[1:upto + 1]:
            pts += _hop_south(pts[-1], pos[s["id"]], corner, pitch / 2)
        return pts

    drawn = []
    for line in lines:
        d = lanes[line["id"]]
        path = _offset(centre(_last_stop(line, index)), d)
        dots = {s: _snap((pos[s][0] + d, pos[s][1]), path) for s in line["stops"] if s in pos}
        drawn.append({"id": line["id"], "lane": d, "path": _round(path), "dots": dots})
    labels = {s["id"]: {"x": k["label_x"], "y": round(pos[s["id"]][1], 1), "angle": 0, "anchor": "start",
                        "leader": [[pos[s["id"]][0], pos[s["id"]][1]], [k["label_x"] - 6, pos[s["id"]][1]]]}
              for s in stations}
    zones = [{"id": who, "label": DECIDER_LABEL[who], "zone": i + 1,
              "x": round(zone_x[who] - k["col"] / 2, 1), "y": 0, "w": k["col"], "h": round(height, 1)}
             for i, who in enumerate(DECIDERS)]
    return {"orientation": "portrait", "width": k["width"], "height": round(height, 1),
            "stations": {sid: [round(x, 1), round(y, 1)] for sid, (x, y) in pos.items()},
            "labels": labels, "zones": zones, "lines": drawn,
            "rails": {"a": _round(_clean(centre(len(stations) - 1))), "b": [], "junction": None,
                      "on_b": []}}


# ---------------------------------------------------------------------------
# Charters
# ---------------------------------------------------------------------------

CHARTER_FIELDS = ("charter", "name", "slug", "created", "signature", "head", "allowed_tools",
                  "legs", "exit", "source_turns", "window")
# Written only when true, so a charter from before enforcement reads back
# byte for byte. An enforced charter refuses any tool outside its allowed list
# on a turn whose head matches (estate/runtime/charter_guard.py).
ENFORCE = "enforce"
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:60].strip("-")


def default_name(parts: dict) -> str:
    """A name built from the route by code. Vinay can change it."""
    if parts.get("triage") == "quick":
        return "quick reply"
    tools = parts.get("tools") or []
    lead = " and ".join(parts.get("skills") or []) or ("recall" if parts.get("gate") == "retrieve"
                                                        else "plain answer")
    return lead + (" with " + ", ".join(tools) if tools else "")


def render_charter(charter: dict) -> str:
    """The charter file: front matter with one JSON value per line, then the
    same facts as sentences."""
    head = charter["head"]
    keys = CHARTER_FIELDS + ((ENFORCE,) if charter.get(ENFORCE) is True else ())
    front = "\n".join(f"{key}: {json.dumps(charter[key], ensure_ascii=False)}" for key in keys)
    allowed = ", ".join(f"`{t}`" for t in charter["allowed_tools"]) or "no tool"
    legs = ", ".join(LEG_LABEL[leg] for leg in charter["legs"]) or "none of the three legs"
    body = [
        f"# {charter['name']}",
        "",
        f"This charter covers turns whose route is `{charter['signature']}`.",
        "",
        (f"- A turn belongs here when the retrieval gate says `{head.get('gate') or 'nothing'}`, "
         f"the loaded skills are {', '.join(head.get('skills') or []) or 'none'}"
         f"{' and triage sends it to a quick reply' if head.get('triage') else ''}."),
        f"- It may use: {allowed}.",
        f"- It touches: {legs}.",
        f"- It was drawn from {len(charter['source_turns'])} turns in the `{charter['window']}` window.",
        "",
        ("Alfred refuses any tool outside this list on a turn that starts this way, and reports "
         "the refusal." if charter.get(ENFORCE) is True
         else "Alfred checks every turn against this file and reports drift. It blocks nothing."),
    ]
    return f"---\n{front}\n---\n\n" + "\n".join(body) + "\n"


def parse_charter(text: str) -> dict | None:
    """The charter a file holds, or None when it is not one."""
    if not isinstance(text, str) or not text.startswith("---\n"):
        return None
    front, sep, _ = text[4:].partition("\n---")
    if not sep:
        return None
    out: dict = {}
    for line in front.splitlines():
        key, colon, value = line.partition(": ")
        if not colon:
            return None
        try:
            out[key.strip()] = json.loads(value)
        except ValueError:
            return None
    strings = all(isinstance(out.get(k), str) for k in ("name", "slug", "created", "signature", "exit", "window"))
    lists = all(isinstance(out.get(k), list) and all(isinstance(v, str) for v in out[k])
                for k in ("allowed_tools", "legs", "source_turns"))
    head = out.get("head")
    if not (out.get("charter") == CHARTER_SCHEMA and strings and lists and isinstance(head, dict)
            and _SLUG.fullmatch(out["slug"]) and set(out["legs"]) <= set(LEGS)
            and isinstance(head.get("skills"), list)):
        return None
    if ENFORCE in out and out[ENFORCE] is not True:
        return None   # written only as true; anything else is not this version's file
    out["head"] = {"triage": head.get("triage"), "gate": head.get("gate"),
                   "skills": [str(s) for s in head["skills"]]}
    return {key: out[key] for key in CHARTER_FIELDS} | ({ENFORCE: True} if out.get(ENFORCE) else {})


def read_charters(home: Path) -> tuple[list[dict], list[str]]:
    """(charters by slug, names of files under charters/ that are not one)."""
    charters, invalid = [], []
    for path in sorted((Path(home) / "charters").glob("*.md")):
        try:
            charter = parse_charter(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            charter = None
        if charter is None or charter["slug"] != path.stem:
            invalid.append(path.name)
        else:
            charters.append(charter)
    return charters, invalid


def audit_turn(turn: dict, charters: list[dict]) -> dict:
    """One turn against the charters: on its charter, drifted, or unchartered.

    A turn is checked against the charter with its head whose allowed list
    covers most of its tools. It has drifted when it used a tool outside that
    list; the answer names the tool, its station and the last stop before it."""
    head = turn_head(turn["signature"])
    candidates = [c for c in charters if c["head"] == head]
    if not candidates:
        return {"class": "unchartered", "charter": None}

    def score(charter: dict) -> tuple:
        allowed = charter["allowed_tools"]
        outside = [t for t in turn["tools"] if t not in allowed]
        shared = 0
        for mine, theirs in zip(turn["tools"], allowed, strict=False):
            if mine != theirs:
                break
            shared += 1
        return (len(outside), -shared, charter["slug"])

    best = min(candidates, key=score)
    outside = [t for t in turn["tools"] if t not in best["allowed_tools"]]
    if not outside:
        return {"class": "on", "charter": best["slug"]}
    station = turn["tool_at"][outside[0]]
    at = turn["order"].index(station) if station in turn["order"] else 0
    blocked = turn.get("blocked") or []
    # an enforced charter refused every tool the turn reached for outside it:
    # the attempt is on the trace, and nothing outside the list ran
    kind = "blocked" if all(t in blocked for t in outside) else "drifted"
    return {"class": kind, "charter": best["slug"], "tool": outside[0], "station": station,
            "after": turn["order"][at - 1] if at > 0 else "gateway"}


def charter_legs(charter_tools: list[str], head: dict, flags: dict) -> tuple[list[str], list[str]]:
    legs, unknown = set(), []
    for name in charter_tools:
        found = tool_legs(name, flags)
        if found is None:
            unknown.append(name)
        else:
            legs.update(found)
    if head.get("gate") == "retrieve":
        legs.update(_legs(STATION_LEGS["memory_search"], flags))
    return [leg for leg in LEGS if leg in legs], unknown


# ---------------------------------------------------------------------------
# Ghost lines: routes the trace says turns would have taken, drawn hollow
# ---------------------------------------------------------------------------

GHOST_KINDS = ("shadow", "ablation", "before")
_TOOL_CALL = re.compile(r"^\[tool call\] (\S+)", re.MULTILINE)


def read_ablations(home: Path) -> list[dict]:
    """Every rerun the Ablation view made (traces/ablations/<date>.jsonl). A
    line that is not a JSON object is skipped."""
    rows = []
    for path in sorted((Path(home) / "traces" / "ablations").glob("*.jsonl")):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for line in text.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("ran") and isinstance(row.get("turn_id"), str):
                rows.append(row)
    return rows


def _in_order(ids, stations: list[dict]) -> list[str]:
    index = {s["id"]: i for i, s in enumerate(stations)}
    return sorted({i for i in ids if i in index}, key=index.__getitem__)


def _ghost(gid: str, kind: str, stops: list[str], stations: list[dict], turn_ids: list[str],
           **extra) -> dict:
    tool_ids = {s["id"] for s in stations if s["kind"] == "tool"}
    return {"id": gid, "kind": kind, "key": gid, "stops": stops,
            "tool_stops": [s for s in stops if s in tool_ids],
            "turns": len(turn_ids), "turn_ids": turn_ids, **extra}


def shadow_ghosts(lines: list[dict], turns: list[dict], stations: list[dict]) -> list[dict]:
    """For each drawn line, its turns the gate sent past memory although the
    shadow search found something. The ghost is the line with the memory
    search it skipped."""
    by_id = {t["turn_id"]: t for t in turns}
    out = []
    for line in lines:
        hit = [by_id[i] for i in line["turn_ids"]
               if i in by_id and by_id[i]["signature"].get("gate") == "skip"
               and (by_id[i].get("shadow_hits") or 0) > 0]
        if not hit:
            continue
        out.append(_ghost(f"shadow-{line['id']}", "shadow",
                          _in_order(set(line["stops"]) | {"memory_search"}, stations), stations,
                          [t["turn_id"] for t in hit], of=line["id"], colour=line["colour"],
                          found=_median(t["shadow_hits"] for t in hit),
                          of_turns=line["turns"]))
    return out


def ablation_ghosts(home: Path, turns: list[dict], stations: list[dict]) -> list[dict]:
    """One ghost per rerun whose next step differed from the recorded one: the
    turn's route as far as the model, then the tools the rerun asked for, or
    the reply when it asked for none. A rerun is one call, so the ghost shows
    one step past the fork and no further."""
    by_id = {t["turn_id"]: t for t in turns}
    out = []
    for n, row in enumerate(read_ablations(home)):
        turn = by_id.get(row["turn_id"])
        if turn is None or row.get("same"):
            continue
        asked = _TOOL_CALL.findall(str(row.get("ablated") or ""))
        before = _TOOL_CALL.findall(str(row.get("original") or ""))
        head = turn["order"][:turn["order"].index("model") + 1] if "model" in turn["order"] else turn["order"]
        after = [turn["tool_at"].get(name) or tool_station(name, None) for name in asked] or ["reply"]
        removed = [b.get("rule") or b.get("type") or "block" for b in row.get("removed") or []
                   if isinstance(b, dict)]
        out.append(_ghost(f"ablation-{n + 1}", "ablation", _in_order(set(head) | set(after), stations),
                          stations, [turn["turn_id"]], line=None, removed=removed,
                          asked=asked, recorded=before, call_index=row.get("call_index"),
                          ts=row.get("ts")))
    return out


def before_ghosts(prev: list[dict], keys_now: set[str], stations: list[dict], flags: dict,
                  letters: dict[str, str]) -> list[dict]:
    """The lines of the earlier window that are not lines now."""
    groups: dict[str, list[dict]] = {}
    for turn in prev:
        groups.setdefault(turn["signature"]["key"], []).append(turn)
    out = []
    for key in sorted(groups, key=lambda k: (-len(groups[k]), k)):
        if len(groups[key]) < LINE_MIN_TURNS or key in keys_now:
            continue
        group = _group(groups[key], stations, flags)
        out.append(_ghost(f"before-{letters.get(key) or len(out) + 1}", "before", group["stops"],
                          stations, group["turn_ids"], letter=letters.get(key) or "",
                          signature=key))
    return out[:MAX_LINES]


def compare_windows(turns: list[dict], prev: list[dict], lines: list[dict], start: datetime,
                    prev_start: datetime) -> dict:
    """The window against the one of the same length just before it."""
    now_keys = Counter(t["signature"]["key"] for t in turns)
    before_keys = Counter(t["signature"]["key"] for t in prev)
    reached_now: Counter = Counter()
    reached_before: Counter = Counter()
    for t in turns:
        reached_now.update(t["order"])
    for t in prev:
        reached_before.update(t["order"])
    return {
        "from": prev_start.isoformat(timespec="seconds"), "to": start.isoformat(timespec="seconds"),
        "turns_now": len(turns), "turns_before": len(prev),
        "usd_now": _median(t["usd"] for t in turns), "usd_before": _median(t["usd"] for t in prev),
        "lines": [{"id": ln["id"], "key": ln["key"], "now": ln["turns"],
                   "before": before_keys.get(ln["key"], 0),
                   "delta": ln["turns"] - before_keys.get(ln["key"], 0)} for ln in lines],
        "routes_new": sorted(k for k in now_keys if k not in before_keys),
        "routes_gone": sorted(k for k in before_keys if k not in now_keys),
        "stations": {sid: {"now": reached_now[sid], "before": reached_before[sid]}
                     for sid in sorted(set(reached_now) | set(reached_before))
                     if reached_now[sid] != reached_before[sid]},
    }


# ---------------------------------------------------------------------------
# The page's data
# ---------------------------------------------------------------------------


def window_start(window: str, now: datetime | None = None) -> datetime | None:
    now = now or datetime.now(UTC)
    return {"7d": now - timedelta(days=7), "30d": now - timedelta(days=30)}.get(window)


def _trimmed_turns(home: Path) -> frozenset[str]:
    """The turns in which a trim step cut a tool result. Only the manifest
    stream records a trim (estate/ops/manifest.py), by the block's rule."""
    from estate.ops import ledger  # noqa: PLC0415 -- ledger pulls in the memory stack

    return frozenset(str(call.get("turn_id") or "") for call in ledger.read_manifests(Path(home))
                     if any(str(b.get("rule") or "").startswith("trim.") for b in call.get("blocks", [])))


def _outside_turns(events: list[dict], start: datetime | None) -> dict[str, int]:
    """Trace lines written between turns, by kind: a gather run, a judge's
    score, a provider switch, a voice wake scan."""
    out: Counter = Counter()
    inside = False
    for ev in events:
        kind = ev.get("type")
        if kind == "turn_start":
            inside = True
        elif kind == "turn_end":
            inside = False
        elif not inside and observability._in_window(ev, start):
            out[f"{ev.get('workflow')} run" if kind == "graph_start" else str(kind)] += 1
    return dict(out)


def _station_rows(stations: list[dict], turns: list[dict], lines: list[dict], flags: dict,
                  audits: dict[str, dict]) -> list[dict]:
    reached: Counter = Counter()
    calls: Counter = Counter()
    fails: Counter = Counter()
    ms: dict[str, list[int]] = {}
    seen_tools: dict[str, list[str]] = {}
    for turn in turns:
        reached.update(turn["order"])
        for station, step in turn["_steps"].items():
            calls[station] += step["calls"]
            fails[station] += step["fail"]
            ms.setdefault(station, []).extend(step["ms"])
        for name, station in turn["tool_at"].items():
            if name not in seen_tools.setdefault(station, []):
                seen_tools[station].append(name)
    drift: Counter = Counter(a["station"] for a in audits.values() if a["class"] == "drifted")
    held: Counter = Counter(a["station"] for a in audits.values() if a["class"] == "blocked")
    rows = []
    for s in stations:
        sid = s["id"]
        stopping = [ln["id"] for ln in lines if sid in ln["stops"]]
        flag = s.get("flag") or STATION_FLAG.get(sid)
        off = bool(flag) and not flags.get(flag)
        if stopping:
            state = "live"
        elif reached[sid]:
            state = "no_line"
        elif sid in STUBS:
            state = "stub"
        elif off:
            state = "off"
        else:
            state = "unused"
        names = seen_tools.get(sid) or ([sid] if s["kind"] == "tool" and not sid.startswith("mcp:") else [])
        legs, unknown = set(), []
        for name in names:
            found = tool_legs(name, flags)
            if found is None:
                unknown.append(name)
            else:
                legs.update(found)
        if sid.startswith("mcp:") and not names:
            guess = tool_legs(sid[4:] + "_", flags)
            if guess is None:
                unknown.append(sid)
            else:
                legs.update(guess)
                if sid == "mcp:shared_memory":
                    legs.add(OUTBOUND)
        legs.update(_legs(STATION_LEGS.get(sid, ()), flags))
        rows.append({
            "id": sid, "label": s["label"], "kind": s["kind"], "part": s["part"],
            "decider": s["decider"], "zone": DECIDERS.index(s["decider"]) + 1,
            "state": state, "ghost": state != "live",
            "flag": FLAG_TEXT.get(flag, flag) if off else None,
            "census": s.get("census", True), "seen": s.get("seen"),
            "turns": reached[sid], "calls": calls[sid], "failures": fails[sid],
            "median_ms": _median(ms.get(sid, [])),
            "lines": stopping, "size": len(stopping), "drift": drift[sid], "blocked": held[sid],
            "tools": seen_tools.get(sid, []),
            "legs": [leg for leg in LEGS if leg in legs], "legs_unknown": unknown,
        })
    return rows


def payload(home: Path, *, window: str = "7d", flags: dict | None = None,
            now: datetime | None = None, provider: str = "", model: str = "",
            compare: bool = False) -> dict:
    """Everything the Interchange page draws, in one answer. It reads the
    traces, the manifests, mcp.json and the charter files, and writes nothing."""
    home = Path(home)
    window = window if window in WINDOWS else "7d"
    flags = flags or {}
    start = window_start(window, now)
    servers = observability.mcp_servers(home)
    events, errors, _ = observability.read_events(home)
    trims = _trimmed_turns(home)
    all_turns = [derive(t, servers, trims, provider, model) for t in observability.group_turns(events)]
    turns = [t for t in all_turns if observability._in_window(t, start)]
    stations = station_list(all_turns, _mcp_names(home))
    letters = line_letters(all_turns)
    lines, other, routes = build_lines(turns, stations, letters, flags)
    charters, invalid = read_charters(home)
    audits = {t["turn_id"]: audit_turn(t, charters) for t in turns}
    drawn = lines + ([other] if other and lines else [])
    line_of = {tid: ln["id"] for ln in lines for tid in ln["turn_ids"]}
    no_station: Counter = Counter()
    unknown: Counter = Counter()
    for turn in turns:
        no_station.update(turn["_no_station"])
        unknown.update(turn["_unknown"])
    for charter in charters:
        legs, unknown_legs = charter_legs(charter["allowed_tools"], charter["head"], flags)
        mine = [a for a in audits.values() if a.get("charter") == charter["slug"]]
        charter.update(legs_now=legs, legs_unknown=unknown_legs,
                       three_legs=all(leg in legs for leg in LEGS),
                       on=sum(1 for a in mine if a["class"] == "on"),
                       drifted=sum(1 for a in mine if a["class"] == "drifted"),
                       blocked=sum(1 for a in mine if a["class"] == "blocked"),
                       enforced=charter.get(ENFORCE) is True)
    on_lines = sum(ln["turns"] for ln in lines)
    largest = max((r["turns"] for r in routes), default=0)
    ghosts = shadow_ghosts(lines, turns, stations) + ablation_ghosts(home, turns, stations)
    compared = None
    if compare and start is not None:
        prev_start = start - ((now or datetime.now(UTC)) - start)
        prev = [t for t in all_turns
                if (at := observability._ts(t.get("ts"))) and prev_start <= at < start]
        compared = compare_windows(turns, prev, lines, start, prev_start)
        ghosts += before_ghosts(prev, {ln["key"] for ln in lines}, stations, flags, letters)
    elif compare:
        compared = {"error": "The all-time window has no window before it to compare with."}
    return {
        "window": window, "windows": list(WINDOWS),
        "line_min_turns": LINE_MIN_TURNS, "max_lines": MAX_LINES,
        "charter_min_turns": CHARTER_MIN_TURNS,
        "stations": _station_rows(stations, turns, lines, flags, audits),
        "lines": lines, "other": other, "routes": routes,
        "turns": [{k: v for k, v in t.items() if not k.startswith("_")}
                  | {"line": line_of.get(t["turn_id"], "other"), "audit": audits[t["turn_id"]]}
                  for t in sorted(turns, key=lambda t: str(t["ts"] or ""), reverse=True)],
        "charters": charters, "charter_files_unread": invalid,
        "audit": dict(Counter(a["class"] for a in audits.values())),
        "layout": {"landscape": layout_landscape(stations, drawn),
                   "portrait": layout_portrait(stations, drawn),
                   "landscape_min_width": LANDSCAPE["min_width"]},
        # ghosts get lanes of their own, so drawing them moves no real line
        "ghosts": ghosts, "compare": compared,
        "ghost_layout": {"landscape": layout_landscape(stations, ghosts)["lines"] if ghosts else [],
                         "portrait": layout_portrait(stations, ghosts)["lines"] if ghosts else []},
        "deciders": [{"id": who, "label": DECIDER_LABEL[who], "zone": i + 1}
                     for i, who in enumerate(DECIDERS)],
        "legs": [{"id": leg, "label": LEG_LABEL[leg]} for leg in LEGS],
        # the browser places a live event with these, so it keeps no table of its own
        "live": {"events": EVENT_STATION, "llm": LLM_STATION, "no_station": sorted(NO_STATION),
                 "servers": list(servers)},
        "accounting": {
            "turns_all_time": len(all_turns), "turns": len(turns),
            "on_lines": on_lines, "other": len(turns) - on_lines,
            "routes": len(routes), "largest_route": largest,
            "events": sum(t["_events"] for t in turns),
            "placed": sum(t["_placed"] for t in turns),
            "no_station": dict(no_station), "unknown": dict(unknown),
            "outside_turns": _outside_turns(events, start),
            "not_in_census": [s["id"] for s in stations if not s.get("census", True)],
            "trace_errors": errors,
        },
    }


# ---------------------------------------------------------------------------
# The one write: a charter file
# ---------------------------------------------------------------------------


def _charter_path(home: Path, slug: str) -> Path | None:
    return Path(home) / "charters" / f"{slug}.md" if isinstance(slug, str) and _SLUG.fullmatch(slug) else None


def draft_charter(home: Path, key: str, window: str, flags: dict, now: datetime | None = None,
                  name: str = "") -> dict:
    """The charter a route would become. It reads the route's own turns from
    the trace, so a request cannot supply tools or turn ids of its own."""
    data = payload(home, window=window, flags=flags, now=now)
    route = next((r for r in data["routes"] if r["key"] == key), None)
    if route is None:
        return {"error": "No route in this window has that signature."}
    if route["turns"] < CHARTER_MIN_TURNS:
        return {"error": f"A charter needs a route with {CHARTER_MIN_TURNS} turns. "
                         f"This one has {route['turns']}."}
    members = sorted((t for t in data["turns"] if t["turn_id"] in route["turn_ids"]),
                     key=lambda t: str(t["ts"] or ""))
    parts = members[0]["signature"]
    tools: list[str] = []
    for turn in members:
        for tool in turn["tools"]:
            if tool not in tools:
                tools.append(tool)
    head = turn_head(parts)
    legs, unknown = charter_legs(tools, head, flags)
    name = " ".join(str(name or "").split())[:80] or default_name(parts)
    slug = slugify(name)
    if not slug:
        return {"error": "A charter's name needs at least one letter or digit."}
    return {"draft": {
        "charter": CHARTER_SCHEMA, "name": name, "slug": slug,
        "created": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
        "signature": key, "head": head, "allowed_tools": tools, "legs": legs, "exit": parts["exit"],
        "source_turns": [t["turn_id"] for t in members], "window": data["window"],
    }, "legs_unknown": unknown, "three_legs": all(leg in legs for leg in LEGS),
        "exists": (Path(home) / "charters" / f"{slug}.md").exists()}


def charter_action(home: Path, request: dict, flags: dict | None = None,
                   now: datetime | None = None) -> dict:
    """POST /api/charter. `propose` answers with a draft and writes nothing.
    `write`, `delete` and turning `enforce` on act only with `confirm: true`;
    `rename` moves one file. Every path is `<home>/charters/<slug>.md` with a checked slug."""
    request = request if isinstance(request, dict) else {}
    flags = flags or {}
    home = Path(home)
    action = request.get("action")
    window = request.get("window") if request.get("window") in WINDOWS else "all"
    if action in ("propose", "write"):
        out = draft_charter(home, str(request.get("signature") or ""), window, flags, now,
                            name=str(request.get("name") or ""))
        if "error" in out or action == "propose":
            return out
        if request.get("confirm") is not True:
            return {"error": "Writing a charter needs confirm: true."}
        path = _charter_path(home, out["draft"]["slug"])
        if path is None or path.exists():
            return {"error": f"A charter named {out['draft']['slug']} already exists. Choose another name."}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_charter(out["draft"]), encoding="utf-8")
        return {"ok": True, "written": f"charters/{path.name}", "charter": out["draft"]}
    path = _charter_path(home, request.get("slug"))
    if path is None or not path.is_file():
        return {"error": "No charter has that slug."}
    charter = parse_charter(path.read_text(encoding="utf-8"))
    if charter is None:
        return {"error": "That file is not a charter this version can read."}
    if action == "rename":
        name = " ".join(str(request.get("name") or "").split())[:80]
        target = _charter_path(home, slugify(name))
        if not name or target is None:
            return {"error": "A charter's name needs at least one letter or digit."}
        if target != path and target.exists():
            return {"error": f"A charter named {target.stem} already exists."}
        charter.update(name=name, slug=target.stem)
        target.write_text(render_charter(charter), encoding="utf-8")
        if target != path:
            path.unlink()
        return {"ok": True, "written": f"charters/{target.name}", "charter": charter}
    if action == "enforce":
        # Turning enforcement on changes what Alfred may do, so it needs the
        # second click. Turning it off only widens the audit back, so it does not.
        on = request.get("on") is True
        if on and request.get("confirm") is not True:
            return {"error": "Enforcing a charter needs confirm: true."}
        if on:
            charter[ENFORCE] = True
        else:
            charter.pop(ENFORCE, None)
        path.write_text(render_charter(charter), encoding="utf-8")
        return {"ok": True, "written": f"charters/{path.name}", "charter": charter}
    if action == "delete":
        if request.get("confirm") is not True:
            return {"error": "Deleting a charter needs confirm: true."}
        path.unlink()
        return {"ok": True, "deleted": f"charters/{path.name}"}
    return {"error": "action must be propose, write, rename, enforce or delete."}
