"""LLM-AS-JUDGE: is a text written to Rosa, short, the way a person texts? (decision 0238)

Not a unit test. Two cases from evals/rosa_fixture.py. First the judge scores
the request 73 draft (BAD), which talks about Rosa and reads as a report, and
must score it low. Then a writer, given the texting skill and the owner's
instruction, writes the body, and the judge must score it high for addressing
Rosa directly, as "you", in a short conversational text.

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
STEPS = [
    ("The output is a text message sent to Rosa. Check that it is written to her, in the "
     "second person ('you', 'your dad'), and never refers to her as 'she' or 'her'."),
    ("Check that it reads like a text a person sends: short, conversational sentences, no "
     "numbered or bulleted list, no headings, at most three suggestions."),
    ("Check that it carries no report notes: no 'best first', no 'top pick', nothing about how "
     "sure the writer is or which shop stocks what."),
]


def _metric():
    from deepeval.metrics import GEval
    from deepeval.test_case import LLMTestCaseParams

    from evals.judge.anthropic_judge import AnthropicJudge
    return GEval(name="TextToTheReader", evaluation_steps=STEPS,
                 evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT],
                 model=AnthropicJudge(), threshold=0.7)


def test_the_request_73_draft_scores_low():
    from deepeval.test_case import LLMTestCase
    metric = _metric()
    metric.measure(LLMTestCase(input=rosa.INSTRUCTION, actual_output=rosa.BAD))
    assert metric.score < 0.5, metric.reason


def test_a_draft_from_the_skill_is_written_to_rosa():
    from deepeval import assert_test
    from deepeval.test_case import LLMTestCase

    from evals.judge.anthropic_judge import AnthropicJudge
    prompt = (f"{SKILL.read_text()}\n\nYou are Alfred, Mr Nair's assistant. Mr Nair says: "
              f"\"{rosa.INSTRUCTION}\"\n\nWrite only the body of the text to Rosa, nothing else.")
    body = AnthropicJudge().generate(prompt).strip()
    assert imessage.register_problem(body) == "", body
    assert_test(LLMTestCase(input=rosa.INSTRUCTION, actual_output=body), [_metric()])
