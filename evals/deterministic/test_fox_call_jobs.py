"""DETERMINISTIC EVAL: Fox takes build and fix jobs on a call (decision 0153).

Offline and 0/1. Fox's turns are recorders and the queue is not started.

Pinned here:
  - a spoken fix request files a queued job and starts the queue, with no turn
  - a spoken question stays a talk turn and files nothing
  - a spoken go confirms a drafted brief and queues it
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from estate.db import connect
from estate.ops import dashboard
from estate.runtime import brief, fox, jobs
from evals.deterministic.test_brief import ARGS, WORDS
from evals.deterministic.test_fox_talk import _Stop


def _door(monkeypatch, home, message, **kw):
    """A spoken message through chat_stream. Returns the turns that ran, the
    done events, and one entry for each time the queue was started."""
    got, done, started = [], [], []

    def fox_turn(kind):
        def run(app, message, **kw):
            got.append((kind, message))
            raise _Stop
        return run

    monkeypatch.setattr(dashboard, "load_settings",
                        lambda: SimpleNamespace(provider="claude-plan", home=home))
    monkeypatch.setattr(dashboard, "get_agent", object)
    monkeypatch.setattr(dashboard, "dash_session", lambda: "dashboard-test")
    monkeypatch.setattr(dashboard, "maybe_rotate_session", lambda agent: None)
    monkeypatch.setattr(dashboard, "_fox_next", lambda: started.append(True))
    monkeypatch.setattr(fox, "problem", lambda text, provider: None)
    monkeypatch.setattr(fox, "file_problem", kw.pop("file_problem", lambda text, provider: None))
    monkeypatch.setattr(fox, "respond", fox_turn("fox-build"))
    monkeypatch.setattr(fox, "talk", fox_turn("fox-talk"))
    try:
        dashboard.chat_stream(message, lambda kind, ev: done.append(ev) if kind == "done" else None,
                              spoken=True, **kw)
    except _Stop:
        pass
    return got, done, started


@pytest.mark.parametrize("message, kw", [
    ("fix the trace page", {"source": "voice", "agent": "fox"}),
    ("Lucius, fix the trace page", {"source": "phone"}),
])
def test_a_spoken_fix_request_files_a_job(monkeypatch, tmp_path, message, kw):
    got, done, started = _door(monkeypatch, tmp_path, message, **kw)

    assert got == []
    (ev,) = done
    assert ev["agent"] == "fox"
    assert f"Job {ev['job']}" in ev["reply"] and "starts now" in ev["reply"]
    job = jobs.get(connect(tmp_path), ev["job"])
    assert job["status"] == jobs.QUEUED and job["brief"] == "fix the trace page"
    assert len(started) == 1


def test_a_spoken_question_stays_talk(monkeypatch, tmp_path):
    got, _, started = _door(monkeypatch, tmp_path, "how is the build going?",
                            source="voice", agent="fox")

    assert got == [("fox-talk", "how is the build going?")]
    assert jobs.recent(connect(tmp_path)) == []
    assert started == []


def test_a_spoken_go_starts_a_drafted_brief(monkeypatch, tmp_path):
    job_id = brief.handoff(tmp_path, dict(ARGS), message=WORDS, turn_id="t_1")["id"]

    got, done, started = _door(monkeypatch, tmp_path, "go", source="voice", agent="fox")

    assert got == []
    (ev,) = done
    assert ev["job"] == job_id
    assert ev["reply"].startswith("Confirmed.") and f"Job {job_id}" in ev["reply"]
    job = jobs.get(connect(tmp_path), job_id)
    assert job["status"] == jobs.QUEUED and brief.of(job).confirmed_by
    assert len(started) == 1


def test_a_spoken_go_with_nothing_waiting_says_so(monkeypatch, tmp_path):
    got, done, _ = _door(monkeypatch, tmp_path, "go", source="voice", agent="fox")

    assert got == []
    (ev,) = done
    assert ev["reply"] == dashboard.NO_GO and "job" not in ev
    assert jobs.recent(connect(tmp_path)) == []


def test_filing_names_the_job_ahead(monkeypatch, tmp_path):
    conn = connect(tmp_path)
    building = jobs.create(conn, "add a test for the greeting")
    jobs.move(conn, building, jobs.BUILDING)

    _, done, _ = _door(monkeypatch, tmp_path, "fix the trace page", source="voice", agent="fox")

    assert f"after job {building}" in done[0]["reply"]


def test_a_job_that_cannot_be_filed_is_spoken_and_not_filed(monkeypatch, tmp_path):
    got, done, started = _door(monkeypatch, tmp_path, "fix the trace page", source="voice",
                               agent="fox", file_problem=lambda text, provider: fox.OFF_PLAN)

    assert got == [] and started == []
    assert done[0]["reply"] == fox.OFF_PLAN
    assert jobs.recent(connect(tmp_path)) == []


def test_a_repeated_call_turn_files_one_job(monkeypatch, tmp_path):
    _door(monkeypatch, tmp_path, "fix the trace page", source="voice", agent="fox", key="k1")
    _, done, _ = _door(monkeypatch, tmp_path, "fix the trace page", source="voice",
                       agent="fox", key="k1")

    assert done[0].get("duplicate") is True
    assert len(jobs.recent(connect(tmp_path))) == 1


def test_a_spoken_go_leaves_a_refused_job_for_the_chat(monkeypatch, tmp_path):
    conn = connect(tmp_path)
    job_id = brief.handoff(tmp_path, dict(ARGS), message=WORDS, turn_id="t_1")["id"]
    brief.confirm(conn, job_id)
    jobs.move(conn, job_id, jobs.BUILDING)
    jobs.move(conn, job_id, jobs.NEEDS_YOU, reason=f"{brief.REFUSED} check 1 failed")

    _, done, _ = _door(monkeypatch, tmp_path, "go", source="voice", agent="fox")

    assert "refused at Done" in done[0]["reply"] and "chat" in done[0]["reply"]
    assert jobs.get(connect(tmp_path), job_id)["status"] == jobs.NEEDS_YOU


def test_filing_waits_on_a_restart(monkeypatch, tmp_path):
    monkeypatch.setattr(dashboard, "restart_pending", lambda: True)

    _, done, _ = _door(monkeypatch, tmp_path, "fix the trace page", source="voice", agent="fox")

    assert "after the restart" in done[0]["reply"]
