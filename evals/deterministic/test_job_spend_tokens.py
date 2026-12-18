"""DETERMINISTIC EVAL: one slice's and one job's tokens for the job store (decision 0151).

Made-up ledger and trace rows in tmp_path. No model, no network.
"""

from __future__ import annotations

import json
from pathlib import Path

from estate.runtime import job_spend, pool

START, END = "2026-12-11T10:00:00+00:00", "2026-12-11T10:30:00+00:00"
JOB = {"id": 9, "created_at": "2026-12-10T17:16:00+00:00", "updated_at": "2026-12-10T19:00:00+00:00"}


def _write(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for r in rows:
            f.write((json.dumps(r) if isinstance(r, dict) else r) + "\n")


def _row(subagent: str, ts: str, tokens_in: int, out: int, **more) -> dict:
    return {"ts": ts, "model": "m", "kind": "subagent", "turn_id": "", "agent": "fox",
            "subagent": subagent, "in": tokens_in, "out": out, **more}


def test_a_slice_tokens_are_its_worker_and_reviewer_rows_in_its_window(tmp_path):
    _write(tmp_path / "usage.jsonl", [
        _row("writer:page", "2026-12-11T10:01:00+00:00", 1_000, 10),
        # the same instant written in another zone, still inside the window
        _row("writer:page", "2026-12-11T11:05:00+01:00", 2_000, 20),
        _row("writer:page-review", "2026-12-11T10:20:00", 500, 5),           # naive: UTC
        _row("writer:page", "2026-12-11T10:31:00+00:00", 90_000, 9),        # after the end
        _row("writer:page", "2026-12-11T09:59:59+00:00", 80_000, 8),        # before the start
        _row("writer:other", "2026-12-11T10:10:00+00:00", 70_000, 7),       # another slice
        _row("writer:pages", "2026-12-11T10:10:00+00:00", 60_000, 6),       # a name that only starts alike
        "not json",
    ])
    got = job_spend.slice_tokens(tmp_path, "page", START, END)
    assert got == {"in": 3_500, "out": 35, "cached": None, "calls": 3}
    # the bounds are inclusive
    assert job_spend.slice_tokens(tmp_path, "page", "2026-12-11T10:31:00+00:00", END) is None
    assert job_spend.slice_tokens(tmp_path, "page", START, "2026-12-11T10:01:00+00:00")["calls"] == 1


def test_a_slice_cached_is_a_sum_when_some_rows_carry_it_and_a_repeat_counts_once(tmp_path):
    _write(tmp_path / "usage.jsonl", [
        _row("writer:page", "2026-12-11T10:01:00+00:00", 1_000, 3, cached=800),
        _row("writer:page", "2026-12-11T10:01:01+00:00", 1_000, 40, cached=800),   # one call, per block
        _row("writer:page", "2026-12-11T10:02:00+00:00", 1_500, 7),                 # no cached field
        _row("writer:page-review", "2026-12-11T10:03:00+00:00", 600, 2, cached=100),
    ])
    got = job_spend.slice_tokens(tmp_path, "page", START, END)
    assert got == {"in": 3_100, "out": 49, "cached": 900, "calls": 3}
    assert job_spend.used(got) == 3_100 - 900 + 49


def test_a_slice_with_nothing_recorded_or_unreadable_times_is_none(tmp_path):
    assert job_spend.slice_tokens(tmp_path, "page", START, END) is None              # no ledger
    _write(tmp_path / "usage.jsonl", [_row("writer:other", "2026-12-11T10:01:00+00:00", 1, 1)])
    assert job_spend.slice_tokens(tmp_path, "page", START, END) is None              # no row of it
    _write(tmp_path / "usage.jsonl", [_row("writer:page", "2026-12-11T10:01:00+00:00", 1, 1)])
    assert job_spend.slice_tokens(tmp_path, "page", "not a time", END) is None
    assert job_spend.slice_tokens(tmp_path, "page", START, None) is None
    assert job_spend.slice_tokens(tmp_path, "page", START, END)["calls"] == 1


def test_a_jobs_tokens_carry_cached_and_count_no_call_twice(tmp_path):
    assert job_spend.job_tokens(tmp_path, JOB) is None                               # no trace
    day = tmp_path / "traces" / (job_spend._days(JOB)[0] + ".jsonl")
    _write(day, [
        {"type": "turn_start", "turn_id": "t_a", "job": "9", "agent": "fox"},
        {"type": "llm", "worker": "page", "job": "9", "usage": {"in": 10_000, "out": 3, "cached": 9_000}},
        {"type": "llm", "worker": "page", "job": "9", "usage": {"in": 10_000, "out": 50, "cached": 9_000}},
    ])
    _write(tmp_path / "usage.jsonl", [
        {"turn_id": "t_a", "kind": "loop", "in": 20_000, "out": 5, "agent": "fox", "subagent": ""},
        {"turn_id": "t_a", "kind": "loop", "in": 20_000, "out": 300, "agent": "fox", "subagent": "",
         "cached": 15_000},
        {"turn_id": "t_a", "kind": "compact", "in": 4_000, "out": 0, "agent": "fox", "subagent": ""},
        # the worker's own ledger row: no turn id, so not counted again here
        _row("writer:page", "2026-12-10T18:00:00+00:00", 10_000, 50, cached=9_000),
    ])
    got = job_spend.job_tokens(tmp_path, JOB)
    assert got == {"in": 34_000, "out": 350, "cached": 24_000, "calls": 3}
    spend = job_spend.of(tmp_path, JOB)
    assert spend["parts"]["workers"] == {"in": 10_000, "out": 50, "calls": 1, "cached": 9_000}
    assert spend["parts"]["summaries"] == {"in": 4_000, "out": 0, "calls": 1}


def test_used_is_in_less_cached_plus_out():
    assert job_spend.used({"in": 1_000, "out": 50, "cached": 600, "calls": 1}) == 450
    assert job_spend.used({"in": 1_000, "out": 50, "cached": None, "calls": 1}) == 1_050
    assert job_spend.used(None) is None


def test_the_workers_ledger_row_carries_cached_only_above_zero(tmp_path):
    pool._usage_row(tmp_path, "claude", "m", "page", {"in": 1_000, "out": 9, "cached": 700})
    pool._usage_row(tmp_path, "claude", "m", "page", {"in": 1_000, "out": 9, "cached": 0})
    pool._usage_row(tmp_path, "claude", "m", "page", {"in": 1_000, "out": 9})
    rows = [json.loads(x) for x in (tmp_path / "usage.jsonl").read_text().splitlines()]
    assert rows[0]["cached"] == 700 and rows[0]["subagent"] == "writer:page"
    assert "cached" not in rows[1] and "cached" not in rows[2]
