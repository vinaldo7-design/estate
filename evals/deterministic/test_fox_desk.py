"""DETERMINISTIC EVAL: Alfred's three tools for Fox's work (decision 0078).

Offline: a scripted client stands in for the model.

Pinned here:
  - Alfred has pass_to_fox, forward and builds, and none of Fox's tools
  - a pass made in a real turn carries the turn's message byte for byte
  - Fox's read-back and his report stand in the reply word for word
  - Alfred cannot say "merged" unless the job board says so
"""
from __future__ import annotations

import pytest

from estate.db import connect
from estate.runtime import approvals, brief, jobs
from estate.tools import fox_desk
from estate.tools.registry import Tool
from evals.deterministic.test_brief import ARGS, REPORT, WORDS
from evals.helpers import ScriptedClient, make_alfred, response, text_block, tool_block

GATE_NO = response([text_block('{"retrieve": false, "query": "", "reason": "test"}')])
ROUTE = (jobs.BUILDING, jobs.IN_REVIEW, jobs.AWAITING_MR, jobs.MERGING, jobs.RESTARTING, jobs.LIVE)


def _job(home, status, **fields):
    """A plain job walked along the route to `status`."""
    conn = connect(home)
    job = jobs.create(conn, "make the greeting follow the hour")
    for step in ROUTE:
        if jobs.get(conn, job)["status"] == status:
            break
        jobs.move(conn, job, step)
    if fields:
        jobs.update(conn, job, **fields)
    return job


def _call(tool, output, **args):
    return {"tool": f"mcp__alfred__{tool}", "args": args, "output": output}


# ---- what Alfred holds ------------------------------------------------------------

def test_alfred_has_the_three_tools_and_none_of_foxs(tmp_path, monkeypatch):
    from estate.tools import experimental

    stubs = experimental.make_tools
    monkeypatch.setattr(experimental, "make_tools", lambda settings: stubs(settings) + [
        Tool(name, "a builder's tool", {"type": "object", "properties": {}}, lambda: "ran")
        for name in ("Bash", "Edit", "ship_push", "logs")])
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]), experimental=True,
                     apple_tools=True, gh_tool=True)
    names = set(app.tools._tools)
    assert set(fox_desk.NAMES) <= names
    assert not names & fox_desk.BUILDER_TOOLS
    assert "Error: unknown tool" in app.tools.execute("Bash", {})
    for name in fox_desk.NAMES:            # reads and a draft: none waits for an approval
        assert not approvals.is_write(name, {})


