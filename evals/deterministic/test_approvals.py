"""DETERMINISTIC EVAL -- the approval queue for writes (estate/runtime/approvals.py).

Decision 0005: Alfred reads freely, and every write waits for the owner.

  1. a write is queued and not run; a read runs at once
  2. approve runs the saved call exactly once; a second verdict is refused
  3. decline never runs it and keeps the reason
  4. edit runs the edited arguments
  5. each verdict lands in the turn's corpus episode as a label
  6. ESTATE_APPROVALS=0 restores today's behaviour
  7. on the plan route the queue is a PreToolUse hook, after the charter's
  8. the reply says plainly what is waiting

Fake tools and a temp home throughout; no model, no network.
"""

from __future__ import annotations

import asyncio
import json
import urllib.request
from types import SimpleNamespace

import pytest

from estate.config import Settings
from estate.ops import corpus
from estate.runtime import approvals
from estate.tools.registry import Tool, ToolRegistry
from evals.helpers import ScriptedClient, approval_rows, make_alfred, serve, text_block, tool_block

GATE = '{"retrieve": false, "query": "", "reason": "chat"}'
OBJ = {"type": "object", "properties": {}}


def _registry(ran: list):
    """A write (send_message) and a read (search_web), each noting its calls."""
    reg = ToolRegistry()
    reg.register(Tool("send_message", "Send.", OBJ,
                      lambda to, body: ran.append(("send_message", to, body)) or f"Sent to {to}."))
    reg.register(Tool("search_web", "Search.", OBJ,
                      lambda query: ran.append(("search_web", query)) or "results"))
    reg.register(Tool("manage_memory", "Memory.", OBJ,
                      lambda action, **kw: ran.append(("manage_memory", action)) or "ok"))
    return reg


def _run(reg):
    return approvals.runner(reg)


# ---- 1. queued, not run ------------------------------------------------------

def test_a_write_is_queued_and_not_run(tmp_path):
    ran: list = []
    gate = approvals.Gate(_registry(ran), tmp_path, turn_id="t_0123456789abcdef")
    out = gate.execute("send_message", {"to": "Sam", "body": "Hello"})
    assert ran == []
    assert out.startswith("Queued for the owner's approval as request 1.")
    row = approvals.Store(tmp_path).get(1)
    assert (row["tool"], row["args"], row["status"]) == ("send_message", {"to": "Sam", "body": "Hello"}, "pending")
    assert row["turn_id"] == "t_0123456789abcdef" and row["created_at"]
    assert row["summary"] == "Message to Sam: Hello"
    assert gate.queued == [1]


def test_a_read_runs_at_once(tmp_path):
    ran: list = []
    gate = approvals.Gate(_registry(ran), tmp_path)
    assert gate.execute("search_web", {"query": "weather"}) == "results"
    assert ran == [("search_web", "weather")]
    assert approvals.Store(tmp_path).all() == []


def test_manage_memory_writes_only_on_update_and_delete(tmp_path):
    ran: list = []
    gate = approvals.Gate(_registry(ran), tmp_path)
    assert gate.execute("manage_memory", {"action": "search", "query": "x"}) == "ok"
    gate.execute("manage_memory", {"action": "delete", "id": 3})
    gate.execute("manage_memory", {"action": "update", "id": 3, "content": "y"})
    assert ran == [("manage_memory", "search")]
    assert approvals.Store(tmp_path).pending() == 2


def test_the_table_of_writes_is_pinned():
    """A new write tool is a read until it is added here, so this table is
    the review signal (decision 0005)."""
    assert approvals.WRITES == {"send_message", "draft_imessage", "draft_whatsapp", "create_event", "save_note", "update_soul",
                                "create_skill", "edit_skill", "create_reminder", "create_note",
                                "run_command", "schedule_task",   # delegate_task went in 0072
                                "move_to_trash",   # decision 0064
                                "send_imessage"}   # decision 0172
    for read in ("search_web", "list_events", "github_read", "read_apple_mail",
                 "switch_route", "choose_model"):
        assert not approvals.is_write(read, {})
    assert approvals.is_write("shared_memory_memory_remember", {},
                              extra=("shared_memory_memory_remember",))


