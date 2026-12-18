"""DETERMINISTIC EVAL: the Command page's data (decision 0088).

estate/ops/command.py reads the house's stores for the Estate's landing page.
These cases build each store by hand in a temporary home, with made-up text,
and check that every panel is real or None, that every trace step has a room,
and that reading never writes. No network, no model."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from estate.ops import command
from estate.runtime import approvals, ship

ROOT = Path(__file__).resolve().parents[2]

# The same searches test_interchange.py uses for the kinds the harness emits,
# and one for the lines written outside a turn (tracing.append).
_NOTIFY = re.compile(r'\b_?notify\(\s*"([a-z_]+)"')
_TRACER = re.compile(r'tracer\.event\(\s*"([a-z_]+)"')
_APPEND = re.compile(r'tracing\.append\([^,()]+(?:\([^()]*\))?[^,()]*,\s*"([a-z_]+)"')
# Lines the tracer writes itself, the judge's score, and the manifest stream.
WRITTEN_DIRECTLY = {"turn_start", "turn_end", "receipt", "config", "wake_scan", "score",
                    "llm", "tool", "context_manifest"}

KEYS = {"now", "estate", "waiting", "spend", "channel", "hours", "pipeline", "desk", "day", "studio"}


def _now() -> datetime:
    """Local noon today, so every made-up time below falls on the same local day."""
    return datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0).astimezone(UTC)


def _at(now: datetime, minutes: float) -> str:
    return (now - timedelta(minutes=minutes)).isoformat(timespec="milliseconds")


def _trace(home: Path, lines: list[dict]) -> None:
    folder = home / "traces"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{datetime.now():%Y-%m-%d}.jsonl").open("a", encoding="utf-8") as f:
        for line in lines:
            f.write(json.dumps(line) + "\n")


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    """No scheduler, no daily limit, and no probe of a real voice service."""
    monkeypatch.delenv("ESTATE_SCHEDULER", raising=False)
    monkeypatch.delenv("ESTATE_DAILY_TOKENS", raising=False)
    monkeypatch.setattr(command, "_voice", lambda: None)


# ---------------------------------------------------------------------------
# Rooms
# ---------------------------------------------------------------------------

def _emitted() -> set[str]:
    source = "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "estate").rglob("*.py")))
    return (set(_NOTIFY.findall(source)) | set(_TRACER.findall(source))
            | set(_APPEND.findall(source)) | WRITTEN_DIRECTLY)


def test_every_trace_step_has_a_room():
    emitted = _emitted()
    assert len(emitted) >= 30, f"the search found only {sorted(emitted)}"
    assert {"gate", "consolidation", "approval_queued", "fallback", "end_of_turn", "subagent_llm"} <= emitted
    # every type the code writes is placed on purpose, not by the fallback
    assert emitted - set(command.EVENT_ROOMS) == set()
    rooms = {name for name, _ in command.ROOMS}
    assert len(command.ROOMS) == 8 and [w for _, w in command.ROOMS] == ["a"] * 4 + ["f"] * 4
    for kind in emitted:
        for agent in ("alfred", "fox"):
            assert command.room_of({"type": kind, "tool": "Bash", "args": {}}, agent) in command.PLACES
    assert rooms <= command.PLACES

    def at(event: dict, agent: str = "alfred") -> str:
        return command.room_of(event, agent)

    def tool(name: str, args=None, agent: str = "fox") -> str:
        return at({"type": "tool", "tool": name, "args": args or {}}, agent)

    # the spec's table, row by row
    assert at({"type": "channel"}) == at({"type": "turn_start"}) == "Front door"
    assert at({"type": "skill_match"}) == at({"type": "context_manifest"}) == "Briefing room"
    assert at({"type": "gate"}) == at({"type": "memory_query"}) == "Strongroom"
    assert at({"type": "llm", "kind": "gate"}) == "Strongroom"
    assert tool("search_memory", agent="alfred") == tool("shared_memory_memory_search", agent="alfred") \
        == "Strongroom"
    assert at({"type": "llm", "kind": "loop"}) == "Office"
    assert tool("get_weather", {"place": "Testville"}, agent="alfred") == "Office"
    assert at({"type": "turn_end"}) == "Office"
    assert at({"type": "consolidation"}) == at({"type": "llm", "kind": "consolidation"}) == "Sorting room"
    assert tool("build_slices") == tool("Read", {"file_path": "estate/x.py"}) == "Drafting room"
    assert tool("Edit", {"file_path": "estate/x.py"}) == "Workshop"
    assert tool("Agent", {"subagent_type": "explorer"}) == "Workshop"
    for cmd in ("uv run pytest evals/deterministic/test_x.py -q", "make eval", "make eval-changed",
                "make lint", "ruff check alfred"):
        assert tool("Bash", {"command": cmd}) == "Inspection bay", cmd
    assert tool("Agent", {"subagent_type": "reviewer"}) == "Inspection bay"
    assert tool("Bash", '{"command": "pytest evals/deterministic/test_x.py"') == "Inspection bay"
    assert tool("Read", {"file_path": "docs/decisions/0088-estate-command.md"}) == "Reference room"
    assert tool("Write", {"file_path": "home/agents/fox/lessons.md"}) == "Reference room"
    assert tool("recipe") == "Reference room"
    assert at({"type": "approval_queued", "id": 1}) == "Your in-tray"
    assert tool(ship.MERGE_TOOL) == tool("Bash", {"command": "gh pr merge 12"}) == "Master switch"
    # an unknown type falls back to the agent's home room
    assert at({"type": "never_seen"}, "alfred") == "Office"
    assert at({"type": "never_seen"}, "fox") == "Workshop"
    assert command.HOME_ROOM == {"alfred": "Office", "fox": "Workshop"}


# ---------------------------------------------------------------------------
# The empty home
# ---------------------------------------------------------------------------

def test_an_empty_home_gives_every_key_and_no_figure(tmp_path):
    out = command.payload(tmp_path, now=_now())
    assert set(out) == KEYS
    assert list(tmp_path.iterdir()) == []          # reading wrote nothing
    estate = out["estate"]
    assert [r["name"] for r in estate["rooms"]] == ["Strongroom", "Sorting room", "Briefing room",
                                                    "Office", "Reference room", "Drafting room",
                                                    "Workshop", "Inspection bay"]
    assert all(r["idle"] is None for r in estate["rooms"])
    assert estate["agents"]["alfred"] == {"room": "Office", "trail": ["Office"], "active": False,
                                          "doing": None}
    assert estate["agents"]["fox"]["room"] == "Workshop" and not estate["agents"]["fox"]["active"]
    assert estate["sparks"] == [] and estate["waiting"] is None, "no queue, so no count"
    assert out["waiting"] is None and out["spend"] is None and out["hours"] is None
    assert out["pipeline"] is None and out["desk"] is None and out["day"] is None
    assert out["channel"]["lines"] == [] and out["channel"]["models"] == {
        "alfred": None, "fox": None, "oracle": None, "gordon": None}
    studio = out["studio"]
    assert studio["phone"] is None and studio["voice"] is None and studio["tests_passing"] is None
    assert studio["uptime_s"] is None
    for key in ("cpu", "memory", "storage"):
        assert studio[key] is None or 0 <= studio[key] <= 100
    started = _now() - timedelta(seconds=90)
    assert command.payload(tmp_path, now=_now(), started=started)["studio"]["uptime_s"] == 90


# ---------------------------------------------------------------------------
# Where Fox stands
# ---------------------------------------------------------------------------

def test_an_open_fox_turn_on_pytest_is_in_the_inspection_bay(tmp_path):
    now = _now()
    _trace(tmp_path, [
        {"type": "turn_start", "turn_id": "t_fox1", "agent": "fox", "user_message": "Build the widget.",
         "ts": _at(now, 3)},
        {"type": "llm", "kind": "loop", "turn_id": "t_fox1", "agent": "fox", "model": "claude-opus-5-5",
         "ts": _at(now, 2.5)},
        {"type": "tool", "tool": "Read", "args": {"file_path": "estate/widget.py"}, "turn_id": "t_fox1",
         "agent": "fox", "ts": _at(now, 2)},
        {"type": "tool", "tool": "Edit", "args": {"file_path": "estate/widget.py"}, "turn_id": "t_fox1",
         "agent": "fox", "ts": _at(now, 1.5)},
        {"type": "tool", "tool": "Bash", "args": {"command": "uv run pytest evals/deterministic/test_w.py"},
         "turn_id": "t_fox1", "agent": "fox", "ts": _at(now, 1)},
    ])
    fox = command.payload(tmp_path, now=now)["estate"]["agents"]["fox"]
    assert fox["room"] == "Inspection bay" and fox["active"] is True and fox["doing"] == "testing"
    assert fox["trail"] == ["Front door", "Drafting room", "Workshop", "Inspection bay"]

    _trace(tmp_path, [{"type": "turn_end", "turn_id": "t_fox1", "agent": "fox", "reply": "Done.",
                       "ts": _at(now, 0.5)}])
    fox = command.payload(tmp_path, now=now)["estate"]["agents"]["fox"]
    assert fox == {"room": "Workshop", "trail": ["Workshop"], "active": False, "doing": None}


def test_a_stale_open_turn_is_at_home_unless_fox_lane_is_held(tmp_path):
    now = _now()
    _trace(tmp_path, [
        {"type": "turn_start", "turn_id": "t_old", "agent": "fox", "user_message": "Long build.",
         "ts": _at(now, 30)},
        {"type": "tool", "tool": "build_slices", "args": {}, "turn_id": "t_old", "agent": "fox",
         "ts": _at(now, 29)},
    ])
    assert command.payload(tmp_path, now=now)["estate"]["agents"]["fox"]["active"] is False
    fox = command.payload(tmp_path, now=now, fox_busy=True)["estate"]["agents"]["fox"]
    assert fox["room"] == "Drafting room" and fox["doing"] == "planning"


# ---------------------------------------------------------------------------
# Real work and real labels (decision 0227)
# ---------------------------------------------------------------------------

def _talk(agent: str, turn_id: str, ended: float, now: datetime, **extra) -> list[dict]:
    return [{"type": "turn_start", "turn_id": turn_id, "agent": agent, "user_message": "Hello.",
             "ts": _at(now, ended + 0.2), **extra},
            {"type": "turn_end", "turn_id": turn_id, "agent": agent, "reply": "Hello.", "ts": _at(now, ended)}]


def test_an_alfred_line_with_no_turn_id_joins_alfred_not_an_open_gordon_review():
    events = [{"type": "turn_start", "turn_id": "a1", "agent": "alfred", "ts": "2026-12-13T10:00:00+00:00"},
              {"type": "turn_start", "turn_id": "g1", "agent": "gordon", "pr": 7, "ts": "2026-12-13T10:00:01+00:00"},
              {"type": "tool", "tool": "search_web", "ts": "2026-12-13T10:00:02+00:00"},
              {"type": "turn_end", "turn_id": "g1", "agent": "gordon", "ts": "2026-12-13T10:00:03+00:00"},
              {"type": "tool", "tool": "get_weather", "ts": "2026-12-13T10:00:04+00:00"}]
    turns, _ = command._turns(events)
    assert [e.get("tool") for e in turns["a1"]["events"][1:]] == ["search_web", "get_weather"]
    assert [e["type"] for e in turns["g1"]["events"]] == ["turn_start", "turn_end"]


def test_an_agent_talked_to_a_minute_ago_is_at_its_talking_post(tmp_path):
    now = _now()
    _trace(tmp_path, _talk("alfred", "t_a", 1, now) + _talk("fox", "t_f", 1, now, talk=True)
           + _talk("oracle", "t_o", 1, now, talk=True) + _talk("gordon", "t_g", 1, now, talk=True))
    agents = command.payload(tmp_path, now=now)["estate"]["agents"]
    assert agents["alfred"] == {"room": "Office", "trail": ["Office"], "active": True, "doing": "listening"}
    assert agents["fox"] == {"room": "Workshop", "trail": ["Workshop"], "active": True, "doing": "listening"}
    assert agents["oracle"]["active"] and agents["oracle"]["doing"] == "listening"
    assert agents["gordon"]["active"] and agents["gordon"]["doing"] == "listening"


def test_talk_older_than_the_window_or_a_finished_build_is_idle(tmp_path):
    now = _now()
    old = command.TALKING_S / 60 + 1
    _trace(tmp_path, _talk("alfred", "t_a", old, now) + _talk("fox", "t_f", 1, now, job=47)
           + _talk("gordon", "t_g", old, now, talk=True))
    agents = command.payload(tmp_path, now=now)["estate"]["agents"]
    assert not agents["alfred"]["active"] and agents["alfred"]["doing"] is None
    assert not agents["fox"]["active"] and agents["fox"]["doing"] is None
    assert not agents["gordon"]["active"] and agents["gordon"]["doing"] is None


def test_fox_label_carries_the_job_and_its_step(tmp_path):
    now = _now()
    _trace(tmp_path, [
        {"type": "turn_start", "turn_id": "t_j", "agent": "fox", "user_message": "Build.", "job": 47,
         "ts": _at(now, 2)},
        {"type": "tool", "tool": "Bash", "args": {"command": "make eval-changed"}, "turn_id": "t_j",
         "agent": "fox", "ts": _at(now, 1)},
    ])
    fox = command.payload(tmp_path, now=now)["estate"]["agents"]["fox"]
    assert fox["room"] == "Inspection bay" and fox["doing"] == "job 47, testing"


def test_a_gordon_review_in_progress_is_at_the_bench_with_its_pr(tmp_path):
    now = _now()
    _trace(tmp_path, [{"type": "turn_start", "turn_id": "t_r", "agent": "gordon",
                       "user_message": "reviewing PR 176", "pr": 176, "job": 47, "ts": _at(now, 1)}])
    gordon = command.payload(tmp_path, now=now)["estate"]["agents"]["gordon"]
    assert gordon["room"] == "The Precinct" and gordon["active"] and gordon["doing"] == "reviewing PR 176"


def test_donna_label_names_her_run(tmp_path):
    now = _now()
    for lane, said in (("reader:markets", "reading, markets desk"), ("editor", "editing the brief")):
        _trace(tmp_path, [{"type": "turn_start", "turn_id": f"t_{lane}", "agent": "oracle",
                           "user_message": "[Donna]", "oracle": lane, "ts": _at(now, 1)}])
        assert command.payload(tmp_path, now=now)["estate"]["agents"]["oracle"]["doing"] == said
        _trace(tmp_path, [{"type": "turn_end", "turn_id": f"t_{lane}", "agent": "oracle", "reply": "",
                           "ts": _at(now, 0.9)}])


def _lane(turn_id: str, job: int, command_line: str | None, started: float, now: datetime) -> list[dict]:
    lines = [{"type": "turn_start", "turn_id": turn_id, "agent": "fox", "user_message": "Build.",
              "job": job, "ts": _at(now, started)}]
    if command_line:
        lines.append({"type": "tool", "tool": "Bash", "args": {"command": command_line}, "turn_id": turn_id,
                      "agent": "fox", "ts": _at(now, started - 0.5)})
    else:
        lines.append({"type": "tool", "tool": "build_slices", "args": {}, "turn_id": turn_id,
                      "agent": "fox", "ts": _at(now, started - 0.5)})
    return lines


def test_two_fox_lanes_each_show_their_job_and_step(tmp_path):
    """Decision 0211: one Fox turn per lane. Both lanes are named, and the
    earlier lane still counts when the later one has ended."""
    now = _now()
    _trace(tmp_path, _lane("t_47", 47, "make eval-changed", 3, now) + _lane("t_48", 48, None, 2, now))
    fox = command.payload(tmp_path, now=now)["estate"]["agents"]["fox"]
    assert fox["active"] and fox["room"] == "Drafting room"      # where the newest lane is
    assert fox["doing"] == "job 47, testing; job 48, planning"
    _trace(tmp_path, [{"type": "turn_end", "turn_id": "t_48", "agent": "fox", "reply": "Done.",
                       "ts": _at(now, 0.5)}])
    fox = command.payload(tmp_path, now=now)["estate"]["agents"]["fox"]
    assert fox["active"] and fox["room"] == "Inspection bay" and fox["doing"] == "job 47, testing"


def test_two_long_lanes_both_count_while_fox_is_busy(tmp_path):
    now = _now()
    _trace(tmp_path, _lane("t_47", 47, "make eval", 40, now) + _lane("t_48", 48, None, 30, now))
    assert not command.payload(tmp_path, now=now)["estate"]["agents"]["fox"]["active"]
    fox = command.payload(tmp_path, now=now, fox_busy=True)["estate"]["agents"]["fox"]
    assert fox["doing"] == "job 47, testing; job 48, planning"


def test_a_tower_turn_with_nothing_to_name_carries_no_made_up_label(tmp_path):
    now = _now()
    _trace(tmp_path, [
        {"type": "turn_start", "turn_id": "t_gt", "agent": "gordon", "user_message": "Hi.", "talk": True,
         "ts": _at(now, 1)},
        {"type": "turn_start", "turn_id": "t_dx", "agent": "oracle", "user_message": "[Donna]",
         "oracle": "planner", "ts": _at(now, 1)},
    ])
    agents = command.payload(tmp_path, now=now)["estate"]["agents"]
    assert agents["gordon"]["active"] and agents["gordon"]["doing"] == "talking"
    assert agents["oracle"]["doing"] == "planner"          # her lane, as she named it
    for agent in ("oracle", "gordon"):
        assert command._tower_label(agent, {"type": "turn_start"}) is None
    assert "at work" not in Path(command.__file__).read_text(encoding="utf-8")


def test_a_real_donna_run_writes_the_markers_the_hologram_reads(tmp_path, monkeypatch):
    """Through oracle/turns.plan, the runner every desk, the editor and the
    wildcards use: she is active with her lane while the run is open."""
    from estate.loop import plan_route
    from estate.runtime.oracle import lane, turns

    seen = {}

    def run_turn(client, **_):
        seen["during"] = command.payload(tmp_path, now=datetime.now(UTC))["estate"]["agents"]["oracle"]
        return type("R", (), {"reply": "[]", "iterations": 1})()

    monkeypatch.setattr(plan_route, "run_turn", run_turn)
    monkeypatch.setattr(lane, "_tracer", None)
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    (tmp_path / "traces").mkdir()
    turns.plan(tmp_path, system="s", prompt="p", model="m", builtin=(), hook=None, max_iterations=1,
               label="reader:markets")
    assert seen["during"]["active"] and seen["during"]["room"] == "The Library"
    assert seen["during"]["doing"] == "reading, markets desk"
    after = command.payload(tmp_path, now=datetime.now(UTC))["estate"]["agents"]["oracle"]
    assert not after["active"] and after["doing"] is None


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def test_route_guess_is_a_name_or_alfred():
    """Decision 0174: only a name sends to Fox, as on every other door
    (agents.route). A keyword or who he spoke to last no longer does."""
    rules = command.RULES
    assert command.route_guess("Fox, what's on my calendar tomorrow?", rules) == ("fox", "you named Fox")
    assert command.route_guess("lucius: hello", rules) == ("fox", "you named Fox")
    assert command.route_guess("Alfred please fix the bug", rules) == ("alfred", "you named Alfred")
    assert command.route_guess("please fix the login page", rules) == ("alfred", "Alfred answers first")
    assert command.route_guess("and then?", rules) == ("alfred", "Alfred answers first")
    assert command.line_reason("please fix the login page", "fox") == "your pick"
    assert command.line_reason("Fox, fix it", "fox") == "you named Fox"
    assert set(command.RULES) == {"names"}


# ---------------------------------------------------------------------------
# The channel, the model and the in-tray
# ---------------------------------------------------------------------------

def test_the_reply_model_comes_from_the_trace_after_a_fallback(tmp_path):
    now = _now()
    store = approvals.Store(tmp_path)
    outbound = min(approvals.OUTBOUND)
    alfred_ask = store.queue(outbound, {"text": "Hello there."}, turn_id="t_alf1", said="Send a greeting.")
    fox_ask = store.queue("save_note", {"text": "A made-up note."}, turn_id="t_fox2", said="Keep a note.")
    merge = store.queue(ship.MERGE_TOOL, {"pr": 7}, said="Merge PR 7: a made-up change")
    _trace(tmp_path, [
        {"type": "turn_start", "turn_id": "t_alf1", "agent": "alfred", "user_message": "What is the weather?",
         "ts": _at(now, 20)},
        {"type": "channel", "channel": "dashboard", "trust": "owner-mac", "agent": "alfred", "ts": _at(now, 20)},
        {"type": "fallback", "from": "claude-opus-5-5", "to": "claude-sonnet-5-5", "agent": "alfred",
         "ts": _at(now, 19.5)},
        {"type": "llm", "kind": "loop", "turn_id": "t_alf1", "agent": "alfred", "model": "claude-opus-5-5",
         "ts": _at(now, 19)},
        {"type": "approval_queued", "id": alfred_ask, "tool": outbound, "agent": "alfred", "ts": _at(now, 18.8)},
        {"type": "tool", "tool": "pass_to_fox", "args": {}, "output": "Job 3 is drafted for Fox, not started.",
         "turn_id": "t_alf1", "agent": "alfred", "call_id": "c1", "ts": _at(now, 18.5)},
        {"type": "turn_end", "turn_id": "t_alf1", "agent": "alfred", "reply": "Mild and dry.",
         "ts": _at(now, 18)},
        {"type": "turn_start", "turn_id": "t_fox2", "agent": "fox", "user_message": "Fox, fix the button.",
         "ts": _at(now, 10)},
        {"type": "llm", "kind": "loop", "turn_id": "t_fox2", "agent": "fox", "model": "claude-fable-5-2",
         "ts": _at(now, 9)},
        {"type": "turn_end", "turn_id": "t_fox2", "agent": "fox", "reply": "Fixed.", "ts": _at(now, 8)},
        {"type": "turn_start", "turn_id": "t_sched", "agent": "alfred", "user_message": "Morning check.",
         "ts": _at(now, 5)},
        {"type": "channel", "channel": "scheduler", "trust": "owner-mac", "agent": "alfred", "ts": _at(now, 5)},
        {"type": "turn_end", "turn_id": "t_sched", "agent": "alfred", "reply": "Nothing new.", "ts": _at(now, 4)},
    ])
    out = command.payload(tmp_path, now=now)
    lines = out["channel"]["lines"]
    said = [(ln["from"], ln["to"], ln["text"]) for ln in lines]
    assert said == [("you", "alfred", "What is the weather?"),
                    ("alfred", "fox", "Job 3 is drafted for Fox, not started."),
                    ("alfred", "you", "Mild and dry."),
                    ("you", "fox", "Fox, fix the button."),
                    ("fox", "you", "Fixed.")]       # the scheduler's own turn is not a line
    assert lines[0]["why"] == "Alfred answers first" and lines[3]["why"] == "you named Fox"
    assert lines[1]["side"] is True and lines[0]["side"] is False
    assert lines[2]["model"] == "claude-sonnet-5-5" and lines[2]["model_tag"] == "Sonnet 5.5"
    assert lines[4]["model_tag"] == "Fable 5.2" and lines[0]["model_tag"] is None
    assert lines[2]["approval"] == alfred_ask
    assert out["channel"]["models"] == {"alfred": "Sonnet 5.5", "fox": "Fable 5.2",
                                        "oracle": None, "gordon": None}
    assert set(out["channel"]["routing"]) == {"names"}
    assert out["channel"]["routing"]["names"]["fox"] == ["fox", "lucius"]

    waiting = {w["id"]: w for w in out["waiting"]}
    assert set(waiting) == {alfred_ask, fox_ask, merge}
    assert waiting[alfred_ask]["from"] == "alfred" and waiting[alfred_ask]["to"] == "outside"
    assert waiting[fox_ask]["from"] == "fox" and waiting[fox_ask]["summary"]
    assert waiting[merge]["from"] == "fox" and waiting[merge]["to"] == "the live Estate"
    assert waiting[merge]["tool"] == ship.MERGE_TOOL and waiting[merge]["asked_at"]
    assert out["estate"]["waiting"] == 3
    # the pass to Fox was 18.5 minutes ago: past the spark window
    assert out["estate"]["sparks"] == []
    later = command.payload(tmp_path, now=now - timedelta(minutes=17))["estate"]["sparks"]
    assert later and later[0]["from"] == "alfred" and later[0]["to_room"] == "Workshop"


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------

def test_tokens_split_by_agent_and_by_hour(tmp_path, monkeypatch):
    now = _now()
    local = now.astimezone()

    def row(hour: int, agent: str, n_in: int, n_out: int, provider: str = "claude-plan") -> dict:
        ts = local.replace(hour=hour, minute=15).astimezone(UTC).isoformat()
        return {"ts": ts, "provider": provider, "model": "claude-opus-5-5", "kind": "loop",
                "turn_id": "", "in": n_in, "out": n_out, "agent": agent, "subagent": ""}

    yesterday = row(10, "alfred", 999, 999)
    yesterday["ts"] = (local - timedelta(days=1)).astimezone(UTC).isoformat()
    rows = [row(10, "alfred", 1000, 200), row(11, "fox", 3000, 500), row(11, "alfred", 100, 50),
            yesterday]
    (tmp_path / "usage.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    monkeypatch.setenv("ESTATE_DAILY_TOKENS", "2_000_000")
    out = command.payload(tmp_path, now=now)
    spend = out["spend"]
    assert spend["by_agent"]["alfred"]["tokens"] == 1350 and spend["by_agent"]["fox"]["tokens"] == 3500
    assert spend["tokens"] == 4850 and spend["limit"] == 2_000_000
    # plan calls at list price: Opus 5.5 is $4 in and $20 out per million
    assert spend["by_agent"]["fox"]["api_usd"] == pytest.approx(3000 * 4e-6 + 500 * 20e-6)
    assert spend["api_usd"] == pytest.approx(4100 * 4e-6 + 750 * 20e-6)
    assert spend["spent_usd"] is None                # nothing was charged exactly
    hours = out["hours"]
    # always the last 24 hours, oldest first, so one hour after midnight is not the whole chart
    assert [h["hour"] for h in hours] == list(range(13, 24)) + list(range(13))
    assert hours[-3] == {"hour": 10, "alfred": 1200, "fox": 0}
    assert hours[-2] == {"hour": 11, "alfred": 150, "fox": 3500}
    assert sum(h["alfred"] + h["fox"] for h in hours) == 4850   # yesterday's 10:00 is over 24 hours ago


# ---------------------------------------------------------------------------
# Fox's pipeline, the desk and the day
# ---------------------------------------------------------------------------

def test_pipeline_desk_and_day_read_their_stores(tmp_path):
    import sqlite3

    from estate.db import connect
    from estate.runtime import jobs

    now = _now()
    conn = connect(tmp_path)
    queued = jobs.create(conn, "Add a made-up page.")
    building = jobs.create(conn, "Rework the made-up widget.")
    jobs.move(conn, building, jobs.BUILDING)
    jobs.create(conn, "A drafted made-up job.", status=jobs.DRAFTED)
    start = (now + timedelta(hours=2)).isoformat()
    conn.execute("INSERT INTO calendar_events (title, start) VALUES (?, ?)", ("Made-up lunch", start))
    conn.execute("INSERT INTO calendar_events (title, start) VALUES (?, ?)",
                 ("Too far ahead", (now + timedelta(days=3)).isoformat()))
    conn.commit()
    conn.close()
    with sqlite3.connect(tmp_path / "inbox.db") as db:
        db.execute("CREATE TABLE sorted (id TEXT PRIMARY KEY, category TEXT, why TEXT, link TEXT, "
                   "sorted_at TEXT)")
        db.executemany("INSERT INTO sorted VALUES (?, ?, '', '', '')",
                       [("m1", "reply"), ("m2", "noise"), ("m3", "bills")])
    out = command.payload(tmp_path, now=now)
    pipe = out["pipeline"]
    assert pipe["queued"] == 1 and pipe["building"] == 1 and pipe["needs_you"] == 1 and pipe["shipped"] == 0
    assert pipe["job"] == {"id": building, "title": "Rework the made-up widget.", "stage": "build"}
    assert queued != building
    desk = out["desk"]
    assert desk == {"sorted": 3, "flagged": 2, "needs_you": 1, "nudges": None, "next": None}
    assert [e["title"] for e in out["day"]["events"]] == ["Made-up lunch"]
    assert out["day"]["events"][0]["who"] == "you" and out["day"]["quiet"] is None
    rooms = {r["name"]: r["idle"] for r in out["estate"]["rooms"]}
    assert rooms["Workshop"] == "1 queued" and rooms["Drafting room"] == "1 drafted"