def test_no_code_path_gives_alfred_a_workshop_turn():
    """Alfred.respond still takes workshop=True for the protected workshop
    evals; nothing shipped under estate/ may pass it."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "estate"
    assert [str(p.relative_to(root)) for p in root.rglob("*.py")
            if "workshop=True" in p.read_text(encoding="utf-8").replace("`workshop=True`", "")] == []


# ---- the pass, through a real turn ------------------------------------------------

def test_a_pass_in_a_real_turn_carries_his_message_byte_for_byte(tmp_path):
    client = ScriptedClient([GATE_NO,
                             response([tool_block("pass_to_fox", ARGS)], stop_reason="tool_use"),
                             response([text_block("I have drafted it for Fox, sir.")])])
    app = make_alfred(tmp_path / "home", client=client)
    result = app.respond(WORDS)
    (job,) = jobs.recent(connect(app.settings.home))
    contract = brief.of(job)
    assert contract.words[0].encode() == WORDS.encode()
    assert job["status"] == jobs.DRAFTED and contract.confirmed_by == ""
    assert contract.message_ids[0].startswith("turn:t_")
    # the read-back is under his reply as stored, not as Alfred would retell it
    assert result.reply.startswith("I have drafted it for Fox, sir.")
    assert WORDS in result.reply and ARGS["done_means"][1] in result.reply
    assert f"Fox's read-back of job {job['id']}" in result.reply


def test_alfred_cannot_pass_what_he_was_not_asked_to(tmp_path):
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]))
    fox_desk.note_turn(app.tools, "The greeting is wrong at 7pm.", "t_1", "s1")
    out = app.tools.execute("pass_to_fox", dict(ARGS))
    assert out.startswith("Refused:") and "only when Mr Nair asks" in out
    assert jobs.recent(connect(app.settings.home)) == []
    fox_desk.note_turn(app.tools, WORDS, "t_2", "s1")
    assert app.tools.execute("pass_to_fox", dict(ARGS)).startswith("Job 1 is drafted for Fox, not started.")


# ---- forward: quote, do not retell ------------------------------------------------

def test_a_forwarded_report_is_in_the_reply_word_for_word(tmp_path):
    job = _job(tmp_path, jobs.BUILDING)
    conn = connect(tmp_path)
    brief.file_report(conn, job, REPORT)
    report = brief.report_text(jobs.get(conn, job))
    forward = fox_desk.make_tools(tmp_path, fox_desk.Turn())[1].fn
    assert forward(job=job) == report and forward() == report
    calls = [_call("forward", report, job=job)]
    retold = "Fox says it all went well, sir."
    said = fox_desk.settle_reply(tmp_path, retold, calls)
    assert said == f"{retold}\n\n{report}"
    for value in REPORT.values():
        assert value in said
    quoted = f"Here is his report, sir.\n\n{report}"
    assert fox_desk.settle_reply(tmp_path, quoted, calls) == quoted      # already whole: not twice
    assert "No job 99" in forward(job=99)


def test_the_report_comes_from_the_board_not_from_the_call(tmp_path):
    job = _job(tmp_path, jobs.BUILDING)
    conn = connect(tmp_path)
    brief.file_report(conn, job, REPORT)
    report = brief.report_text(jobs.get(conn, job))
    cut = _call("forward", report[:60] + " [cut]", job=job)    # a long result is cut for the model
    assert fox_desk.settle_reply(tmp_path, "His report, sir.", [cut]).endswith(report)


# ---- "merged" needs the status ----------------------------------------------------

@pytest.mark.parametrize("status, reply, says", [
    (jobs.AWAITING_MR, "Fox's build is merged, sir.", "job 1 is not merged. The job board says awaiting_mr."),
    (jobs.IN_REVIEW, "Job 1 has been merged.", "job 1 is not merged. The job board says in_review."),
    (jobs.IN_REVIEW, "PR 31 was merged this morning.", "job 1 is not merged"),
    (jobs.BUILDING, "Fox shipped the greeting fix.", "job 1 is not merged. The job board says building."),
    (jobs.RESTARTING, "Job 1 is live now.", "job 1 is not live. The job board says restarting."),
    (jobs.MERGING, "The build is now live.", "job 1 is not live"),
    (jobs.AWAITING_MR, "I can confirm the build is merged.", "job 1 is not merged"),
    (jobs.AWAITING_MR, "No problem, sir: Fox's work is merged.", "job 1 is not merged"),
    (jobs.RESTARTING, "Job 1 is merged and it's live.", "job 1 is not live"),
])
def test_alfred_cannot_say_merged_without_the_status(tmp_path, status, reply, says):
    _job(tmp_path, status, pr=31)
    said = fox_desk.settle_reply(tmp_path, reply, [])
    assert said.startswith(reply) and f"\n\nCorrection: {says}" in said


@pytest.mark.parametrize("status, reply", [
    (jobs.RESTARTING, "Job 1 is merged; the restart is waiting."),
    (jobs.LIVE, "Fox's build is merged and is live."),
    (jobs.AWAITING_MR, "Job 1 is not merged yet. It waits for your ship."),
    (jobs.AWAITING_MR, "Fox's build will be merged once you say mr."),
    (jobs.AWAITING_MR, "Is the build merged? The board says awaiting_mr."),
    (jobs.AWAITING_MR, "Fox's card says \"merged\" only after your ship."),
    (jobs.AWAITING_MR, "The two companies merged last year."),           # not about a build
    (jobs.AWAITING_MR, "Fox Corporation and Disney merged in 2019."),
    (jobs.AWAITING_MR, "The bank branch merged with the one on Marlow Road."),
    (jobs.AWAITING_MR, "PR 12 was merged upstream yesterday."),          # not one of Fox's jobs
])
def test_a_true_or_unclaimed_merged_is_left_alone(tmp_path, status, reply):
    _job(tmp_path, status)
    assert fox_desk.settle_reply(tmp_path, reply, []) == reply


def test_merged_with_an_empty_board_is_corrected(tmp_path):
    said = fox_desk.settle_reply(tmp_path, "Fox's build is merged.", [])
    assert said.endswith("Correction: no build on the job board is merged.")


def test_fox_saying_merged_inside_his_report_is_not_alfreds_claim(tmp_path):
    job = _job(tmp_path, jobs.BUILDING)
    conn = connect(tmp_path)
    brief.file_report(conn, job, {**REPORT, "changed": "The branch was merged with main locally."})
    report = brief.report_text(jobs.get(conn, job))
    said = fox_desk.settle_reply(tmp_path, "His report, sir.", [_call("forward", report, job=job)])
    assert "Correction" not in said


def test_a_turn_through_alfred_gets_the_correction(tmp_path):
    client = ScriptedClient([GATE_NO, response([text_block("Fox's build is merged, sir.")])])
    app = make_alfred(tmp_path / "home", client=client)
    app.settings.ensure_home()
    _job(app.settings.home, jobs.IN_REVIEW)
    result = app.respond("did Fox's build go in?")
    assert "Correction: job 1 is not merged. The job board says in_review." in result.reply


# ---- builds -----------------------------------------------------------------------

def test_builds_reads_the_board_and_changes_nothing(tmp_path):
    builds = fox_desk.make_tools(tmp_path, fox_desk.Turn())[2].fn
    assert builds() == "The job board is empty."
    _job(tmp_path, jobs.AWAITING_MR, pr=31)
    passed = brief.handoff(tmp_path, dict(ARGS), message=WORDS, turn_id="t_1")
    before = jobs.recent(connect(tmp_path))
    listed = builds()
    assert "Job 1: awaiting_mr, PR 31." in listed and "Job 2: drafted." in listed
    assert ARGS["goal"] in listed
    one = builds(job=passed["id"])
    assert "Check 1: The greeting says good evening at 19:00. [not passed]" in one
    assert "No job 9" in builds(job=9)
    assert jobs.recent(connect(tmp_path)) == before
