"""DETERMINISTIC EVAL -- the plan route (estate/loop/plan_route.py).

ESTATE_PROVIDER=claude-plan runs a turn on a Claude subscription through the
Claude Agent SDK, in place of run_loop. These checks pin what that route
promises, offline and without the SDK installed (CI installs only `.[dev]`):

  1. the SDK's subprocess gets ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN
     blanked, so Claude Code cannot bill an API account
  2. the SDK's messages become the loop's events: one `llm` event per model
     call, with the stream's final output count and stop reason, and one
     `tool` event per call, with what the registry returned
  3. the charter guard, as a PreToolUse hook, denies a call outside an
     enforced charter with the API route's refusal and charter_block event
  4. a whole Alfred turn on the route: the side calls and the turn go through
     the plan client, run_loop never runs, the trace has llm, tool and
     turn_end, and the receipt says route "plan" with $0 that is not an
     estimate. A turn on any other provider says route "api", as before.

The SDK's message classes are matched by name, so the stand-ins below share
their names and fields. options(), mcp_server() and pre_tool_use() build SDK
objects and are swapped for plain ones here; the one check that needs the
real SDK skips without it.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

import pytest

import estate.app
from estate.loop import plan_route
from estate.loop.plan_route import PREFIX, PlanClient, Trace
from estate.ops import pricing
from estate.runtime import charter_guard
from estate.tools.registry import Tool, ToolRegistry
from evals.helpers import ScriptedClient, make_alfred, response, text_block

SONNET = "claude-sonnet-5"


# ---- stand-ins for the SDK's classes (same names, same fields) -------------

@dataclass
class TextBlock:
    text: str


@dataclass
class ToolUseBlock:
    id: str
    name: str
    input: dict


@dataclass
class ToolResultBlock:
    tool_use_id: str
    content: Any = None
    is_error: bool | None = None


@dataclass
class AssistantMessage:
    content: list
    model: str = SONNET
    usage: dict | None = None
    message_id: str | None = None
    stop_reason: str | None = None
    parent_tool_use_id: str | None = None


@dataclass
class UserMessage:
    content: Any


@dataclass
class StreamEvent:
    event: dict


@dataclass
class ResultMessage:
    subtype: str = "success"
    is_error: bool = False
    result: str | None = None
    usage: dict | None = None
    stop_reason: str | None = "end_turn"
    errors: list = field(default_factory=list)


def _call(message_id: str, out: int, stop: str) -> list:
    """The stream events that open and close one model call."""
    return [StreamEvent({"type": "message_start", "message": {"id": message_id}}),
            StreamEvent({"type": "message_delta", "delta": {"stop_reason": stop},
                         "usage": {"output_tokens": out}})]


def _registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(Tool("list_events", "List events.", {"type": "object"}, lambda **a: "dentist 15:00"))
    reg.register(Tool("send_message", "Send a message.", {"type": "object"}, lambda **a: "sent"))
    return reg


# ---- 1. the plan bills the subscription, never an API key -----------------

def test_the_sdk_subprocess_gets_no_api_key():
    assert plan_route.sdk_env() == {"ANTHROPIC_API_KEY": "", "ANTHROPIC_AUTH_TOKEN": ""}
    assert plan_route.route_of("claude-plan") == "plan"
    assert plan_route.route_of("anthropic") == "api"


def test_the_real_options_blank_the_key_and_load_only_alfreds_tools():
    pytest.importorskip("claude_agent_sdk")
    opts = plan_route.options(model=SONNET, system="s", max_turns=3,
                              allowed=(PREFIX + "list_events",))
    assert opts.env["ANTHROPIC_API_KEY"] == "" and opts.env["ANTHROPIC_AUTH_TOKEN"] == ""
    assert opts.tools == [] and opts.setting_sources == [] and opts.strict_mcp_config
    assert opts.allowed_tools == ["mcp__alfred__list_events"]


def test_a_one_off_plan_call_does_not_think_and_a_turn_still_may():
    # 2026-12-08: Claude Code thinks unless told not to, so every gate and
    # consolidation call on the plan thought first. Consolidation wrote about
    # 6,000 tokens on Haiku and the chat's `done` came a minute after the reply.
    pytest.importorskip("claude_agent_sdk")
    assert plan_route.options(model=SONNET, system="s", max_turns=1,
                              think=False).thinking == {"type": "disabled"}
    assert plan_route.options(model=SONNET, system="s", max_turns=3).thinking is None


def test_a_plan_call_costs_no_api_dollars_whatever_its_model():
    assert pricing.price_for("claude-plan", SONNET) == (0.0, 0.0)
    assert pricing.price_for("anthropic", SONNET) != (0.0, 0.0)


# ---- 2. the SDK's messages are read as the loop's events ------------------

def test_one_llm_event_per_model_call_and_one_tool_event_per_call():
    events, ran = [], [("list_events", "{}", "dentist 15:00", 4)]
    trace = Trace(lambda kind, ev: events.append((kind, ev)), ran)
    early = {"input_tokens": 1000, "cache_read_input_tokens": 200, "output_tokens": 3}
    for message in [
        *_call("m1", 40, "tool_use"),
        AssistantMessage([TextBlock("Checking.")], usage=early, message_id="m1"),
        AssistantMessage([ToolUseBlock("tu1", PREFIX + "list_events", {})],
                         usage=early, message_id="m1"),
        UserMessage([ToolResultBlock("tu1", [{"type": "text", "text": "(a preview)"}])]),
        *_call("m2", 12, "end_turn"),
        AssistantMessage([TextBlock("Dentist at 3pm.")],
                         usage={"input_tokens": 1300, "output_tokens": 1}, message_id="m2"),
        ResultMessage(result="Dentist at 3pm."),
    ]:
        trace.read(message)
    result = trace.finish()

    # "step" says a tool started; the chat's step log reads it (test_chat_step_log)
    assert [kind for kind, _ in events] == ["step", "llm", "tool", "llm"]
    first, tool, second = (ev for kind, ev in events if kind != "step")
    # cached input counts as input; the output count is the stream's, not the snapshot
    assert first["usage"] == {"in": 1200, "out": 40, "cached": 200} and first["stop_reason"] == "tool_use"
    assert second["usage"] == {"in": 1300, "out": 12} and second["model"] == SONNET
    # the registry's own output, not Claude Code's preview of it
    assert tool == {"tool": "list_events", "args": {}, "output": "dentist 15:00",
                    "call_id": "tu1", "duration_ms": 4}
    assert result.reply == "Dentist at 3pm." and result.iterations == 2
    assert result.tool_calls == [tool] and not result.limit_reached


# ---- a clear desk: build turns tell Claude Code when to summarise ----------

@dataclass
class SystemMessage:
    subtype: str
    data: dict


def test_a_build_turn_tells_claude_code_when_to_clear_its_desk():
    from estate.runtime import workshop

    assert workshop.desk_env() == {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": str(workshop.DESK_TOKENS),
                                   **workshop.SHARED_VENV_ENV}
    assert 50_000 <= workshop.DESK_TOKENS <= 150_000
    pytest.importorskip("claude_agent_sdk")
    opts = plan_route.options(model=SONNET, system="s", max_turns=3, env=workshop.desk_env())
    assert opts.env["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] == str(workshop.DESK_TOKENS)
    # a setting can never put a key back: the turn stays on the plan
    keyed = plan_route.options(model=SONNET, system="s", max_turns=3,
                               env={"ANTHROPIC_API_KEY": "sk-not-blank"})
    assert keyed.env["ANTHROPIC_API_KEY"] == ""
    # a chat turn sets nothing
    assert "CLAUDE_CODE_AUTO_COMPACT_WINDOW" not in plan_route.options(
        model=SONNET, system="s", max_turns=3).env


def test_fox_his_writers_and_his_tree_workers_all_get_the_desk_setting():
    import inspect

    from estate.runtime import fox, pool, tree, workshop

    assert "desk_env()" in inspect.getsource(fox)
    # a worker builds one slice: its desk is cleared sooner than Fox's
    for module in (pool, tree):
        assert "desk_env(workshop.WORKER_DESK_TOKENS)" in inspect.getsource(module), module.__name__
    assert workshop.desk_env(workshop.WORKER_DESK_TOKENS) == {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "60000",
                                                             **workshop.SHARED_VENV_ENV}
    assert workshop.WORKER_DESK_TOKENS < workshop.DESK_TOKENS


def test_a_summary_claude_code_wrote_is_on_the_trace_with_what_it_read(tmp_path):
    events = []
    trace = Trace(lambda kind, ev: events.append((kind, ev)), [])
    usage = {"input_tokens": 99_000, "output_tokens": 3}
    for message in [
        AssistantMessage([TextBlock("Reading.")], usage=usage, message_id="m1"),
        SystemMessage("compact_boundary", {"compact_metadata": {"trigger": "auto",
                                                                "pre_tokens": 101_000}}),
        SystemMessage("status", {"status": "requesting"}),
        AssistantMessage([TextBlock("Done.")], usage={"input_tokens": 30_000}, message_id="m2"),
        ResultMessage(result="Done."),
    ]:
        trace.read(message)
    assert [ev for kind, ev in events if kind == "compact"] == [
        {"pre_tokens": 101_000, "trigger": "auto", "iteration": 0}]
    assert trace.finish().iterations == 2   # the summary is not one of the turn's steps

    # the ledger counts what the summary read, under its own kind
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]))
    app.tracer.event("compact", {"pre_tokens": 101_000, "trigger": "auto", "iteration": 4})
    rows = [json.loads(r) for r in (tmp_path / "home" / "usage.jsonl").read_text().splitlines()]
    assert [(r["kind"], r["in"]) for r in rows] == [("compact", 101_000)]


# ---- tools on demand: a core stays loaded, the rest load when asked for ----

def test_core_tools_stay_loaded_and_the_rest_wait_on_a_second_server():
    reg = _registry()
    first, rest, names = plan_route.split_tools(reg, ("list_events", "not_registered"))
    assert [s["name"] for s in first.schemas()] == ["list_events"] and first.server == "alfred"
    assert [s["name"] for s in rest.schemas()] == ["send_message"] and rest.server == "alfred_more"
    assert names == ("mcp__alfred__list_events", "mcp__alfred_more__send_message")
    # either server's handler reaches the same registry
    assert rest.execute("send_message", {}) == "sent"
    # both names read back as the registry's
    assert [plan_route.tool_name(n) for n in names] == ["list_events", "send_message"]


def test_with_no_core_or_nothing_outside_it_every_tool_is_sent_as_before():
    reg = _registry()
    for core in ((), ("unknown",), ("list_events", "send_message")):
        first, rest, names = plan_route.split_tools(reg, core)
        assert first is reg and rest is None
        assert names == (PREFIX + "list_events", PREFIX + "send_message")


def test_the_real_options_mark_the_core_always_loaded_and_defer_the_rest():
    pytest.importorskip("claude_agent_sdk")
    opts = plan_route.options(model=SONNET, system="s", max_turns=3,
                              server={"type": "sdk", "name": "alfred"},
                              more={"type": "sdk", "name": "alfred_more"},
                              builtin=(plan_route.TOOL_SEARCH,))
    assert opts.mcp_servers["alfred"]["alwaysLoad"] is True
    assert "alwaysLoad" not in opts.mcp_servers["alfred_more"]
    assert opts.tools == ["ToolSearch"]


def test_loading_a_definition_is_on_the_trace_and_is_not_a_tool_call():
    events, ran = [], [("send_message", "{}", "sent", 2)]
    trace = Trace(lambda kind, ev: events.append((kind, ev)), ran)
    usage = {"input_tokens": 1000, "output_tokens": 3}
    for message in [
        AssistantMessage([ToolUseBlock("ts1", "ToolSearch", {"query": "select:send_message"})],
                         usage=usage, message_id="m1"),
        UserMessage([ToolResultBlock("ts1", [{"type": "tool_reference"}])]),
        AssistantMessage([ToolUseBlock("tu1", plan_route.MORE_PREFIX + "send_message", {})],
                         usage=usage, message_id="m2"),
        UserMessage([ToolResultBlock("tu1", "sent")]),
        AssistantMessage([TextBlock("Drafted.")], usage=usage, message_id="m3"),
        ResultMessage(result="Drafted."),
    ]:
        trace.read(message)
    result = trace.finish()
    assert [kind for kind, _ in events] == ["llm", "tool_search", "step", "llm", "tool", "llm"]
    assert [t["tool"] for t in result.tool_calls] == ["send_message"]
    assert result.iterations == 3   # the search costs a model call, and the trace says so


def test_the_charter_is_never_asked_about_the_search_itself():
    async def deny_all(input_data, tool_use_id, context):
        return {"hookSpecificOutput": {"permissionDecision": "deny"}}
    hook = plan_route._letting_search(deny_all)
    assert asyncio.run(hook({"tool_name": "ToolSearch", "tool_input": {}}, "t", None)) == {}
    assert asyncio.run(hook({"tool_name": plan_route.MORE_PREFIX + "send_message"}, "t", None))


def test_a_call_split_by_a_tool_result_counts_once():
    # 2026-12-11: Claude Code runs a tool while the model call is still
    # writing, so a tool result can land between two blocks of one call.
    # Each block after it used to start a new "call": one Fox job logged
    # 122 calls for 48 and the usage ledger read 2.5 times too high.
    events, ran = [], [("list_events", "{}", "dentist 15:00", 4),
                       ("send_message", "{}", "sent", 2)]
    trace = Trace(lambda kind, ev: events.append((kind, ev)), ran)
    usage = {"input_tokens": 1000, "output_tokens": 3}
    for message in [
        *_call("m1", 50, "tool_use"),
        AssistantMessage([ToolUseBlock("tu1", PREFIX + "list_events", {})],
                         usage=usage, message_id="m1"),
        UserMessage([ToolResultBlock("tu1", "dentist 15:00")]),
        AssistantMessage([ToolUseBlock("tu2", PREFIX + "send_message", {})],
                         usage=usage, message_id="m1"),
        UserMessage([ToolResultBlock("tu2", "sent")]),
        *_call("m2", 9, "end_turn"),
        AssistantMessage([TextBlock("Done.")], usage={"input_tokens": 1400, "output_tokens": 1},
                         message_id="m2"),
        ResultMessage(result="Done."),
    ]:
        trace.read(message)
    result = trace.finish()
    llm = [ev for kind, ev in events if kind == "llm"]
    assert [ev["usage"]["in"] for ev in llm] == [1000, 1400]
    assert result.iterations == 2 and len(result.tool_calls) == 2
    # the late block's step is the call it belongs to, not a new one
    assert [ev["iteration"] for kind, ev in events if kind == "step"] == [1, 1]


def test_text_streams_only_when_asked():
    for stream, expected in ((True, [("text", {"delta": "Hi"})]), (False, [])):
        events = []
        trace = Trace(lambda kind, ev, out=events: out.append((kind, ev)), [], stream=stream)
        trace.read(StreamEvent({"type": "content_block_delta",
                                "delta": {"type": "text_delta", "text": "Hi"}}))
        assert events == expected


def test_hitting_max_turns_keeps_what_was_written_and_says_so():
    trace = Trace(lambda kind, ev: None, [])
    trace.read(AssistantMessage([TextBlock("Partial answer.")], message_id="m1"))
    trace.read(ResultMessage(subtype="error_max_turns", is_error=True))
    result = trace.finish()
    assert result.limit_reached and result.reply == "Partial answer."


def test_a_failed_plan_call_raises_like_a_failed_api_call():
    trace = Trace(lambda kind, ev: None, [])
    trace.read(ResultMessage(subtype="error_during_execution", is_error=True,
                             errors=["rate limited"]))
    with pytest.raises(RuntimeError, match="rate limited"):
        trace.finish()


# ---- 3. the charter guard as a PreToolUse hook ----------------------------

def test_the_charter_hook_denies_a_call_outside_the_charter():
    events = []
    guarded = charter_guard.GuardedTools(_registry(), ["calendar"], ["list_events"],
                                         lambda kind, ev: events.append((kind, ev)))
    hook = charter_guard.pre_tool_use(guarded, plan_route.tool_name)

    allowed = asyncio.run(hook({"tool_name": PREFIX + "list_events", "tool_input": {}}, "tu1", None))
    denied = asyncio.run(hook({"tool_name": PREFIX + "send_message", "tool_input": {}}, "tu2", None))

    assert allowed == {}
    out = denied["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and out["hookEventName"] == "PreToolUse"
    # the same words and the same event as the API route's refusal
    assert out["permissionDecisionReason"] == charter_guard.REFUSAL.format(
        charters="calendar", tool="send_message", allowed="list_events")
    assert events == [("charter_block", {"tool": "send_message", "charters": ["calendar"],
                                         "allowed": ["list_events"]})]


def test_a_denied_call_is_on_the_trace_with_its_refusal():
    ran = []
    guarded = charter_guard.GuardedTools(_registry(), ["calendar"], ["list_events"])
    hook = plan_route._noting(charter_guard.pre_tool_use(guarded, plan_route.tool_name), ran)
    asyncio.run(hook({"tool_name": PREFIX + "send_message", "tool_input": {"to": "x"}}, "tu1", None))
    events = []
    trace = Trace(lambda kind, ev: events.append(ev), ran)
    trace.read(AssistantMessage([ToolUseBlock("tu1", PREFIX + "send_message", {"to": "x"})],
                                message_id="m1"))
    trace.read(UserMessage([ToolResultBlock("tu1", "hook error: Refused ...", is_error=True)]))
    assert events[-1]["output"].startswith("Refused: the charter calendar")


def test_a_call_the_hook_missed_is_still_refused_by_the_guarded_tools():
    guarded = charter_guard.GuardedTools(_registry(), ["calendar"], ["list_events"])
    out = plan_route.call_tool(guarded, "send_message", {}, None, [])
    assert out["content"][0]["text"].startswith("Refused: the charter calendar")


# ---- 4. a whole Alfred turn on the plan -----------------------------------

class FakeServer:
    """What mcp_server returns here: the tools, callable as Claude Code would."""

    def __init__(self, tools, notify, ran):
        self.tools, self.notify, self.ran = tools, notify, ran

    def call(self, name: str, args: dict) -> dict:
        return plan_route.call_tool(self.tools, name, args, self.notify, self.ran)


@pytest.fixture
def plan_sdk(monkeypatch):
    """Swap the three SDK builders for plain ones; record every query."""
    seen: list[dict] = []
    monkeypatch.setattr(plan_route, "options", lambda **kw: kw)
    monkeypatch.setattr(plan_route, "mcp_server", FakeServer)
    monkeypatch.setattr(plan_route, "pre_tool_use", lambda hook: {"PreToolUse": [hook]})

    async def query(*, prompt, options):
        seen.append({"prompt": prompt, **options})
        if options.get("server") is None:       # a side call: the gate, consolidation...
            yield ResultMessage(result=json.dumps({"retrieve": False, "reason": "chat"}),
                                usage={"input_tokens": 50, "output_tokens": 5})
            return
        for event in _call("m1", 30, "tool_use"):
            yield event
        yield AssistantMessage([ToolUseBlock("tu1", PREFIX + "list_events", {})],
                               usage={"input_tokens": 900}, message_id="m1")
        output = options["server"].call("list_events", {})
        yield UserMessage([ToolResultBlock("tu1", output["content"])])
        for event in _call("m2", 10, "end_turn"):
            yield event
        yield AssistantMessage([TextBlock("Dentist at 3pm.")],
                               usage={"input_tokens": 1000}, message_id="m2")
        yield ResultMessage(result="Dentist at 3pm.")

    return seen, query


def test_a_turn_on_the_plan_answers_traces_and_costs_no_api_dollars(tmp_path, plan_sdk, monkeypatch):
    seen, query = plan_sdk
    monkeypatch.setenv("ESTATE_GATE", "model")   # decision 0125: this pins the model gate's side call
    monkeypatch.setattr(estate.app, "run_loop", lambda **kw: pytest.fail("run_loop ran on the plan"))
    app = make_alfred(tmp_path / "home", client=PlanClient(query=query),
                      provider="claude-plan", model=SONNET, history_turns=2)
    app.tools.register(Tool("list_events", "List events.", {"type": "object"},
                            lambda **a: "dentist 15:00"))
    app.session.history = [{"role": "user", "content": "I'm Vinay."},
                           {"role": "assistant", "content": "Hello, Vinay."}]

    result = app.respond("What's on tomorrow?", source="discord")

    assert result.reply == "Dentist at 3pm."
    turn = next(q for q in seen if q.get("server") is not None)
    assert turn["prompt"].endswith("## The message\n\nWhat's on tomorrow?") and turn["model"] == SONNET
    assert "I'm Vinay." in turn["prompt"] and "I'm Vinay." not in turn["system"]   # decision 0081
    # the gate and consolidation ask Claude Code not to think; the turn is left alone
    side = [q for q in seen if q.get("server") is None]
    assert side and all(q["think"] is False for q in side)
    assert "think" not in turn
    # tools on demand: his "what's on" hints list_events (decision 0130), so it
    # is loaded; send_message is outside the core and unhinted, so it is on MORE
    assert PREFIX + "list_events" in turn["allowed"]
    assert plan_route.MORE_PREFIX + "send_message" in turn["allowed"]
    assert PREFIX + "search_web" in turn["allowed"] and turn["more"] is not None
    assert turn["builtin"] == (plan_route.TOOL_SEARCH,)
    # no enforced charter: the one hook is the loop guard's (decision 0010)
    (hook,) = turn["hooks"]["PreToolUse"]
    assert asyncio.run(hook({"tool_name": PREFIX + "list_events", "tool_input": {}}, "t", None)) == {}

    receipt = result.receipt
    assert receipt["route"] == "plan"
    assert receipt["model"]["usd"] == 0.0 and receipt["total_usd"] == 0.0
    assert receipt["model"]["estimate"] is False
    assert {"kind": "loop", "n": 2} in receipt["model"]["calls"]
    assert [t["tool"] for t in receipt["tools"]] == ["list_events"]

    lines = [json.loads(line) for f in (tmp_path / "home" / "traces").glob("*.jsonl")
             for line in f.read_text().splitlines()]
    kinds = [e["type"] for e in lines]
    assert {"llm", "tool", "turn_end", "receipt"} <= set(kinds)
    assert kinds.index("tool") < kinds.index("turn_end")
    usage = [json.loads(r) for r in (tmp_path / "home" / "usage.jsonl").read_text().splitlines()]
    assert usage and all(r["provider"] == "claude-plan" for r in usage)


def test_an_enforced_charter_reaches_the_plan_turn_as_a_hook(tmp_path, plan_sdk, monkeypatch):
    seen, query = plan_sdk
    monkeypatch.setattr(charter_guard, "guard", lambda reg, home, head, notify:
                        charter_guard.GuardedTools(reg, ["calendar"], ["list_events"], notify))
    app = make_alfred(tmp_path / "home", client=PlanClient(query=query),
                      provider="claude-plan", model=SONNET)
    app.tools.register(Tool("list_events", "List events.", {"type": "object"},
                            lambda **a: "dentist 15:00"))
    app.respond("What's on tomorrow?")
    turn = next(q for q in seen if q.get("server") is not None)
    (hook,) = turn["hooks"]["PreToolUse"]
    denied = asyncio.run(hook({"tool_name": PREFIX + "send_message", "tool_input": {}}, "t", None))
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_the_api_route_is_unchanged_and_says_so(tmp_path):
    client = ScriptedClient([response([text_block('{"retrieve": false}')]),
                             response([text_block("Hello.")])])
    app = make_alfred(tmp_path / "home", client=client, provider="anthropic", model=SONNET)
    result = app.respond("what can you do?")   # "hi" would skip the gate call by rule
    assert result.reply == "Hello." and result.receipt["route"] == "api"
    assert result.receipt["model"]["estimate"] is True


def test_get_client_builds_the_plan_client_or_says_how_to_install(monkeypatch):
    from estate.config import Settings
    from estate.loop import models

    monkeypatch.setattr(plan_route, "available", lambda: False)
    with pytest.raises(SystemExit, match="uv sync --extra plan"):
        models.get_client(Settings(provider="claude-plan"))

    monkeypatch.setattr(plan_route, "available", lambda: True)
    monkeypatch.delenv("ESTATE_MODEL", raising=False)
    settings = Settings(provider="claude-plan", model="", small_model="")
    assert isinstance(models.get_client(settings), PlanClient)
    assert (settings.model, settings.small_model) == models.models_for("anthropic")


def test_a_tool_claude_code_ran_is_timed_from_the_ask_to_its_result(monkeypatch):
    """Read, Bash and subagents are run by Claude Code, so no handler of
    Alfred's timed them and the trace said 0 ms for every one."""
    clock = iter([10.0, 10.0, 12.5, 12.5])
    monkeypatch.setattr(plan_route.time, "perf_counter", lambda: next(clock, 99.0))
    events = []
    trace = Trace(lambda kind, ev: events.append((kind, ev)), [])
    trace.read(AssistantMessage([ToolUseBlock("tu1", "Bash", {"command": "make eval"}),
                                 ToolUseBlock("tu2", "Read", {"file_path": "a.py"})], message_id="m1"))
    trace.read(UserMessage([ToolResultBlock("tu1", "3 passed"), ToolResultBlock("tu2", "x = 1")]))
    tools = [ev for kind, ev in events if kind == "tool"]
    assert [(t["tool"], t["duration_ms"]) for t in tools] == [("Bash", 2500), ("Read", 2500)]


def test_a_tool_alfred_ran_keeps_the_time_its_handler_measured():
    events = []
    ran = [("list_events", plan_route._args_key({"day": "today"}), "dentist 15:00", 7)]
    trace = Trace(lambda kind, ev: events.append((kind, ev)), ran)
    trace.read(AssistantMessage([ToolUseBlock("tu1", PREFIX + "list_events", {"day": "today"})],
                                message_id="m1"))
    trace.read(UserMessage([ToolResultBlock("tu1", "dentist 15:00")]))
    (tool,) = [ev for kind, ev in events if kind == "tool"]
    assert (tool["output"], tool["duration_ms"]) == ("dentist 15:00", 7)


def test_a_build_turn_never_syncs_the_shared_venv():
    """.venv is shared by every checkout: a `uv run` in a workshop once pointed the
    live Estate's editable install at Fox's copy (2026-12-11)."""
    from estate.runtime import workshop  # noqa: PLC0415

    env = workshop.desk_env()
    assert env["UV_NO_SYNC"] == "1" and env["PYTHONPATH"] == "."
