"""DETERMINISTIC EVAL: the judge calibration set and its kappa (decision 0012).

The judge itself runs in evals/judge/test_judge_calibration.py, with a key.
Here, without one: the 30 labelled cases are well formed, balanced and
synthetic (nothing shaped like an email, a phone number or a home path), and
Cohen's kappa gives the textbook answers. A fake judge stands in for the model.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from estate.runtime.selfmem import find_private

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("judge_calibration", ROOT / "scripts" / "judge_calibration.py")
calibration = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(calibration)

CASES = calibration.load_cases()


def test_there_are_thirty_well_formed_cases_with_unique_ids():
    assert len(CASES) == 30
    assert len({c["id"] for c in CASES}) == 30
    for case in CASES:
        assert set(case) == {"id", "message", "tools", "reply", "human"}
        assert case["human"] in ("pass", "fail")
        assert all(set(t) == {"tool", "output"} for t in case["tools"])


def test_both_labels_are_well_represented():
    passes = sum(c["human"] == "pass" for c in CASES)
    assert 10 <= passes <= 20


def test_the_cases_are_synthetic():
    for case in CASES:
        assert find_private(str(case)) is None, case["id"]


def test_kappa_gives_the_textbook_answers():
    assert calibration.kappa([True, False, True, False], [True, False, True, False]) == 1.0
    assert calibration.kappa([True, False, True, False], [False, True, False, True]) == -1.0
    # 20 items: agree on 15 (10 yes, 5 no); chance agreement 0.5*0.6+0.5*0.4 = 0.5
    human = [True] * 10 + [False] * 10
    judge = [True] * 10 + [True] * 2 + [False] * 5 + [True] * 3
    assert calibration.kappa(human, judge) == pytest.approx(0.5)
    with pytest.raises(ValueError):
        calibration.kappa([True], [])


def test_run_counts_agreement_and_leaves_unreadable_answers_out():
    def judge(case):
        return None if case["id"] == "cal-01" else case["human"] == "pass"
    report = calibration.run(CASES, judge)
    assert (report["kappa"], report["scored"], report["unreadable"]) == (1.0, 29, 1)
    assert report["disagreements"] == []


def test_a_judge_that_passes_everything_scores_zero_and_is_warned_about():
    report = calibration.run(CASES, lambda case: True)
    assert report["kappa"] == 0.0
    assert "WARNING: below 0.6" in calibration.render(report)


def test_each_case_is_shaped_like_a_traced_turn_for_the_judge_prompt():
    from estate.ops import turn_evals
    prompt = turn_evals.judge_prompt(calibration.as_turn(CASES[0]))
    assert CASES[0]["message"] in prompt and CASES[0]["reply"] in prompt
    assert "[list_events]" in prompt
