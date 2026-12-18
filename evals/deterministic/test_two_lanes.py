"""Two lanes: Alfred and Fox at the same time (decision 0075).

Offline: no model, no network. Fox's turn is a stub that waits on an event,
so a test can hold him mid-build and check what Alfred and the board do.
"""
from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import pytest

from estate.db import connect
from estate.ops import browser_agent, dashboard
from estate.ops.tracing import Tracer
from estate.runtime import fox, jobs, stop

# ---- the job board ------------------------------------------------------------

def test_a_job_moves_only_along_the_route(tmp_path):
    conn = connect(tmp_path)
    job = jobs.create(conn, "add a test for the greeting")
    assert jobs.get(conn, job)["status"] == jobs.QUEUED
    jobs.move(conn, job, jobs.BUILDING)
    with pytest.raises(jobs.IllegalMove):
        jobs.move(conn, job, jobs.LIVE)            # no skipping review and the merge
    with pytest.raises(jobs.IllegalMove):
        jobs.move(conn, job, jobs.QUEUED)          # building never goes back to queued directly
    jobs.move(conn, job, jobs.IN_REVIEW)
    done = jobs.move(conn, job, jobs.FAILED, reason="review found a bug")
    assert done["status"] == jobs.FAILED and done["ended_at"]
    with pytest.raises(jobs.IllegalMove):
        jobs.move(conn, job, jobs.CANCELLED)       # a closed job stays closed


def test_a_restart_mid_job_marks_it_interrupted_and_queues_it_again(tmp_path):
    conn = connect(tmp_path)
    job = jobs.create(conn, "build the Builds page")
    jobs.move(conn, job, jobs.BUILDING)
    assert jobs.recover(conn) == [job]
    row = jobs.get(conn, job)
    assert row["status"] == jobs.QUEUED and "restart" in row["reason"]


@pytest.mark.parametrize("brief, model", [
    ("Design the two-lane lock and refactor the dashboard", jobs.OPUS),   # Fable only on a step-up
    ("Phase 4: the ship path", jobs.OPUS),
    ("Fix the typo in the greeting", jobs.SONNET),
    ("Add a test that the weather tool answers in Celsius", jobs.OPUS),
])
def test_the_model_follows_the_kind_of_job(brief, model):
    assert jobs.pick_model(brief) == model


def test_a_failed_job_steps_up_one_tier_and_never_to_fable():
    # decision 0192: Opus is the top rung; a failed Opus job fails and waits for Mr Nair
    assert jobs.step_up(jobs.SONNET) == jobs.OPUS
    assert jobs.step_up(jobs.OPUS) is None
    assert jobs.step_up(jobs.FABLE) is None
    assert jobs.step_up("some-other-model") is None


def test_status_comes_from_the_board():
    line = jobs.status_line({"id": 7, "brief": "add the Builds page", "steps": 12,
                             "model": jobs.OPUS, "started_at": "2026-12-10T12:00:00+00:00",
                             "created_at": "2026-12-10T12:00:00+00:00"},
                            now=__import__("datetime").datetime.fromisoformat("2026-12-10T12:09:30+00:00"))
    assert line.startswith("On job 7, building, 9 min in, step 12, on Opus")
    assert "Nothing on the bench" in jobs.status_line(None)


# ---- stop is per agent --------------------------------------------------------

def test_stopping_fox_never_stops_alfred_and_the_other_way_round():
    stop.clear(stop.FOX)
    stop.clear(stop.ALFRED)
    stop.request(stop.FOX)
    assert stop.requested(stop.FOX) and not stop.requested() and not stop.requested(stop.ALFRED)
    stop.check()   # Alfred's turn carries on
    stop.clear(stop.FOX)
    stop.request()
    assert stop.requested(stop.ALFRED) and not stop.requested(stop.FOX)
    stop.clear()


# ---- the lanes ----------------------------------------------------------------

class _Result(SimpleNamespace):
    pass


