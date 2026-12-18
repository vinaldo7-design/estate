"""DETERMINISTIC EVAL: the routing size sets a plan turn's effort (decision 0016).

quick, standard and deep each map to a thinking budget and an output budget.
On the plan route, when the pick answers the turn, they reach Claude Code's
subprocess as MAX_THINKING_TOKENS and CLAUDE_CODE_MAX_OUTPUT_TOKENS in the
turn query's options. Shadow mode passes nothing and the receipt says what it
would have used. The SDK is stood in for, as in test_plan_route.py.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest

from estate.loop import plan_route
from estate.loop.plan_route import PlanClient
from estate.runtime import model_router as mr
from evals.helpers import make_alfred


@dataclass
class TextBlock:
    text: str


@dataclass
class AssistantMessage:
    content: list
    model: str = "claude-haiku-5-5"
    usage: dict | None = None
    message_id: str | None = "m1"
    stop_reason: str | None = "end_turn"
    parent_tool_use_id: str | None = None


@dataclass
class ResultMessage:
    subtype: str = "success"
    is_error: bool = False
    result: str | None = None
    usage: dict | None = None
    stop_reason: str | None = "end_turn"
    errors: list = field(default_factory=list)


@pytest.fixture
def plan(monkeypatch):
    monkeypatch.delenv(mr.MANUAL_ENV, raising=False)
    monkeypatch.setattr(plan_route, "options", lambda **kw: kw)
    monkeypatch.setattr(plan_route, "mcp_server", lambda tools, notify, ran: SimpleNamespace())
    monkeypatch.setattr(plan_route, "pre_tool_use", lambda hook: {"PreToolUse": [hook]})
    seen: list[dict] = []

    async def query(*, prompt, options):
        seen.append(options)
        if options.get("server") is None:
            yield ResultMessage(result=json.dumps({"retrieve": False, "reason": "chat"}))
            return
        yield AssistantMessage([TextBlock("Hello.")], usage={"input_tokens": 10})
        yield ResultMessage(result="Hello.")

    return seen, query


def _turn(tmp_path, query, message="hi"):
    app = make_alfred(tmp_path / "home", client=PlanClient(query=query),
                      provider="claude-plan", model="claude-sonnet-5-5")
    return app.respond(message)


def test_each_size_has_a_thinking_and_an_output_budget():
    assert [mr.EFFORT[s]["level"] for s in mr.ORDER] == ["low", "medium", "high"]
    assert mr.effort_env("deep") == {"MAX_THINKING_TOKENS": "16000",
                                     "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "32000"}
    assert mr.effort_env("workshop") == {}
    budgets = [mr.EFFORT[s]["max_output"] for s in mr.ORDER]
    assert budgets == sorted(budgets)


def test_the_env_is_laid_over_the_options_never_replacing_them():
    opts = {"env": {"ANTHROPIC_API_KEY": ""}}
    out = mr.with_env(opts, {"MAX_THINKING_TOKENS": "0"})
    assert out["env"] == {"ANTHROPIC_API_KEY": "", "MAX_THINKING_TOKENS": "0"}
    obj = SimpleNamespace(env={"ANTHROPIC_API_KEY": ""})
    assert mr.with_env(obj, {"X": "1"}).env == {"ANTHROPIC_API_KEY": "", "X": "1"}


def test_with_routing_on_a_quick_turn_runs_at_low_effort(tmp_path, plan, monkeypatch):
    monkeypatch.setenv(mr.MODE_ENV, "on")
    seen, query = plan
    result = _turn(tmp_path, query)
    turn = next(o for o in seen if o.get("server") is not None)
    assert turn["model"] == mr.TABLE["quick"]
    assert turn["env"] == {"MAX_THINKING_TOKENS": "0", "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "4096"}
    # the side calls (the gate) are untouched
    assert all("env" not in o for o in seen if o.get("server") is None)
    effort = result.receipt["routing"]["effort"]
    assert effort == {"level": "low", "thinking": 0, "max_output": 4096, "applied": True}


def test_shadow_mode_passes_nothing_and_says_what_it_would_use(tmp_path, plan, monkeypatch):
    monkeypatch.setenv(mr.MODE_ENV, "shadow")
    seen, query = plan
    result = _turn(tmp_path, query)
    turn = next(o for o in seen if o.get("server") is not None)
    assert "env" not in turn and turn["model"] == "claude-sonnet-5-5"
    assert result.receipt["routing"]["effort"]["applied"] is False
    assert result.receipt["routing"]["effort"]["level"] == "low"
