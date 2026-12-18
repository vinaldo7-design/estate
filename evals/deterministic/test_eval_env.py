"""DETERMINISTIC EVAL -- the evals never inherit Alfred's own settings.

A /workshop turn runs `make eval` from inside the running dashboard, whose
environment holds ESTATE_PROVIDER=claude-plan and the rest. evals/conftest.py
drops every ESTATE_* variable before any test runs, so the tests take the route
they script, whatever shell started them.
"""

from __future__ import annotations

import os


def test_no_alfred_setting_leaks_into_the_evals():
    # conftest sets these three itself; anything else would have leaked in
    leaked = sorted(n for n in os.environ if n.startswith(("ESTATE_", "ALFRED_"))
                    and n not in ("ESTATE_HOME", "ESTATE_PROVIDER", "ESTATE_CONSOLIDATE_TRIGGER"))
    assert leaked == [] and os.environ["ESTATE_PROVIDER"] == "anthropic"
    assert os.environ["ESTATE_CONSOLIDATE_TRIGGER"] == "count"


def test_the_home_is_a_throwaway_one():
    assert "alfred-evals-" in os.environ["ESTATE_HOME"]