# ---- 2-4. verdicts -------------------------------------------------------------

def test_approve_runs_it_exactly_once(tmp_path):
    ran: list = []
    reg = _registry(ran)
    approvals.Gate(reg, tmp_path).execute("send_message", {"to": "Sam", "body": "Hi"})
    row = approvals.decide(tmp_path, 1, "approve", _run(reg))
    assert ran == [("send_message", "Sam", "Hi")]
    assert (row["status"], row["result"]) == ("approved", "Sent to Sam.")
    with pytest.raises(approvals.Refused, match="already approved"):
        approvals.decide(tmp_path, 1, "approve", _run(reg))
    with pytest.raises(approvals.Refused):
        approvals.decide(tmp_path, 1, "decline", _run(reg))
    assert len(ran) == 1


def test_an_approved_write_keeps_the_turns_mail_origin(tmp_path):
    """Decision 0003: a fact saved after the turn read someone else's mail is
    theirs. The origin is stored when the call is queued and restored while
    the approved call runs, then put back."""
    seen: list = []
    memory = SimpleNamespace(origin="mail")
    reg = ToolRegistry()
    reg.register(Tool("save_note", "Save.", OBJ,
                      lambda subject, content: seen.append(memory.origin) or "saved"))
    approvals.Gate(reg, tmp_path, origin=lambda: memory.origin).execute(
        "save_note", {"subject": "x", "content": "y"})
    assert approvals.Store(tmp_path).get(1)["origin"] == "mail"
    memory.origin = ""                      # the turn ended
    approvals.decide(tmp_path, 1, "approve", approvals.runner(reg, memory))
    assert seen == ["mail"] and memory.origin == ""


def test_two_verdicts_at_once_run_it_once(tmp_path):
    """The claim is one conditional UPDATE: of two racing verdicts, one wins."""
    store = approvals.Store(tmp_path)
    store.queue("send_message", {"to": "Sam", "body": "Hi"})
    assert store.claim(1) is True
    assert store.claim(1) is False


def test_decline_never_runs_it_and_keeps_the_reason(tmp_path):
    ran: list = []
    reg = _registry(ran)
    approvals.Gate(reg, tmp_path).execute("send_message", {"to": "Sam", "body": "Hi"})
    row = approvals.decide(tmp_path, 1, "decline", _run(reg), reason="Not today.")
    assert ran == []
    assert (row["status"], row["reason"], row["result"]) == ("declined", "Not today.", None)
    with pytest.raises(approvals.Refused):
        approvals.decide(tmp_path, 1, "approve", _run(reg))
    assert ran == []


def test_edit_runs_the_edited_arguments(tmp_path):
    ran: list = []
    reg = _registry(ran)
    approvals.Gate(reg, tmp_path).execute("send_message", {"to": "Sam", "body": "Hi"})
    row = approvals.decide(tmp_path, 1, "edit", _run(reg), args={"to": "Sam", "body": "Hello, Sam"})
    assert ran == [("send_message", "Sam", "Hello, Sam")]
    assert row["status"] == "edited"
    assert row["args"] == {"to": "Sam", "body": "Hi"}               # what Alfred proposed
    assert row["run_args"] == {"to": "Sam", "body": "Hello, Sam"}   # what ran


def test_an_edit_needs_arguments_and_a_known_verb(tmp_path):
    ran: list = []
    reg = _registry(ran)
    approvals.Gate(reg, tmp_path).execute("send_message", {"to": "Sam", "body": "Hi"})
    with pytest.raises(approvals.Refused, match="new arguments"):
        approvals.decide(tmp_path, 1, "edit", _run(reg), args="not a dict")
    with pytest.raises(approvals.Refused, match="not a verdict"):
        approvals.decide(tmp_path, 1, "undo", _run(reg))
    with pytest.raises(approvals.Refused, match="no request 9"):
        approvals.decide(tmp_path, 9, "approve", _run(reg))
    assert ran == [] and approvals.Store(tmp_path).get(1)["status"] == "pending"


