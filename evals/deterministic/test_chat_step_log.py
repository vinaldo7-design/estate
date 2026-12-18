"""DETERMINISTIC EVAL -- what the chat shows while a long turn runs.

Two fixes from 2026-12-08, when a 150-step workshop turn ran in the chat:

  1. The live card said "still waiting: slow models (free tiers especially)
     can queue..." after 20 seconds, during a turn that was busy the whole
     time. Now the plan route sends a `step` event when a tool starts, with
     the step number and the turn's limit, and the card's status line says
     the step, the tool running and for how long. The warning appears only
     after QUIET_MS with no event at all, and names no free tier.
  2. The text Alfred wrote between tools was wiped when the next step began.
     Now it moves into a step log (with the tools, in order), open while the
     turn runs and folded when it is done, with the final reply below it.

`step` is for the live chat only: it is never written to the trace.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import estate.app
from estate.loop import plan_route
from estate.loop.plan_route import PREFIX, PlanClient, Trace
from estate.tools.registry import Tool
from evals.deterministic.test_plan_route import (
    AssistantMessage,
    FakeServer,
    ResultMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)
from evals.helpers import make_alfred

ROOT = Path(__file__).resolve().parents[2]
JS = (ROOT / "estate/ops/static/js/render.js").read_text(encoding="utf-8")


# ---- 1. the plan says when a tool starts --------------------------------------

def test_a_tool_start_is_a_step_event_with_the_step_and_the_limit():
    events = []
    trace = Trace(lambda kind, ev: events.append((kind, ev)), [], cap=150)
    trace.read(AssistantMessage([TextBlock("Running the evals.")], message_id="m1"))
    trace.read(AssistantMessage([ToolUseBlock("tu1", "Bash", {"command": "make eval"})],
                                message_id="m1"))
    assert events == [("step", {"tool": "Bash", "args": {"command": "make eval"},
                                "iteration": 1, "max_iterations": 150})]
    # the tool's own event comes only when it ends
    trace.read(UserMessage([ToolResultBlock("tu1", "1863 passed")]))
    trace.read(AssistantMessage([ToolUseBlock("tu2", PREFIX + "list_events", {})],
                                message_id="m2"))
    assert [k for k, _ in events] == ["step", "llm", "tool", "step"]
    assert events[-1][1]["iteration"] == 2


@pytest.fixture
def plan_turn(monkeypatch):
    monkeypatch.setattr(plan_route, "options", lambda **kw: kw)
    monkeypatch.setattr(plan_route, "mcp_server", FakeServer)
    # the loop guard's hook is always there (decision 0010); the SDK is not
    monkeypatch.setattr(plan_route, "pre_tool_use", lambda hook: {"PreToolUse": [hook]})
    monkeypatch.setattr(estate.app, "run_loop", lambda **kw: pytest.fail("run_loop ran"))

    async def query(*, prompt, options):
        if options.get("server") is None:        # a side call
            yield ResultMessage(result=json.dumps({"retrieve": False}),
                                usage={"input_tokens": 5, "output_tokens": 1})
            return
        yield AssistantMessage([TextBlock("Checking the calendar.")],
                               usage={"input_tokens": 10}, message_id="m1")
        yield AssistantMessage([ToolUseBlock("tu1", PREFIX + "list_events", {})],
                               usage={"input_tokens": 10}, message_id="m1")
        output = options["server"].call("list_events", {})
        yield UserMessage([ToolResultBlock("tu1", output["content"])])
        yield AssistantMessage([TextBlock("Dentist at 3pm.")],
                               usage={"input_tokens": 20}, message_id="m2")
        yield ResultMessage(result="Dentist at 3pm.")

    return query


def test_a_turn_tells_the_chat_its_limit_and_keeps_steps_off_the_trace(tmp_path, plan_turn):
    app = make_alfred(tmp_path / "home", client=PlanClient(query=plan_turn),
                      provider="claude-plan", model="claude-sonnet-5")
    app.tools.register(Tool("list_events", "List events.", {"type": "object"},
                            lambda **a: "dentist 15:00"))
    seen = []
    app.respond("What's on tomorrow?", observer=lambda kind, ev: seen.append((kind, ev)))

    steps = [ev for kind, ev in seen if kind == "step"]
    assert [s["tool"] for s in steps] == ["list_events"]
    assert steps[0]["max_iterations"] == app.settings.max_iterations
    lines = [json.loads(line) for f in (tmp_path / "home" / "traces").glob("*.jsonl")
             for line in f.read_text().splitlines()]
    assert "step" not in {e["type"] for e in lines}
    assert "tool" in {e["type"] for e in lines}


# ---- 2. the chat card -----------------------------------------------------------

def _between(start: str, end: str) -> str:
    return JS[JS.index(start):JS.index(end, JS.index(start))]


def test_the_free_tier_warning_is_gone_and_quiet_means_no_events():
    assert "free tiers" not in JS
    status = _between("function statusLine", "const streamingCard")
    assert "m.lastEvent" in status and "QUIET_MS" in status
    assert "Step ${m.step}" in status and "of ${m.cap}" in status
    assert "running ${esc(m.running.tool)}" in status
    apply = _between("function applyStreamEvent", "function autogrow")
    assert "pending.lastEvent = Date.now()" in apply
    assert 'ev.kind === "step"' in apply


def test_text_between_tools_moves_to_the_step_log_instead_of_vanishing():
    apply = _between("function applyStreamEvent", "function autogrow")
    tool = apply[apply.index('ev.kind === "tool"'):apply.index('ev.kind === "done"')]
    assert "keepNote(pending)" in tool and 'pending.stream = ""' not in tool
    keep = _between("function keepNote", "function applyStreamEvent")
    assert "pending.log" in keep and "{note}" in keep


def test_the_step_log_is_open_while_running_and_folded_when_done():
    card = _between("const chatTurnCard", "const nodesRow")
    assert "stepLog(t, false)" in card
    assert card.index("stepLog(t, false)") < card.index("renderMarkdown(t.reply)")
    assert "stepLog(m, true)" in _between("const streamingCard", "const historicalCard")
    log = _between("function stepLog", "const QUIET_MS")
    assert "STEP_LOG_OPEN[m.id] : live" in log and "<details" in log


def test_the_clock_ticks_only_the_status_line():
    send = _between("async function sendChat", "await readEvents(res")
    ticker = send[send.index("const ticker"):send.index("\n", send.index("const ticker"))]
    assert "tickStatus(pending)" in ticker and "syncChatLogs" not in ticker
    tick = _between("function tickStatus", "const streamingCard")
    assert ".chat-status" in tick and "statusLine(m)" in tick
