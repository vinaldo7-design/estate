"""A job left in merging resolves from the records (2026-12-12: Fox still told
the owner PRs 164 and 165 waited for his ship after 165 was merged by hand and
GitHub refused 164's merge for a conflict)."""
from __future__ import annotations

import json
import subprocess

from estate.db import connect
from estate.runtime import approvals, jobs, ship


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def _house(tmp_path):
    live, home = tmp_path / "live", tmp_path / "home"
    (home / "logs").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(live)], check=True)
    _git(live, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "start")
    _git(live, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m",
         "Merge pull request #165 from a/b\n\nthe log")
    return live, home, _git(live, "rev-parse", "HEAD")


def _merging(conn, pr, card=None):
    job = jobs.create(conn, f"job for {pr}")
    conn.execute("UPDATE jobs SET status = ?, pr = ?, card = ? WHERE id = ?", (jobs.MERGING, pr, card, job))
    conn.commit()
    return job


def test_a_job_merged_by_hand_goes_live_once_the_running_commit_has_it(tmp_path):
    live, home, sha = _house(tmp_path)
    (home / "logs" / "supervisor.jsonl").write_text(json.dumps({"event": "live", "commit": sha}) + "\n")
    conn = connect(home)
    job = _merging(conn, 165)
    ship.settle(home, live)
    row = jobs.get(conn, job)
    assert row["status"] == jobs.LIVE and row["merge_commit"] == sha


def test_a_job_merged_but_not_yet_running_waits_in_restarting(tmp_path):
    live, home, _sha = _house(tmp_path)
    conn = connect(home)
    job = _merging(conn, 165)
    ship.settle(home, live)
    assert jobs.get(conn, job)["status"] == jobs.RESTARTING


def test_a_refused_merge_goes_back_to_review_with_githubs_reason(tmp_path):
    live, home, _ = _house(tmp_path)
    store = approvals.Store(home)
    card = store.queue("merge_pr", {"pr": 164, "head": "x"})
    assert store.claim(card)
    store.finish(card, "approved", result="Error running merge_pr: gh could not merge PR 164: conflicts")
    conn = connect(home)
    job = _merging(conn, 164, card)
    ship.settle(home, live)
    row = jobs.get(conn, job)
    assert row["status"] == jobs.IN_REVIEW and "the merge failed" in row["reason"]
    assert jobs.MERGING in jobs.ROUTE and jobs.IN_REVIEW in jobs.ROUTE[jobs.MERGING]
