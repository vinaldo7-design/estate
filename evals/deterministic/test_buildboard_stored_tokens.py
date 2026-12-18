"""The Builds page sends the tokens and clocks the job store holds (decision 0151).

Each slice carries `tokens`, `started_at` and `ended_at`, and the job's cost
carries `stored`. What the store has as NULL is null in the payload.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from estate.db import connect
from estate.ops import buildboard, command
from estate.runtime import jobs

NOW = datetime(2026, 12, 11, 12, 0).astimezone()
STARTED = (NOW - timedelta(minutes=40)).isoformat(timespec="seconds")
ENDED = (NOW - timedelta(minutes=30)).isoformat(timespec="seconds")


def _clock(value: str) -> str:
    return command._local(value).isoformat(timespec="seconds")


def _job(home: Path, tokens: dict | None, slices: tuple[dict, ...] = ()) -> dict:
    """A made-up job with these stored tokens and slices, as the page sends it."""
    conn = connect(home)
    job_id = jobs.create(conn, "Made-up job about a widget", model=jobs.OPUS)
    jobs.set_tokens(conn, job_id, tokens)
    for record in slices:
        jobs.record_slice(conn, job_id, record)
    conn.close()
    return buildboard.payload(home, job_id=job_id, now=NOW)["job"]


def _turn(home: Path, job_id: int) -> None:
    """A made-up Fox turn on the job with one model call."""
    ts = (NOW - timedelta(hours=1)).isoformat(timespec="milliseconds")
    base = {"turn_id": "t_job", "agent": "fox", "ts": ts}
    lines = [{**base, "type": "turn_start", "job": job_id},
             {**base, "type": "llm", "kind": "loop", "model": "made-up-model",
              "usage": {"in": 100, "out": 50}},
             {**base, "type": "turn_end"}]
    path = home / "traces" / "t_job.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in lines), encoding="utf-8")


def test_the_job_payload_carries_stored_tokens_per_slice_and_per_job(tmp_path):
    job = _job(tmp_path, {"in": 9000, "out": 700, "cached": 6000}, (
        {"name": "slice-one", "tokens_in": 5000, "tokens_out": 400, "tokens_cached": 3000,
         "started_at": STARTED, "ended_at": ENDED},
        {"name": "slice-two", "tokens_in": 2000, "tokens_out": 100},
    ))
    one, two = job["slices"]
    assert one["tokens"] == {"in": 5000, "out": 400, "cached": 3000, "used": 2400}
    assert one["started_at"] == _clock(STARTED) and one["ended_at"] == _clock(ENDED)
    assert two["tokens"] == {"in": 2000, "out": 100, "cached": None, "used": 2100}
    assert job["cost"]["stored"] == {"in": 9000, "out": 700, "cached": 6000, "used": 3700}


def test_a_slice_and_a_job_with_nothing_recorded_send_null(tmp_path):
    conn = connect(tmp_path)
    job_id = jobs.create(conn, "Made-up job about a widget", model=jobs.OPUS)
    jobs.record_slice(conn, job_id, {"name": "slice-one"})
    conn.close()
    _turn(tmp_path, job_id)
    job = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]
    (one,) = job["slices"]
    assert one["tokens"] is None
    assert one["started_at"] is None and one["ended_at"] is None
    assert job["cost"]["stored"] is None
    assert job["cost"]["tokens"] == 150


def test_a_job_with_stored_tokens_but_no_trace_turns_still_has_a_cost(tmp_path):
    job = _job(tmp_path, {"in": 800, "out": 90})
    assert job["cost"] == {"tokens": None, "api_usd": None, "partial": False, "rooms": [],
                           "stored": {"in": 800, "out": 90, "cached": None, "used": 890}}


def test_a_job_with_no_stored_tokens_and_no_trace_turns_has_no_cost(tmp_path):
    assert _job(tmp_path, None)["cost"] is None


def test_used_is_null_when_the_tokens_out_were_not_recorded(tmp_path):
    job = _job(tmp_path, {"in": 800})
    assert job["cost"]["stored"] == {"in": 800, "out": None, "cached": None, "used": None}
