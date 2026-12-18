"""DETERMINISTIC EVAL: the pass@k and pass^k arithmetic behind `make judge-k` (decision 0012).

`scripts/judge_k.py` runs the judge suite K times and reports, per case, pass@k
(passed at least once in K runs) and pass^k (passed in all K). The judge runs
themselves need a key and never run here or in CI; this checks only the
arithmetic and the reading of pytest's junit XML, on hand-made outcomes.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("judge_k", ROOT / "scripts" / "judge_k.py")
judge_k = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(judge_k)

JUNIT = """<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest">
<testcase classname="evals.judge.test_turn_judge" name="test_low" time="1.0"/>
<testcase classname="evals.judge.test_turn_judge" name="test_high" time="1.0"><failure message="x"/></testcase>
<testcase classname="evals.judge.test_gate" name="test_case[chitchat-1]" time="1.0"><error message="y"/></testcase>
<testcase classname="evals.judge.test_gate" name="test_skip" time="0.0"><skipped message="no key"/></testcase>
</testsuite></testsuites>"""


def test_junit_is_read_as_pass_fail_or_skip():
    assert judge_k.outcomes(JUNIT) == {
        "evals.judge.test_turn_judge::test_low": True,
        "evals.judge.test_turn_judge::test_high": False,
        "evals.judge.test_gate::test_case[chitchat-1]": False,
        "evals.judge.test_gate::test_skip": None,
    }


def test_pass_at_k_needs_one_pass_and_pass_hat_k_needs_all():
    runs = [{"a": True, "b": True, "c": False, "s": None},
            {"a": True, "b": False, "c": False, "s": None},
            {"a": True, "b": True, "c": False, "s": None}]
    report = judge_k.score(runs)
    assert report["cases"] == {
        "a": {"passes": 3, "runs": 3, "pass_at_k": True, "pass_hat_k": True},
        "b": {"passes": 2, "runs": 3, "pass_at_k": True, "pass_hat_k": False},
        "c": {"passes": 0, "runs": 3, "pass_at_k": False, "pass_hat_k": False},
    }
    assert (report["k"], report["pass_at_k"], report["pass_hat_k"]) == (3, 2 / 3, 1 / 3)


def test_a_case_missing_from_a_run_counts_as_not_passing_that_run():
    report = judge_k.score([{"a": True}, {}])
    assert report["cases"]["a"] == {"passes": 1, "runs": 2, "pass_at_k": True, "pass_hat_k": False}


def test_the_report_names_each_case_and_both_rates():
    text = judge_k.render(judge_k.score([{"a": True, "b": False}, {"a": True, "b": True}]))
    assert "pass@2 50%" not in text
    assert "pass@2: 100%" in text and "pass^2: 50%" in text
    assert "b  1 of 2" in text


def test_it_refuses_to_run_in_ci(monkeypatch, capsys):
    monkeypatch.setenv("CI", "true")
    assert judge_k.main(["judge_k.py", "3"]) == 2
    assert "never in CI" in capsys.readouterr().out


@pytest.mark.parametrize("arg", ["0", "x", "-1"])
def test_k_must_be_a_whole_number_of_one_or_more(arg, monkeypatch, capsys):
    monkeypatch.delenv("CI", raising=False)
    assert judge_k.main(["judge_k.py", arg]) == 2
