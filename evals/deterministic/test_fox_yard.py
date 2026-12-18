"""DETERMINISTIC EVAL: Fox builds several jobs at once (decision 0211).

Pins the yard: how many jobs run, how many workers each, that two jobs never
change the same file, the day's and each job's ceilings, a worktree per job,
and that the dashboard's queue starts every job it may and no more.
"""
from __future__ import annotations

import asyncio
import subprocess
import threading
from types import SimpleNamespace

from estate.db import connect
from estate.ops import dashboard
from estate.runtime import jobs, yard


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def _repo(path):
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", "work")
    _git(path, "config", "user.email", "t@example.invalid")
    _git(path, "config", "user.name", "t")
    (path / "docs" / "decisions").mkdir(parents=True)
    (path / "docs" / "decisions" / "0208-last.md").write_text("x")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "start")
    return path


def _building(conn, brief):
    job_id = jobs.create(conn, brief, model=jobs.OPUS)
    jobs.move(conn, job_id, jobs.BUILDING, attempts=1)
    yard.note_predicted(conn, jobs.get(conn, job_id))
    return job_id


# ---- the numbers --------------------------------------------------------------

def test_the_limits_are_the_measured_ones():
    assert (yard.JOBS, yard.WRITERS, yard.WORKERS_MAX) == (3, 12, 6)
    assert (yard.JOB_TOKENS, yard.JOB_MINUTES, yard.DAY_TOKENS) == (3_000_000, 60, 25_000_000)


def test_workers_share_the_writers():
    assert [yard.workers_for(n) for n in (0, 1, 2, 3)] == [6, 6, 5, 3]
    for n in (1, 2, 3):   # never more writers than the Studio has room for
        assert n * (1 + yard.workers_for(n)) <= yard.WRITERS


def test_no_build_path_reaches_fable():
    assert jobs.FABLE not in jobs.TIERS and jobs.step_up(jobs.OPUS) is None
    assert jobs.pick_model("design the whole thing across many files") == jobs.OPUS


# ---- lanes ----------------------------------------------------------------------

def test_lanes_take_up_to_the_limit_and_a_rebuild_waits_for_all(tmp_path):
    lanes = yard.Lanes(2, home=lambda: tmp_path)
    assert lanes.take(1) and lanes.take(2) and not lanes.take(3)
    assert lanes.full() and lanes.locked() and lanes.held() == [1, 2]
    assert len(list((tmp_path / "run" / "busy").iterdir())) == 2   # the supervisor waits
    entered = threading.Event()

    def rebuild():
        with lanes:
            entered.set()

    t = threading.Thread(target=rebuild)
    t.start()
    assert not entered.wait(0.2)
    lanes.give_back(1)
    assert not entered.wait(0.2)
    lanes.give_back(2)
    assert entered.wait(2)
    t.join(2)
    assert not lanes.locked() and lanes.free() == 2
    assert list((tmp_path / "run" / "busy").iterdir()) == []


def test_a_closed_gate_lets_no_job_start(tmp_path):
    lanes = yard.Lanes(3, home=lambda: tmp_path)
    with lanes:
        assert not lanes.take(1) and lanes.free() == 0


# ---- files ----------------------------------------------------------------------

def test_a_brief_names_its_files_and_shared_docs_never_count():
    said = ("Change estate/ops/dashboard.py and evals/deterministic/test_fox.py, "
            "add a line to docs/PORT_LOG.md and write docs/decisions/0211-x.md.")
    assert yard.predicted(said) == {"estate/ops/dashboard.py", "evals/deterministic/test_fox.py"}


def test_a_job_on_a_held_file_waits_and_a_later_free_job_goes_first(tmp_path):
    conn = connect(tmp_path)
    first = _building(conn, "change estate/ops/dashboard.py")
    second = jobs.create(conn, "also estate/ops/dashboard.py", model=jobs.OPUS)
    third = jobs.create(conn, "change estate/ops/phone.py", model=jobs.OPUS)
    go, why = yard.startable(conn, free=2)
    assert [j["id"] for j in go] == [third]
    assert why == {second: f"job {first} is changing estate/ops/dashboard.py"}


def test_free_lanes_cap_how_many_start(tmp_path):
    conn = connect(tmp_path)
    ids = [jobs.create(conn, f"job {n}", model=jobs.OPUS) for n in range(3)]
    go, why = yard.startable(conn, free=1)
    assert [j["id"] for j in go] == ids[:1] and set(why) == set(ids[1:])


def test_the_days_ceiling_holds_the_queue(tmp_path):
    conn = connect(tmp_path)
    done = jobs.create(conn, "a big one", model=jobs.OPUS)
    jobs.move(conn, done, jobs.BUILDING, attempts=1)
    conn.execute("UPDATE jobs SET tokens_in = ?, tokens_cached = 0, tokens_out = 0 WHERE id = ?",
                 (yard.DAY_TOKENS, done))
    conn.commit()
    waiting = jobs.create(conn, "next", model=jobs.OPUS)
    go, why = yard.startable(conn, free=3)
    assert go == [] and "ceiling" in why[waiting]


