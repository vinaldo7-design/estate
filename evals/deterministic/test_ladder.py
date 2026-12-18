"""DETERMINISTIC EVAL -- the permission ladder (estate/runtime/ladder.py) and
the dashboard's POST guard (estate/ops/dashboard.py), decision 0006.

  1. ESTATE_LADDER off changes nothing: every write is queued, as decision 0005
  2. Earned runs without a queue, and is recorded
  3. Off refuses (reads of the class too); Read refuses writes only; Draft never runs
  4. a capped class never reaches Earned, whatever the setting
  5. 19 approvals do not propose; 20 over 14 days do; a decline or edit resets
  6. a POST from a foreign Origin, or to /api/ without JSON, is refused

Fake tools and a temp home throughout; no model, no network.
"""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from estate.config import Settings
from estate.runtime import approvals, ladder
from estate.tools.registry import Tool, ToolRegistry
from evals.helpers import serve

OBJ = {"type": "object", "properties": {}}


def _registry(ran: list):
    reg = ToolRegistry()
    reg.register(Tool("create_event", "Book.", OBJ,
                      lambda title, start: ran.append(("create_event", title)) or f"Booked {title}."))
    reg.register(Tool("list_events", "Read.", OBJ,
                      lambda **kw: ran.append(("list_events",)) or "nothing on"))
    reg.register(Tool("send_message", "Send.", OBJ,
                      lambda to, body: ran.append(("send_message", to)) or f"Sent to {to}."))
    reg.register(Tool("search_web", "Search.", OBJ,
                      lambda query: ran.append(("search_web",)) or "results"))
    return reg


def _rungs(home, **rungs):
    home.mkdir(parents=True, exist_ok=True)
    (home / ladder.FILE).write_text(json.dumps({"rungs": rungs}), encoding="utf-8")


EVENT = {"title": "Dentist", "start": "2026-12-09T09:00"}


# ---- 1. off changes nothing ---------------------------------------------------

def test_off_by_default_and_in_the_registry(monkeypatch, tmp_path):
    from estate import integrations

    monkeypatch.delenv("ESTATE_LADDER", raising=False)
    assert Settings(home=tmp_path).ladder is False
    for on in ("1", "true", "yes", "on"):
        monkeypatch.setenv("ESTATE_LADDER", on)
        assert Settings(home=tmp_path).ladder is True
    assert "ESTATE_LADDER" in integrations.render_env_example_block()


def test_off_every_class_behaves_as_ask(tmp_path):
    _rungs(tmp_path, calendar="earned", notes="off", messages="draft")
    ran: list = []
    gate = approvals.Gate(_registry(ran), tmp_path)   # ladder off
    out = gate.execute("create_event", EVENT)
    assert out.startswith("Queued for the owner's approval as request 1.")
    assert gate.execute("list_events", {}) == "nothing on"
    assert ran == [("list_events",)]
    assert approvals.Store(tmp_path).get(1)["status"] == "pending"


# ---- 2. earned ------------------------------------------------------------------

def test_earned_runs_without_a_queue_and_is_recorded(tmp_path):
    _rungs(tmp_path, calendar="earned")
    ran: list = []
    gate = approvals.Gate(_registry(ran), tmp_path, ladder=True)
    assert gate.execute("create_event", EVENT) == "Booked Dentist."
    assert ran == [("create_event", "Dentist")]
    row = approvals.Store(tmp_path).get(1)
    assert (row["status"], row["result"]) == ("earned", "Booked Dentist.")
    assert approvals.Store(tmp_path).pending() == 0 and gate.queued == []
    with pytest.raises(approvals.Refused, match="already earned"):
        approvals.decide(tmp_path, 1, "approve", approvals.runner(_registry(ran)))


