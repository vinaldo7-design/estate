"""DETERMINISTIC EVAL: the Traces page's data (decision 0089).

estate/ops/logbook.py reads the trace, the context manifests and the usage
ledger for the Estate's Traces tab. These cases build each store by hand in a
temporary home, with made-up text, and check that every panel is real or
None, that the answer has exactly the shape the decision gives, and that
reading never writes. No network, no model."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from estate.ops import command, logbook
from estate.ops import observability as obs

KEYS = {"now", "logbook", "tools", "turn", "numbers", "slowest", "paths", "doors", "hours"}
PANELS = KEYS - {"now"}
ROW_KEYS = {"n", "kind", "indent", "label", "room", "at_ms", "ms", "tokens_in", "tokens_out", "ok"}
TURN_KEYS = {"id", "agent", "title", "at", "ms", "open", "model", "channel", "job", "span_ms",
             "rows", "workers", "context", "reply"}
LOGBOOK_KEYS = {"id", "at", "agent", "title", "ms", "tokens", "open", "job"}
HALF = 30_000    # half a minute in milliseconds: every made-up gap below is a multiple of it


def _now() -> datetime:
    """Local noon today, so every made-up time below falls on the same local day."""
    return datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0).astimezone(UTC)


def _at(now: datetime, minutes: float) -> str:
    return (now - timedelta(minutes=minutes)).isoformat(timespec="milliseconds")


def _jsonl(path: Path, lines: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for line in lines:
            f.write(json.dumps(line) + "\n")


def _trace(home: Path, lines: list[dict]) -> None:
    _jsonl(home / "traces" / f"{datetime.now():%Y-%m-%d}.jsonl", lines)


def _manifests(home: Path, lines: list[dict]) -> None:
    _jsonl(home / "traces" / "manifests" / f"{datetime.now():%Y-%m-%d}.jsonl", lines)


def _row(kind: str, label: str, room: str, at_ms, ms, *, n=None, tokens=(None, None), ok=None) -> dict:
    return {"n": n, "kind": kind, "indent": kind == "tool", "label": label, "room": room,
            "at_ms": at_ms, "ms": ms, "tokens_in": tokens[0], "tokens_out": tokens[1], "ok": ok}


def _whole_turn(now: datetime) -> list[dict]:
    """One closed turn of Alfred's: the front door, the gate, two loops with
    two tools (one failed) and the reply."""
    def line(kind: str, minutes: float, /, **more) -> dict:   # "/" so a line may carry its own kind=
        return {"type": kind, "turn_id": "t_a1", "agent": "alfred", "ts": _at(now, minutes), **more}

    return [
        line("turn_start", 10, user_message="What is the  weather\nin Testville?"),
        line("channel", 10, channel="dashboard", trust="owner-mac"),
        line("skill_match", 9.5, skills=["weather"]),
        line("gate", 9, decision="search"),
        line("memory_query", 9, query="Testville"),
        line("llm", 8.5, kind="gate", model="made-up-small", usage={"in": 100, "out": 10}),
        line("llm", 8, kind="loop", model="claude-opus-5-5", usage={"in": 1000, "out": 50}),
        line("tool", 7.5, tool="get_weather", args={"place": "Testville"}, ok=True, duration_ms=1200),
        line("tool", 7, tool="search_memory", args={"query": "Testville"}, ok=False),
        line("llm", 6.5, model="claude-opus-5-5", usage={"in": 1500, "out": 200}),
        line("turn_end", 6, reply="Mild and dry in Testville."),
    ]


# ---------------------------------------------------------------------------
# The empty home
# ---------------------------------------------------------------------------

def test_an_empty_home_gives_every_key_and_no_figure(tmp_path):
    now = _now()
    out = logbook.payload(tmp_path, now=now)
    assert set(out) == KEYS
    assert list(tmp_path.iterdir()) == []          # reading wrote nothing
    assert out["now"] == now.isoformat(timespec="seconds")
    for panel in PANELS:
        assert out[panel] is None, panel
    assert logbook.payload(tmp_path, turn_id="t_nowhere", now=now)["turn"] is None
    assert list(tmp_path.iterdir()) == []
    json.dumps(out)


def test_a_trace_folder_with_no_turn_gives_empty_panels_not_none(tmp_path):
    (tmp_path / "traces").mkdir()
    out = logbook.payload(tmp_path, now=_now())
    assert set(out) == KEYS and out["turn"] is None
    assert out["logbook"] == [] and out["tools"] == [] and out["slowest"] == []
    assert out["paths"] == [] and out["doors"] == []
    assert out["numbers"] == {"turns": 0, "tool_calls": 0, "failed_steps": 0, "tokens": 0,
                              "api_usd": None, "typical_ms": None}
    assert out["hours"] == [{"hour": h, "alfred": 0, "fox": 0} for h in range(24)]
    assert [p.name for p in tmp_path.iterdir()] == ["traces"]
    assert list((tmp_path / "traces").iterdir()) == []


# ---------------------------------------------------------------------------
# One whole turn
# ---------------------------------------------------------------------------

def test_a_whole_turn_gives_its_rows_timing_tokens_and_numbers(tmp_path):
    now = _now()
    _trace(tmp_path, _whole_turn(now))
    out = logbook.payload(tmp_path, now=now)
    assert set(out) == KEYS
    turn = out["turn"]
    assert set(turn) == TURN_KEYS and all(set(r) == ROW_KEYS for r in turn["rows"])
    assert turn["rows"] == [
        _row("place", "Front door", "Front door", 0, None),
        _row("place", "Briefing room", "Briefing room", 0, HALF),
        _row("place", "Strongroom", "Strongroom", HALF, HALF),     # the gate and its search, merged
        _row("side", "gate", "Strongroom", 2 * HALF, HALF, tokens=(100, 10)),
        _row("loop", "claude-opus-5-5", "Office", 3 * HALF, HALF, n=1, tokens=(1000, 50)),
        _row("tool", "get_weather", "Office", 4 * HALF, 1200, ok=True),      # its own duration wins
        _row("tool", "search_memory", "Strongroom", 5 * HALF, HALF, ok=False),
        _row("loop", "claude-opus-5-5", "Office", 6 * HALF, HALF, n=2, tokens=(1500, 200)),
        _row("speaking", "Speaking", "Office", 7 * HALF, HALF),
    ]
    assert turn["id"] == "t_a1" and turn["agent"] == "alfred" and turn["open"] is False
    assert turn["title"] == "What is the weather in Testville?"
    assert turn["at"] == command._local(_at(now, 10)).isoformat(timespec="seconds")
    assert turn["ms"] == turn["span_ms"] == 8 * HALF
    assert turn["model"] == "claude-opus-5-5" and turn["channel"] == "dashboard"
    assert turn["job"] is None and turn["workers"] == []
    assert turn["context"] is None, "no manifest was recorded, as for a turn on the plan"
    assert turn["reply"] == "Mild and dry in Testville."

    assert out["logbook"] == [{"id": "t_a1", "at": turn["at"], "agent": "alfred", "title": turn["title"],
                               "ms": 8 * HALF, "tokens": 2860, "open": False, "job": None}]
    assert out["tools"] == [{"tool": "get_weather", "calls": 1, "failed": 0},
                            {"tool": "search_memory", "calls": 1, "failed": 1}]
    assert out["numbers"] == {"turns": 1, "tool_calls": 2, "failed_steps": 1, "tokens": 2860,
                              "api_usd": None, "typical_ms": 8 * HALF}
    assert out["doors"] == [{"channel": "dashboard", "turns": 1}]
    json.dumps(out)


def test_a_row_with_no_readable_time_has_no_time(tmp_path):
    now = _now()
    _trace(tmp_path, [
        {"type": "turn_start", "turn_id": "t_bad", "agent": "alfred", "user_message": "Hello.",
         "ts": _at(now, 5)},
        {"type": "llm", "kind": "final", "turn_id": "t_bad", "agent": "alfred", "ts": "not a time"},
        {"type": "tool", "tool": "get_weather", "turn_id": "t_bad", "agent": "alfred", "ok": "yes",
         "ts": _at(now, 4)},
    ])
    rows = logbook.payload(tmp_path, now=now)["turn"]["rows"]
    assert rows[1] == _row("loop", "Model call", "Office", 0, None, n=1)
    # the gap is measured from the last line whose time could be read
    assert rows[2] == _row("tool", "get_weather", "Office", 0, 2 * HALF)


# ---------------------------------------------------------------------------
# An open turn
# ---------------------------------------------------------------------------

def test_an_open_turn_has_no_duration_and_no_reply(tmp_path):
    now = _now()
    _trace(tmp_path, [
        {"type": "turn_start", "turn_id": "t_open", "agent": "fox", "user_message": "Build the widget.",
         "ts": _at(now, 3)},
        {"type": "llm", "kind": "loop", "turn_id": "t_open", "agent": "fox", "model": "claude-fable-5-2",
         "usage": {"in": 400, "out": 30}, "ts": _at(now, 2.5)},
        {"type": "tool", "tool": "Edit", "args": {"file_path": "estate/widget.py"}, "turn_id": "t_open",
         "agent": "fox", "ok": True, "ts": _at(now, 1.5)},
    ])
    out = logbook.payload(tmp_path, now=now)
    turn = out["turn"]
    assert turn["open"] is True and turn["ms"] is None and turn["reply"] is None
    assert turn["span_ms"] == 3 * HALF, "the furthest any bar reaches"
    assert [r["kind"] for r in turn["rows"]] == ["place", "loop", "tool"]
    assert turn["rows"][2] == _row("tool", "Edit", "Workshop", HALF, 2 * HALF, ok=True)
    assert out["logbook"][0]["open"] is True and out["logbook"][0]["ms"] is None
    assert out["logbook"][0]["tokens"] == 430
    assert out["numbers"]["typical_ms"] is None and out["numbers"]["turns"] == 1

    _trace(tmp_path, [{"type": "turn_start", "turn_id": "t_bare", "agent": "alfred",
                       "user_message": "Hm.", "ts": "not a time"},
                      {"type": "turn_start", "turn_id": "t_quiet", "agent": "alfred",
                       "user_message": "Hm.", "ts": _at(now, 1)}])
    out = logbook.payload(tmp_path, now=now)
    assert out["turn"]["id"] == "t_quiet" and out["turn"]["span_ms"] is None
    assert out["logbook"][0]["tokens"] is None, "no model call, so no token count"
    bare = logbook.payload(tmp_path, turn_id="t_bare", now=now)["turn"]
    assert bare["at"] is None and bare["rows"] == [_row("place", "Front door", "Front door", None, None)]


# ---------------------------------------------------------------------------
# Choosing a turn
# ---------------------------------------------------------------------------

def test_turn_id_selects_an_older_turn_and_an_unknown_id_gives_none(tmp_path):
    now = _now()
    day = 24 * 60
    old = [
        {"type": "turn_start", "turn_id": "t_old", "agent": "alfred", "user_message": "An older question.",
         "ts": _at(now, day + 10)},
        {"type": "llm", "kind": "loop", "turn_id": "t_old", "agent": "alfred", "model": "claude-opus-5-5",
         "usage": {"in": 10, "out": 5}, "ts": _at(now, day + 9)},
        {"type": "tool", "tool": "get_weather", "turn_id": "t_old", "agent": "alfred", "ok": False,
         "ts": _at(now, day + 8.5)},
        {"type": "turn_end", "turn_id": "t_old", "agent": "alfred", "reply": "An older answer.",
         "ts": _at(now, day + 8)},
    ]
    _trace(tmp_path, old)
    only_old = logbook.payload(tmp_path, now=now)
    assert only_old["turn"] is None and only_old["logbook"] == [] and only_old["tools"] == []
    assert only_old["numbers"]["turns"] == 0 and only_old["numbers"]["failed_steps"] == 0

    _trace(tmp_path, _whole_turn(now))
    newest = logbook.payload(tmp_path, now=now)
    assert newest["turn"]["id"] == "t_a1"
    assert [r["id"] for r in newest["logbook"]] == ["t_a1"], "yesterday's turn is not in today's logbook"

    chosen = logbook.payload(tmp_path, turn_id="t_old", now=now)
    assert chosen["turn"]["id"] == "t_old" and chosen["turn"]["reply"] == "An older answer."
    assert chosen["turn"]["ms"] == 4 * HALF
    assert [r["kind"] for r in chosen["turn"]["rows"]] == ["place", "loop", "tool", "speaking"]
    assert chosen["logbook"] == newest["logbook"] and chosen["numbers"] == newest["numbers"]

    unknown = logbook.payload(tmp_path, turn_id="t_never", now=now)
    assert unknown["turn"] is None and unknown["logbook"] == newest["logbook"]


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------

def _block(kind: str, slot: str, tokens: int, *, cached: bool = False, msg=None, part=None) -> dict:
    return {"block_id": f"b-{kind}-{msg}-{part}-{tokens}", "type": kind, "slot": slot, "msg": msg,
            "part": part, "tokens": tokens, "in_cached_prefix": cached}


def test_context_is_the_last_loop_call_with_its_cached_prefix_and_what_the_loop_added(tmp_path):
    now = _now()
    _trace(tmp_path, [
        {"type": "turn_start", "turn_id": "t_ctx", "agent": "alfred", "user_message": "And tomorrow?",
         "ts": _at(now, 5)},
        {"type": "turn_end", "turn_id": "t_ctx", "agent": "alfred", "reply": "Rain.", "ts": _at(now, 4)},
    ])

    def call(index: int, kind: str, blocks: list[dict], turn_id: str = "t_ctx") -> dict:
        return {"ts": _at(now, 5), "turn_id": turn_id, "call_index": index, "kind": kind, "blocks": blocks}

    def head(cached: bool) -> list[dict]:
        return [_block("tools", "tools", 300, cached=cached), _block("soul", "system", 200, cached=cached),
                _block("fact", "system", 50, cached=cached), _block("fact", "system", 30),
                _block("mystery", "system", 5),
                _block("history", "messages", 100, msg=0, part=0),
                _block("user", "messages", 20, msg=1, part=0)]

    first_step = [_block("assistant_text", "messages", 10, msg=2, part=0),
                  _block("tool_use", "messages", 40, msg=2, part=1),
                  _block("tool_result", "messages", 60, msg=3, part=0)]
    second_step = [_block("tool_use", "messages", 45, msg=4, part=0),
                   _block("tool_result", "messages", 65, msg=5, part=0)]
    _manifests(tmp_path, [
        call(1, "gate", [_block("system_other", "system", 999)]),
        call(4, "final", head(True) + first_step + second_step),       # written out of order
        call(2, "loop", head(False)),
        call(3, "loop", head(True) + first_step),
        call(5, "consolidation", [_block("system_other", "system", 999)]),
        call(9, "loop", [_block("soul", "system", 7)], turn_id="t_other"),
    ])
    context = logbook.payload(tmp_path, now=now)["turn"]["context"]
    assert set(context) == {"loop", "total", "cached", "pieces"}
    assert context["loop"] == 3, "the third of the turn's loop calls"

    def piece(kind: str, source: str, tokens: int, cached: bool = False) -> dict:
        return {"what": logbook.WHAT.get(kind, kind), "type": kind, "source": source, "cached": cached,
                "tokens": tokens}

    assert context["pieces"] == [
        piece("tools", "tool registry", 300, True),
        piece("soul", "file", 200, True),
        piece("fact", "store", 50, True),
        piece("fact", "store", 30),
        piece("mystery", logbook.SOURCE_UNKNOWN, 5),
        piece("history", "logbook", 100),
        piece("user", "front door", 20),
        # a block the loop appended is named by the first loop call that was sent it
        piece("assistant_text", "added in loop 2", 10),
        piece("tool_use", "added in loop 2", 40),
        piece("tool_result", "added in loop 2", 60),
        piece("tool_use", "added in loop 3", 45),
        piece("tool_result", "added in loop 3", 65),
    ]
    assert [p["what"] for p in context["pieces"]] == [
        "Tool definitions", "Who he is", "Facts", "Facts", "mystery", "Earlier conversation",
        "His message", "His own words", "Tool calls", "Tool results", "Tool calls", "Tool results"]
    assert context["total"] == 925 == sum(p["tokens"] for p in context["pieces"])
    assert context["cached"] == 550
    assert logbook.WHAT["skill"] == "Skills" and logbook.WHAT["episode"] == "Events"
    assert logbook.WHAT["brain"] == "Shared Memory" and logbook.WHAT["system_other"] == "House rules"
    assert logbook.SOURCE["skill"] == "file" and logbook.SOURCE["episode"] == logbook.SOURCE["brain"] == "store"
    assert logbook.SOURCE["system_other"] == "harness"


def test_a_plan_turn_with_no_manifest_has_no_context(tmp_path):
    now = _now()
    _trace(tmp_path, [
        {"type": "turn_start", "turn_id": "t_plan", "agent": "fox", "user_message": "Fix the button.",
         "ts": _at(now, 5)},
        {"type": "llm", "kind": "loop", "turn_id": "t_plan", "agent": "fox", "model": "claude-fable-5-2",
         "usage": {"in": 900, "out": 80}, "ts": _at(now, 4)},
        {"type": "turn_end", "turn_id": "t_plan", "agent": "fox", "reply": "Fixed.", "ts": _at(now, 3)},
    ])
    # another turn's manifest, and a side call of this turn, are not this turn's context
    _manifests(tmp_path, [
        {"turn_id": "t_else", "call_index": 1, "kind": "loop", "blocks": [_block("soul", "system", 7)]},
        {"turn_id": "t_plan", "call_index": 1, "kind": "gate", "blocks": [_block("soul", "system", 7)]},
    ])
    turn = logbook.payload(tmp_path, now=now)["turn"]
    assert turn["id"] == "t_plan" and turn["context"] is None
    assert turn["rows"][1]["tokens_in"] == 900


# ---------------------------------------------------------------------------
# Workers
# ---------------------------------------------------------------------------

def test_worker_lines_land_under_their_jobs_turn_and_not_in_fox_own_rows(tmp_path):
    now = _now()

    def fox(kind: str, minutes: float, turn_id: str, /, **more) -> dict:
        return {"type": kind, "turn_id": turn_id, "agent": "fox", "ts": _at(now, minutes), **more}

    def worker(kind: str, minutes: float, name: str, job: int = 7, /, **more) -> dict:
        return {"type": kind, "worker": name, "job": job, "agent": "fox", "ts": _at(now, minutes), **more}

    _trace(tmp_path, [
        # an earlier run of the same job, closed before any worker line below
        fox("turn_start", 40, "t_first", user_message="Build job 7.", job=7),
        fox("turn_end", 39, "t_first", reply="Stopped."),
        fox("turn_start", 20, "t_job", user_message="Build job 7 again.", job=7),
        fox("llm", 19, "t_job", kind="loop", model="claude-opus-5-5", usage={"in": 2000, "out": 100}),
        fox("tool", 18, "t_job", tool="build_slices", args={}, ok=True),
        worker("llm", 17, "slice-data", model="claude-haiku-5-5", usage={"in": 500, "out": 40}),
        worker("tool", 16.5, "slice-data", tool="Read", args={"file_path": "estate/widget.py"},
               output="made-up text", ok=True, duration_ms=800),
        worker("tool", 15.5, "slice-page", tool="Bash", args={"command": "ruff check alfred"}, ok=False),
        worker("llm", 16, "slice-data", model="claude-fable-5-2", usage={"in": 600, "out": 60}),
        worker("tool", 15.5, "slice-lost", job=99, tool="Read", ok=False),     # no turn has job 99
        fox("turn_end", 15, "t_job", reply="Both slices are in."),
    ])
    out = logbook.payload(tmp_path, now=now)
    turn = out["turn"]
    assert turn["id"] == "t_job" and turn["job"] == 7
    # Fox's own rows: the worker lines are not glued to his open turn, so the
    # reply's gap is measured from his own last line
    assert turn["rows"] == [
        _row("place", "Front door", "Front door", 0, None),
        _row("loop", "claude-opus-5-5", "Workshop", 0, 2 * HALF, n=1, tokens=(2000, 100)),
        _row("tool", "build_slices", "Drafting room", 2 * HALF, 2 * HALF, ok=True),
        _row("speaking", "Speaking", "Workshop", 4 * HALF, 6 * HALF),
    ]
    assert turn["model"] == "claude-opus-5-5", "a worker's model is not the turn's"
    assert turn["workers"] == [
        {"worker": "slice-data", "model": "claude-fable-5-2", "tokens_in": 1100, "tokens_out": 100,
         "rows": [
             # a worker's first line has no line before it, so it has no duration
             _row("loop", "claude-haiku-5-5", "Workshop", 6 * HALF, None, n=1, tokens=(500, 40)),
             _row("tool", "Read", "Drafting room", 6 * HALF, 800, ok=True),
             _row("loop", "claude-fable-5-2", "Workshop", 7 * HALF, HALF, n=2, tokens=(600, 60)),
         ]},
        # no model call of his is in the trace, so his tokens are not known: None, never 0
        {"worker": "slice-page", "model": None, "tokens_in": None, "tokens_out": None,
         "rows": [_row("tool", "Bash", "Inspection bay", 9 * HALF, None, ok=False)]},
    ]
    assert all(set(r) == ROW_KEYS for w in turn["workers"] for r in w["rows"])
    assert turn["ms"] == turn["span_ms"] == 10 * HALF

    first = logbook.payload(tmp_path, turn_id="t_first", now=now)["turn"]
    assert first["job"] == 7 and first["workers"] == [], "the lines go to the newest turn of the job"
    rows = {r["id"]: r for r in out["logbook"]}
    assert [r["id"] for r in out["logbook"]] == ["t_job", "t_first"]
    assert set(rows["t_job"]) == LOGBOOK_KEYS
    assert rows["t_job"]["tokens"] == 2100 + 1200 and rows["t_job"]["job"] == 7
    assert rows["t_first"]["tokens"] is None
    tools = {t["tool"]: t for t in out["tools"]}
    assert tools == {"build_slices": {"tool": "build_slices", "calls": 1, "failed": 0},
                     "Read": {"tool": "Read", "calls": 1, "failed": 0},
                     "Bash": {"tool": "Bash", "calls": 1, "failed": 1}}
    assert out["numbers"]["tool_calls"] == 3 and out["numbers"]["failed_steps"] == 1
    assert out["numbers"]["tokens"] == 3300 and out["numbers"]["turns"] == 2
    assert out["paths"] == [], "a worker's tools are not part of the turn's path"


def test_a_worker_line_with_no_readable_time_does_not_cost_the_next_its_time(tmp_path):
    """A worker line whose time cannot be read cannot be placed under a turn,
    so it is left out; the line after it is still timed from the last good one."""
    now = _now()

    def line(kind: str, minutes: float, /, **more) -> dict:
        return {"type": kind, "agent": "fox", "ts": _at(now, minutes), **more}

    _trace(tmp_path, [
        line("turn_start", 20, turn_id="t_job", user_message="Build job 3.", job=3),
        line("tool", 19, worker="slice-a", job=3, tool="Read", ok=True),
        {"type": "tool", "agent": "fox", "worker": "slice-a", "job": 3, "tool": "Grep", "ok": True,
         "ts": "not a time"},
        line("tool", 18, worker="slice-a", job=3, tool="Edit", ok=True),
    ])
    rows = logbook.payload(tmp_path, now=now)["turn"]["workers"][0]["rows"]
    assert [(r["label"], r["at_ms"], r["ms"]) for r in rows] == [
        ("Read", 2 * HALF, None), ("Edit", 2 * HALF, 2 * HALF)]


def test_a_turn_id_started_twice_is_listed_once(tmp_path):
    now = _now()
    _trace(tmp_path, [
        {"type": "turn_start", "turn_id": "t_twice", "agent": "alfred", "ts": _at(now, 9), "user_message": "One."},
        {"type": "turn_start", "turn_id": "t_twice", "agent": "alfred", "ts": _at(now, 8), "user_message": "Two."},
        {"type": "turn_end", "turn_id": "t_twice", "agent": "alfred", "ts": _at(now, 7), "reply": "Done."},
    ])
    out = logbook.payload(tmp_path, now=now)
    assert [r["id"] for r in out["logbook"]] == ["t_twice"] and out["numbers"]["turns"] == 1
    assert sum(h["alfred"] for h in out["hours"]) == 1


# ---------------------------------------------------------------------------
# The right-hand panels
# ---------------------------------------------------------------------------

def test_slowest_paths_doors_and_hours(tmp_path):
    now = _now()
    local = now.astimezone()

    def turn(turn_id: str, agent: str, hour: int, minute: int, model_s: int, tools: list[tuple[str, int]],
             channel: str | None) -> list[dict]:
        start = local.replace(hour=hour, minute=minute)

        def line(kind: str, seconds: int, /, **more) -> dict:
            ts = (start + timedelta(seconds=seconds)).astimezone(UTC).isoformat(timespec="milliseconds")
            return {"type": kind, "turn_id": turn_id, "agent": agent, "ts": ts, **more}

        lines = [line("turn_start", 0, user_message=f"Made-up request {turn_id}.")]
        if channel:
            lines.append(line("channel", 0, channel=channel))
        lines.append(line("llm", model_s, kind="loop", model="made-up-model", usage={"in": 1, "out": 1}))
        lines += [line("tool", model_s + 1, tool=name, args={}, ok=True, duration_ms=ms) for name, ms in tools]
        return [*lines, line("turn_end", model_s + 2, reply="Done.")]

    weather = [("get_weather", 100), ("get_weather", 200), ("save_note", 300)]
    _trace(tmp_path, [
        *turn("t_1", "alfred", 9, 0, 10, weather, "dashboard"),
        *turn("t_2", "alfred", 9, 30, 40, [("get_weather", 50), ("save_note", 60), ("save_note", 70)], "phone"),
        *turn("t_3", "fox", 10, 0, 30, [("Read", 25_000), ("Edit", 500)], "dashboard"),
        *turn("t_4", "alfred", 11, 0, 5, [("get_weather", 20_000), ("get_weather", 1)], None),
    ])
    out = logbook.payload(tmp_path, now=now)
    assert out["slowest"] == [
        {"label": "made-up-model", "turn": "t_2", "agent": "alfred", "ms": 40_000},
        {"label": "made-up-model", "turn": "t_3", "agent": "fox", "ms": 30_000},
        {"label": "Read", "turn": "t_3", "agent": "fox", "ms": 25_000},
        {"label": "get_weather", "turn": "t_4", "agent": "alfred", "ms": 20_000},
        {"label": "made-up-model", "turn": "t_1", "agent": "alfred", "ms": 10_000},
    ]
    # two turns took the same path; Fox's was taken once, and one tool repeated is no path
    assert out["paths"] == [{"tools": ["get_weather", "save_note"], "turns": 2}]
    assert out["doors"] == [{"channel": "dashboard", "turns": 2}, {"channel": "phone", "turns": 1}]
    hours = out["hours"]
    assert [h["hour"] for h in hours] == list(range(24))
    assert hours[9] == {"hour": 9, "alfred": 2, "fox": 0}
    assert hours[10] == {"hour": 10, "alfred": 0, "fox": 1}
    assert hours[11] == {"hour": 11, "alfred": 1, "fox": 0}
    assert sum(h["alfred"] + h["fox"] for h in hours) == 4
    assert out["tools"][0] == {"tool": "get_weather", "calls": 5, "failed": 0}
    assert out["numbers"]["typical_ms"] == 22_000, "the median of 12, 42, 32 and 7 seconds"
    assert [r["id"] for r in out["logbook"]] == ["t_4", "t_3", "t_2", "t_1"]
    assert out["turn"]["id"] == "t_4"

    many = [(f"tool_{i}", 1) for i in range(10)]
    _trace(tmp_path, turn("t_5", "alfred", 11, 30, 1, many, None))
    assert len(logbook.payload(tmp_path, now=now)["tools"]) == 8


# ---------------------------------------------------------------------------
# Dollars
# ---------------------------------------------------------------------------

def test_api_usd_is_none_without_a_ledger_and_a_number_with_one(tmp_path):
    now = _now()
    _trace(tmp_path, _whole_turn(now))
    assert logbook.payload(tmp_path, now=now)["numbers"]["api_usd"] is None

    def row(minutes: float, n_in: int, n_out: int) -> dict:
        return {"ts": _at(now, minutes), "provider": "claude-plan", "model": "claude-opus-5-5",
                "kind": "loop", "turn_id": "t_a1", "in": n_in, "out": n_out, "agent": "alfred",
                "subagent": ""}

    rows = [row(8, 1000, 50), row(6.5, 1500, 200), row(24 * 60 + 5, 999_999, 999_999)]
    text = "".join(json.dumps(r) + "\n" for r in rows) + "not json\n"
    (tmp_path / "usage.jsonl").write_text(text, encoding="utf-8")
    numbers = logbook.payload(tmp_path, now=now)["numbers"]
    # plan calls at list price: Opus 5.5 is $4 in and $20 out per million
    assert numbers["api_usd"] == pytest.approx(2500 * 4e-6 + 250 * 20e-6)
    assert numbers["api_usd"] == pytest.approx(0.015)
    events = obs.read_events(tmp_path)[0]
    assert numbers["api_usd"] == round(command.spend(tmp_path, events, now)["api_usd"], 4)
    assert (tmp_path / "usage.jsonl").read_text(encoding="utf-8") == text


def test_one_broken_panel_does_not_take_the_page_down(tmp_path, monkeypatch):
    now = _now()
    _trace(tmp_path, _whole_turn(now))

    def broken(*args, **kwargs):
        raise RuntimeError("a made-up fault")

    monkeypatch.setattr(logbook.ledger, "read_manifests", broken)
    monkeypatch.setattr(command, "_ledger", broken)
    out = logbook.payload(tmp_path, now=now)
    assert set(out) == KEYS
    assert out["turn"]["context"] is None and len(out["turn"]["rows"]) == 9
    assert out["numbers"]["api_usd"] is None and out["numbers"]["turns"] == 1
