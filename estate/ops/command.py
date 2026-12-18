"""The Command page's data: the estate, the in-tray, the channel and the panels (decision 0088).

The Estate's landing page shows the whole house at once. Everything on it is
read here, from the stores the house already keeps, and nothing here writes:

    estate     the eight rooms, where each agent stands now (read from his
               newest trace event, through `room_of`), the trail of rooms he
               came through, and the work passed between the two of them
    waiting    every write still waiting for the owner (approvals.db)
    spend      today's tokens and dollars, split by agent (usage.jsonl)
    channel    today's lines between the owner and the agents, and why each
               message went to the agent it went to (the trace's turns)
    hours      tokens per hour today, by agent (usage.jsonl)
    pipeline   Fox's job board (state.db, table jobs)
    desk       Alfred's desk: the sorted inbox, the nudges, the next check
    day        the next 24 hours: the local calendar and the scheduled work
    studio     the Mac itself: load, memory and its pressure, the GPU, disk,
               the phone, the voice, the models loaded and Fox's running job

Where a room comes from. Every line in the trace has a `type`. EVENT_ROOMS
names the room for each type the code writes; `llm`, `tool`, `tool_start` and
`step` are placed by what they did (`_llm_room`, `_tool_room`), and a type
nobody listed falls back to the agent's home room, so no step is untagged.

The rule for every panel: a store that is missing or cannot be read gives
None, never a made-up figure, and never an exception. Stores are opened
read-only, as estate/ops/housekeeping.py does, so polling this page cannot create
or change a file under the home directory.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.ops import fds, housekeeping, macstats, pricing, workshop_stats
from estate.ops import observability as obs
from estate.runtime import agents, approvals, jobs, scheduler, ship

# ---------------------------------------------------------------------------
# The rooms
# ---------------------------------------------------------------------------

STRONGROOM, SORTING, BRIEFING, OFFICE = "Strongroom", "Sorting room", "Briefing room", "Office"
LIBRARY, DRAFTING, WORKSHOP, INSPECTION = "Reference room", "Drafting room", "Workshop", "Inspection bay"
# Places a step can happen that are not one of the eight rooms on the plan.
FRONT_DOOR, IN_TRAY, MASTER_SWITCH = "Front door", "Your in-tray", "Master switch"

# The eight rooms in the page's order, with their wing: "a" is Alfred's, "f" is Fox's.
ROOMS = ((STRONGROOM, "a"), (SORTING, "a"), (BRIEFING, "a"), (OFFICE, "a"),
         (LIBRARY, "f"), (DRAFTING, "f"), (WORKSHOP, "f"), (INSPECTION, "f"))
PLACES = frozenset({name for name, _ in ROOMS} | {FRONT_DOOR, IN_TRAY, MASTER_SWITCH})
HOME_ROOM = {"alfred": OFFICE, "fox": WORKSHOP}
# Everyone who speaks on the Command channel (decision 0158).
AGENT_NAMES = ("alfred", "fox", "oracle", "gordon")
# Donna (the `oracle` profile) and Gordon each keep to a tower of their own on
# the 3D Estate; their turns are counted with Alfred's everywhere but the channel.
TOWER_ROOM = {"oracle": "The Library", "gordon": "The Precinct"}

# Stands for "the agent's own home room" in EVENT_ROOMS.
HOME = "home"
# Stands for "placed by what the step did" in EVENT_ROOMS.
BY_DETAIL = "by detail"

# Every event type the code writes to the trace, and its room. The eval
# test_command_data.py greps estate/ for the types and fails on one missing here.
EVENT_ROOMS: dict[str, str] = {
    # the message arriving and being routed
    "turn_start": FRONT_DOOR, "channel": FRONT_DOOR, "triage": FRONT_DOOR, "route": FRONT_DOOR,
    "graph_start": FRONT_DOOR, "node_start": FRONT_DOOR, "node_end": FRONT_DOOR,
    "graph_end": FRONT_DOOR, "wake_scan": FRONT_DOOR, "end_of_turn": FRONT_DOOR,
    "voice_refused": FRONT_DOOR,
    # the prompt being put together
    "skill_match": BRIEFING, "context_manifest": BRIEFING,
    # memory: the gate, its searches and what entered the prompt
    "gate": STRONGROOM, "gate_shadow": STRONGROOM, "gate_retrieved": STRONGROOM,
    "memory_query": STRONGROOM, "memory_injected": STRONGROOM, "slot": STRONGROOM,
    # after the reply: the chat sorted into facts and episodes
    "consolidation": SORTING,
    # a write held for the owner
    "approval_queued": IN_TRAY,
    # a judge's verdict on a turn
    "score": INSPECTION,
    # a subagent's progress and its model calls
    "subagent": WORKSHOP, "subagent_llm": WORKSHOP,
    # the agent at his own desk: speaking, and the bookkeeping of his own turn
    "turn_end": HOME, "receipt": HOME, "correction": HOME, "report": HOME, "stopped": HOME,
    "budget": HOME, "retry": HOME, "fallback": HOME, "config": HOME, "taint": HOME,
    "loop_guard": HOME, "charter_block": HOME, "secret_block": HOME, "search_route": HOME,
    "text": HOME, "compact": HOME, "tool_search": HOME,
    # placed by what the step did
    "llm": BY_DETAIL, "tool": BY_DETAIL, "tool_start": BY_DETAIL, "step": BY_DETAIL,
}

# What an agent is doing, said in one word, by the room his newest step is in.
DOING = {FRONT_DOOR: "listening", BRIEFING: "gathering", STRONGROOM: "remembering",
         SORTING: "sorting", OFFICE: "working", DRAFTING: "planning", WORKSHOP: "working",
         INSPECTION: "testing", LIBRARY: "reading", IN_TRAY: "waiting", MASTER_SWITCH: "merging"}

# Tools, by the room they work in.
MEMORY_TOOLS = frozenset({"search_memory", "manage_memory", "update_soul", "save_note"})
LIBRARY_TOOLS = frozenset({"recipe", "create_skill", "edit_skill"})
PLANNING_TOOLS = frozenset({"build_slices"})
CHECKING_TOOLS = frozenset({"bind_check", "health", "logs"})
SUBAGENT_TOOLS = obs.SUBAGENT_TOOLS
READING_TOOLS = frozenset({"Read", "Grep", "Glob"})
WRITING_TOOLS = frozenset({"Edit", "Write"})
REVIEWERS = ("reviewer",)
# A path in the house's written record: lessons, recipes, the journal, decisions.
LIBRARY_PATH = re.compile(r"(?:^|/)(?:docs/decisions|lessons|recipes|journal)(?:/|\.|$)|"
                          r"(?:^|/)(?:lessons|journal)\w*\.", re.IGNORECASE)
TEST_COMMAND = re.compile(r"\b(?:pytest|ruff|make\s+(?:eval|eval-changed|lint|gate))\b")
# A merge by hand, or the restart request ship.py writes after one.
MERGE_COMMAND = re.compile(r"\b(?:git\s+merge|gh\s+pr\s+merge)\b|run/restart-request")

# ---------------------------------------------------------------------------
# Routing a message: who the owner meant
# ---------------------------------------------------------------------------

NAMES = {"alfred": ("alfred",), "fox": ("fox", "lucius"), "oracle": ("donna",),
         "gordon": ("gordon", "commissioner")}
# Decision 0174: only a name, or his pick on the chip, sends a message to an
# agent other than Alfred, the rule every other door keeps (agents.route).
# Keywords and "whoever he spoke to last" sent everyday messages to a busy Fox.
RULES = {"names": NAMES}
TITLE = dict(agents.DISPLAY)
PICKED = "your pick"

# ---------------------------------------------------------------------------
# Limits
# ---------------------------------------------------------------------------

TRAIL_MAX = 4
TALKING_S = 180          # an agent talked to this recently stays at his talking post (decision 0227)
SPARK_S = 300            # an agent-to-agent pass this recent still shows as a spark
CHANNEL_MAX = 200        # today's lines, newest kept
TEXT_MAX = 2000          # one line's text
SIDE_MAX = 200           # one agent-to-agent line's text
DAY_HOURS = 24
VM_STAT_TIMEOUT = 1.0    # seconds for `vm_stat` on a Mac
VOICE_PROBE_S = 0.3      # seconds to wait for the voice service to answer
SPARK_TOOLS = {"pass_to_fox": ("alfred", "fox"), "forward": ("fox", "alfred")}
# The jobs that need the owner, and those that count as in hand.
NEEDS_YOU = (jobs.DRAFTED, jobs.NEEDS_YOU, jobs.AWAITING_MR)
IN_HAND_STAGE = {jobs.BUILDING: "build", jobs.NEEDS_YOU: "build", jobs.IN_REVIEW: "review",
                 jobs.AWAITING_MR: "merge", jobs.MERGING: "merge", jobs.RESTARTING: "merge"}


# ---------------------------------------------------------------------------
# Small readers
# ---------------------------------------------------------------------------

def _ro(path: Path) -> sqlite3.Connection | None:
    """A read-only connection to a SQLite file, or None when it is not there.
    Read-only means a missing file is never created."""
    if not path.is_file():
        return None
    try:
        return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    except sqlite3.Error:
        return None


def _rows(path: Path, sql: str, args: tuple = ()) -> list[tuple] | None:
    """Rows from a SQLite file opened read-only; None when the file or the
    table is missing or cannot be read."""
    conn = _ro(path)
    if conn is None:
        return None
    try:
        return conn.execute(sql, args).fetchall()
    except sqlite3.Error:
        return None
    finally:
        conn.close()


_LEDGER: dict[Path, tuple[tuple[int, int], list[dict]]] = {}


def _ledger(home: Path) -> list[dict] | None:
    """usage.jsonl's rows, or None when there is no ledger.

    The dashboard polls every few seconds and spend() and hours() both ask,
    so the parsed rows are kept until the file's size or mtime changes.
    Callers only read the rows."""
    path = home / "usage.jsonl"
    try:
        st = path.stat()
    except OSError:
        return None
    if not path.is_file():
        return None
    stamp = (st.st_size, st.st_mtime_ns)
    kept = _LEDGER.get(path)
    if kept and kept[0] == stamp:
        return kept[1]
    rows = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    except (OSError, UnicodeDecodeError):
        return None
    _LEDGER[path] = (stamp, rows)
    return rows


def _local(value) -> datetime | None:
    """An ISO time (a naive one is UTC, as SQLite and the trace write it) in
    local time."""
    when = obs._ts(str(value).replace(" ", "T", 1)) if value else None
    return when.astimezone() if when else None


def _today(value, now: datetime) -> bool:
    when = _local(value)
    return when is not None and when.date() == now.astimezone().date()


def _agent(value) -> str:
    return "fox" if value == agents.FOX else "alfred"


def _speaker(value) -> str:
    """Who the owner was talking to: Donna and Gordon too, not just the wing."""
    return value if value in agents.PEERS else _agent(value)


# What the owner reads as a line's sender. Donna is stored as `oracle`, so an
# old row and a new one both read "Donna" (decision 0217).
DISPLAY = {"you": "You", "owner": "You", "alfred": "Alfred", "fox": "Fox",
           "oracle": "Donna", "donna": "Donna", "gordon": "Gordon"}

# Donna's own lane turns are traced "[oracle <label>] ..." (old) or
# "[Donna <label>] ..." (decision 0217).
_LANE_TAG = re.compile(r"^\s*\[(?:oracle|donna) ([\w-]+)\]\s*", re.IGNORECASE)
_DATA_BLOCK = re.compile(r"<<<BEGIN DATA from .*?(?:<<<END DATA from [^>]*>>>|\Z)", re.DOTALL)


def display_name(key) -> str:
    """The name a chat line shows for an agent key: never `oracle`."""
    key = str(key or "").strip().lower()
    return DISPLAY.get(key, key.title())


def chat_text(text) -> str:
    """A line's text as the owner may read it: no data wrappers, no lane tag,
    and no raw JSON (a text that is a JSON list or object becomes empty)."""
    text = _LANE_TAG.sub("", _DATA_BLOCK.sub("", str(text or ""))).strip()
    if text[:1] in "[{" and text:
        try:
            json.loads(text)
            return ""
        except ValueError:
            if re.match(r"\[\s*[\"'{]", text):
                return ""
    return text


def lane_label(turn: dict) -> str | None:
    """The label of one of Donna's own lane turns (readers, the editor, the
    wild cards), or None for any other turn."""
    start = turn["events"][0] if turn.get("events") else {}
    if start.get("oracle"):
        return str(start["oracle"]).lower()
    found = _LANE_TAG.match(turn.get("message") or "")
    return found.group(1).lower() if found else None


def wildcard_text(reply) -> str:
    """Donna's wild-card reply as one sentence per card, or "" for none."""
    from estate.runtime.oracle import wildcards  # noqa: PLC0415

    return "\n".join(f"Wild card: {w['topic']}" + (f", {w['angle']}" if w["angle"] else "")
                     for w in wildcards.parse(str(reply or "")))