def test_on_the_plan_route_earned_is_allowed_and_recorded(tmp_path):
    _rungs(tmp_path, calendar="earned")
    gate = approvals.Gate(_registry([]), tmp_path, ladder=True)
    hook = approvals.pre_tool_use(gate, lambda n: n.removeprefix("mcp__alfred__"))
    out = asyncio.run(hook({"tool_name": "mcp__alfred__create_event", "tool_input": EVENT}, "tu_1", None))
    assert out == {}
    # The plan route's MCP handler then runs it through the gate, which
    # records it once, with its result (decision 0015: the hook used to as well).
    gate.execute("create_event", EVENT)
    assert [r["status"] for r in approvals.Store(tmp_path).all()] == ["earned"]


# ---- 3. off, read, draft, ask -----------------------------------------------------

def test_off_refuses_the_class_and_its_reads(tmp_path):
    _rungs(tmp_path, calendar="off")
    ran: list = []
    gate = approvals.Gate(_registry(ran), tmp_path, ladder=True)
    assert gate.execute("create_event", EVENT).startswith("Refused: the owner has turned Calendar off")
    assert gate.execute("list_events", {}).startswith("Refused")
    assert gate.execute("search_web", {"query": "x"}) == "results"   # no class: runs
    assert ran == [("search_web",)] and approvals.Store(tmp_path).all() == []


def test_read_refuses_writes_but_lets_reads_run(tmp_path):
    _rungs(tmp_path, calendar="read")
    ran: list = []
    gate = approvals.Gate(_registry(ran), tmp_path, ladder=True)
    assert gate.execute("create_event", EVENT).startswith("Refused: Calendar is on the Read rung")
    assert gate.execute("list_events", {}) == "nothing on"
    assert ran == [("list_events",)]


def test_draft_is_saved_and_never_runs(tmp_path):
    _rungs(tmp_path, messages="draft")
    ran: list = []
    gate = approvals.Gate(_registry(ran), tmp_path, ladder=True)
    out = gate.execute("send_message", {"to": "Sam", "body": "Hi"})
    assert out.startswith("Saved as draft 1 for the owner")
    assert ran == [] and approvals.Store(tmp_path).get(1)["status"] == "draft"
    with pytest.raises(approvals.Refused):
        approvals.decide(tmp_path, 1, "approve", approvals.runner(_registry(ran)))
    assert ran == []
    assert "Drafted for you to send yourself: draft 1" in approvals.waiting_note(tmp_path, "", "")


def test_ask_is_the_default_rung(tmp_path):
    gate = approvals.Gate(_registry([]), tmp_path, ladder=True)
    assert gate.execute("create_event", EVENT).startswith("Queued for the owner's approval")


def test_every_write_has_a_class_of_its_own():
    for tool in approvals.WRITES:
        assert ladder.klass_of(tool, {}) in ladder.CLASSES and ladder.klass_of(tool, {}) != "other", tool
    assert ladder.klass_of("manage_memory", {"action": "delete"}) == "forget"
    assert ladder.klass_of("manage_memory", {"action": "update"}) == "memory"
    assert ladder.klass_of("memory_remember", {}, extra=("memory_remember",)) == "other"
    assert ladder.klass_of("search_web", {}) is None


# ---- 4. capped ------------------------------------------------------------------

def test_capped_classes_never_reach_earned(tmp_path):
    # Anything that sends outside the Mac, deletes, or spends money.
    assert {"messages", "forget", "delegate", "schedule", "commands", "other"} <= {
        k for k in ladder.CLASSES if ladder.capped(k)}
    assert ladder.klass_of("send_message", {}) == "messages"
    _verdicts(tmp_path, "send_message", ["approved"] * 25, span_days=20)
    assert ladder.proposed(tmp_path, "messages") is False
    for klass in ("messages", "forget", "delegate", "schedule", "commands", "other"):
        with pytest.raises(approvals.Refused, match="capped"):
            ladder.set_rung(tmp_path, klass, "earned")
    # A hand-edited file does not get round it.
    _rungs(tmp_path, messages="earned")
    ran: list = []
    gate = approvals.Gate(_registry(ran), tmp_path, ladder=True)
    assert gate.execute("send_message", {"to": "Sam", "body": "Hi"}).startswith("Queued")
    assert ran == []