def test_the_hook_refuses_a_file_another_job_holds_and_records_the_rest(tmp_path):
    conn = connect(tmp_path)
    other = _building(conn, "change estate/ops/dashboard.py")
    mine = _building(conn, "something else")

    async def allow(*_):
        return {}

    gate = yard.hook(tmp_path, mine, tmp_path, allow)

    def write(path):
        return asyncio.run(gate({"tool_name": "Edit", "tool_input": {"file_path": str(tmp_path / path)}},
                                "id", None))

    refused = write("estate/ops/dashboard.py")
    assert refused["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert f"job {other}" in refused["hookSpecificOutput"]["permissionDecisionReason"]
    assert write("estate/ops/phone.py") == {} and "estate/ops/phone.py" in yard.files(conn, mine)
    assert write("docs/PORT_LOG.md") == {}   # a shared doc is never held


# ---- one job's budget ------------------------------------------------------------

def test_a_budget_counts_fresh_tokens_and_minutes():
    now = [0.0]
    budget = yard.Budget(tokens=1000, minutes=1, clock=lambda: now[0])
    budget.add("llm", {"usage": {"in": 5000, "cached": 4500, "out": 100}})
    budget.add("tool", {"usage": {"in": 10**6}})   # only model calls count
    assert budget.used == 600 and budget.spent() is None
    budget.add("subagent", {"usage": {"in": 400, "out": 0}})
    assert "fresh tokens" in budget.spent()
    late = yard.Budget(tokens=0, minutes=1, clock=lambda: now[0])
    now[0] = 61
    assert "60" not in late.spent() and "1 minutes" in late.spent()


# ---- worktrees ------------------------------------------------------------------

def test_each_job_gets_its_own_worktree_and_a_closed_one_is_swept(tmp_path):
    (tmp_path / "home").mkdir()
    conn = connect(tmp_path / "home")
    ws = _repo(tmp_path / "ws")
    a, b = (jobs.create(conn, f"job {n}", model=jobs.OPUS) for n in (1, 2))
    path_a = yard.worktree(conn, ws, a, f"job-{a}")
    path_b = yard.worktree(conn, ws, b, f"job-{b}")
    assert path_a != path_b and path_a.parent == ws.parent / "ws-jobs"
    assert yard.worktree(conn, ws, a, f"job-{a}") == path_a   # kept across a restart
    assert yard.root_of(conn, a) == path_a
    assert yard.keep_decision(conn, a, path_a) == 209 and yard.keep_decision(conn, b, path_b) == 210
    jobs.move(conn, a, jobs.BUILDING, attempts=1)
    jobs.move(conn, a, jobs.FAILED, reason="test")
    assert yard.sweep(conn, ws) == [a]
    assert not path_a.exists() and path_b.exists()


# ---- the dashboard's queue ----------------------------------------------------------

def _house(monkeypatch, tmp_path, limit=3):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    monkeypatch.setattr(dashboard, "fox_lock", yard.Lanes(limit, home=lambda: tmp_path))
    started = []

    class _Thread:
        def __init__(self, target, args, name, daemon):
            started.append(name)

        def start(self):
            pass

    monkeypatch.setattr(dashboard.threading, "Thread", _Thread)
    return started


def test_the_queue_starts_every_job_it_may(monkeypatch, tmp_path):
    started = _house(monkeypatch, tmp_path)
    conn = connect(tmp_path)
    first = _building(conn, "change estate/ops/dashboard.py")
    dashboard.fox_lock.take(first)
    blocked = jobs.create(conn, "estate/ops/dashboard.py again", model=jobs.OPUS)
    free = [jobs.create(conn, f"job {n}", model=jobs.OPUS) for n in range(3)]
    assert dashboard._fox_next() == free[:2]
    assert started == [f"fox-job-{n}" for n in free[:2]]
    assert jobs.get(conn, blocked)["reason"] == f"waiting: job {first} is changing estate/ops/dashboard.py"
    assert jobs.get(conn, free[2])["reason"] == "waiting: every lane is busy"


def test_a_claim_moves_the_job_to_building_or_says_why_it_waits(monkeypatch, tmp_path):
    _house(monkeypatch, tmp_path, limit=1)
    conn = connect(tmp_path)
    one = jobs.create(conn, "first", model=jobs.OPUS)
    two = jobs.create(conn, "second", model=jobs.OPUS)
    assert dashboard._fox_claim(conn, one) is None
    assert jobs.get(conn, one)["status"] == jobs.BUILDING
    said = dashboard._fox_claim(conn, two)
    assert said == f"Job {two} is queued, waiting: every lane is busy."
    assert jobs.get(conn, two)["status"] == jobs.QUEUED
