"""DETERMINISTIC EVAL: what one of Fox's builds cost in tokens (decision 0126).

Put together from the trace and the ledger as they are written today. No
model, no network.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from estate.runtime import job_spend
from estate.tools import fox_desk

JOB = {"id": 9, "created_at": "2026-12-10T17:16:00+00:00", "updated_at": "2026-12-10T19:00:00+00:00",
       "status": "live", "report": "", "reply": "Built it."}


def _write(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def _fill(home: Path) -> None:
    day = home / "traces" / (job_spend._days(JOB)[0] + ".jsonl")
    _write(day, [
        {"type": "turn_start", "turn_id": "t_a", "job": "9", "agent": "fox"},
        {"type": "turn_start", "turn_id": "t_other", "job": "8", "agent": "fox"},
        {"type": "turn_start", "turn_id": "t_chat", "agent": "alfred"},
        # a tree worker's call, written once per block before 2026-12-11: one call
        {"type": "llm", "worker": "page", "job": "9", "usage": {"in": 11_000, "out": 3}},
        {"type": "llm", "worker": "page", "job": "9", "usage": {"in": 11_000, "out": 170}},
        {"type": "llm", "worker": "page", "job": "9", "usage": {"in": 12_500, "out": 40}},
        {"type": "llm", "worker": "elsewhere", "job": "8", "usage": {"in": 99_000, "out": 9}},
    ])
    _write(home / "usage.jsonl", [
        {"turn_id": "t_a", "kind": "loop", "in": 20_000, "out": 5, "agent": "fox", "subagent": ""},
        {"turn_id": "t_a", "kind": "loop", "in": 20_000, "out": 300, "agent": "fox", "subagent": ""},
        {"turn_id": "t_a", "kind": "loop", "in": 26_000, "out": 100, "agent": "fox", "subagent": ""},
        {"turn_id": "t_a", "kind": "subagent", "in": 60_000, "out": 50, "agent": "fox", "subagent": "explorer"},
        {"turn_id": "t_a", "kind": "compact", "in": 101_000, "out": 0, "agent": "fox", "subagent": ""},
        {"turn_id": "t_other", "kind": "loop", "in": 500_000, "out": 1, "agent": "fox", "subagent": ""},
        {"turn_id": "t_chat", "kind": "loop", "in": 9_000, "out": 20, "agent": "alfred", "subagent": ""},
        {"turn_id": "t_a", "kind": "gate", "in": 800, "out": 10},
        "not json",
    ])


def test_a_jobs_tokens_are_its_own_turns_subagents_summaries_and_workers(tmp_path):
    _fill(tmp_path)
    spend = job_spend.of(tmp_path, JOB)
    assert spend["parts"] == {
        "fox": {"in": 46_000, "out": 400, "calls": 2},              # the split call counted once
        "subagents": {"in": 60_000, "out": 50, "calls": 1},
        "workers": {"in": 23_500, "out": 210, "calls": 2},
        "summaries": {"in": 101_000, "out": 0, "calls": 1},
    }
    assert (spend["in"], spend["out"], spend["calls"]) == (230_500, 660, 6)
    assert job_spend.line(spend) == (
        "Tokens: 230,500 read and 660 written over 6 model calls "
        "(Fox 46,000, his subagents 60,000, tree workers 23,500, summaries 101,000)")


def test_a_job_the_trace_knows_nothing_of_costs_nothing_and_says_nothing(tmp_path):
    spend = job_spend.of(tmp_path, JOB)
    assert spend["calls"] == 0 and job_spend.line(spend) == ""
    assert job_spend.of(tmp_path, {"id": 1})["calls"] == 0          # no dates: no files read
    assert job_spend._short(11_300_000) == "11.3 million"


def test_alfred_reads_the_cost_under_fox_report_and_the_report_is_as_filed(tmp_path):
    from estate.runtime import brief

    _fill(tmp_path)
    said = fox_desk._report(tmp_path, JOB)
    assert said.startswith(brief.report_text(JOB))
    assert said.endswith("tree workers 23,500, summaries 101,000)")
    # nothing in the trace: the report alone, unchanged
    assert fox_desk._report(tmp_path / "empty", JOB) == brief.report_text(JOB)


def test_spend_says_today_by_agent_and_the_newest_builds_with_no_model(tmp_path, monkeypatch):
    from contextlib import closing
    from datetime import datetime
    from types import SimpleNamespace

    from estate.db import connect
    from estate.ops import dashboard
    from estate.runtime import jobs

    now = datetime(2026, 12, 11, 9, 0).astimezone()
    stamp = now.isoformat()
    _write(tmp_path / "usage.jsonl", [
        {"ts": stamp, "turn_id": "t1", "kind": "loop", "in": 9_000, "out": 20, "agent": "alfred"},
        {"ts": stamp, "turn_id": "t2", "kind": "loop", "in": 1_200_000, "out": 5, "agent": "fox"},
        {"ts": stamp, "turn_id": "t2", "kind": "loop", "in": 1_200_000, "out": 900, "agent": "fox"},   # one call
        {"ts": stamp, "turn_id": "t3", "kind": "loop", "in": 13_000, "out": 300, "agent": "oracle"},
        {"ts": "2026-12-09T09:00:00+00:00", "turn_id": "t0", "kind": "loop", "in": 77_000, "out": 1, "agent": "fox"},
        {"ts": stamp, "turn_id": "t4", "kind": "gate", "in": 800, "out": 10},                         # no agent: Alfred's
    ])
    spent = job_spend.today(tmp_path, now)
    assert spent["agents"]["fox"] == {"in": 1_200_000, "out": 900, "calls": 1}
    assert spent["agents"]["alfred"] == {"in": 9_800, "out": 30, "calls": 2}
    assert (spent["in"], spent["calls"]) == (1_222_800, 4)

    with closing(connect(tmp_path)) as conn, conn:
        jobs.ensure(conn)
        job = jobs.create(conn, "Add a page")
        conn.execute("UPDATE jobs SET created_at = ?, updated_at = ? WHERE id = ?",
                     (now.astimezone(jobs.UTC).isoformat(), now.astimezone(jobs.UTC).isoformat(), job))
    _write(tmp_path / "traces" / f"{now:%Y-%m-%d}.jsonl", [
        {"type": "turn_start", "turn_id": "t2", "job": str(job), "agent": "fox"},
        {"type": "llm", "worker": "page", "job": str(job), "usage": {"in": 400_000, "out": 50}},
    ])
    said = job_spend.reply(tmp_path, now)
    assert said.startswith("Today: 1.2 million tokens read and 1,230 written, over 4 model calls.")
    assert "- Fox: 1.2 million read, 900 written, 1 calls" in said
    assert f"- Job {job} (queued): 1.6 million read, 400,000 of it by tree workers" in said
    assert job_spend.reply(tmp_path / "empty", now).startswith("No tokens spent yet today.")

    monkeypatch.setattr("estate.config.load_settings", lambda: SimpleNamespace(home=tmp_path))
    monkeypatch.setattr(dashboard, "browser_agent", SimpleNamespace(
        current=lambda: pytest.fail("a typed /spend reached the model")))
    sent = []
    dashboard._run_command(("spend", ""), lambda kind, data: sent.append((kind, data)))
    assert sent[0][0] == "done" and sent[0][1]["iterations"] == 0 and sent[0][1]["reply"].startswith(("Today:", "No tokens"))


def test_workers_side_by_side_are_each_counted_once_per_call(tmp_path):
    """Two workers' lines interleave in the trace; each worker's repeated
    line is still one call."""
    day = tmp_path / "traces" / (job_spend._days(JOB)[0] + ".jsonl")
    _write(day, [
        {"type": "llm", "worker": "a", "job": "9", "usage": {"in": 10_000, "out": 3}},
        {"type": "llm", "worker": "b", "job": "9", "usage": {"in": 20_000, "out": 4}},
        {"type": "llm", "worker": "a", "job": "9", "usage": {"in": 10_000, "out": 90}},
        {"type": "llm", "worker": "b", "job": "9", "usage": {"in": 20_000, "out": 70}},
        {"type": "llm", "worker": "a", "job": "9", "usage": {"in": 15_000, "out": 10}},
    ])
    assert job_spend.of(tmp_path, JOB)["parts"]["workers"] == {"in": 45_000, "out": 170, "calls": 3}
