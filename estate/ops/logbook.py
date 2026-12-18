"""The Traces page's data: today's logbook and one turn, step by step (decision 0089).

The Estate's Traces tab shows what the house did today and how one turn went.
Everything on it is read here, from what the house already keeps, and nothing
here writes:

    logbook    today's turns, newest first (the trace's turns)
    tools      the tools used most today, and how often each failed (the trace)
    turn       one turn: its rows (the front door, the Briefing room, the
               Strongroom, every model call with its tool calls, the reply),
               read from the trace's lines in order; its workers, read from
               the trace lines a build-tree worker wrote under the turn's job;
               its context, read from the context manifest of its last loop
               call (traces/manifests); and what he said back
    numbers    today in figures (the trace), and dollars at API rates
               (usage.jsonl, priced as the Command page prices them)
    slowest    today's five slowest steps (the trace)
    paths      tool sequences more than one turn took today (the trace)
    doors      today's turns by the channel they came in on (the trace)
    hours      today's turns by the local hour they started, by agent (the trace)

How a row is timed. A trace line is written when its step ends, so a row
lasts from the line before it to its own line, and its bar starts where the
line before it ended. A tool line's own `duration_ms` wins. A time that
cannot be read gives None, not a guess.

The rule for every panel: a store that is missing or cannot be read gives
None, never a made-up figure, and never an exception. Nothing under the home
directory is created or written: the trace folder is only listed and read.
"""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from estate.ops import command, housekeeping, ledger, manifest
from estate.ops import observability as obs

# ---------------------------------------------------------------------------
# Labels: the page never invents one
# ---------------------------------------------------------------------------

# What a piece of context is, by the manifest's block type.
WHAT: dict[str, str] = {
    "tools": "Tool definitions", "soul": "Who he is", "skill": "Skills", "fact": "Facts",
    "episode": "Events", "brain": "Shared Memory", "history": "Earlier conversation",
    "user": "His message", "assistant_text": "His own words", "tool_use": "Tool calls",
    "tool_result": "Tool results", "system_other": "House rules",
}
# Where a piece of context came from, by the manifest's block type.
SOURCE: dict[str, str] = {
    "tools": "tool registry", "soul": "file", "skill": "file", "fact": "store", "episode": "store",
    "brain": "store", "history": "logbook", "user": "front door", "system_other": "harness",
}
# A block type with no entry in SOURCE that the loop did not add.
SOURCE_UNKNOWN = "not recorded"
ADDED = "added in loop {n}"
MESSAGES_SLOT = "messages"

PLACE, LOOP, SIDE, TOOL, SPEAKING = "place", "loop", "side", "tool", "speaking"
PLACE_ROOMS = (command.BRIEFING, command.STRONGROOM)
SPEAKING_LABEL = "Speaking"
NO_MODEL = "Model call"
TIMED_KINDS = (LOOP, SIDE, TOOL)      # the rows that can be a "slowest step"

# ---------------------------------------------------------------------------
# Limits
# ---------------------------------------------------------------------------

TOOLS_MAX = 8
SLOWEST_MAX = 5
PATHS_MAX = 4
PATH_MIN_TOOLS = 2       # a path is at least two different steps
PATH_MIN_TURNS = 2       # and at least two turns took it
TITLE_MAX = 90
REPLY_MAX = 4000
DAY_HOURS = 24


# ---------------------------------------------------------------------------
# Small readers
# ---------------------------------------------------------------------------

