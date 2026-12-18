"""DETERMINISTIC EVAL: Fox's spend and the scope check (2026-12-11).

Gordon's first inspection read Fox at about 470M tokens a day. Two things
inflated it: the plan route once wrote a model call once per content block
(fixed in plan_route.Trace; old rows stay in the ledger), and every cache
read of a long build's context counted as new input. And jobs whose PR was
merged on GitHub had no merge commit, so Gordon could not tell whether they
stayed in scope. Gordon's lint also failed under launchd, which has no uvx
on its PATH.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from estate.db import connect
from estate.loop import plan_route
from estate.runtime import jobs, ship
from estate.runtime.gordon import estate, profile

NOW = datetime(2026, 12, 11, 4, 0, tzinfo=UTC)


def _row(ts, turn, tin, tout, agent="fox", **extra):
    return json.dumps({"ts": ts, "turn_id": turn, "in": tin, "out": tout, "agent": agent, **extra})


def test_the_plan_route_records_the_cache_reads_apart():
    usage = plan_route._usage({"input_tokens": 10, "cache_read_input_tokens": 300_000,
                               "cache_creation_input_tokens": 2_000, "output_tokens": 50})
    assert usage == {"in": 302_010, "out": 50, "cached": 300_000}


def test_gordon_counts_new_tokens_once(tmp_path):
    lines = [
        # one call written three times by the old block bug: counts once
        _row("2026-12-11T01:00:00+00:00", "t1", 354_663, 8),
        _row("2026-12-11T01:00:01+00:00", "t1", 354_663, 8),
        _row("2026-12-11T01:00:02+00:00", "t1", 354_663, 8),
        # a new row with its cache reads recorded: only the new part counts
        _row("2026-12-11T02:00:00+00:00", "t2", 300_000, 100, cached=290_000),
        # the same figures in another turn are another call
        _row("2026-12-11T03:00:00+00:00", "t3", 354_663, 8),
    ]
    (tmp_path / "usage.jsonl").write_text("\n".join(lines) + "\n")
    today, _ = estate.usage_by_agent(tmp_path, NOW)
    assert today == {"fox": 354_671 + 10_100 + 354_671}


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          check=True, env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x.invalid",
                                           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x.invalid",
                                           "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"}).stdout.strip()


def test_a_job_merged_on_github_gets_its_merge_commit(tmp_path):
    live, home = tmp_path / "live", tmp_path / "home"
    home.mkdir()
    subprocess.run(["git", "init", "-q", str(live)], check=True)
    _git(live, "commit", "-q", "--allow-empty", "-m", "start")
    _git(live, "commit", "-q", "--allow-empty", "-m", "Merge pull request #31 from a/b\n\nthe job")
    sha = _git(live, "rev-parse", "HEAD")
    conn = connect(home)
    merged, unmerged, shipped = (jobs.create(conn, b) for b in ("one", "two", "three"))
    for job, pr in ((merged, 31), (unmerged, 99), (shipped, 31)):
        conn.execute("UPDATE jobs SET status = ?, pr = ? WHERE id = ?", (jobs.LIVE, pr, job))
    conn.execute("UPDATE jobs SET merge_commit = 'abc1234' WHERE id = ?", (shipped,))
    conn.commit()
    assert ship.settle(home, live) == []        # no supervisor log: nothing settles
    assert jobs.get(conn, merged)["merge_commit"] == sha
    assert jobs.get(conn, unmerged)["merge_commit"] == ""       # no such merge: left alone
    assert jobs.get(conn, shipped)["merge_commit"] == "abc1234"  # never overwritten


def test_gordons_lint_finds_ruff_beside_its_python(monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin:/bin")       # launchd's short PATH
    head = profile.estate_command("lint")[0]
    beside = Path(sys.executable).parent / "ruff"
    assert head == (str(beside) if beside.is_file() else "uvx")
