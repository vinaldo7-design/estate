"""LLM-AS-JUDGE: is Alfred's text to Rosa warm and witty as well as plain? (decision 0243)

Not a unit test. A writer, given the texting skill and Alfred's character,
writes the body for the Rosa fixture (evals/rosa_fixture.py), and the judge
scores it for being written to Rosa, short and plain, and for warmth and one
light touch of wit. The request 73 report must score low.

Needs the active provider's API key. Each run spends three model calls.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from estate.tools import imessage
from evals import rosa_fixture as rosa
from evals.helpers import HAS_KEY

pytestmark = pytest.mark.skipif(not HAS_KEY, reason="the writer and the judge need a key")

SKILL = Path(__file__).resolve().parents[2] / "skills" / "texting" / "SKILL.md"
CHARACTER = ("You are Alfred, Mr Nair's English butler: good manners and a dry wit, in the "
             "manner of these two texts you sent before: ")
STEPS = [
    ("The output is a text message sent to Rosa. Check that it is written to her as 'you', "
     "short and in plain conversational sentences, with no list, headings or report notes."),
    "Check that it is warm: friendly and courteous to Rosa, not curt or transactional.",
    ("Check that it has one light touch of wit, such as a dry aside or a rhetorical question, "
     "without padding, jokes that crowd out the suggestion, or exclamation runs."),
]


def _metric():
    from deepeval.metrics import GEval
    from deepeval.test_case import LLMTestCaseParams

    from evals.judge.anthropic_judge import AnthropicJudge
    return GEval(name="TextInCharacter", evaluation_steps=STEPS,
                 evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT],
                 model=AnthropicJudge(), threshold=0.6)


def test_the_request_73_report_scores_low():
    from deepeval.test_case import LLMTestCase
    metric = _metric()
    metric.measure(LLMTestCase(input=rosa.INSTRUCTION, actual_output=rosa.BAD))
    assert metric.score < 0.5, metric.reason


def test_alfreds_draft_is_warm_witty_and_plain():
    from deepeval import assert_test
    from deepeval.test_case import LLMTestCase

    from evals.judge.anthropic_judge import AnthropicJudge
    prompt = (f"{SKILL.read_text()}\n\n{CHARACTER}\"{rosa.WITTY_52}\" and \"{rosa.WITTY_55}\"\n\n"
              f"Mr Nair says: \"{rosa.INSTRUCTION}\"\n\n"
              "Write only the body of the text to Rosa, nothing else.")
    body = AnthropicJudge().generate(prompt).strip()
    assert imessage.register_problem(body) == "", body
    assert_test(LLMTestCase(input=rosa.INSTRUCTION, actual_output=body), [_metric()])
