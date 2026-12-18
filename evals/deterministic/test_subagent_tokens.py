"""A subagent's last call is counted with its true output tokens.

A subagent's AssistantMessage carries its usage as the call began, so the
ledger counted about 8 output tokens a call on 55k in. The Agent tool's
result holds the real usage of the subagent's last call (on 11 December an
explorer wrote 3,756 tokens where 9 were counted); the difference now goes
to the ledger as one more subagent_llm event.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from estate.loop.plan_route import Trace
from evals.deterministic.test_plan_route import AssistantMessage, ToolResultBlock, ToolUseBlock


@dataclass
class UserMessage:
    content: Any
    tool_use_result: Any = None
    parent_tool_use_id: str | None = None


def _run(result) -> list[dict]:
    events: list[tuple[str, dict]] = []
    trace = Trace(lambda kind, ev: events.append((kind, ev)), [])
    trace.read(AssistantMessage([ToolUseBlock("t1", "Agent", {"subagent_type": "explorer"})],
                                message_id="m1", usage={"input_tokens": 10, "output_tokens": 5}))
    trace.read(AssistantMessage([], message_id="s1", parent_tool_use_id="t1",
                                usage={"input_tokens": 50_000, "output_tokens": 9}))
    trace.read(UserMessage([ToolResultBlock("t1", "the summary")], tool_use_result=result))
    return [ev for kind, ev in events if kind == "subagent_llm"]


def test_the_missing_output_is_counted_once():
    sent = _run({"usage": {"output_tokens": 3756}, "resolvedModel": "claude-haiku-5-5"})
    assert [e["usage"] for e in sent] == [{"in": 50_000, "out": 9}, {"in": 0, "out": 3747}]
    assert sent[1]["subagent"] == "explorer" and sent[1]["model"] == "claude-haiku-5-5"


def test_no_usage_in_the_result_adds_nothing():
    assert len(_run({"status": "completed"})) == 1
    assert len(_run(None)) == 1


def test_a_result_that_is_not_more_adds_nothing():
    assert len(_run({"usage": {"output_tokens": 9}})) == 1
