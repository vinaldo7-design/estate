"""Fox builds several jobs at once (decision 0211), offline. Each job has its
own stop request, and the tools find the job they were given, not whichever
building job is newest. With no job given, nothing changes."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from estate.db import connect
from estate.loop import plan_route
from estate.runtime import brief, jobs, pool, ship, stop, tree


@pytest.fixture(autouse=True)
def _clean_stops():
    yield
    stop.clear(stop.FOX)
    for n in (901, 902):
        stop.clear_job(n)


@pytest.fixture
def two_building(tmp_path):
    """Two jobs both building; the second is the newest."""
    conn = connect(tmp_path)
    older, newer = (jobs.create(conn, f"job {n}", model=jobs.OPUS) for n in (1, 2))
    for n in (older, newer):
        jobs.move(conn, n, jobs.BUILDING)
    assert jobs.running(conn)["id"] == newer
    conn.close()
    return tmp_path, older, newer


# ---- per-job stop -------------------------------------------------------------

def test_a_job_stop_request_touches_only_that_job():
    stop.request_job(901)
    assert stop.job_requested(901) and not stop.job_requested(902)
    assert not stop.requested(stop.FOX)


def test_clear_job_clears_its_request():
    stop.request_job(901)
    stop.clear_job(901)
    assert not stop.job_requested(901)


def test_the_fox_wide_stop_stops_every_job():
    stop.request(stop.FOX)
    assert stop.job_requested(901) and stop.job_requested(902)


# ---- the tools find their own job ---------------------------------------------

WHOLE = ("What changes for you: x.\nHow to try it:\n1. y\n"
         "What could go wrong: z.\nUndo: w.")


def test_ship_tool_files_the_pr_against_the_given_job(two_building, monkeypatch):
    home, older, newer = two_building
    seen = []
    card = {"id": "c1", "args": {"pr": 1, "url": "u", "tests": {"passed": 2, "failed": 0}}}
    monkeypatch.setattr(brief, "leak", lambda *a, **k: None)
    monkeypatch.setattr(ship, "open_pr", lambda *a, **k: seen.append(k["job_id"]) or card)
    for job in (older, None):
        reg = ship.tools(home, home, job=job)
        list(reg._tools.values())[1].fn(title="t", summary=WHOLE)
    assert seen == [older, newer]


def test_brief_tools_use_the_given_job(two_building, monkeypatch):
    home, older, newer = two_building
    seen = []
    monkeypatch.setattr(brief, "file_report", lambda conn, job_id, f: seen.append(job_id) or
                        {"steps": 1, "minutes": 1})
    for job in (older, None):
        list(brief.tools(home, home, job=job))[1].fn(changed="x")
    assert seen == [older, newer]


def test_brief_tools_refuse_a_job_that_does_not_exist(two_building):
    home, _, _ = two_building
    bind_check = next(iter(brief.tools(home, home, job=999))).fn
    assert bind_check(check=1, test="x") == "Refused: no job is on the bench."


def test_tree_tool_checks_the_model_of_the_given_job(two_building):
    home, older, newer = two_building
    conn = connect(home)
    conn.execute("UPDATE jobs SET model = ? WHERE id = ?", ("sonnet", older))
    conn.commit()
    conn.close()
    assert tree._on_bench(home, older)["id"] == older
    assert tree._on_bench(home)["id"] == newer
    app = SimpleNamespace(settings=SimpleNamespace(provider=plan_route.PROVIDER))
    do = tree.tools(app, home, home, job=older)._tools["build_slices"].fn
    assert f"job {older} runs on" in do(slices=[])


# ---- the number of workers is passed on ---------------------------------------

def test_pool_tool_passes_workers_on(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(pool, "run_parallel", lambda *a, **k: seen.update(k) or [])
    monkeypatch.setattr(pool, "writer", lambda *a: None)
    for n in (5, None):
        kw = {} if n is None else {"workers": n}
        pool.tools(None, tmp_path, tmp_path, **kw)._tools["build_in_parallel"].fn(tasks=[])
        assert seen["workers"] == (n or pool.WORKERS)


def test_tree_tool_passes_workers_on(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(tree, "run_tree", lambda *a, **k: seen.update(k) or {})
    monkeypatch.setattr(tree, "split", lambda s: s)
    monkeypatch.setattr(tree, "worker", lambda *a: None)
    monkeypatch.setattr(tree, "reviewer", lambda *a: None)
    monkeypatch.setattr(tree, "report", lambda out: "ok")
    app = SimpleNamespace(settings=SimpleNamespace(provider=plan_route.PROVIDER))
    tree.tools(app, tmp_path, tmp_path, workers=4)._tools["build_slices"].fn(slices=[])
    assert seen["workers"] == 4
