"""DETERMINISTIC EVAL -- the training record on the plan route.

On ESTATE_PROVIDER=claude-plan Claude Code makes the model calls, and Alfred
sees only what the Claude Agent SDK yields. Pinned here, offline, with
stand-ins that share the SDK classes' names and fields:

  1. a plan turn writes one episode in the same chat fine-tuning format as an
     API turn, with route "plan" and Alfred's tool named as the registry
     names it
  2. `sdk` holds the query Alfred sent and every message the SDK yielded, in
     order, with a thinking block and a sub-agent's message kept; token deltas
     are counted and not stored
  3. the turn's own model calls are in `calls` with what came back and no
     request, because the SDK never yields one; the gate's call, which Alfred
     builds himself, has its request
  4. the plan route is handed the very same messages, in the same order
  5. a workshop turn is recorded: `workshop` is true, Claude Code's own tools
     are listed by name without parameters, and a Bash result is tagged
     `repo` and third party
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

import pytest

import estate.app
from estate.loop import plan_route
from estate.loop.plan_route import PREFIX, PlanClient
from estate.ops import corpus
from estate.tools.registry import Tool
from evals.helpers import make_alfred

SONNET = "claude-sonnet-5"


@dataclass
class TextBlock:
    text: str


@dataclass
class ThinkingBlock:
    thinking: str
    signature: str = ""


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
    parent_tool_use_id: str | None = None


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
    total_cost_usd: float | None = None
    duration_ms: int | None = None
    session_id: str | None = None


def _call(message_id: str, out: int, stop: str, deltas: int = 0) -> list:
    """The stream events of one model call: start, some token deltas, the end."""
    return [StreamEvent({"type": "message_start", "message": {"id": message_id}}),
            *[StreamEvent({"type": "content_block_delta",
                           "delta": {"type": "text_delta", "text": "De"}}) for _ in range(deltas)],
            StreamEvent({"type": "message_delta", "delta": {"stop_reason": stop},
                         "usage": {"output_tokens": out}})]


class FakeServer:
    def __init__(self, tools, notify, ran):
        self.tools, self.notify, self.ran = tools, notify, ran

    def call(self, name: str, args: dict) -> dict:
        return plan_route.call_tool(self.tools, name, args, self.notify, self.ran)


GATE = json.dumps({"retrieve": False, "reason": "chat"})


def _sdk(monkeypatch, turn):
    """Swap the SDK builders for plain ones. `turn(options)` yields the SDK's
    messages for the turn itself; a side call (the gate) gets one result."""
    monkeypatch.setattr(plan_route, "options", lambda **kw: kw)
    monkeypatch.setattr(plan_route, "mcp_server", FakeServer)
    monkeypatch.setattr(plan_route, "pre_tool_use", lambda hook: {"PreToolUse": [hook]})

    async def query(*, prompt, options):
        if options.get("server") is None:
            yield ResultMessage(result=GATE, usage={"input_tokens": 50, "output_tokens": 5})
            return
        for message in turn(options):
            yield message
    return query


def _calendar_turn(options):
    yield from _call("m1", 30, "tool_use")
    yield AssistantMessage([ThinkingBlock("They want tomorrow.", "sig")],
                           usage={"input_tokens": 900}, message_id="m1")
    yield AssistantMessage([ToolUseBlock("tu1", PREFIX + "list_events", {"day": "tomorrow"})],
                           usage={"input_tokens": 900}, message_id="m1")
    output = options["server"].call("list_events", {"day": "tomorrow"})
    yield UserMessage([ToolResultBlock("tu1", output["content"])])
    # a sub-agent's message: kept in `sdk`, never a step of this turn
    yield AssistantMessage([TextBlock("sub-agent chatter")], message_id="s1",
                           parent_tool_use_id="tu1")
    yield from _call("m2", 10, "end_turn", deltas=3)
    yield AssistantMessage([TextBlock("Dentist at 3pm.")], usage={"input_tokens": 1000},
                           message_id="m2")
    yield ResultMessage(result="Dentist at 3pm.", usage={"input_tokens": 1900, "output_tokens": 40},
                        total_cost_usd=0.0, duration_ms=812, session_id="sess-1")


def _plan_app(tmp_path, monkeypatch, turn):
    app = make_alfred(tmp_path / "home", client=PlanClient(query=_sdk(monkeypatch, turn)),
                      provider="claude-plan", model=SONNET, history_turns=2)
    app.tools.register(Tool("list_events", "List events.", {"type": "object"},
                            lambda **a: "dentist 15:00, from an invite by Dr Okafor"))
    return app


def _episode(tmp_path) -> dict:
    found = list(corpus.episodes(tmp_path / "home"))
    assert len(found) == 1
    return found[0]


def test_a_plan_turn_is_one_episode_in_the_same_format(tmp_path, monkeypatch):
    monkeypatch.setattr(estate.app, "run_loop", lambda **kw: pytest.fail("run_loop ran on the plan"))
    app = _plan_app(tmp_path, monkeypatch, _calendar_turn)
    app.session.history = [{"role": "user", "content": "Morning."},
                           {"role": "assistant", "content": "Good morning."}]

    result = app.respond("What's on tomorrow?", source="dashboard")

    ep = _episode(tmp_path)
    assert (ep["route"], ep["provider"], ep["model"]) == ("plan", "claude-plan", SONNET)
    assert ep["episode_id"] == result.receipt["turn_id"] and ep["history_len"] == 2
    assert [m["role"] for m in ep["messages"]] == ["system", "user", "assistant", "user",
                                                   "assistant", "tool", "assistant"]
    assert "The conversation so far" not in ep["messages"][0]["content"]
    assert ep["messages"][1:4] == [{"role": "user", "content": "Morning."},
                                   {"role": "assistant", "content": "Good morning."},
                                   {"role": "user", "content": "What's on tomorrow?"}]
    step, tool, reply = ep["messages"][4:]
    assert step["tool_calls"] == [{"id": "tu1", "type": "function", "function": {
        "name": "list_events", "arguments": json.dumps({"day": "tomorrow"})}}]
    assert tool == {"role": "tool", "tool_call_id": "tu1",
                    "content": "dentist 15:00, from an invite by Dr Okafor"}
    assert reply == {"role": "assistant", "content": "Dentist at 3pm."}
    assert any(t["function"]["name"] == "list_events" for t in ep["tools"])
    assert [(c["tool"], c["source"], c["third_party"]) for c in ep["tool_calls"]] == [
        ("list_events", "calendar", True)]
    assert ep["tokens"]["by_kind"]["loop"] == {"calls": 2, "in": 1900, "out": 40}


def test_sdk_holds_the_query_and_every_message_the_sdk_yielded(tmp_path, monkeypatch):
    app = _plan_app(tmp_path, monkeypatch, _calendar_turn)
    app.session.history = [{"role": "user", "content": "Morning."},
                           {"role": "assistant", "content": "Good morning."}]
    app.respond("What's on tomorrow?")

    sdk = _episode(tmp_path)["sdk"]
    query = sdk["query"]
    assert query["prompt"].endswith("## The message\n\nWhat's on tomorrow?") and query["model"] == SONNET
    # decision 0081: the chat window and the clock ride in the prompt; the
    # system prompt is the stable, cached prefix
    assert query["prompt"].startswith("## The conversation so far\n\nUser: Morning.")
    assert "Right now it is" in query["prompt"] and "Right now it is" not in query["system_prompt"]
    assert "conversation so far" not in query["system_prompt"]
    # tools on demand: his "what's on" hints list_events, so it rides with the
    # core (decision 0130); send_message waits on the second server, and the one
    # Claude Code tool switched on is the search that loads it
    assert PREFIX + "list_events" in query["allowed_tools"]
    assert plan_route.MORE_PREFIX + "send_message" in query["allowed_tools"]
    assert query["tools"] == [plan_route.TOOL_SEARCH]
    assert isinstance(query["max_turns"], int) and query["cwd"]

    kinds = [m["type"] for m in sdk["messages"]]
    assert kinds == ["StreamEvent", "StreamEvent", "AssistantMessage", "AssistantMessage",
                     "UserMessage", "AssistantMessage", "StreamEvent", "StreamEvent",
                     "AssistantMessage", "ResultMessage"]
    assert sdk["deltas_dropped"] == 3
    thinking = sdk["messages"][2]["content"][0]
    assert thinking == {"type": "ThinkingBlock", "thinking": "They want tomorrow.",
                        "signature": "sig"}
    assert sdk["messages"][4]["content"][0]["tool_use_id"] == "tu1"
    assert sdk["messages"][5]["parent_tool_use_id"] == "tu1"
    result = sdk["messages"][-1]
    assert (result["usage"], result["duration_ms"], result["session_id"]) == (
        {"input_tokens": 1900, "output_tokens": 40}, 812, "sess-1")


def test_a_plan_turns_own_calls_have_a_response_and_no_request(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTATE_GATE", "model")   # decision 0125: the model gate, when asked for
    app = _plan_app(tmp_path, monkeypatch, _calendar_turn)
    app.respond("What's on tomorrow?")

    calls = _episode(tmp_path)["calls"]
    assert [(c["n"], c["kind"]) for c in calls] == [(1, "gate"), (2, "loop"), (3, "loop")]
    gate, first, second = calls
    # Alfred builds the gate's request himself, so it is on the record
    assert gate["request"]["messages"] and gate["response"]["content"][0]["text"] == GATE
    assert first["request"] is None and second["request"] is None
    assert first["response"] == {
        "id": "m1", "stop_reason": "tool_use", "usage": {"input_tokens": 900},
        "output_tokens": 30,
        "content": [{"type": "thinking", "thinking": "They want tomorrow.", "signature": "sig"},
                    {"type": "tool_use", "id": "tu1", "name": PREFIX + "list_events",
                     "input": {"day": "tomorrow"}}]}
    assert second["response"]["content"] == [{"type": "text", "text": "Dentist at 3pm."}]
    assert (second["response"]["stop_reason"], second["response"]["output_tokens"]) == ("end_turn", 10)


def test_the_plan_route_is_handed_the_same_messages_in_the_same_order(tmp_path):
    sent = [StreamEvent({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "H"}}),
            AssistantMessage([TextBlock("Hi.")], message_id="m1"), ResultMessage(result="Hi.")]
    seen: dict = {}

    class Real:
        cwd = "/somewhere"

        def query(self, *, prompt, options):
            seen.update(prompt=prompt, options=options)

            async def run():
                for message in sent:
                    yield message
            return run()

    episode = corpus.Episode(tmp_path, "hi")
    client = episode.plan_client(Real())
    options = {"model": SONNET, "system": "s", "max_turns": 3, "builtin": ("Bash",)}

    async def read():
        return [m async for m in client.query(prompt="hi", options=options)]

    got = asyncio.run(read())
    assert len(got) == 3 and all(a is b for a, b in zip(got, sent, strict=True))
    assert seen["prompt"] == "hi" and seen["options"] is options
    assert client.cwd == "/somewhere"
    assert episode.sdk["query"]["tools"] == ["Bash"] and episode.sdk["deltas_dropped"] == 1
    assert [m["type"] for m in episode.sdk["messages"]] == ["AssistantMessage", "ResultMessage"]


def test_a_workshop_turn_is_recorded_with_claude_codes_own_tools(tmp_path, monkeypatch):
    def turn(options):
        yield from _call("m1", 20, "tool_use")
        yield AssistantMessage([ToolUseBlock("tu1", "Bash", {"command": "git log -1"})],
                               usage={"input_tokens": 500}, message_id="m1")
        yield UserMessage([ToolResultBlock("tu1", "commit abc1234 by Ada Obi: fix the gate")])
        yield from _call("m2", 8, "end_turn")
        yield AssistantMessage([TextBlock("The last commit fixed the gate.")],
                               usage={"input_tokens": 600}, message_id="m2")
        yield ResultMessage(result="The last commit fixed the gate.")

    worktree = tmp_path / "workshop"
    worktree.mkdir()
    monkeypatch.setattr(estate.app.workshop_mode, "root", lambda: worktree)
    monkeypatch.setattr(estate.app.workshop_mode, "system_note", lambda path: "\n## Workshop mode\n")
    monkeypatch.setattr(estate.app.workshop_mode, "hook", lambda cwd, hook: None)
    monkeypatch.setattr(estate.app.self_card, "note", lambda *args: "\n## Self card\n")
    monkeypatch.setattr(estate.app.code_map, "note", lambda *args: "")
    app = _plan_app(tmp_path, monkeypatch, turn)

    app.respond("What changed last?", source="workshop", workshop=True)

    ep = _episode(tmp_path)
    assert ep["workshop"] is True and ep["source"] == "workshop" and ep["route"] == "plan"
    assert ep["messages"][0]["content"].endswith("\n## Workshop mode\n\n## Self card\n")
    assert {"type": "function", "function": {"name": "Bash"}} in ep["tools"]
    assert ep["sdk"]["query"]["tools"] == ["Read", "Edit", "Write", "Glob", "Grep", "Bash"]
    assert ep["sdk"]["query"]["cwd"] == str(worktree)
    call = ep["tool_calls"][0]
    assert (call["tool"], call["source"], call["third_party"]) == ("Bash", "repo", True)
    assert call["args"] == {"command": "git log -1"}
    assert call["output"] == "commit abc1234 by Ada Obi: fix the gate"
    assert ep["messages"][-2] == {"role": "tool", "tool_call_id": "tu1",
                                  "content": "commit abc1234 by Ada Obi: fix the gate"}
