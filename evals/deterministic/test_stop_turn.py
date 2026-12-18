"""DETERMINISTIC EVAL -- the chat's Stop button (estate/runtime/stop.py).

  1. on the Claude plan, a stop cancels the SDK query (its generator is
     closed, which is what ends Claude Code's subprocess) and the turn keeps
     what it wrote, with the stopped note
  2. on the API, a stop unwinds run_loop at its next event, past the loop's
     own `except Exception`, and the next model call is never made
  3. the stored turn says it was stopped
  4. the dashboard clears an old stop before each turn, has the route, and
     only asks for a stop while a turn runs
  5. the chat's button turns into Stop while a turn runs, and the log keeps
     your scroll position unless you are at its bottom
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.loop import plan_route
from estate.loop.plan_route import PlanClient
from estate.runtime import stop
from evals.deterministic.test_plan_route import (
    AssistantMessage,
    FakeServer,
    ResultMessage,
    TextBlock,
)
from evals.helpers import ScriptedClient, make_alfred, response, text_block

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _clear():
    stop.clear()
    yield
    stop.clear()


# ---- 1. the plan ------------------------------------------------------------

def test_a_stop_on_the_plan_cancels_the_query_and_keeps_what_it_wrote(tmp_path, monkeypatch):
    monkeypatch.setattr(plan_route, "options", lambda **kw: kw)
    monkeypatch.setattr(plan_route, "mcp_server", FakeServer)
    # the loop guard's hook is always there (decision 0010); the SDK is not
    monkeypatch.setattr(plan_route, "pre_tool_use", lambda hook: {"PreToolUse": [hook]})
    monkeypatch.setattr(plan_route, "STOP_POLL", 0.01)
    closed = []

    async def query(*, prompt, options):
        if options.get("server") is None:        # the gate
            yield ResultMessage(result=json.dumps({"retrieve": False}),
                                usage={"input_tokens": 5, "output_tokens": 1})
            return
        try:
            yield AssistantMessage([TextBlock("Reading the code first.")],
                                   usage={"input_tokens": 10}, message_id="m1")
            stop.request()                        # the person presses Stop
            await asyncio.sleep(30)               # a long tool call, never finished
            yield ResultMessage(result="never")
        finally:
            closed.append(True)                   # the SDK closes its subprocess here

    app = make_alfred(tmp_path / "home", client=PlanClient(query=query),
                      provider="claude-plan", model="claude-sonnet-5")
    result = app.respond("build the thing")
    assert closed == [True]
    assert result.reply.startswith("Reading the code first.")
    assert result.reply.endswith(stop.NOTE)


# ---- 2. the API ---------------------------------------------------------------

def test_a_stop_on_the_api_ends_before_the_next_call(tmp_path):
    client = ScriptedClient([response([text_block('{"retrieve": false}')]),
                             response([text_block("a reply that never comes")])])

    def press_stop(kind, ev):
        if kind == "gate":
            stop.request()

    app = make_alfred(tmp_path / "home", client=client)
    result = app.respond("what can you do?", observer=press_stop)   # "hi": no gate call (0019)
    assert result.reply == stop.NOTE
    assert len(client._script) == 1              # the gate ran, the loop never called


def test_turn_stopped_is_not_an_exception_the_loop_could_swallow():
    assert not issubclass(stop.TurnStopped, Exception)


# ---- 3. the stored turn ---------------------------------------------------------

def test_the_stored_turn_says_it_was_stopped(tmp_path):
    client = ScriptedClient([response([text_block('{"retrieve": false}')])])
    app = make_alfred(tmp_path / "home", client=client)
    app.respond("hi", observer=lambda kind, ev: stop.request() if kind == "gate" else None)
    meta = json.loads(app.memory.conn.execute(
        "SELECT meta FROM chat_log WHERE role='assistant'").fetchone()[0])
    assert meta["stopped"] is True


# ---- 4. the dashboard -----------------------------------------------------------

def test_a_new_turn_clears_an_old_stop(monkeypatch):
    from estate.ops import dashboard

    seen = []

    class Agent:
        settings = SimpleNamespace(provider="anthropic", model="m", small_model="s")

        def respond(self, message, **kw):
            seen.append(stop.requested())
            return SimpleNamespace(reply="ok", tool_calls=[], iterations=1,
                                   read_first=[], used=[], receipt=None)

    monkeypatch.setattr(dashboard, "get_agent", Agent)
    monkeypatch.setattr(dashboard, "maybe_rotate_session", lambda agent: None)
    monkeypatch.setattr(dashboard, "_switched", lambda agent: False)
    stop.request()                                # a late click from an earlier turn
    done = []
    dashboard.chat_stream("hello", lambda kind, ev: done.append(ev) if kind == "done" else None)
    assert seen == [False] and done[-1]["stopped"] is False


def test_the_dashboard_has_the_stop_route():
    source = (ROOT / "estate/ops/dashboard.py").read_text(encoding="utf-8")
    assert '"/api/chat/stop"' in source and "agent_lock.locked()" in source


# ---- 5. the chat ----------------------------------------------------------------

def test_the_send_button_becomes_stop_and_the_log_keeps_your_place():
    js = (ROOT / "estate/ops/static/js/render.js").read_text(encoding="utf-8")
    assert 'fetch("/api/chat/stop"' in js
    assert "chatRunning ? stopChat() : sendChat(i)" in js
    sync = js[js.index("function syncChatLogs"):js.index("function chatToBottom")]
    assert "atBottom ? el.scrollHeight : y" in sync


def test_a_reply_cut_off_mid_stream_keeps_what_was_streamed():
    from estate.loop.plan_route import Trace

    trace = Trace(lambda kind, ev: None, [], stream=True)
    trace._delta({"type": "message_start", "message": {"id": "m1"}})
    trace._delta({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Once upon "}})
    trace._delta({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "a time"}})
    assert trace.stopped().reply == f"Once upon a time\n\n{stop.NOTE}"