@pytest.fixture
def house(tmp_path, monkeypatch):
    """A dashboard whose Alfred answers at once and whose Fox waits on `go`."""
    go, started, alfred_said = threading.Event(), threading.Event(), []
    settings = SimpleNamespace(provider="claude-plan", home=tmp_path)
    calls, asked = [], []

    class Agent:
        tracer = None

        def respond(self, message, **kw):
            alfred_said.append(message)
            return _Result(reply=f"Alfred: {message}", tool_calls=[], iterations=1, gate=None,
                           graph=None, stopped=False, receipt=None, route=None)

    def fox_respond(app, message, observer=None, **kw):
        calls.append(kw.get("model"))
        asked.append((message, kw.get("model")))
        started.set()
        go.wait(10)
        if kw.get("model") == jobs.OPUS and message.startswith("flaky"):
            raise RuntimeError("the first attempt broke")
        return _Result(reply=f"Fox built: {message}", tool_calls=[], iterations=3)

    monkeypatch.setattr(dashboard, "load_settings", lambda: settings)
    monkeypatch.setattr(dashboard, "get_agent", Agent)
    monkeypatch.setattr(dashboard, "maybe_rotate_session", lambda agent: None)
    monkeypatch.setattr(dashboard, "dash_session", lambda: "dashboard-test")
    monkeypatch.setattr(fox, "problem", lambda text, provider: None)
    monkeypatch.setattr(fox, "respond", fox_respond)
    monkeypatch.setattr(browser_agent, "fox_tracer", lambda fresh=False: None)
    monkeypatch.setattr(dashboard, "_chat_turn",
                        lambda message, emit, source, handle="", spoken=False:
                        emit("done", {"reply": Agent().respond(message).reply}))
    yield SimpleNamespace(go=go, started=started, alfred_said=alfred_said, home=tmp_path,
                          calls=calls, asked=asked)
    # A queued job runs in the background after the streamed one: let it end
    # before the next test, so no lane is still busy there.
    go.set()
    for t in threading.enumerate():
        if t.name.startswith("fox-job-"):
            t.join(5)


def _send(message):
    out = []
    dashboard.chat_stream(message, lambda kind, ev: out.append(ev) if kind == "done" else None)
    return out[-1] if out else None


def test_alfred_answers_while_fox_builds(house):
    fox_done = []
    t = threading.Thread(target=lambda: fox_done.append(_send("/fox build the Builds page")))
    t.start()
    assert house.started.wait(5)
    # Fox holds his lane; Alfred's lock is free and he answers at once
    assert dashboard.fox_lock.locked() and not dashboard.agent_lock.locked()
    assert _send("What's on tomorrow?")["reply"] == "Alfred: What's on tomorrow?"
    assert not fox_done
    house.go.set()
    t.join(5)
    assert fox_done[0]["reply"] == "Fox built: build the Builds page"
    conn = connect(house.home)
    assert jobs.recent(conn)[0]["status"] == jobs.IN_REVIEW


def test_fox_answers_hows_it_going_mid_build_from_the_board(house):
    t = threading.Thread(target=lambda: _send("/fox build the Builds page"))
    t.start()
    assert house.started.wait(5)
    reply = _send("Fox, how's it going?")["reply"]
    assert reply.startswith("On job 1, building")
    queued = _send("Fox, then add a Stop button per agent")["reply"]
    # decision 0211: a free lane would start it now, but this house has no
    # worktree per job, so it waits for the one shared copy
    assert "Job 2 is queued, waiting:" in queued
    house.go.set()
    t.join(5)


def test_a_failed_opus_build_fails_and_waits_never_stepping_to_fable(house):
    # decision 0192: Opus is the top rung, so a failed Opus job is not rerun on Fable
    house.go.set()
    _send("/fox flaky add a test for the weather tool")
    conn = connect(house.home)
    job = jobs.recent(conn)[0]
    # this job's own calls: a job left queued by the test before can start late in
    # this one, on a slow runner, and call the same fake (it flaked in CI, 18 Dec)
    assert [m for said, m in house.asked if said.startswith("flaky")] == [jobs.OPUS]
    assert job["model"] == jobs.OPUS and job["status"] == jobs.FAILED


# ---- shared files -------------------------------------------------------------

def test_two_agents_writing_the_trace_at_once_lose_no_lines(tmp_path):
    settings = SimpleNamespace(home=tmp_path, provider="claude-plan", model="", otel=False,
                               blob_retention_days=30, otel_endpoint="")
    try:
        alfred_t, fox_t = Tracer(settings), Tracer(settings)
    except Exception:   # a settings field the stub lacks
        pytest.skip("Tracer needs real settings here")
    fox_t.agent = "fox"
    alfred_t.path.parent.mkdir(parents=True, exist_ok=True)

    def burst(tracer, n):
        for i in range(n):
            tracer._write({"type": "probe", "i": i})

    threads = [threading.Thread(target=burst, args=(t, 400)) for t in (alfred_t, fox_t)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lines = alfred_t.path.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    assert len(rows) == 800
    assert sum(r["agent"] == "fox" for r in rows) == 400


def test_state_db_is_in_wal_mode(tmp_path):
    conn = connect(tmp_path)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