# ---- 5. a whole turn, and the corpus ------------------------------------------

def _turn(tmp_path, **overrides):
    """One recorded turn in which the model calls send_message once."""
    script = [SimpleNamespace(stop_reason="end_turn", content=[text_block(GATE)],
                              usage=SimpleNamespace(input_tokens=1, output_tokens=1)),
              SimpleNamespace(stop_reason="tool_use",
                              content=[tool_block("send_message", {"to": "Sam", "body": "Hi"}, "tu_7")],
                              usage=SimpleNamespace(input_tokens=1, output_tokens=1)),
              SimpleNamespace(stop_reason="end_turn", content=[text_block("I have drafted it.")],
                              usage=SimpleNamespace(input_tokens=1, output_tokens=1))]
    app = make_alfred(tmp_path / "home", client=ScriptedClient(script), model="claude-sonnet-5",
                      small_model="claude-haiku-5", **overrides)
    ran: list = []
    app.tools.get("send_message").fn = lambda to, body: ran.append((to, body)) or f"Sent to {to}."
    result = app.respond("Tell Sam hi")
    return app, result, ran


def test_in_a_turn_the_write_waits_and_the_reply_says_so(tmp_path):
    _, result, ran = _turn(tmp_path, approvals=True)
    assert ran == []
    # the end state: one pending row in the queue, holding the call as made
    assert [(r["tool"], r["args"], r["status"]) for r in approval_rows(tmp_path / "home")] == [
        ("send_message", {"to": "Sam", "body": "Hi"}, "pending")]
    assert result.tool_calls[0]["output"].startswith("Queued for the owner's approval as request 1.")
    assert result.reply.endswith("Waiting for your approval: request 1, Message to Sam: Hi")


@pytest.mark.parametrize("verb, kwargs, verdict", [
    ("approve", {}, "approved"),
    ("decline", {"reason": "No."}, "declined"),
    ("edit", {"args": {"to": "Sam", "body": "Hello"}}, "edited"),
])
def test_each_verdict_lands_in_the_corpus(tmp_path, verb, kwargs, verdict):
    app, _, ran = _turn(tmp_path, approvals=True)
    home = tmp_path / "home"
    row = approvals.decide(home, 1, verb, approvals.runner(app.tools, app.memory), **kwargs)
    assert row["labelled"] is True
    turn_labels = corpus.labels(home)[row["turn_id"]]
    assert [(lab["verdict"], lab["target"]) for lab in turn_labels] == [(verdict, "tu_7")]
    if verdict == "edited":
        assert json.loads(turn_labels[0]["before"]) == {"body": "Hi", "to": "Sam"}
        assert json.loads(turn_labels[0]["after"]) == {"body": "Hello", "to": "Sam"}
        assert ran == [("Sam", "Hello")]
    elif verdict == "approved":
        assert ran == [("Sam", "Hi")]
    else:
        assert ran == [] and turn_labels[0]["note"] == "No."


def test_a_turn_that_was_not_recorded_still_keeps_the_verdict(tmp_path):
    app, _, ran = _turn(tmp_path, approvals=True, record=False)
    row = approvals.decide(tmp_path / "home", 1, "approve", approvals.runner(app.tools, app.memory))
    assert (row["status"], row["labelled"]) == ("approved", False)
    assert ran == [("Sam", "Hi")]


# ---- 6. off --------------------------------------------------------------------

def test_off_restores_todays_behaviour(tmp_path):
    _, result, ran = _turn(tmp_path, approvals=False)
    assert ran == [("Sam", "Hi")]
    assert result.tool_calls[0]["output"] == "Sent to Sam."
    assert "approval" not in result.reply
    assert approval_rows(tmp_path / "home") == []


