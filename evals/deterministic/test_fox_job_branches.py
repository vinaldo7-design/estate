"""Decision 0144: each Fox job builds and ships on its own branch, so queued
jobs no longer stack into one pull request. Offline: a bare repository
stands in for GitHub."""
from __future__ import annotations

import pytest

from estate.runtime import ship
from evals.deterministic.test_ship import TESTS, sh, world  # noqa: F401 -- the fixture


def _commit(w, line):
    (w.work / "app.py").write_text((w.work / "app.py").read_text() + line + "\n")
    sh("git", "-C", str(w.work), "commit", "-q", "-am", line)


class Host:
    """Records which branch each PR was opened from."""

    def __init__(self):
        self.opened = []

    def open(self, repo, title, body_file):
        self.opened.append(ship.branch(repo))
        return {"number": len(self.opened), "url": f"local://pr/{len(self.opened)}", "head": ""}


def test_a_job_moves_the_copy_onto_its_own_branch(world):  # noqa: F811
    assert ship.start_job(world.work, 17) == "claude/project-thread-yhmc9f-job-17"
    assert ship.branch(world.work) == ship.job_branch(17)


def test_two_jobs_open_two_prs_from_two_branches(world, tmp_path):  # noqa: F811
    host = Host()
    for job in (17, 18):
        ship.start_job(world.work, job)
        _commit(world, f"print('job {job}')")
        assert ship.push(world.work) == f"Pushed {ship.head(world.work)[:7]} to {ship.job_branch(job)}."
        ship.open_pr(world.work, world.home, f"Job {job}", "s", host=host,
                     tests=lambda repo: TESTS, job_id=job)
    assert host.opened == [ship.job_branch(17), ship.job_branch(18)]
    # the later job carries the earlier one's commit, so it builds on it
    log = sh("git", "-C", str(world.bare), "log", "--format=%s", ship.job_branch(18))
    assert "print('job 17')" in log


def test_uncommitted_work_is_never_moved(world):  # noqa: F811
    (world.work / "app.py").write_text("half done\n")
    assert ship.start_job(world.work, 19) == ship.BRANCH
    assert ship.branch(world.work) == ship.BRANCH


def test_only_his_branches_push(world):  # noqa: F811
    for name in ("claude/project-thread-yhmc9f-job-x", "claude/project-thread-u075po", "main",
                 "claude/project-thread-yhmc9f-job-1-evil"):
        assert not ship.pushable(name)
    assert ship.pushable(ship.BRANCH) and ship.pushable(ship.job_branch(3))
    sh("git", "-C", str(world.work), "checkout", "-q", "-b", "main")
    with pytest.raises(ship.Refused, match="pushes only"):
        ship.push(world.work)
    assert ship.start_job(world.work, 20) == "main"   # never moves a copy off a branch not his
