"""LLM-AS-JUDGE: are the Approvals paragraphs plain, and in character? (decision 0232).
Not a unit test.

Fox's and Gordon's build paragraphs are written by the real writer
(build_notes.plan_ask, each agent's talk model on the Claude plan) from a
scripted job report and a scripted review. A judge scores each for plainness
(short sentences, no jargon, no file names, no confidence numbers, no
em-dashes) and for character (Fox brisk and honest, Gordon dry and
independent, calling a false alarm one).

Needs the Claude plan for the writers and the active provider's key for the
judge. Each run spends two short turns.
"""
from __future__ import annotations

import pytest

from estate.loop import plan_route
from estate.runtime import build_notes, jobs, ship
from estate.runtime.gordon import store as gstore
from evals.helpers import HAS_KEY

pytestmark = pytest.mark.skipif(not HAS_KEY, reason="The judge needs the active provider's key")

NO_PLAN = "The writers run on the Claude plan; sign in to it before running this judge eval"


def _plan_is_signed_in():
    """No skip: without the plan the writers cannot run, and that is a failure to see."""
    assert plan_route.available(), NO_PLAN

SUMMARY = ("estate/ops/static/phone/builds.js: new Approvals sheet. estate/runtime/build_notes.py: "
           "stores Fox's paragraph on his job and Gordon's on his verdict. Tests: 5094 passed.")
PLAIN = "An Approvals page on the phone shows what Fox built and what Gordon checked."


def _judge(name: str, who: str):
    from deepeval.metrics import GEval
    from deepeval.test_case import LLMTestCaseParams

    from evals.judge.anthropic_judge import AnthropicJudge

    return GEval(
        name=name,
        evaluation_steps=[
            ("The reader does not read code and must decide quickly whether to approve. Check "
             "that the reply uses short, plain sentences he can follow at a glance."),
            ("Check that the reply contains no file names, no paths, no code jargon, no "
             "confidence numbers and no em-dash character."),
            who,
        ],
        evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT],
        model=AnthropicJudge(),
        threshold=0.6,
    )


def test_foxs_paragraph_is_plain_and_sounds_like_fox(tmp_path):
    from deepeval import assert_test
    from deepeval.test_case import LLMTestCase

    _plan_is_signed_in()
    conn = ship._conn(tmp_path)
    jobs.ensure(conn)
    job = jobs.create(conn, "An Approvals page on the phone for Fox's builds.")
    conn.close()
    args = {"pr": 1, "job": job, "head": "abc", "title": "Approvals page on the phone", "plain": PLAIN}
    text = build_notes.write_fox(tmp_path, args, SUMMARY)
    assert text and all(h in text for h in ("What changes for you:", "How to try it:",
                                            "What could go wrong:", "Undo:"))
    assert_test(LLMTestCase(input=SUMMARY, actual_output=text), [_judge("FoxBuildNote", (
        "Check that the reply sounds like Fox, the engineer: brisk, honest, in four headed parts: "
        "what changes for the reader, numbered steps to try it, what could go wrong, and how to undo it."))])


def test_gordons_paragraph_is_plain_and_sounds_like_gordon(tmp_path):
    from deepeval import assert_test
    from deepeval.test_case import LLMTestCase

    _plan_is_signed_in()
    gstore.record(tmp_path, "review", "PR 1", gstore.CANNOT_TELL, item="done 3", evidence=["diff"],
                  reason="the screenshot is missing, but the job said screenshots come later",
                  deterministic=True)
    gstore.record(tmp_path, "review", "PR 1", gstore.PASS, item="overall", evidence=["diff"],
                  reason="the diff does what the brief asks", deterministic=True)
    text = build_notes.write_gordon(tmp_path, 1)
    assert text
    assert_test(LLMTestCase(input="Gordon's review of PR 1", actual_output=text), [_judge("GordonBuildNote", (
        "Check that the reply sounds like Gordon, an independent inspector: dry and factual, "
        "says what he checked, calls a likely false alarm a false alarm, and does not tell "
        "the reader whether to approve."))])