def _short(text, limit: int, *, one_line: bool = False) -> str:
    """`text` cut to `limit` characters; on one line when `one_line`."""
    text = " ".join(str(text or "").split()) if one_line else str(text or "").strip()
    return text if len(text) <= limit else text[:limit - 3] + "..."


# ---------------------------------------------------------------------------
# room_of: where one trace step happened
# ---------------------------------------------------------------------------

def _subagent_kind(args) -> str:
    if isinstance(args, dict):
        return str(args.get("subagent_type") or "")
    found = re.search(r'"subagent_type":\s*"([^"]*)"', str(args or ""))
    return found.group(1) if found else ""


def _path_of(args) -> str:
    if isinstance(args, dict):
        return " ".join(str(args.get(k) or "") for k in ("file_path", "path", "pattern", "notebook_path"))
    return str(args or "")


def _tool_room(name: str, args, agent: str) -> str:
    """The room of one tool call, by what it did."""
    home = HOME_ROOM.get(agent, OFFICE)
    if name == ship.MERGE_TOOL:
        return MASTER_SWITCH
    if name in MEMORY_TOOLS or obs.span_kind(name) in ("retrieval", "memory_write") \
            or name.startswith(obs.ESTATE_MEMORY_PREFIX):
        return STRONGROOM
    if agent != "fox":
        return home   # every other tool call of Alfred's is made in the Office: Fox's wing is Fox's
    if name == "Bash" or name == "run_command":
        command = workshop_stats.command_of(args)
        if TEST_COMMAND.search(command):
            return INSPECTION
        if MERGE_COMMAND.search(command):
            return MASTER_SWITCH
        return WORKSHOP if name == "Bash" else home
    if name in SUBAGENT_TOOLS:
        return INSPECTION if _subagent_kind(args) in REVIEWERS else WORKSHOP
    if name in LIBRARY_TOOLS:
        return LIBRARY
    if name in READING_TOOLS or name in WRITING_TOOLS:
        if LIBRARY_PATH.search(_path_of(args)):
            return LIBRARY
        return DRAFTING if name in READING_TOOLS else WORKSHOP
    if name in PLANNING_TOOLS:
        return DRAFTING
    if name in CHECKING_TOOLS:
        return INSPECTION
    return home


