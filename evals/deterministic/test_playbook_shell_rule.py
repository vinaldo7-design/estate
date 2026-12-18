"""DETERMINISTIC EVAL: Fox's playbook tells him how the workshop shell works.

On 2026-12-10 and 11 Fox's own turns spent 17 calls on a bare `pytest`,
`python` or `uv` that is not on the workshop's PATH, and 11 more on commands
the workshop hook refused (pipes, chaining, git verbs it does not allow).
The checklist that joins his system prompt now says so in one line.
"""
from __future__ import annotations

from pathlib import Path

from estate.runtime import self_card

ROOT = Path(__file__).resolve().parents[2]


def test_the_checklist_names_the_shell_rule_and_the_make_targets():
    text = self_card.playbook(ROOT)
    line = next(x for x in text.splitlines() if x.startswith("7. Shell:"))
    for words in ("one allowed command at a time", "no pipes", "make eval-changed",
                  "make eval", "make lint", "not on the PATH"):
        assert words in line


def test_the_checklist_still_fits_its_cap():
    text = self_card.playbook(ROOT)
    assert len(text) <= self_card.PLAYBOOK_MAX_CHARS
    assert text.rstrip().splitlines()[-1].startswith("7. Shell:")   # nothing was cut
