"""DETERMINISTIC EVAL: a job row's tokens are filled when Fox's turn ends (decision 0151).

Made-up ledger and trace rows in tmp_path. Fox's turn is a stub. No model, no
network.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from estate.db import connect
from estate.ops import dashboard
from estate.runtime import job_spend, jobs, stop
from evals.deterministic.test_two_lanes import _Result, house  # noqa: F401 -- the fixture


def _write(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def _turn(home: Path, job_id: int) -> None:
    """The trace line that ties turn t_a to the job."""
    day = datetime.now().astimezone().date().isoformat()
    _write(home / "traces" / f"{day}.jsonl",
           [{"type": "turn_start", "turn_id": "t_a", "job": str(job_id), "agent": "fox"}])


def _call(tokens_in, out, **more) -> dict:
    return {"turn_id": "t_a", "kind": "loop", "in": tokens_in, "out": out,
            "agent": "fox", "subagent": "", **more}


def _columns(conn, job_id: int) -> tuple:
    job = jobs.get(conn, job_id)
    return job["tokens_in"], job["tokens_out"], job["tokens_cached"]


@pytest.fixture
def quiet_ship(monkeypatch):
    """Nothing after the turn reaches GitHub, Gordon or the next job."""
    monkeypatch.setattr(dashboard.ship, "after_turn", lambda home, job_id: None)
    monkeypatch.setattr(dashboard.ship, "retrospect", lambda home, job_id: None)
    monkeypatch.setattr(dashboard, "_gordon_gate", lambda home, job_id: None)
    monkeypatch.setattr(dashboard, "_fox_next", lambda: None)


def test_the_job_row_is_filled_from_the_ledger_when_the_job_ends(house, quiet_ship, monkeypatch):  # noqa: F811
    def respond(app, message, **kw):
        _turn(house.home, kw["job"])
        _write(house.home / "usage.jsonl", [_call(20_000, 300, cached=15_000), _call(4_000, 50)])
        return _Result(reply="Built.", tool_calls=[], iterations=2)

    monkeypatch.setattr(dashboard.fox, "respond", respond)
    conn = connect(house.home)
    job = jobs.create(conn, "add a test for the greeting")

    dashboard._fox_turn("add a test for the greeting", lambda kind, ev: None, "dashboard", job)

    assert jobs.get(conn, job)["status"] == jobs.IN_REVIEW
    assert _columns(conn, job) == (24_000, 350, 15_000)


def test_the_job_row_is_filled_when_the_turn_is_stopped(house, quiet_ship, monkeypatch):  # noqa: F811
    def respond(app, message, **kw):
        _turn(house.home, kw["job"])
        _write(house.home / "usage.jsonl", [_call(1_000, 10)])
        raise stop.TurnStopped

    monkeypatch.setattr(dashboard.fox, "respond", respond)
    conn = connect(house.home)
    job = jobs.create(conn, "add a test for the greeting")

    with pytest.raises(stop.TurnStopped):
        dashboard._fox_turn("add a test for the greeting", lambda kind, ev: None, "dashboard", job)

    assert _columns(conn, job) == (1_000, 10, None)


def test_a_turn_that_finds_the_job_taken_leaves_its_row_alone(house, quiet_ship, monkeypatch):  # noqa: F811
    def respond(app, message, **kw):
        raise AssertionError("a taken job is not built again")

    monkeypatch.setattr(dashboard.fox, "respond", respond)
    conn = connect(house.home)
    job = jobs.create(conn, "add a test for the greeting")
    jobs.move(conn, job, jobs.BUILDING, attempts=1)                    # another turn has it
    _turn(house.home, job)
    _write(house.home / "usage.jsonl", [_call(9_000, 90)])             # that turn, part way

    dashboard._fox_turn("add a test for the greeting", lambda kind, ev: None, "dashboard", job)

    assert _columns(conn, job) == (None, None, None)


def test_store_writes_what_the_ledger_gave_and_no_more(tmp_path):
    conn = connect(tmp_path)
    job = jobs.create(conn, "add a test for the greeting")
    _turn(tmp_path, job)
    _write(tmp_path / "usage.jsonl", [_call(2_000, 20)])               # no cached field

    assert job_spend.store(conn, tmp_path, job) == {"in": 2_000, "out": 20, "cached": None, "calls": 1}
    assert _columns(conn, job) == (2_000, 20, None)


def test_an_empty_ledger_leaves_the_three_columns_null(tmp_path):
    conn = connect(tmp_path)
    job = jobs.create(conn, "add a test for the greeting")
    _turn(tmp_path, job)
    (tmp_path / "usage.jsonl").write_text("", encoding="utf-8")

    assert job_spend.store(conn, tmp_path, job) is None
    assert _columns(conn, job) == (None, None, None)


@pytest.mark.parametrize("ledger", [
    b"\xff\xfe not text\n",
    b"not json\n",
    b'{"turn_id": "t_a", "kind": "loop", "in": [1], "out": 2}\n',       # TypeError
    b'{"turn_id": "t_a", "kind": "loop", "in": "lots", "out": 2}\n',    # ValueError
])
def test_a_broken_ledger_does_not_raise_and_leaves_the_row_alone(tmp_path, ledger):
    conn = connect(tmp_path)
    job = jobs.create(conn, "add a test for the greeting")
    jobs.set_tokens(conn, job, {"in": 7, "out": 8, "cached": 9})
    _turn(tmp_path, job)
    (tmp_path / "usage.jsonl").write_bytes(ledger)

    assert job_spend.store(conn, tmp_path, job) is None
    assert _columns(conn, job) == (7, 8, 9)


def test_store_does_not_raise_for_a_job_that_is_not_there(tmp_path):
    conn = connect(tmp_path)
    assert job_spend.store(conn, tmp_path, 404) is None
    assert job_spend.store(conn, tmp_path, None) is None