def _llm_room(event: dict, agent: str) -> str:
    """The room of one model call, by its `kind`: the side calls have rooms
    of their own, and the agent's own answer is made at his desk."""
    kind = event.get("kind")
    if kind == "gate":
        return STRONGROOM
    if kind == "consolidation":
        return SORTING
    if kind == "triage":
        return FRONT_DOOR
    if kind == "subagent":
        return WORKSHOP
    return HOME_ROOM.get(agent, OFFICE)


def room_of(event: dict, agent: str) -> str:
    """The room one trace event happened in, for `agent` ("alfred" or "fox").
    An event type nobody placed is at the agent's home room."""
    home = HOME_ROOM.get(agent, OFFICE)
    kind = str((event or {}).get("type") or "")
    room = EVENT_ROOMS.get(kind, HOME)
    if room == BY_DETAIL:
        if kind == "llm":
            return _llm_room(event, agent)
        return _tool_room(str(event.get("tool") or ""), event.get("args"), agent)
    return home if room == HOME else room


# ---------------------------------------------------------------------------
# The turns in the trace
# ---------------------------------------------------------------------------

def _turns(events: list[dict]) -> tuple[dict[str, dict], list[str]]:
    """Every turn in the trace by id, and the ids oldest first. A turn holds
    its agent, its start, its end (or None), its message, its reply, its
    channel, its events in order, the model of its newest loop call and the
    approvals it asked for.

    Alfred and Fox write to the same file at once, so a line with no turn_id
    is joined to the newest open turn of the agent who wrote it."""
    turns: dict[str, dict] = {}
    order: list[str] = []
    current: dict[str, str] = {}
    for ev in events:
        kind = ev.get("type")
        agent = _agent(ev.get("agent"))
        # open turns are kept per speaker, so Donna's and Gordon's never take Alfred's id-less lines
        who = _speaker(ev.get("agent"))
        if kind == "turn_start":
            turn_id = str(ev.get("turn_id") or f"turn-{len(order)}")
            turns[turn_id] = {"id": turn_id, "agent": agent, "who": who,
                              "start": ev.get("ts"), "end": None,
                              "message": str(ev.get("user_message") or ""), "reply": None,
                              "channel": None, "events": [ev], "model": None, "sent_down": "",
                              "approvals": []}
            order.append(turn_id)
            current[who] = turn_id
            continue
        turn = turns.get(str(ev.get("turn_id") or "")) or turns.get(current.get(who, ""))
        if turn is None:
            continue
        turn["events"].append(ev)
        if kind == "turn_end":
            turn["end"], turn["reply"] = ev.get("ts"), str(ev.get("reply") or "")
            if current.get(who) == turn["id"]:
                current.pop(who)
        elif kind == "channel":
            turn["channel"] = ev.get("channel")
        elif kind == "fallback":
            turn["sent_down"] = str(ev.get("to") or "")
        elif kind == "llm" and ev.get("kind") in housekeeping.LOOP_CALLS:
            model = turn["sent_down"] or str(ev.get("model") or "")
            turn["sent_down"] = ""
            turn["model"] = model or turn["model"]
        elif kind == "approval_queued" and ev.get("id") is not None:
            turn["approvals"].append(ev.get("id"))
    return turns, order