# ---- 5. promotion is proposed ------------------------------------------------------

def _verdicts(home, tool, statuses, span_days):
    """Verdicts on `tool`, spread evenly over `span_days`, oldest first."""
    store = approvals.Store(home)
    start = datetime.now(UTC) - timedelta(days=span_days + 1)
    step = span_days / max(len(statuses) - 1, 1)
    for i, status in enumerate(statuses):
        rid = store.queue(tool, EVENT if tool == "create_event" else {})
        when = (start + timedelta(days=i * step)).isoformat(timespec="seconds")
        with closing(store._connect()) as conn, conn:
            conn.execute("UPDATE requests SET status = ?, decided_at = ? WHERE id = ?", (status, when, rid))


def test_nineteen_approvals_do_not_propose(tmp_path):
    _verdicts(tmp_path, "create_event", ["approved"] * 19, span_days=20)
    assert ladder.streak(tmp_path, "calendar")["count"] == 19
    assert ladder.proposed(tmp_path, "calendar") is False
    with pytest.raises(approvals.Refused, match="needs 20 over 14 days"):
        ladder.set_rung(tmp_path, "calendar", "earned")


def test_twenty_over_thirteen_days_do_not_propose(tmp_path):
    _verdicts(tmp_path, "create_event", ["approved"] * 20, span_days=13)
    assert ladder.proposed(tmp_path, "calendar") is False


def test_twenty_over_fourteen_days_propose_and_only_the_click_promotes(tmp_path):
    _verdicts(tmp_path, "create_event", ["approved"] * 20, span_days=14)
    assert ladder.proposed(tmp_path, "calendar") is True
    assert ladder.rung(tmp_path, "calendar") == "ask"   # proposed, not moved
    panel = ladder.panel(tmp_path, True)
    row = next(c for c in panel["classes"] if c["klass"] == "calendar")
    assert row["proposed"] and panel["proposal"] == "Let Alfred do this without asking?"
    ladder.set_rung(tmp_path, "calendar", "earned")
    assert ladder.rung(tmp_path, "calendar") == "earned"


@pytest.mark.parametrize("reset", ["declined", "edited"])
def test_a_decline_or_edit_resets_the_count(tmp_path, reset):
    _verdicts(tmp_path, "create_event", ["approved"] * 20 + [reset] + ["approved"] * 3, span_days=20)
    assert ladder.streak(tmp_path, "calendar")["count"] == 3
    assert ladder.proposed(tmp_path, "calendar") is False


def test_a_late_decline_on_an_old_request_still_resets(tmp_path):
    """The count follows the order the verdicts were given, not request ids."""
    store = approvals.Store(tmp_path)
    old = store.queue("create_event", EVENT)          # request 1 waits ...
    _verdicts(tmp_path, "create_event", ["approved"] * 20, span_days=15)
    with closing(store._connect()) as conn, conn:     # ... and is declined last
        conn.execute("UPDATE requests SET status = 'declined', decided_at = ? WHERE id = ?",
                     (datetime.now(UTC).isoformat(timespec="seconds"), old))
    assert ladder.streak(tmp_path, "calendar")["count"] == 0
    assert ladder.proposed(tmp_path, "calendar") is False


def test_with_approvals_off_the_ladder_cannot_be_moved(tmp_path, monkeypatch):
    from estate.ops import dashboard

    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("ESTATE_LADDER", "1")
    monkeypatch.setenv("ESTATE_APPROVALS", "0")
    assert "ESTATE_APPROVALS=0" in dashboard.ladder_action({"klass": "calendar", "rung": "off"})["error"]
    assert dashboard.approvals_data()["ladder"]["enabled"] is False


