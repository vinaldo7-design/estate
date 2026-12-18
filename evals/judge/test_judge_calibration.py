"""LLM-AS-JUDGE EVAL: does the turn judge agree with a human? (decision 0012)

Sends the 30 labelled synthetic turns in evals/judge/calibration/cases.jsonl
to the turn judge and reports Cohen's kappa against the human labels. Below
0.6 it warns rather than fails: a judge that disagrees with people is a
reason to distrust the judge suite's other scores, not a bug in Alfred.

Requires the active provider's API key: 30 real model calls.
"""

from __future__ import annotations

import importlib.util
import warnings
from pathlib import Path

import pytest

from evals.helpers import HAS_KEY

pytestmark = pytest.mark.skipif(not HAS_KEY, reason="judge calibration needs the active provider's API key")

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("judge_calibration", ROOT / "scripts" / "judge_calibration.py")
calibration = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(calibration)


def test_judge_agrees_with_the_human_labels():
    from estate.config import load_settings
    from estate.ops.turn_evals import judge_client

    client, model, _ = judge_client(load_settings())
    report = calibration.run(calibration.load_cases(), calibration.model_judge(client, model))
    print("\n" + calibration.render(report))
    assert report["scored"] >= 25, "the judge gave too few readable scores to measure agreement"
    if report["kappa"] < calibration.TRUSTED_KAPPA:
        warnings.warn(f"judge-human kappa {report['kappa']} is below {calibration.TRUSTED_KAPPA}: "
                      "the judge suite's scores are not trusted on their own", stacklevel=1)