def _int(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _gap(later, earlier) -> int | None:
    """Milliseconds from one ISO time to a later one, never below zero; None
    when either cannot be read."""
    end, start = command._local(later), command._local(earlier)
    if end is None or start is None:
        return None
    return max(0, round((end - start).total_seconds() * 1000))


def _iso(value) -> str | None:
    when = command._local(value)
    return when.isoformat(timespec="seconds") if when else None


def _usage(event: dict) -> tuple[int | None, int | None]:
    """One model call's tokens in and out, each None when the line has none."""
    usage = event.get("usage") if isinstance(event.get("usage"), dict) else {}
    return _int(usage.get("in")), _int(usage.get("out"))


def _row(kind: str, label: str, room: str, at_ms: int | None, ms: int | None, *, n: int | None = None,
         tokens: tuple[int | None, int | None] = (None, None), ok: bool | None = None) -> dict:
    return {"n": n, "kind": kind, "indent": kind == TOOL, "label": label, "room": room,
            "at_ms": at_ms, "ms": ms, "tokens_in": tokens[0], "tokens_out": tokens[1], "ok": ok}


def _timing(event: dict, previous, start) -> tuple[int | None, int | None]:
    """(at_ms, ms) for one line: where its bar starts, measured from the
    turn's start, and how long it is. `previous` is the time of the line
    before it. A first line has no line before it: its bar ends at its own
    time and has a length only when the line carries its own duration."""
    own = _int(event.get("duration_ms")) if event.get("type") == "tool" else None
    if own is not None and own < 0:
        own = None
    if previous is None:
        end = _gap(event.get("ts"), start)
        return (None if end is None else max(0, end - (own or 0))), own
    return _gap(previous, start), (own if own is not None else _gap(event.get("ts"), previous))


def _tool_row(event: dict, agent: str, at_ms: int | None, ms: int | None) -> dict:
    ok = event.get("ok")
    return _row(TOOL, str(event.get("tool") or ""), command.room_of(event, agent), at_ms, ms,
                ok=ok if isinstance(ok, bool) else None)


# ---------------------------------------------------------------------------
# Worker lines: taken out of the trace and joined to their job's turn
# ---------------------------------------------------------------------------

def _split(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """(the house's own lines, the build-tree workers' lines). A worker's
    line carries no turn id, so left in it would be glued to Fox's open turn."""
    own, workers = [], []
    for event in events:
        (workers if event.get("worker") and event.get("job") is not None else own).append(event)
    return own, workers


def _attach(turns: dict[str, dict], order: list[str], lines: list[dict]) -> None:
    """Give every turn its `job` and its `lines`: each worker line goes to the
    newest turn whose turn_start carries the line's job and started at or
    before it. A line no turn claims is dropped."""
    for turn_id in order:
        turn = turns[turn_id]
        turn["job"] = _int(turn["events"][0].get("job"))
        turn["lines"] = []
    for line in lines:
        when = command._local(line.get("ts"))
        if when is None:
            continue
        for turn_id in reversed(order):
            turn = turns[turn_id]
            began = command._local(turn["start"])
            if turn["job"] is not None and turn["job"] == line.get("job") and began and began <= when:
                turn["lines"].append(line)
                break


# ---------------------------------------------------------------------------
# One turn's rows
# ---------------------------------------------------------------------------

def _merge(rows: list[dict], row: dict) -> None:
    """Add a place row, or fold it into the row before it when that is the
    same place: one row, its time the sum."""
    last = rows[-1] if rows else None
    if last and last["kind"] == PLACE and last["label"] == row["label"]:
        both = last["ms"] is not None and row["ms"] is not None
        last["ms"] = last["ms"] + row["ms"] if both else None
        return
    rows.append(row)


def _rows(turn: dict) -> list[dict]:
    """The turn's own rows, in the order its lines were written."""
    agent, start = turn["agent"], turn["start"]
    rows: list[dict] = []
    loops, previous = 0, None
    for event in turn["events"]:
        kind = event.get("type")
        at_ms, ms = _timing(event, previous, start)
        if command._local(event.get("ts")) is not None:
            previous = event.get("ts")
        room = command.room_of(event, agent)
        if kind == "turn_start":
            rows.append(_row(PLACE, command.FRONT_DOOR, room, at_ms, ms))
        elif kind == "llm" and event.get("kind") in housekeeping.LOOP_CALLS:
            loops += 1
            rows.append(_row(LOOP, str(event.get("model") or "") or NO_MODEL, room, at_ms, ms,
                             n=loops, tokens=_usage(event)))
        elif kind == "llm":
            rows.append(_row(SIDE, str(event.get("kind")), room, at_ms, ms, tokens=_usage(event)))
        elif kind == "tool":
            rows.append(_tool_row(event, agent, at_ms, ms))
        elif kind == "turn_end":
            rows.append(_row(SPEAKING, SPEAKING_LABEL, room, at_ms, ms))
        elif room in PLACE_ROOMS:
            _merge(rows, _row(PLACE, room, room, at_ms, ms))
    return rows


def _workers(turn: dict) -> list[dict]:
    """One group per worker, in the order each first wrote a line: every
    model call a numbered row, every tool call an indented one."""
    groups: dict[str, dict] = {}
    state: dict[str, dict] = {}
    for line in turn.get("lines") or []:
        name = str(line.get("worker"))
        # tokens stay None until a model call of his is seen: a worker with
        # only tool lines has no known tokens, and the page then shows none
        group = groups.setdefault(name, {"worker": name, "model": None, "tokens_in": None,
                                         "tokens_out": None, "rows": []})
        mine = state.setdefault(name, {"loops": 0, "previous": None})
        at_ms, ms = _timing(line, mine["previous"], turn["start"])
        if command._local(line.get("ts")) is not None:     # as _rows: a bad time is skipped over
            mine["previous"] = line.get("ts")
        agent = command._agent(line.get("agent"))
        if line.get("type") == "llm":
            mine["loops"] += 1
            tokens = _usage(line)
            group["model"] = str(line.get("model") or "") or None
            group["tokens_in"] = (group["tokens_in"] or 0) + (tokens[0] or 0)
            group["tokens_out"] = (group["tokens_out"] or 0) + (tokens[1] or 0)
            group["rows"].append(_row(LOOP, group["model"] or NO_MODEL, command.room_of(line, agent),
                                      at_ms, ms, n=mine["loops"], tokens=tokens))
        elif line.get("type") == "tool":
            group["rows"].append(_tool_row(line, agent, at_ms, ms))
    return list(groups.values())


def _steps(turn: dict) -> dict:
    """What is worked out once per turn: its rows, its workers, its duration,
    its tokens and its tool lines (its workers' included)."""
    lines = turn.get("lines") or []
    calls = [e for e in [*turn["events"], *lines] if e.get("type") == "llm"]
    tokens = sum((n or 0) for call in calls for n in _usage(call)) if calls else None
    own_tools = [e for e in turn["events"] if e.get("type") == "tool"]
    return {"rows": _rows(turn), "workers": _workers(turn),
            "ms": _gap(turn["end"], turn["start"]) if turn["end"] else None,
            "tokens": tokens, "own_tools": own_tools,
            "tools": own_tools + [e for e in lines if e.get("type") == "tool"]}


def _span(turn: dict, steps: dict) -> int | None:
    """How long the turn's timeline is: its duration, or for an open turn
    the furthest any bar reaches."""
    if turn["end"]:
        return steps["ms"]
    rows = steps["rows"] + [r for w in steps["workers"] for r in w["rows"]]
    ends = [r["at_ms"] + r["ms"] for r in rows if r["at_ms"] is not None and r["ms"] is not None]
    return max(ends) if ends else None


# ---------------------------------------------------------------------------
# One turn's context
# ---------------------------------------------------------------------------

def _context(home: Path, turn_id: str) -> dict | None:
    """Every piece of context of the turn's last loop call, from its
    manifest. None when no manifest was recorded for the turn, as on the
    plan route."""
    calls = [m for m in ledger.read_manifests(home)
             if str(m.get("turn_id") or "") == turn_id and m.get("kind") in manifest.LOOP_KINDS]
    if not calls:
        return None
    calls.sort(key=lambda m: _int(m.get("call_index")) or 0)
    sent = [{(b.get("msg"), b.get("part")) for b in call["blocks"]
             if isinstance(b, dict) and b.get("slot") == MESSAGES_SLOT} for call in calls]

    def source(block: dict) -> str:
        position = (block.get("msg"), block.get("part"))
        if block.get("slot") == MESSAGES_SLOT and position not in sent[0]:
            # the loop appended it: name the first loop call that was sent it
            first = next(n for n, positions in enumerate(sent, 1) if position in positions)
            return ADDED.format(n=first)
        return SOURCE.get(str(block.get("type") or ""), SOURCE_UNKNOWN)

    pieces: dict[tuple, dict] = {}
    for block in calls[-1]["blocks"]:
        if not isinstance(block, dict):
            continue
        kind = str(block.get("type") or "")
        cached = bool(block.get("in_cached_prefix"))
        key = (kind, source(block), cached)
        piece = pieces.setdefault(key, {"what": WHAT.get(kind, kind), "type": kind, "source": key[1],
                                        "cached": cached, "tokens": 0})
        piece["tokens"] += _int(block.get("tokens")) or 0
    out = list(pieces.values())
    return {"loop": len(calls), "total": sum(p["tokens"] for p in out),
            "cached": sum(p["tokens"] for p in out if p["cached"]), "pieces": out}


# ---------------------------------------------------------------------------
# The panels
# ---------------------------------------------------------------------------

def _title(turn: dict) -> str:
    return command._short(turn["message"], TITLE_MAX, one_line=True)


def _turn(home: Path, turn: dict, steps: dict) -> dict:
    """The selected turn, whole."""
    reply = command._short(turn["reply"], REPLY_MAX) if turn["end"] else None
    return {"id": turn["id"], "agent": turn["agent"], "title": _title(turn), "at": _iso(turn["start"]),
            "ms": steps["ms"], "open": not turn["end"], "model": turn["model"] or None,
            "channel": turn["channel"] or None, "job": turn.get("job"), "span_ms": _span(turn, steps),
            "rows": steps["rows"], "workers": steps["workers"],
            "context": command._safe(lambda: _context(home, turn["id"])), "reply": reply}


def _logbook(today: list[dict], steps: dict[str, dict]) -> list[dict]:
    """Today's turns, newest first."""
    return [{"id": t["id"], "at": _iso(t["start"]), "agent": t["agent"], "title": _title(t),
             "ms": steps[t["id"]]["ms"], "tokens": steps[t["id"]]["tokens"], "open": not t["end"],
             "job": t.get("job")} for t in reversed(today)]


def _tools(today: list[dict], steps: dict[str, dict]) -> list[dict]:
    """The tools used most today, the workers' calls included."""
    found: dict[str, dict] = {}
    for turn in today:
        for event in steps[turn["id"]]["tools"]:
            name = str(event.get("tool") or "")
            mine = found.setdefault(name, {"tool": name, "calls": 0, "failed": 0})
            mine["calls"] += 1
            mine["failed"] += event.get("ok") is False
    return sorted(found.values(), key=lambda t: -t["calls"])[:TOOLS_MAX]


def _api_usd(home: Path, now: datetime) -> float | None:
    """Today's ledger rows at API rates, as command.spend() prices them;
    None when there is no ledger."""
    rows = command._ledger(home)
    if rows is None:
        return None
    return round(sum(command._api_usd(row) for row in rows if command._today(row.get("ts"), now)), 4)


def _numbers(home: Path, today: list[dict], steps: dict[str, dict], now: datetime) -> dict:
    """Today in figures."""
    mine = [steps[t["id"]] for t in today]
    tools = [event for s in mine for event in s["tools"]]
    closed = [s["ms"] for s in mine if s["ms"] is not None]
    return {"turns": len(today), "tool_calls": len(tools),
            "failed_steps": sum(event.get("ok") is False for event in tools),
            "tokens": sum(s["tokens"] or 0 for s in mine),
            "api_usd": command._safe(lambda: _api_usd(home, now)),
            "typical_ms": int(statistics.median(closed)) if closed else None}


def _slowest(today: list[dict], steps: dict[str, dict]) -> list[dict]:
    """Today's slowest model calls and tool calls, slowest first."""
    found = [{"label": row["label"], "turn": turn["id"], "agent": turn["agent"], "ms": row["ms"]}
             for turn in today for row in steps[turn["id"]]["rows"]
             if row["kind"] in TIMED_KINDS and row["ms"] is not None]
    return sorted(found, key=lambda step: -step["ms"])[:SLOWEST_MAX]


def _paths(today: list[dict], steps: dict[str, dict]) -> list[dict]:
    """The tool sequences more than one turn took today, most shared first.
    A tool called several times running is one step of the path."""
    taken: Counter[tuple[str, ...]] = Counter()
    for turn in today:
        path: list[str] = []
        for event in steps[turn["id"]]["own_tools"]:
            name = str(event.get("tool") or "")
            if not path or path[-1] != name:
                path.append(name)
        if len(path) >= PATH_MIN_TOOLS:
            taken[tuple(path)] += 1
    return [{"tools": list(path), "turns": count} for path, count in taken.most_common()
            if count >= PATH_MIN_TURNS][:PATHS_MAX]


def _doors(today: list[dict]) -> list[dict]:
    """Today's turns by the channel they came in on, busiest first."""
    counts = Counter(str(t["channel"]) for t in today if t["channel"])
    return [{"channel": channel, "turns": count} for channel, count in counts.most_common()]


def _hours(today: list[dict]) -> list[dict]:
    """Today's turns by the local hour they started, by agent."""
    out = [{"hour": hour, "alfred": 0, "fox": 0} for hour in range(DAY_HOURS)]
    for turn in today:
        out[command._local(turn["start"]).hour][turn["agent"]] += 1
    return out


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------

def _by_start(turns: dict[str, dict], order: list[str]) -> list[dict]:
    """The turns oldest first by when they started; one with no readable
    start keeps its place in the trace. An id the trace starts twice is one
    turn (the later start), listed once."""
    known = [turns[i] for i in dict.fromkeys(order)]
    floor = datetime.min.replace(tzinfo=UTC)
    return sorted(known, key=lambda t: command._local(t["start"]) or floor)


def payload(home: Path, *, turn_id: str = "", now: datetime | None = None) -> dict:
    """GET /api/logbook: everything the Traces page draws. With `turn_id` the
    turn is that one, from any day; without, today's newest."""
    home = Path(home)
    now = now or datetime.now(UTC)
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    safe = command._safe
    kept = safe(lambda: (home / "traces").is_dir(), False)
    events = safe(lambda: obs.read_events(home)[0], []) if kept else []
    own, lines = safe(lambda: _split(events), (events, []))
    turns, order = safe(lambda: command._turns(own), ({}, []))
    safe(lambda: _attach(turns, order, lines))
    today = safe(lambda: [t for t in _by_start(turns, order) if command._today(t["start"], now)], [])
    chosen = turns.get(str(turn_id)) if turn_id else (today[-1] if today else None)
    steps: dict[str, dict] = {}
    for turn in [*today, *([chosen] if chosen else [])]:
        if turn["id"] not in steps:
            found = safe(lambda turn=turn: _steps(turn))
            if found is not None:
                steps[turn["id"]] = found

    def panel(read):
        """A panel of today: None when the house keeps no trace."""
        return safe(read) if kept else None

    return {
        "now": now.isoformat(timespec="seconds"),
        "logbook": panel(lambda: _logbook(today, steps)),
        "tools": panel(lambda: _tools(today, steps)),
        "turn": safe(lambda: _turn(home, chosen, steps[chosen["id"]])) if chosen else None,
        "numbers": panel(lambda: _numbers(home, today, steps, now)),
        "slowest": panel(lambda: _slowest(today, steps)),
        "paths": panel(lambda: _paths(today, steps)),
        "doors": panel(lambda: _doors(today)),
        "hours": panel(lambda: _hours(today)),
    }