def test_a_class_can_always_be_demoted_and_the_count_restarts(tmp_path):
    _verdicts(tmp_path, "create_event", ["approved"] * 20, span_days=15)
    ladder.set_rung(tmp_path, "calendar", "earned")
    ladder.set_rung(tmp_path, "calendar", "off")
    assert ladder.rung(tmp_path, "calendar") == "off"
    assert ladder.streak(tmp_path, "calendar")["count"] == 0
    ladder.set_rung(tmp_path, "calendar", "ask")
    with pytest.raises(approvals.Refused):
        ladder.set_rung(tmp_path, "calendar", "earned")
    with pytest.raises(approvals.Refused, match="not a rung"):
        ladder.set_rung(tmp_path, "calendar", "trusted")


# ---- 6. the dashboard's POST guard ---------------------------------------------------

@pytest.fixture
def server(tmp_path, monkeypatch):
    from estate.ops import dashboard

    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "home"))
    calls: list = []
    monkeypatch.setattr(dashboard, "approval_verdict",
                        lambda rid, verb, payload: calls.append(("approve", rid)) or {"ok": True})
    monkeypatch.setattr(dashboard, "chat", lambda message: calls.append(("chat",)) or {"reply": "hi"})
    monkeypatch.setattr(dashboard, "apply_settings", lambda payload: calls.append(("settings",)) or {"ok": True})
    httpd = serve(dashboard.Handler)
    try:
        yield httpd.server_address[1], calls
    finally:
        httpd.shutdown()
        httpd.server_close()


ROUTES = [("/api/approvals/1/approve", {}), ("/api/chat", {"message": "hello"}), ("/api/settings", {})]


def _post(port, path, body, origin=None, ctype="application/json"):
    headers = {"Content-Type": ctype}
    if origin is not None:
        headers["Origin"] = origin
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as reply:
            return reply.status, json.loads(reply.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


@pytest.mark.parametrize("path, body", ROUTES)
def test_a_foreign_origin_is_refused(server, path, body):
    port, calls = server
    status, out = _post(port, path, body, origin="https://evil.example")
    assert status == 403 and out["ok"] is False and "not from the dashboard" in out["error"]
    status, _ = _post(port, path, body, origin=f"http://evil.example:{port}")
    assert status == 403 and calls == []


@pytest.mark.parametrize("path, body", ROUTES)
def test_the_dashboards_own_origin_and_no_origin_still_work(server, path, body):
    port, calls = server
    for origin in (f"http://127.0.0.1:{port}", f"http://localhost:{port}", None):
        status, _ = _post(port, path, body, origin=origin)
        assert status == 200
    assert len(calls) == 3


@pytest.mark.parametrize("ctype", ["text/plain", "application/x-www-form-urlencoded", "multipart/form-data"])
def test_an_api_post_that_is_not_json_is_refused(server, ctype):
    port, calls = server
    status, out = _post(port, "/api/approvals/1/approve", {}, ctype=ctype)
    assert status == 403 and "application/json" in out["error"] and calls == []
    assert _post(port, "/api/chat", {"message": "x"}, ctype="application/json; charset=utf-8")[0] == 200


def test_the_embed_origins_are_allowed():
    from estate.ops import dashboard

    assert dashboard.post_refusal(dashboard.EMBED_ORIGINS[0], "application/json", 7777, None, api=True) == ""
    assert dashboard.post_refusal("null", "application/json", 7777, None, api=True)


def test_the_ladder_route_is_refused_while_off(tmp_path, monkeypatch):
    from estate.ops import dashboard

    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ESTATE_LADDER", raising=False)
    assert "ESTATE_LADDER=1" in dashboard.ladder_action({"klass": "calendar", "rung": "off"})["error"]
    monkeypatch.setenv("ESTATE_LADDER", "1")
    out = dashboard.ladder_action({"klass": "messages", "rung": "earned"})
    assert out["ok"] is False and "capped" in out["error"]
    assert dashboard.ladder_action({"klass": "calendar", "rung": "off"})["ok"] is True
