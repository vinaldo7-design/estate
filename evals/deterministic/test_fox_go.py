"""DETERMINISTIC EVAL: "Fox, go" and the Done gate, through the dashboard (decision 0078).

Offline: Fox's turn is the stub from test_two_lanes, the check runner is a
plain function, and a folder stands in for the workshop copy.

Pinned here:
  - a passed build does not start until the owner says go to Fox
  - when Fox's turn ends with a check unmet, the job is not in review
  - a second go sends it back to the bench with the reason, and it passes
"""
from __future__ import annotations

from estate.db import connect
from estate.ops import dashboard
from estate.runtime import brief, jobs
from estate.runtime import workshop as workshop_mode
from evals.deterministic.test_brief import ARGS, REPORT, TESTS, WORDS, _repo
from evals.deterministic.test_two_lanes import _send, house  # noqa: F401 -- the fixture


def test_go_with_nothing_waiting_starts_nothing(house):  # noqa: F811
    house.go.set()
    assert _send("Fox, go")["reply"] == dashboard.NO_GO
    assert jobs.recent(connect(house.home)) == []


def test_a_passed_build_waits_for_go_and_done_waits_for_its_checks(house, monkeypatch, tmp_path):  # noqa: F811
    repo = _repo(tmp_path)
    passing, seen = set(), []
    monkeypatch.setattr(workshop_mode, "root", lambda: repo)
    monkeypatch.setattr(brief, "run_test", lambda r, test: test in passing)
    monkeypatch.setattr(brief, "_changes", lambda r: "")
    monkeypatch.setattr(dashboard.fox, "respond",
                        lambda app, message, **kw: seen.append(message) or
                        house_result(f"Built job from a brief of {len(message)} characters."))
    house.go.set()
    job = brief.handoff(house.home, dict(ARGS), message=WORDS, turn_id="t_1")["id"]
    conn = connect(house.home)

    # an ordinary message to Alfred starts nothing, and the draft stays a draft
    _send("What's on tomorrow?")
    assert jobs.get(conn, job)["status"] == jobs.DRAFTED and seen == []

    # his go: confirmed, built, and held, because no check has a test
    done = _send("Fox, go")
    held = jobs.get(conn, job)
    assert WORDS in seen[0] and "Confirmed by: owner" in seen[0]
    assert held["status"] == jobs.NEEDS_YOU
    assert held["reason"] == "Done refused: check 1, 2 has no test bound; no report is filed."
    assert held["reason"] in done["reply"] and "not in review" in done["reply"]
    assert brief.of(held).confirmed_by == "owner"

    # Fox binds both checks and reports; one test still fails
    for n, test in enumerate(TESTS, 1):
        brief.bind(conn, job, n, test, repo)
    brief.file_report(conn, job, REPORT)
    passing.add(TESTS[0])
    again = _send("Fox, go")
    assert "it was refused" in seen[1] and WORDS in seen[1]
    assert jobs.get(conn, job)["status"] == jobs.NEEDS_YOU
    assert "check 2 does not pass" in again["reply"]

    # both pass: now, and only now, it is in review
    passing.add(TESTS[1])
    _send("Fox, go")
    assert jobs.get(conn, job)["status"] == jobs.IN_REVIEW


def test_a_go_that_cannot_start_leaves_the_brief_drafted(house, monkeypatch):  # noqa: F811
    house.go.set()
    monkeypatch.setattr(dashboard.fox, "problem", lambda text, provider: "Fox runs only on the Claude plan.")
    job = brief.handoff(house.home, dict(ARGS), message=WORDS, turn_id="t_1")["id"]
    assert _send("Fox, go")["reply"] == "Fox runs only on the Claude plan."
    row = jobs.get(connect(house.home), job)
    assert row["status"] == jobs.DRAFTED and brief.of(row).confirmed_by == ""


def test_a_job_another_turn_took_is_not_built_twice(house, monkeypatch):  # noqa: F811
    house.go.set()
    conn = connect(house.home)
    job = jobs.create(conn, "add a test for the greeting")
    jobs.move(conn, job, jobs.BUILDING)
    jobs.move(conn, job, jobs.IN_REVIEW, reply="Built once.")
    out = []
    dashboard._fox_turn("add a test for the greeting", lambda kind, ev: out.append(ev), "dashboard", job)
    assert out[-1]["reply"] == f"Job {job} is already in_review."
    assert house.calls == [] and jobs.get(conn, job)["reply"] == "Built once."


def test_a_report_alfred_forwards_taints_the_turn():
    from estate.runtime import approvals

    assert approvals.UNTRUSTED["forward"] == approvals.UNTRUSTED["builds"] == "fox"
    assert "pass_to_fox" not in approvals.UNTRUSTED


def house_result(reply):
    from types import SimpleNamespace

    return SimpleNamespace(reply=reply, tool_calls=[], iterations=3)