def test_the_setting_is_on_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv("ESTATE_APPROVALS", raising=False)
    assert Settings(home=tmp_path).approvals is True
    for off in ("0", "false", "no", "off"):
        monkeypatch.setenv("ESTATE_APPROVALS", off)
        assert Settings(home=tmp_path).approvals is False


def test_the_setting_is_in_the_integrations_registry():
    from estate import integrations

    block = integrations.render_env_example_block()
    assert "# ESTATE_APPROVALS=1" in block


# ---- 7. the plan route's hooks -------------------------------------------------

def _hook_call(hook, tool, args, tool_use_id="tu_3"):
    return asyncio.run(hook({"tool_name": f"mcp__alfred__{tool}", "tool_input": args}, tool_use_id, None))


def test_on_the_plan_route_a_write_is_queued_and_denied(tmp_path):
    from estate.loop import plan_route

    ran: list = []
    gate = approvals.Gate(_registry(ran), tmp_path, turn_id="t_0123456789abcdef")
    hook = approvals.pre_tool_use(gate, plan_route.tool_name)
    out = _hook_call(hook, "send_message", {"to": "Sam", "body": "Hi"})
    decision = out["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    assert decision["permissionDecisionReason"].startswith("Queued for the owner's approval as request 1.")
    assert approvals.Store(tmp_path).get(1)["call_id"] == "tu_3"
    assert _hook_call(hook, "search_web", {"query": "x"}) == {}
    assert ran == []


def test_the_charter_hook_answers_first(tmp_path):
    ran: list = []
    gate = approvals.Gate(_registry(ran), tmp_path)

    async def charter(input_data, tool_use_id, context):
        return {"hookSpecificOutput": {"permissionDecision": "deny",
                                       "permissionDecisionReason": "Refused: charter"}}
    hook = approvals.compose(charter, approvals.pre_tool_use(gate, lambda n: n.removeprefix("mcp__alfred__")))
    out = _hook_call(hook, "send_message", {"to": "Sam", "body": "Hi"})
    assert out["hookSpecificOutput"]["permissionDecisionReason"] == "Refused: charter"
    assert approvals.Store(tmp_path).all() == []   # refused, never queued
    assert approvals.compose(None, None) is None
    assert approvals.compose(charter) is charter


# ---- the dashboard -------------------------------------------------------------

def test_the_dashboard_lists_and_refuses_a_bad_path(tmp_path, monkeypatch):
    from estate.ops import dashboard

    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "home"))
    approvals.Store(tmp_path / "home").queue("save_note", {"subject": "x", "content": "y"})
    httpd = serve(dashboard.Handler)
    try:
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        with urllib.request.urlopen(base + "/api/approvals", timeout=10) as reply:
            data = json.loads(reply.read())
        assert data["pending"] == 1 and data["requests"][0]["detail"] == 'New fact (x): "y"'   # 0273: summary is the headline
        jsn = {"Content-Type": "application/json"}   # decision 0006: the API takes only JSON
        req = urllib.request.Request(base + "/api/approvals/abc/approve", data=b"{}", headers=jsn,
                                     method="POST")
        with urllib.request.urlopen(req, timeout=10) as reply:
            out = json.loads(reply.read())
        assert out["ok"] is False and "/api/approvals/<id>/approve" in out["error"]
        bad = urllib.request.Request(base + "/api/approvals/1/approve", data=b"{not json", headers=jsn,
                                     method="POST")
        with urllib.request.urlopen(bad, timeout=10) as reply:
            out = json.loads(reply.read())
        assert out["ok"] is False and "JSONDecodeError" in out["error"]
        assert approvals.Store(tmp_path / "home").get(1)["status"] == "pending"
    finally:
        httpd.shutdown()
        httpd.server_close()
