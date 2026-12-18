"""The ship path (decision 0076), offline: a local bare repository stands in
for GitHub, and the supervisor runs with a fake child and a fake smoke check.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

from estate.db import connect
from estate.runtime import approvals, jobs, ship

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("supervisor_for_ship", ROOT / "scripts" / "supervisor.py")
supervisor = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = supervisor   # its dataclasses look themselves up there
_spec.loader.exec_module(supervisor)

ENV = {**os.environ, "GIT_AUTHOR_NAME": "Fox", "GIT_AUTHOR_EMAIL": "fox@example.invalid",
       "GIT_COMMITTER_NAME": "Fox", "GIT_COMMITTER_EMAIL": "fox@example.invalid"}


def sh(*argv, cwd=None) -> str:
    return subprocess.run(argv, cwd=cwd, env=ENV, capture_output=True, text=True,
                          check=True).stdout.strip()


class BareHost:
    """GitHub, played by a bare repository: one PR from BRANCH into BASE."""

    def __init__(self, bare: Path, scratch: Path):
        self.bare, self.scratch, self.merged = bare, scratch, []

    def open(self, repo, title, body_file):
        self.body = Path(body_file).read_text(encoding="utf-8")
        return {"number": 1, "url": "local://pr/1", "head": self.head(repo, 1)}

    def head(self, repo, number):
        return sh("git", "-C", str(self.bare), "rev-parse", f"refs/heads/{ship.BRANCH}")

    def merge(self, repo, number):
        m = self.scratch / f"merge-{len(self.merged)}"
        sh("git", "clone", "-q", "-b", ship.BASE, str(self.bare), str(m))
        sh("git", "-C", str(m), "merge", "--no-ff", "-q", "-m", f"Merge PR {number}",
           f"origin/{ship.BRANCH}")
        sh("git", "-C", str(m), "push", "-q", "origin", ship.BASE)
        self.merged.append(number)
        return sh("git", "-C", str(m), "rev-parse", "HEAD")


@pytest.fixture
def world(tmp_path):
    bare, seed = tmp_path / "origin.git", tmp_path / "seed"
    sh("git", "init", "-q", "--bare", str(bare))
    sh("git", "init", "-q", "-b", ship.BASE, str(seed))
    (seed / "app.py").write_text("print('hello')\n")
    sh("git", "-C", str(seed), "add", ".")
    sh("git", "-C", str(seed), "commit", "-q", "-m", "start")
    sh("git", "-C", str(seed), "remote", "add", "origin", str(bare))
    sh("git", "-C", str(seed), "push", "-q", "origin", f"{ship.BASE}:{ship.BASE}",
       f"{ship.BASE}:{ship.BRANCH}")
    work, live = tmp_path / "workshop", tmp_path / "live"
    sh("git", "clone", "-q", "-b", ship.BRANCH, str(bare), str(work))
    sh("git", "clone", "-q", "-b", ship.BASE, str(bare), str(live))
    home = tmp_path / "home"
    home.mkdir()
    return type("World", (), {"bare": bare, "work": work, "live": live, "home": home,
                              "host": BareHost(bare, tmp_path), "start": sh(
                                  "git", "-C", str(live), "rev-parse", "HEAD")})


TESTS = {"passed": 12, "failed": 0, "skipped": 1}


def _fox_builds(w, brief="Add a farewell"):
    conn = connect(w.home)
    job = jobs.create(conn, brief)
    jobs.move(conn, job, jobs.BUILDING)
    (w.work / "app.py").write_text("print('hello')\nprint('goodbye')\n")
    sh("git", "-C", str(w.work), "commit", "-q", "-am", brief)
    return conn, job


def _ship(w, job):
    ship.push(w.work)
    card = ship.open_pr(w.work, w.home, "Add a farewell", "app.py says goodbye.",
                        host=w.host, tests=lambda repo: TESTS, job_id=job)
    return card


def _approve(w, card_id):
    return approvals.decide(w.home, card_id, "approve",
                            ship.runner(w.home, card_id, live=w.live, host=w.host,
                                        fallback=lambda *a: "not a merge"))


class FakeChild:
    def __init__(self):
        self.starts = 0

    def start(self):
        self.starts += 1

    def stop(self, grace=20.0):
        pass

    def running(self):
        return True


# ---- the tools' limits --------------------------------------------------------

def test_a_push_from_any_other_branch_is_refused(world):
    sh("git", "-C", str(world.work), "checkout", "-q", "-b", "main")
    with pytest.raises(ship.Refused, match="pushes only"):
        ship.push(world.work)
    assert sh("git", "-C", str(world.bare), "branch", "--list", "main") == ""


def test_a_pr_needs_the_commit_pushed_first(world):
    _fox_builds(world)
    with pytest.raises(ship.Refused, match="push first"):
        ship.open_pr(world.work, world.home, "Add a farewell", "s", host=world.host,
                     tests=lambda repo: TESTS)


def test_the_pr_body_ends_with_the_attribution_lines(world):
    _conn, job = _fox_builds(world)
    card = _ship(world, job)
    assert world.host.body.rstrip().endswith(ship.ATTRIBUTION.rstrip())   # decision 0273: block first
    assert card["args"]["review"] == "pending" and card["args"]["tests"] == TESTS
    assert card["status"] == approvals.CHECKING      # decision 0247: Gordon checks before the owner sees it


def test_no_merge_without_an_approval_id(world):
    _, job = _fox_builds(world)
    card = _ship(world, job)
    ship.review(world.home, card["id"], "approve")
    with pytest.raises(ship.Refused, match="no approval id"):
        ship.merge(world.home, None, live=world.live, host=world.host)
    with pytest.raises(ship.Refused, match="not a merge card being approved"):
        ship.merge(world.home, card["id"], live=world.live, host=world.host)   # still pending
    assert world.host.merged == []


def test_a_card_gordon_is_checking_is_not_the_owners_yet(world):
    _conn, job = _fox_builds(world)
    card = _ship(world, job)
    store = approvals.Store(world.home)
    assert store.pending() == 0 and not store.claim(card["id"])
    assert ship.release(world.home, card["id"]) and store.get(card["id"])["status"] == approvals.PENDING
    assert not ship.release(world.home, card["id"])          # once only


def test_a_merge_is_never_approved_by_a_rule(tmp_path):
    store = approvals.Store(tmp_path)
    for tool in ("merge_pr", "merge_*"):
        with pytest.raises(approvals.Refused, match="never approved by a rule"):
            store.add_rule(tool, "", "allow")
    store.add_rule("merge_pr", "", "deny")   # refusing is always allowed


def test_a_pr_that_moved_after_review_is_not_merged(world):
    _conn, job = _fox_builds(world)
    card = _ship(world, job)
    ship.review(world.home, card["id"], "approve")
    ship.release(world.home, card["id"])
    (world.work / "app.py").write_text("print('changed after review')\n")
    sh("git", "-C", str(world.work), "commit", "-q", "-am", "late change")
    ship.push(world.work)
    row = _approve(world, card["id"])
    assert "moved since Gordon checked it" in row["result"] and world.host.merged == []


@pytest.mark.parametrize("text, is_mr", [("mr", True), ("MR", True), ("m&r", True), ("M & R.", True),
                                         ("mrs", False), ("mr smith", False), ("m and r", False),
                                         ("ship", True), ("Ship.", True), ("ship 34", True), ("ship PR 34", True),
                                         ("ship #34", True), ("ship it now", False), ("shipped", False)])
def test_mr_and_m_and_r_are_the_same_word(text, is_mr):
    assert bool(ship.MR.match(text)) is is_mr


# ---- end to end ---------------------------------------------------------------

def test_brief_to_live(world):
    conn, job = _fox_builds(world)
    card = _ship(world, job)
    jobs.move(conn, job, jobs.IN_REVIEW)                 # Fox's turn ended
    ship.review(world.home, card["id"], "approve", "Reads right; tests cover it.")
    ship.release(world.home, card["id"])                  # Gordon passed it: the owner's now
    assert jobs.get(conn, job)["status"] == jobs.AWAITING_MR
    row = _approve(world, card["id"])                     # Mr Nair's mr
    assert row["status"] == "approved" and row["result"].startswith("Merged PR 1")
    assert "goodbye" in (world.live / "app.py").read_text()
    request = world.home / "run" / "restart-request"
    assert request.exists() and jobs.get(conn, job)["status"] == jobs.RESTARTING
    # a call is on: the restart is held
    flag = world.home / "run" / "busy" / f"call-{os.getpid()}"
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text(str(os.getpid()))
    sup = supervisor.Supervisor(world.home, FakeChild(), supervisor.Git(world.live),
                                smoke=lambda: (True, "200"))
    (world.home / "run" / "last-good").write_text(world.start + "\n")
    assert sup.tick() == "holding" and request.exists()
    flag.unlink()
    assert sup.tick() == "restarted"
    assert ship.settle(world.home, world.live) == [(job, jobs.LIVE)]
    assert jobs.get(conn, job)["status"] == jobs.LIVE


def test_a_failed_smoke_check_rolls_back_and_fails_the_job(world):
    conn, job = _fox_builds(world)
    card = _ship(world, job)
    jobs.move(conn, job, jobs.IN_REVIEW)
    ship.review(world.home, card["id"], "approve")
    ship.release(world.home, card["id"])
    _approve(world, card["id"])
    merged = sh("git", "-C", str(world.live), "rev-parse", "HEAD")
    (world.home / "run" / "last-good").write_text(world.start + "\n")
    checks = iter([(False, "HTTP 500"), (True, "200")])
    sup = supervisor.Supervisor(world.home, FakeChild(), supervisor.Git(world.live),
                                smoke=lambda: next(checks))
    assert sup.tick() == "rolled back"
    assert sh("git", "-C", str(world.live), "rev-parse", "HEAD") == world.start != merged
    assert ship.settle(world.home, world.live) == [(job, jobs.FAILED)]
    failed = jobs.get(conn, job)
    assert failed["status"] == jobs.FAILED and "rolled back" in failed["reason"]
