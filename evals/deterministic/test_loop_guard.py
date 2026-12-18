"""DETERMINISTIC EVAL: the loop guard warns on the 3rd identical call and
refuses the 5th (decision 0010), on both routes, with fake tools."""

from __future__ import annotations

import asyncio

from estate.runtime import loop_guard
from estate.tools.registry import Tool, ToolRegistry


def _registry(ran: list) -> ToolRegistry:
    reg = ToolRegistry()

    def ping(**args):
        ran.append(args)
        return "pong"
    for name in ("ping", "list_mail"):
        reg.register(Tool(name, "", {"type": "object"}, ping))
    return reg


def test_third_call_warns_and_fifth_is_refused():
    ran, events = [], []
    guard = loop_guard.LoopGuard(_registry(ran), notify=lambda k, e: events.append((k, e)))
    out = [guard.execute("ping", {"b": 1, "a": 2}) for _ in range(5)]
    assert out[0] == out[1] == "pong"
    assert out[2].startswith("pong") and "repeating yourself" in out[2]
    assert "repeating yourself" in out[3]
    assert out[4].startswith("Refused by the loop guard")
    assert len(ran) == 4   # the 5th never ran
    assert guard.execute("ping", {"a": 2, "b": 1}).startswith("Refused")   # key order is ignored
    assert [e["action"] for k, e in events if k == "loop_guard"] == [
        "warned", "warned", "refused", "refused"]


def test_different_arguments_are_different_calls():
    ran = []
    guard = loop_guard.LoopGuard(_registry(ran))
    for i in range(6):
        assert guard.execute("ping", {"i": i}) == "pong"


def test_the_window_forgets_calls_older_than_twenty():
    ran = []
    guard = loop_guard.LoopGuard(_registry(ran))
    guard.execute("ping", {"x": 1})
    guard.execute("ping", {"x": 1})
    for i in range(loop_guard.WINDOW):
        guard.execute("ping", {"i": i})
    assert guard.execute("ping", {"x": 1}) == "pong"


def test_polling_tools_are_exempt():
    ran = []
    guard = loop_guard.LoopGuard(_registry(ran))
    assert all(guard.execute("list_mail", {}) == "pong" for _ in range(8))
    assert len(ran) == 8


def _ask(hook, name, args):
    return asyncio.run(hook({"tool_name": f"mcp__alfred__{name}", "tool_input": args}, "id", None))


def test_the_plan_route_hook_counts_once_and_refuses_the_fifth():
    ran = []
    guard = loop_guard.LoopGuard(_registry(ran))
    hook = loop_guard.pre_tool_use(guard, lambda n: n.removeprefix("mcp__alfred__"))
    outs = []
    for _ in range(4):
        assert _ask(hook, "ping", {"a": 1}) == {}
        outs.append(guard.execute("ping", {"a": 1}))   # what Claude Code runs next
    assert outs[:2] == ["pong", "pong"] and "repeating yourself" in outs[2]
    denied = _ask(hook, "ping", {"a": 1})
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "loop guard" in denied["hookSpecificOutput"]["permissionDecisionReason"]
    assert len(ran) == 4


def test_a_call_the_queue_denies_leaves_no_note_for_a_later_call():
    """The 3rd call is queued and denied by the approval hook after the loop
    guard's, so it never runs; the 4th, which runs, gets its own note only."""
    ran = []
    guard = loop_guard.LoopGuard(_registry(ran))
    verdicts = iter([{}, {}, {"hookSpecificOutput": {"permissionDecision": "deny"}}, {}])

    async def queue(input_data, tool_use_id, context):
        return next(verdicts)
    hook = loop_guard.pre_tool_use(guard, lambda n: n.removeprefix("mcp__alfred__"), then=queue)
    outs = []
    for n in range(4):
        answer = _ask(hook, "ping", {"a": 1})
        if n == 2:
            assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"
            continue
        outs.append(guard.execute("ping", {"a": 1}))
    assert outs[:2] == ["pong", "pong"]
    assert outs[2].count("[Loop guard") == 1 and "call 4 of" in outs[2]
    assert not any(guard._notes.values())


def test_the_hook_leaves_builtin_tools_alone():
    guard = loop_guard.LoopGuard(_registry([]))
    hook = loop_guard.pre_tool_use(guard)
    assert all(_ask(hook, "Bash", {"command": "make eval"}) == {} for _ in range(6))
    assert not guard.window
