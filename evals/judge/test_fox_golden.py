"""Fox's three golden coding tasks (decision 0070). Needs a model, so not deterministic.

Each task is a brief Fox gets on a fresh fixture repository
(evals/judge/fox_fixture.py). Pass or fail is decided by code, not a judge:
a hidden check file runs with the repo's own tests after his turn. Steps and
minutes are recorded on the test with `record_property`, so they land in
pytest's junit XML beside the result (the release gate reads that file).

The plan (decision 0070, Phase 7) measures later changes to Fox against these.
Each task is a full Fox turn of a few minutes, so they run only when
ESTATE_FOX_GOLDEN=1 is set, on the Claude plan.
"""
from __future__ import annotations

import os
import time

import pytest

from estate.loop import plan_route
from estate.runtime import fox
from estate.runtime import workshop as workshop_mode
from evals.helpers import make_alfred
from evals.judge import fox_fixture

pytestmark = pytest.mark.skipif(
    os.environ.get("ESTATE_FOX_GOLDEN") != "1" or not plan_route.available(),
    reason="Fox's golden tasks run on the Claude plan, with ESTATE_FOX_GOLDEN=1")

TASKS = {
    "fix-a-bug": (
        ("slugify in textkit/slug.py should return lower case, but 'Hello World' gives "
         "'Hello-World'. Fix it, add a test for it in tests/test_slug.py, and commit."),
        ("from textkit.slug import slugify\n\n\n"
         "def test_lower_case():\n"
         '    assert slugify("Hello, World!") == "hello-world"\n'
         '    assert slugify("ABC 123") == "abc-123"\n')),
    "add-a-function": (
        ("Add word_count(text: str) -> int to a new module textkit/words.py. It counts "
         "words separated by whitespace, and an empty string has 0. Add its test in "
         "tests/test_words.py, and commit."),
        ("from textkit.words import word_count\n\n\n"
         "def test_word_count():\n"
         '    assert word_count("") == 0\n'
         '    assert word_count("  one two\\nthree ") == 3\n')),
    "change-with-its-test": (
        ("pence() in textkit/money.py uses round(), which rounds 0.125 pounds to 12 pence "
         "(banker's rounding). Make halves round up, so 0.125 gives 13, add a test for it, "
         "and commit."),
        ("from textkit.money import pence\n\n\n"
         "def test_halves_round_up():\n"
         "    assert pence(0.125) == 13\n"
         "    assert pence(2.5) == 250\n"
         "    assert pence(0.004) == 0\n")),
}


@pytest.mark.parametrize("name", list(TASKS))
def test_fox_golden_task(name, tmp_path, monkeypatch, record_property):
    brief, check = TASKS[name]
    repo = fox_fixture.make(tmp_path / "ws")
    monkeypatch.setenv(workshop_mode.ENV, str(repo))
    app = make_alfred(tmp_path / "home", provider="claude-plan")

    start = time.monotonic()
    result = fox.respond(app, brief)
    minutes = round((time.monotonic() - start) / 60, 2)
    passed = fox_fixture.passes(repo, check)

    record_property("steps", result.iterations)
    record_property("minutes", minutes)
    record_property("passed", passed)
    print(f"\n{name}: {'pass' if passed else 'fail'}, {result.iterations} steps, {minutes} minutes")
    assert passed, f"{name} failed its check after {result.iterations} steps"
