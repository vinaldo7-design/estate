"""DETERMINISTIC EVAL: Gordon checks first, with his own runs, and the loop back to Fox (decision 0247).

The order: Fox's PR waits as a "checking" card; Gordon runs the suite at the
head and (when something fails) at the trunk, reads GitHub CI, judges each
Done means line, and has a second look confirm every line he failed. Only
verified problems send the job back to Fox; the rest are notes on the
owner's card. A round that fixes nothing, or the last of MAX_FIXES, hands
the PR to the owner marked stuck. Every step is logged for the live view.
Offline: the runs and the judge are fakes.
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import UTC, datetime, timedelta

import pytest

from estate.db import connect
from estate.runtime import agent_skills, approvals, check_run, jobs, ship
from estate.runtime import brief as briefs
from estate.runtime import review_gate as gate

ENV = {**os.environ, "GIT_AUTHOR_NAME": "Fox", "GIT_AUTHOR_EMAIL": "fox@example.invalid",
       "GIT_COMMITTER_NAME": "Fox", "GIT_COMMITTER_EMAIL": "fox@example.invalid"}
BRIEF = briefs.Brief(goal="Say goodbye.", words=("say goodbye",), message_ids=("chat:1",),
                     done_means=("app.py says goodbye.",), out_of_scope="Nothing else.",
                     pointers=("app.py",), size="small")
CLEAN = {"passed": 10, "failed": 0, "skipped": 0, "failures": [], "seconds": 1}


def sh(*argv):
    return subprocess.run(argv, env=ENV, capture_output=True, text=True, check=True).stdout.strip()


class Runs:
    def __init__(self, suite=CLEAN, trunk=frozenset(), ci=()):
        self.s, self.t, self.c, self.trunk_runs = suite, set(trunk), list(ci), 0

    def suite(self, repo, head):
        return self.s

    def trunk(self, repo):
        self.trunk_runs += 1
        return self.t

    def ci(self, repo, pr):
        return self.c


class Judge:
    """Answers each call in turn from `verdicts` (the last one repeats)."""

    def __init__(self, *verdicts):
        self.verdicts, self.seen = list(verdicts), []

    def __call__(self, system, message):
        self.seen.append(system + message)
        v = self.verdicts[min(len(self.seen), len(self.verdicts)) - 1]
        return json.dumps({"lines": [{"n": 1, "verdict": v, "reason": f"stub {v}"}]})


@pytest.fixture
def card(tmp_path):
    repo, home = tmp_path / "workshop", tmp_path / "home"
    home.mkdir()
    sh("git", "init", "-q", "-b", ship.BRANCH, str(repo))
    (repo / "app.py").write_text("print('hello')\n")
    sh("git", "-C", str(repo), "add", ".")
    sh("git", "-C", str(repo), "commit", "-q", "-m", "start")
    sh("git", "-C", str(repo), "update-ref", f"refs/remotes/{ship.REMOTE}/{ship.BASE}", "HEAD")
    (repo / "app.py").write_text("print('hello')\nprint('goodbye')\n")
    sh("git", "-C", str(repo), "commit", "-q", "-am", "Say goodbye")
    head = sh("git", "-C", str(repo), "rev-parse", "HEAD")

    def make(rounds=0, reply=""):
        conn = connect(home)
        job = jobs.create(conn, "Say goodbye")
        rid = approvals.Store(home).queue(ship.MERGE_TOOL, {"pr": 7, "url": "local://7", "head": head,
                                          "title": "Say goodbye", "tests": {}, "review": "pending",
                                          "notes": "", "job": job}, said="Merge PR 7",
                                          status=approvals.CHECKING)
        jobs.update(conn, job, pr=7, card=rid, rounds=rounds, reply=reply, contract=BRIEF.to_json())
        conn.execute("UPDATE jobs SET status = ? WHERE id = ?", (jobs.IN_REVIEW, job))
        conn.commit()
        conn.close()
        return job, rid

    def check(job, judge, runs):
        return gate.review_card(home, job, repo, judge=judge, runner=runs,
                                post=lambda *a: True)

    def job_row(job):
        conn = connect(home)
        try:
            return jobs.get(conn, job)
        finally:
            conn.close()
    return type("Card", (), {"repo": repo, "home": home, "head": head, "make": staticmethod(make),
                             "check": staticmethod(check), "job": staticmethod(job_row)})


# ---- his own runs ----------------------------------------------------------------

def test_the_suite_output_is_read_for_counts_and_each_failing_test():
    out = ("..F.s\nFAILED evals/deterministic/test_a.py::test_one - assert 0\n"
           "ERROR evals/deterministic/test_b.py::test_two\n"
           "2 failed, 3 passed, 1 skipped, 1 error in 2.0s\n")
    found = check_run.parse_suite(out)
    assert (found["passed"], found["failed"], found["skipped"]) == (3, 3, 1)
    assert found["failures"] == ["evals/deterministic/test_a.py::test_one",
                                 "evals/deterministic/test_b.py::test_two"]


def test_ci_is_waited_for_until_no_check_is_pending_and_his_own_status_is_left_out(monkeypatch):
    answers = iter([
        json.dumps([{"name": "skills-and-evals", "bucket": "pending"}]),
        json.dumps([{"name": "skills-and-evals", "bucket": "pass"},
                    {"name": "gordon/review", "bucket": "fail"}])])
    monkeypatch.setattr(check_run, "_run", lambda *a, **k: (0, next(answers)))
    slept = []
    rows = check_run.ci(".", 7, wait=60, every=1, sleep=slept.append)
    assert rows == [{"name": "skills-and-evals", "bucket": "pass"}] and slept == [1]


def test_a_test_failing_only_on_the_pr_is_a_problem_and_one_failing_on_the_trunk_a_note():
    runs = {"suite": {**CLEAN, "failed": 2, "failures": ["t::new", "t::old"]}, "trunk": {"t::old"}, "ci": []}
    problems, notes = gate.decide({"lines": {}}, "", (), runs)
    assert problems == ["This test fails on the PR but passes on the trunk: t::new"]
    assert any("Already failing on the trunk" in n and "t::old" in n for n in notes)


def test_a_ci_check_red_on_the_trunk_too_is_a_note():
    runs = {"suite": CLEAN, "ci": [{"name": "lint", "bucket": "fail"}], "trunk_ci": {"lint"}}
    problems, notes = gate.decide({"lines": {}}, "", (), runs)
    assert problems == [] and any("fails on the trunk too" in n for n in notes)


def test_a_failing_ci_check_is_a_problem_and_unread_ci_a_note():
    problems, _ = gate.decide({"lines": {}}, "", (), {"suite": CLEAN, "ci": [{"name": "lint", "bucket": "fail"}]})
    assert problems == ["GitHub CI check failed: lint"]
    problems, notes = gate.decide({"lines": {}}, "", (), {"suite": CLEAN, "ci": None})
    assert problems == [] and "I could not read GitHub CI for this PR." in notes


# ---- the check, end to end -----------------------------------------------------------

def test_a_new_failing_test_sends_it_back_even_when_every_line_passes(card):
    job, rid = card.make()
    runs = Runs(suite={**CLEAN, "failed": 1, "failures": ["t::x"]}, trunk=set())
    out = card.check(job, Judge("pass"), runs)
    assert out["sent_back"] and runs.trunk_runs == 1
    row = card.job(job)
    assert row["status"] == jobs.QUEUED and "t::x" in row["fix"]
    assert approvals.Store(card.home).get(rid)["status"] == "declined"


def test_the_trunk_is_run_only_when_something_failed(card):
    job, _ = card.make()
    runs = Runs()
    assert card.check(job, Judge("pass"), runs)["gate"] == gate.PASS and runs.trunk_runs == 0


def test_a_line_the_second_look_does_not_confirm_is_a_note_not_a_round_for_fox(card):
    # arXiv 2609.32616: agents damage correct work when told it is wrong
    job, rid = card.make()
    judge = Judge("fail", "cannot_tell")
    out = card.check(job, judge, Runs())
    assert len(judge.seen) == 2 and "Second look" in judge.seen[1]
    assert out["gate"] == gate.PASS and not out["sent_back"]
    row = approvals.Store(card.home).get(rid)
    assert row["status"] == approvals.PENDING and "Not confirmed on a second look" in row["args"]["notes"]


def test_a_confirmed_line_goes_back_to_fox_with_leave_to_push_back(card):
    job, _ = card.make()
    out = card.check(job, Judge("fail", "fail"), Runs())
    assert out["sent_back"]
    fix = card.job(job)["fix"]
    assert "Done means line 1 is not met" in fix and "confirmed" in fix
    assert "If one is wrong, do not change working code" in fix


def test_foxs_answer_reaches_only_the_second_look(card):
    job, _ = card.make(rounds=1, reply="Line 1 is met: app.py line 2 prints goodbye.")
    judge = Judge("fail", "pass")
    card.check(job, judge, Runs())
    assert "prints goodbye" not in judge.seen[0] and "prints goodbye" in judge.seen[1]


def test_a_round_that_fixed_nothing_comes_to_the_owner_at_once(card):
    job, rid = card.make()
    card.check(job, Judge("fail", "fail"), Runs())          # round 1: back to Fox
    conn = connect(card.home)
    conn.execute("UPDATE jobs SET status = ? WHERE id = ?", (jobs.IN_REVIEW, job))   # Fox pushed again
    rid2 = approvals.Store(card.home).queue(ship.MERGE_TOOL, {**approvals.Store(card.home).get(rid)["args"],
                                            "review": "pending"}, said="Merge PR 7", status=approvals.CHECKING)
    conn.execute("UPDATE jobs SET card = ? WHERE id = ?", (rid2, job))
    conn.commit()
    conn.close()
    out = card.check(job, Judge("fail", "fail"), Runs())   # the same problem again
    assert out.get("stuck") and not out["sent_back"]
    row = approvals.Store(card.home).get(rid2)
    assert row["status"] == approvals.PENDING and row["args"]["gate"] == "block"
    assert "Still failing after 1 round of fixes" in row["args"]["notes"]


def test_every_step_is_logged_in_order_for_the_live_view(card):
    job, _ = card.make()
    card.check(job, Judge("pass"), Runs(ci=[{"name": "lint", "bucket": "pass"}]))
    steps = [r["step"] for r in check_run.steps(card.home, job)]
    assert steps[0] == "start" and steps[-1] == "verdict"
    assert steps.index("suite") < steps.index("ci") < steps.index("judge") < steps.index("line")
    last = check_run.steps(card.home, job)[-1]
    assert last["ok"] is True and last["said"].startswith("Passed. I read this job's diff")
    assert "ran the whole test suite myself (10 passed)" in last["said"]
    assert all(r["round"] == 1 for r in check_run.steps(card.home, job))


def test_a_check_a_restart_cut_short_is_found_again(card):
    job, _ = card.make()
    assert gate.waiting_checks(card.home) == [job]           # never started
    check_run.note(card.home, job, 1, "start", "Checking.")
    assert gate.waiting_checks(card.home) == []               # under way
    later = datetime.now(UTC) + gate.STALE_AFTER + timedelta(minutes=1)
    assert gate.waiting_checks(card.home, now=later) == [job]


def test_a_job_sent_back_starts_with_its_fix_brief_and_counts_a_reopen(tmp_path):
    conn = connect(tmp_path)
    job = jobs.create(conn, "Say goodbye")
    jobs.move(conn, job, jobs.BUILDING)
    jobs.move(conn, job, jobs.IN_REVIEW)
    row = jobs.move(conn, job, jobs.QUEUED, fix="Gordon checked PR 7 and it failed.", rounds=1)
    conn.close()
    assert row["reopens"] == 1 and row["rounds"] == 1
    msg = gate.turn_message(row)
    assert msg.startswith("Say goodbye\n\nGordon checked PR 7 and it failed.")
    assert agent_skills.load("fox", "answer-review") in msg
    assert gate.turn_message({"brief": "Only this"}).startswith("Only this")