# ---------------------------------------------------------------------------
# The estate: rooms, agents, sparks
# ---------------------------------------------------------------------------

def _trail(rooms: list[str]) -> list[str]:
    """Up to TRAIL_MAX distinct rooms, oldest first, ending where he is."""
    out: list[str] = []
    for room in reversed(rooms):
        if room not in out:
            out.append(room)
        if len(out) == TRAIL_MAX:
            break
    return list(reversed(out))


def _talked_to(start: dict, ended, now: datetime) -> bool:
    """A conversation turn that ended within TALKING_S: the agent is still in it."""
    when = obs._ts(ended)
    return when is not None and 0 <= (now - when).total_seconds() <= TALKING_S \
        and not start.get("job") and not start.get("oracle") and not start.get("pr")


def _tower_label(agent: str, start: dict) -> str | None:
    """What Donna's or Gordon's open turn is doing, from its own turn_start:
    the PR, her run's lane, or a talk. None when the turn_start says none of
    these, so no label is made up."""
    if agent == agents.GORDON and start.get("pr"):
        return f"reviewing PR {start['pr']}"
    run = str(start.get("oracle") or "")
    if run.startswith("reader:"):
        return f"reading, {run.split(':', 1)[1]} desk"
    if run == "editor":
        return "editing the brief"
    if run == "wildcards":
        return "finding wildcards"
    if run:
        return run              # a lane this table does not know yet, as she named it
    if start.get("talk"):
        return "talking"
    return None


def _tower(events: list[dict], agent: str, now: datetime) -> dict:
    """Donna or Gordon: always in his or her own tower, active while a turn
    of theirs is open and fresh (a turn_start with no turn_end after it), or
    while a talk with them ended within TALKING_S."""
    room = TOWER_ROOM[agent]
    open_starts: dict[str, dict] = {}
    last_talk_end = None
    for ev in events:
        if ev.get("agent") != agent:
            continue
        turn_id = str(ev.get("turn_id") or "")
        if ev.get("type") == "turn_start":
            open_starts[turn_id] = ev
        elif ev.get("type") == "turn_end":
            start = open_starts.pop(turn_id, None)
            if start is not None and start.get("talk"):
                last_talk_end = ev.get("ts")
    fresh = [s for s in open_starts.values() if housekeeping._fresh(s.get("ts"), now)]
    if fresh:
        return {"room": room, "trail": [room], "active": True, "doing": _tower_label(agent, fresh[-1])}
    if last_talk_end is not None and _talked_to({}, last_talk_end, now):
        return {"room": room, "trail": [room], "active": True, "doing": "listening"}
    return {"room": room, "trail": [room], "active": False, "doing": None}


def _live(mine: list[dict], agent: str, now: datetime, busy: bool) -> list[dict]:
    """His open turns that still count, oldest first: each fresh one, and for
    Fox while a lane is held, each build turn past the crashed-turn mark, the
    newest per job (a build can run past ten minutes); turns with no job
    count together as one lane, the newest of them. Fox runs one turn per lane (decision 0211),
    so two lanes give two."""
    out, jobs_seen = [], set()
    for turn in reversed(mine):
        if turn["end"] is not None:
            continue
        job = turn["events"][0].get("job")
        fresh = housekeeping._fresh(turn["start"], now)
        if not (fresh or (agent == "fox" and busy and job not in jobs_seen)):
            continue
        out.append(turn)
        jobs_seen.add(job)
    return list(reversed(out))


def _lane_label(turn: dict, agent: str) -> str | None:
    word = DOING.get(room_of(turn["events"][-1], agent))
    job = turn["events"][0].get("job")
    return f"job {job}, {word}" if job and word else word


