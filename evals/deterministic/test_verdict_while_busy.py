"""Decision 0226: a verdict given while a turn runs is recorded at once.

12 Dec 2026: Mr Nair pressed Approve mid-turn and was told "A turn is
running. Give the verdict when it has finished." Now an approve is held and
runs when the lane frees, a decline and a merge card go through at once, a
held verdict survives a restart, and a second verdict is still refused.
"""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.ops import dashboard
from estate.runtime import approvals, ship

ROOT = Path(__file__).resolve().parents[2]


class _Session:
    def __init__(self):
        self.added: list[tuple[str, str, str]] = []

    def add_exchange(self, user, reply, source=""):
        self.added.append((user, reply, source))


class _Tools:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def execute(self, tool, args):
        self.calls.append((tool, args))
        return "Sent."


@pytest.fixture
def agent(tmp_path, monkeypatch):
    fake = SimpleNamespace(settings=SimpleNamespace(home=tmp_path), tools=_Tools(),
                           memory=SimpleNamespace(origin=""), session=_Session())
    monkeypatch.setattr(dashboard, "get_agent", lambda: fake)
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    return fake


def _queue(home, tool="send_imessage", args=None) -> int:
    return approvals.Store(home).queue(tool, args or {"to": "a@example.com", "body": "hi"},
                                       origin="mail")


def _until(check, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def test_an_approve_during_a_turn_is_held_then_runs_once_the_turn_ends(agent, tmp_path):
    rid = _queue(tmp_path)
    assert dashboard.agent_lock.acquire(blocking=False)
    try:
        out = dashboard.approval_verdict(rid, "approve", {})
        assert out["ok"] is True and out["request"]["status"] == approvals.HELD
        time.sleep(0.1)
        assert agent.tools.calls == [] and agent.session.added == []
    finally:
        dashboard.agent_lock.release()
    assert _until(lambda: approvals.Store(tmp_path).get(rid)["status"] == "approved")
    assert agent.tools.calls == [("send_imessage", {"to": "a@example.com", "body": "hi"})]
    assert _until(lambda: agent.session.added)
    assert agent.session.added[0][2] == dashboard.VERDICT_SOURCE
    assert agent.memory.origin == ""   # put back after the run (decision 0003)


def test_a_held_run_restores_the_turns_origin(agent, tmp_path):
    rid = _queue(tmp_path)
    seen = []
    agent.tools.execute = lambda tool, args: seen.append(agent.memory.origin) or "Sent."
    with dashboard.agent_lock:
        assert dashboard.approval_verdict(rid, "approve", {})["ok"]
    assert _until(lambda: seen)
    assert seen == ["mail"]


def test_a_decline_during_a_turn_is_recorded_at_once(agent, tmp_path):
    rid = _queue(tmp_path)
    with dashboard.agent_lock:
        out = dashboard.approval_verdict(rid, "decline", {"reason": "not now"})
        assert out["ok"] is True and out["request"]["status"] == "declined"
        assert approvals.Store(tmp_path).get(rid)["status"] == "declined"
        assert agent.session.added == []   # the note waits for the turn to end
    assert _until(lambda: agent.session.added)
    assert agent.tools.calls == []


def test_a_merge_card_is_approved_during_a_turn(agent, tmp_path, monkeypatch):
    card = {"pr": 7, "head": "abc", "review": "approve", "gate": "pass"}
    rid = _queue(tmp_path, ship.MERGE_TOOL, card)
    merged = []

    def fake_merge(home, request_id, *, live, host=None, run_args=None):
        merged.append(approvals.Store(home).get(request_id)["status"])
        return "Merged PR 7."

    monkeypatch.setattr(ship, "merge", fake_merge)
    with dashboard.agent_lock:
        out = dashboard.approval_verdict(rid, "approve", {})
        assert out["ok"] is True, out
        assert out["request"]["status"] == "approved"
        assert out["request"]["result"] == "Merged PR 7."
    assert merged == [approvals.RUNNING]


def test_a_held_verdict_survives_a_restart(agent, tmp_path):
    rid = _queue(tmp_path)
    approvals.hold(tmp_path, rid, "approve")   # the process stopped before the turn ended
    assert approvals.Store(tmp_path).get(rid)["status"] == approvals.HELD
    assert approvals.Store(tmp_path).held_ids() == [rid]
    assert dashboard.resume_held() == 1
    assert _until(lambda: approvals.Store(tmp_path).get(rid)["status"] == "approved")
    assert len(agent.tools.calls) == 1
    assert approvals.run_held(tmp_path, rid, lambda *a: "again") is None   # never twice


def test_a_held_edit_runs_with_his_arguments(agent, tmp_path):
    rid = _queue(tmp_path)
    new = {"to": "a@example.com", "body": "hello"}
    with dashboard.agent_lock:
        assert dashboard.approval_verdict(rid, "edit", {"args": new})["request"]["status"] == "held"
    assert _until(lambda: approvals.Store(tmp_path).get(rid)["status"] == "edited")
    assert agent.tools.calls == [("send_imessage", new)]


def test_a_second_verdict_is_still_refused(agent, tmp_path):
    rid = _queue(tmp_path)
    with dashboard.agent_lock:
        assert dashboard.approval_verdict(rid, "approve", {})["ok"]
        again = dashboard.approval_verdict(rid, "decline", {})
        assert again["ok"] is False and "already held" in again["error"]
    assert _until(lambda: approvals.Store(tmp_path).get(rid)["status"] == "approved")
    late = dashboard.approval_verdict(rid, "approve", {})
    assert late["ok"] is False and "already" in late["error"]
    assert len(agent.tools.calls) == 1


def test_a_held_yes_on_a_call_does_not_say_sent(agent, tmp_path):
    rid = _queue(tmp_path)
    with dashboard.agent_lock:
        out = dashboard.call_verdict({"id": rid, "text": "yes"})
    assert out["ok"] is True
    assert "Sent" not in out["line"] and "finished" in out["line"]


class _RacyLock:
    """A lock whose first release lets a turn in and keep the lane for 2s:
    the window between a free check and a second, blocking acquire."""

    def __init__(self):
        import threading
        self._lock, self._threading, self._raced = threading.Lock(), threading, False

    def acquire(self, blocking=True, timeout=-1):
        return self._lock.acquire(blocking, timeout)

    def release(self):
        self._lock.release()
        if not self._raced:
            self._raced = True
            took = self._threading.Event()

            def turn():
                with self._lock:
                    took.set()
                    time.sleep(2.0)

            self._threading.Thread(target=turn, daemon=True).start()
            took.wait(1.0)

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


def test_a_free_lane_never_blocks_the_request(monkeypatch):
    racy = _RacyLock()
    monkeypatch.setattr(dashboard, "agent_lock", racy)
    ran = []
    start = time.monotonic()
    dashboard._when_lane_frees(lambda: ran.append(True))
    assert time.monotonic() - start < 1.0   # a turn that slips in is never waited on
    assert ran == [True]


def test_the_pages_say_what_a_held_card_means():
    for page in ("estate/ops/static/views/approvals.js", "estate/ops/static/phone/phone.js"):
        assert "runs when Alfred's turn ends" in (ROOT / page).read_text()


def test_the_dashboard_resumes_held_verdicts_at_startup():
    assert 'target=resume_held' in (ROOT / "estate/ops/dashboard.py").read_text()