def _where(turns: dict, order: list[str], agent: str, now: datetime, busy: bool) -> dict:
    home = HOME_ROOM[agent]
    # "who" keeps Donna's and Gordon's turns out of Alfred's place
    mine = [turns[t] for t in order if turns[t]["who"] == agent]
    live = _live(mine, agent, now, busy)
    if not live:
        ended = next((t for t in reversed(mine) if t["end"] is not None), None)
        start = ended["events"][0] if ended else {}
        talk = agent == "alfred" or start.get("talk")
        if ended is not None and talk and _talked_to(start, ended["end"], now):
            return {"room": home, "trail": [home], "active": True, "doing": "listening"}
        return {"room": home, "trail": [home], "active": False, "doing": None}
    # He stands where his newest lane is; the label names every lane's job and step
    rooms = [room_of(ev, agent) for ev in live[-1]["events"]]
    labels = list(dict.fromkeys(x for x in (_lane_label(t, agent) for t in live) if x))
    return {"room": rooms[-1], "trail": _trail(rooms), "active": True,
            "doing": "; ".join(labels) or None}


def _count(path: Path, sql: str, args: tuple = ()) -> int | None:
    rows = _rows(path, sql, args)
    return int(rows[0][0]) if rows else None


def _idle(home: Path) -> dict[str, str | None]:
    """A short real line for each room when nobody is in it, or None."""
    state = home / "state.db"
    facts = _count(state, "SELECT COUNT(*) FROM facts")
    unsorted = _count(state, "SELECT COUNT(*) FROM chat_log WHERE consolidated = 0")
    drafted = _count(state, "SELECT COUNT(*) FROM jobs WHERE status = ?", (jobs.DRAFTED,))
    queued = _count(state, "SELECT COUNT(*) FROM jobs WHERE status = ?", (jobs.QUEUED,))
    passing = _tests_passing(home)
    return {STRONGROOM: f"{facts:,} facts kept" if facts is not None else None,
            SORTING: f"{unsorted:,} lines to sort" if unsorted is not None else None,
            DRAFTING: f"{drafted} drafted" if drafted else None,
            WORKSHOP: f"{queued} queued" if queued else None,
            INSPECTION: f"{passing:,} tests passing" if passing is not None else None}


def _sparks(events: list[dict], now: datetime) -> list[dict]:
    """Work passed between the agents in the last SPARK_S seconds."""
    out = []
    for ev in events:
        if ev.get("type") != "tool" or ev.get("tool") not in SPARK_TOOLS:
            continue
        when = obs._ts(ev.get("ts"))
        if when is None or not 0 <= (now - when).total_seconds() <= SPARK_S:
            continue
        frm, to = SPARK_TOOLS[ev["tool"]]
        out.append({"from": frm, "to": to, "from_room": HOME_ROOM[frm], "to_room": HOME_ROOM[to],
                    "ts": ev.get("ts")})
    return out


def _estate(home: Path, turns: dict, order: list[str], events: list[dict], now: datetime,
            fox_busy: bool, waiting: list[dict] | None) -> dict:
    try:
        idle = _idle(home)
    except Exception:
        idle = {}
    return {"rooms": [{"name": name, "wing": wing, "idle": idle.get(name)} for name, wing in ROOMS],
            "agents": {**{a: _where(turns, order, a, now, fox_busy) for a in HOME_ROOM},
                       **{a: _tower(events, a, now) for a in TOWER_ROOM}},
            "sparks": _sparks(events, now),
            # None when the queue cannot be read: the in-tray then shows no count
            "waiting": None if waiting is None else len(waiting)}


# ---------------------------------------------------------------------------
# The in-tray
# ---------------------------------------------------------------------------

def _to(tool: str) -> str | None:
    if tool == ship.MERGE_TOOL:
        return "the live Estate"
    if tool in approvals.OUTBOUND:
        return "outside"
    if tool in approvals.PERSISTENT:
        return "memory"
    return None


def waiting_list(home: Path, turns: dict) -> list[dict] | None:
    """Every request in approvals.db still pending, oldest first, and who
    asked: the agent whose turn queued it (a merge card is always Fox's)."""
    rows = _rows(home / approvals.FILE,
                 "SELECT id, tool, summary, created_at, turn_id, args FROM requests WHERE status = ? "
                 "ORDER BY id", (approvals.PENDING,))
    if rows is None:
        return None
    out = []
    for request_id, tool, summary, created, turn_id, args in rows:
        turn = turns.get(turn_id or "")
        who = "fox" if tool == ship.MERGE_TOOL else (turn["agent"] if turn else "alfred")
        if tool == ship.MERGE_TOOL:
            # a merge card in plain words, from its whole arguments: the stored
            # summary is cut at its length cap (approvals.merge_sentence)
            try:
                summary = approvals.merge_sentence(json.loads(args or "{}"))
            except (ValueError, TypeError, AttributeError):
                summary = "Fox wants to merge a change."
        out.append({"id": request_id, "from": who, "to": _to(tool), "summary": summary or "",
                    "asked_at": created, "tool": tool})
    return out


# ---------------------------------------------------------------------------
# Spend and hours
# ---------------------------------------------------------------------------

def _api_usd(row: dict) -> float:
    """One ledger row at API rates: a plan call is priced at list price
    (decision 0026), any other at the rate it was charged at."""
    usage = {"in": int(row.get("in") or 0), "out": int(row.get("out") or 0)}
    if row.get("provider") == pricing.PLAN:
        return pricing.api_equivalent(str(row.get("model") or ""), usage)["usd"]
    return obs.llm_cost(str(row.get("provider") or ""), str(row.get("model") or ""), usage)


def spend(home: Path, events: list[dict], now: datetime) -> dict | None:
    """Today's tokens and dollars, by agent, from usage.jsonl."""
    rows = _ledger(home)
    if rows is None:
        return None
    by_agent = {a: {"tokens": 0, "api_usd": 0.0} for a in HOME_ROOM}
    for row in rows:
        if not _today(row.get("ts"), now):
            continue
        mine = by_agent[_agent(row.get("agent"))]
        mine["tokens"] += int(row.get("in") or 0) + int(row.get("out") or 0)
        mine["api_usd"] += _api_usd(row)
    for mine in by_agent.values():
        mine["api_usd"] = round(mine["api_usd"], 6)
    local = now.astimezone()
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        charged = obs.spend_totals(obs.spend_items(home, events), start, events)["charged_usd"]
    except Exception:
        charged = None
    return {"tokens": sum(m["tokens"] for m in by_agent.values()),
            "limit": pricing.daily_limit(),
            "api_usd": round(sum(m["api_usd"] for m in by_agent.values()), 6),
            "spent_usd": charged, "by_agent": by_agent}


HOURS = 24


def hours(home: Path, now: datetime) -> list[dict] | None:
    """Tokens per local hour over the last 24 hours, oldest first, by agent.
    Always 24 slots: just after midnight, today's one hour drawn alone filled
    the whole chart as one white block."""
    rows = _ledger(home)
    if rows is None:
        return None
    top = now.astimezone().replace(minute=0, second=0, microsecond=0)
    start = top - timedelta(hours=HOURS - 1)
    out = [{"hour": (start + timedelta(hours=i)).hour, "alfred": 0, "fox": 0} for i in range(HOURS)]
    for row in rows:
        when = _local(row.get("ts"))
        if when is None or not start <= when < top + timedelta(hours=1):
            continue
        slot = int((when - start).total_seconds() // 3600)
        out[slot][_agent(row.get("agent"))] += int(row.get("in") or 0) + int(row.get("out") or 0)
    return out


# ---------------------------------------------------------------------------
# The channel
# ---------------------------------------------------------------------------

def route_guess(text: str, rules: dict | None = None) -> tuple[str, str]:
    """Who a message is for, and why, in the owner's own terms: a name at
    the start ('you named Fox'), else Alfred, the house's front door
    (decision 0174)."""
    rules = rules or RULES
    text = text or ""
    for agent, names in rules.get("names", {}).items():
        for name in names:
            if re.match(rf"\s*(?:/|mr\.?\s+)?{re.escape(name)}\b", text, re.IGNORECASE):
                return agent, f"you named {TITLE.get(agent, agent)}"
    return "alfred", "Alfred answers first"


def line_reason(text: str, agent: str) -> str:
    """Why the owner's message went to `agent`: route_guess's reason when it
    would have chosen him too, else 'your pick'."""
    guess, why = route_guess(text, RULES)
    return why if guess == agent else PICKED


def _owner_turn(turn: dict) -> bool:
    """A turn the owner started: not one the house ran for itself."""
    from estate.gateway import door  # noqa: PLC0415 -- the gateway is only needed here

    return turn["channel"] not in door.INTERNAL


def _owner_lines(turns: dict, order: list[str], waiting: list[dict] | None,
                 now: datetime) -> tuple[list[dict], str | None]:
    """Today's lines between the owner and an agent, and whom he spoke to last."""
    pending = {w["id"] for w in waiting or []}
    lines, last = [], None
    for turn_id in order:
        turn = turns[turn_id]
        if not _today(turn["start"], now) or not _owner_turn(turn):
            continue
        label = lane_label(turn)
        if label is not None:
            # Donna's own work, not the owner's turn: only the wild cards make a line.
            said = wildcard_text(turn["reply"]) if label == "wildcards" and turn["end"] else ""
            if said:
                lines.append({"id": f"{turn_id}:out", "ts": turn["end"], "from": agents.ORACLE,
                              "to": "you", "text": _short(said, TEXT_MAX), "why": None,
                              "model": None, "model_tag": None, "side": True, "approval": None})
            continue
        agent = turn.get("who") or turn["agent"]
        lines.append({"id": f"{turn_id}:in", "ts": turn["start"], "from": "you", "to": agent,
                      "text": _short(chat_text(turn["message"]), TEXT_MAX),
                      "why": line_reason(turn["message"], agent),
                      "model": None, "model_tag": None, "side": False, "approval": None})
        last = agent
        if turn["end"] is not None:
            asked = next((a for a in reversed(turn["approvals"]) if a in pending), None)
            lines.append({"id": f"{turn_id}:out", "ts": turn["end"], "from": agent, "to": "you",
                          "text": _short(chat_text(turn["reply"]), TEXT_MAX), "why": None,
                          "model": turn["model"],
                          "model_tag": housekeeping.model_tag(turn["model"]) if turn["model"] else None,
                          "side": False, "approval": asked})
    return lines, last


def _when(line: dict) -> str:
    """A line's time as a UTC ISO string, for ordering the merged stream."""
    when = _local(line.get("ts"))
    return when.astimezone(UTC).isoformat() if when else ""


def channel(home: Path, turns: dict, order: list[str], waiting: list[dict] | None,
            now: datetime) -> dict:
    """Today's lines oldest first: the owner's, and the agents' to each other
    (groupchat.py, decision 0158); the routing rules, and each agent's model."""
    from estate.ops import groupchat  # noqa: PLC0415 -- groupchat imports this module

    models = {a: None for a in AGENT_NAMES}
    for turn_id in order:
        turn = turns[turn_id]
        if turn["model"]:
            models[turn.get("who") or turn["agent"]] = housekeeping.model_tag(turn["model"])
    lines, _ = _owner_lines(turns, order, waiting, now)
    lines = sorted(lines + _safe(lambda: groupchat.lines(home, turns, now), []), key=_when)
    lines = [line for line in lines if line["text"]]   # nothing left once cleaned: no empty bubble
    for line in lines:
        line["name"], line["to_name"] = display_name(line["from"]), display_name(line["to"])
    return {"lines": lines[-CHANNEL_MAX:],
            "routing": {"names": {a: list(n) for a, n in NAMES.items()}},
            "models": models}


# ---------------------------------------------------------------------------
# Fox's pipeline
# ---------------------------------------------------------------------------

def _title(brief_text: str, contract: str) -> str:
    try:
        goal = (json.loads(contract) or {}).get("goal") if contract else None
    except ValueError:
        goal = None
    return _short(goal or brief_text, 100, one_line=True)


def pipeline(home: Path, fox_room: str | None, now: datetime) -> dict | None:
    """Fox's job board in counts, and his job in hand with its stage."""
    rows = _rows(home / "state.db", "SELECT id, brief, status, contract, updated_at, ended_at "
                                    "FROM jobs WHERE agent = 'fox' ORDER BY id DESC")
    if rows is None:
        return None
    count = {s: 0 for s in jobs.WORDS}
    shipped = 0
    job = None
    running = []
    for job_id, brief_text, status, contract, updated, ended in rows:
        if status == jobs.BUILDING:
            running.insert(0, {"id": job_id, "title": _title(brief_text or "", contract or "")})
        count[status] = count.get(status, 0) + 1
        if status == jobs.LIVE and _today(ended or updated, now):
            shipped += 1
        if job is None and status in IN_HAND_STAGE:
            stage = IN_HAND_STAGE[status]
            if status == jobs.BUILDING and fox_room in (DRAFTING, INSPECTION):
                stage = "plan" if fox_room == DRAFTING else "test"
            job = {"id": job_id, "title": _title(brief_text or "", contract or ""), "stage": stage}
    return {"queued": count[jobs.QUEUED], "building": count[jobs.BUILDING],
            "needs_you": sum(count[s] for s in NEEDS_YOU), "shipped": shipped, "job": job,
            "running": running}


# ---------------------------------------------------------------------------
# Alfred's desk
# ---------------------------------------------------------------------------

def _next_check(home: Path, now: datetime) -> dict | None:
    """The next scheduled check due, by its name and time, or None when the
    scheduler is off or no check is listed."""
    if not scheduler.scheduler_on():
        return None
    checks, _ = scheduler.load_checks(home)
    runs = _rows(home / scheduler.NUDGES_FILE, "SELECT name, last_run FROM runs") or []
    last = {name: scheduler._aware(at) for name, at in runs}
    best = None
    for check in checks:
        due = _due(check, last.get(check.name), now)
        if due is not None and (best is None or due < best[0]):
            best = (due, check.name)
    return {"name": best[1], "at": best[0].isoformat(timespec="seconds")} if best else None


def _due(check, last: datetime | None, now: datetime) -> datetime | None:
    """When one check next runs: its daily slot, or its last run plus its
    interval (now, when it has never run)."""
    if check.at:
        slot = scheduler._slot(check, now)
        return slot if (now < slot and (last is None or last < slot)) else slot + timedelta(days=1)
    if last is None:
        return now
    return max(now, last + timedelta(minutes=check.every or 1))


def desk(home: Path, now: datetime) -> dict | None:
    """The inbox sorter's counts, the unseen nudges and the next check."""
    from estate.runtime import inbox_sorter  # noqa: PLC0415

    mail = _rows(home / inbox_sorter.FILE, "SELECT category, COUNT(*) FROM sorted GROUP BY category")
    nudges = _count(home / scheduler.NUDGES_FILE, "SELECT COUNT(*) FROM nudges WHERE seen = 0")
    try:
        nxt = _next_check(home, now)
    except Exception:
        nxt = None
    by = dict(mail) if mail is not None else None
    out = {"sorted": sum(by.values()) if by is not None else None,
           # flagged: mail worth a look, everything but newsletters and noise
           "flagged": (sum(n for c, n in by.items() if c not in ("newsletters", "noise"))
                       if by is not None else None),
           "needs_you": by.get("reply", 0) if by is not None else None,
           "nudges": nudges, "next": nxt}
    return out if any(v is not None for v in out.values()) else None


# ---------------------------------------------------------------------------
# The day ahead
# ---------------------------------------------------------------------------

def day(home: Path, now: datetime) -> dict | None:
    """The next 24 hours: the local calendar (state.db, no network and no
    permission prompt) and each agent's scheduled work with a time."""
    end = now + timedelta(hours=DAY_HOURS)
    rows = _rows(home / "state.db", 'SELECT title, start, "end" FROM calendar_events ORDER BY start')
    events = []
    for title, start, finish in rows or []:
        when = scheduler._aware(start)
        if when is not None and now <= when <= end:
            events.append({"who": "you", "title": str(title or ""), "start": when.isoformat(),
                           "end": str(finish) if finish else None})
    scheduled = False
    if scheduler.scheduler_on():
        checks, _ = scheduler.load_checks(home)
        runs = _rows(home / scheduler.NUDGES_FILE, "SELECT name, last_run FROM runs") or []
        last = {name: scheduler._aware(at) for name, at in runs}
        for check in checks:
            if not (check.at or check.run == "fox_audit"):
                continue   # the every-few-minutes checks would fill the day
            scheduled = True
            due = _due(check, last.get(check.name), now)
            if due is not None and due <= end:
                events.append({"who": "fox" if check.run == "fox_audit" else "alfred",
                               "title": "Overnight audit" if check.run == "fox_audit" else check.name,
                               "start": due.isoformat(timespec="seconds"), "end": None})
    if rows is None and not scheduled:
        return None
    events.sort(key=lambda e: e["start"])
    # The house has no setting for quiet hours (estate/ops/phone.py QUIET_HOURS
    # is a fixed band for the dial), so none is shown.
    return {"events": events, "quiet": None}


# ---------------------------------------------------------------------------
# The studio: the Mac
# ---------------------------------------------------------------------------

def _pct(value: float) -> int:
    return max(0, min(100, round(value)))


def _cpu() -> int | None:
    try:
        return _pct(os.getloadavg()[0] / (os.cpu_count() or 1) * 100)
    except (OSError, AttributeError):
        return None


def _memory() -> int | None:
    """Memory in use, from /proc/meminfo or `vm_stat`, else None."""
    meminfo = Path("/proc/meminfo")
    try:
        if meminfo.is_file():
            got = {k: int(v.split()[0]) for k, v in
                   (line.split(":", 1) for line in meminfo.read_text().splitlines() if ":" in line)}
            return _pct((1 - got["MemAvailable"] / got["MemTotal"]) * 100)
        if sys.platform != "darwin":
            return None
        out = subprocess.run(["vm_stat"], capture_output=True, text=True,  # noqa: S607
                             timeout=VM_STAT_TIMEOUT, check=False).stdout
    except (OSError, ValueError, KeyError, ZeroDivisionError, subprocess.TimeoutExpired):
        return None
    pages = {m.group(1): int(m.group(2))
             for m in re.finditer(r'^"?([^:"]+)"?:\s+(\d+)\.', out, re.MULTILINE)}
    used = sum(pages.get(k, 0) for k in ("Pages active", "Pages wired down",
                                         "Pages occupied by compressor"))
    total = used + sum(pages.get(k, 0) for k in ("Pages free", "Pages inactive", "Pages speculative"))
    return _pct(used / total * 100) if total else None


def _storage(home: Path) -> int | None:
    try:
        usage = shutil.disk_usage(home if home.exists() else Path(home.anchor or "/"))
    except OSError:
        return None
    return _pct(usage.used / usage.total * 100) if usage.total else None


def _phone(home: Path) -> bool | None:
    """Whether a phone holds a live key; None with no phones file."""
    path = home / "phones.json"
    if not path.is_file():
        return None
    try:
        phones = (json.loads(path.read_text(encoding="utf-8") or "{}") or {}).get("phones", [])
    except (OSError, ValueError, AttributeError):
        return None
    return any(isinstance(p, dict) and not p.get("revoked") for p in phones)


def _voice() -> bool | None:
    """Whether the voice service answers on this Mac; None when none is listed."""
    from estate import services  # noqa: PLC0415

    try:
        listed = services.load().get("voice")
    except (OSError, ValueError, KeyError):
        return None
    return services.is_up(listed.url, timeout=VOICE_PROBE_S) if listed and listed.url else None


def _tests_passing(home: Path) -> int | None:
    """The newest eval run's passed count: self/scoreboard.json, else the
    regression runs in self/self.db."""
    try:
        board = json.loads((home / "self" / "scoreboard.json").read_text(encoding="utf-8"))
        run = (board or {}).get("run")
        if isinstance(run, dict) and run.get("passed") is not None:
            return int(run["passed"])
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    rows = _rows(home / "self" / "self.db",
                 "SELECT passed FROM eval_runs WHERE suite = 'regression' ORDER BY id DESC LIMIT 1")
    return int(rows[0][0]) if rows else None


def studio(home: Path, now: datetime, started: datetime | None, stt: str | None = None) -> dict:
    """The Mac. `stt` is the speech-to-text model the server holds loaded."""
    uptime = None
    if started is not None:
        begun = started if started.tzinfo else started.replace(tzinfo=UTC)
        uptime = max(0, int((now - begun).total_seconds()))
    return {"cpu": _safe(_cpu), "memory": _safe(_memory), "storage": _safe(lambda: _storage(home)),
            "phone": _safe(lambda: _phone(home)), "voice": _safe(_voice),
            "tests_passing": _safe(lambda: _tests_passing(home)), "uptime_s": uptime,
            # decision 0159, each absent when it cannot be read
            "pressure": _safe(macstats.pressure), "gpu": _safe(macstats.gpu),
            "models": _safe(lambda: macstats.models(stt), []),
            "job": _safe(lambda: macstats.fox_job(home, now)),
            # decision 0246: open file descriptors; warns in the log past 70%
            "fds": _safe(fds.check)}


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------

def _safe(read, default=None):
    """One panel's read. A store that fails gives `default`, never an error."""
    try:
        return read()
    except Exception:
        return default


def payload(home: Path, *, fox_busy: bool = False, now: datetime | None = None,
            started: datetime | None = None, stt: str | None = None) -> dict:
    """GET /api/command: everything the Command page draws. `fox_busy` is
    whether Fox's lane is held, `started` when the server started and `stt`
    the speech-to-text model it holds, which only the server knows."""
    home = Path(home)
    now = now or datetime.now(UTC)
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    events = _safe(lambda: obs.read_events(home)[0], [])
    turns, order = _safe(lambda: _turns(events), ({}, []))
    waiting = _safe(lambda: waiting_list(home, turns))
    places = _safe(lambda: _estate(home, turns, order, events, now, fox_busy, waiting))
    fox = ((places or {}).get("agents") or {}).get("fox") or {}
    fox_room = fox.get("room") if fox.get("active") else None
    return {
        "now": now.isoformat(timespec="seconds"),
        "estate": places,
        "waiting": waiting,
        "spend": _safe(lambda: spend(home, events, now)),
        "channel": _safe(lambda: channel(home, turns, order, waiting, now)),
        "hours": _safe(lambda: hours(home, now)),
        "pipeline": _safe(lambda: pipeline(home, fox_room, now)),
        "desk": _safe(lambda: desk(home, now)),
        "day": _safe(lambda: day(home, now)),
        "studio": _safe(lambda: studio(home, now, started, stt)),
    }
