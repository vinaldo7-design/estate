"""DETERMINISTIC EVAL — self-skills and decision records.

A self-skill is a step-by-step procedure that worked on Alfred's own code, kept
in self.db. A decision record is one Markdown file in docs/decisions/ that says
what was chosen, why, and what came second (estate/runtime/selfmem.py).
"""

from __future__ import annotations

import pytest

from estate.runtime import selfmem
from estate.runtime.selfmem import Refused
from evals.helpers import self_store as _store

STEPS = ["Read one traceback.", "Fix the shared cause.", "Run make eval."]


def test_a_skill_keeps_its_steps_in_order(tmp_path):
    store = _store(tmp_path)
    store.add_skill("red-baseline", "The first eval run is red.", STEPS,
                    "Worked at commit 125785c.", relates_to=["evals/conftest.py"])
    (skill,) = _store(tmp_path).skills()
    assert skill["name"] == "red-baseline"
    assert skill["when_to_use"] == "The first eval run is red."
    assert skill["steps"] == ["Read one traceback.", "Fix the shared cause.", "Run make eval."]
    assert skill["evidence"] == "Worked at commit 125785c."
    assert skill["relates_to"] == ["evals/conftest.py"]


def test_a_skill_needs_steps_and_evidence(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(Refused, match="at least one step"):
        store.add_skill("empty", "Never.", [], "None.")
    with pytest.raises(Refused, match="steps must be a list"):
        store.add_skill("string", "Never.", "Read. Fix. Run.", "None.")
    with pytest.raises(Refused, match="a step is empty"):
        store.add_skill("blank", "Never.", ["Read.", " "], "None.")
    with pytest.raises(Refused, match="evidence is empty"):
        store.add_skill("unproven", "Never.", STEPS, "")
    assert store.skills() == []


def test_a_skill_name_is_used_once(tmp_path):
    store = _store(tmp_path)
    first = store.add_skill("red-baseline", "The first eval run is red.", STEPS, "Worked once.")
    assert store.add_skill("red-baseline", "Other.", ["Other."], "Other.") == first
    assert store.skills()[0]["steps"] == STEPS


def test_skills_list_by_name(tmp_path):
    store = _store(tmp_path)
    for name in ("stage-commit", "add-a-route", "red-baseline"):
        store.add_skill(name, "When needed.", STEPS, "Worked once.")
    assert [s["name"] for s in store.skills()] == ["add-a-route", "red-baseline", "stage-commit"]


# ---- decision records

RECORD = """# 0007: Draw the trend as plain SVG

**Date:** 2026-12-08

## Chosen

The scoreboard trend is an inline SVG polyline.

## Why

- The dashboard has no chart library.

## Second choice

A canvas chart came second.
"""


def test_a_decision_file_is_read_into_what_why_and_second(tmp_path):
    (tmp_path / "0007-plain-svg.md").write_text(RECORD, encoding="utf-8")
    (tmp_path / "README.md").write_text("# Not a decision\n", encoding="utf-8")
    assert selfmem.decisions(tmp_path) == [{
        "file": "docs/decisions/0007-plain-svg.md", "number": "0007",
        "title": "0007: Draw the trend as plain SVG",
        "chosen": "The scoreboard trend is an inline SVG polyline.",
        "why": "- The dashboard has no chart library.",
        "second": "A canvas chart came second."}]


def test_decisions_come_oldest_first_and_a_missing_folder_is_empty(tmp_path):
    for name in ("0002-b.md", "0001-a.md"):
        (tmp_path / name).write_text(RECORD, encoding="utf-8")
    assert [d["number"] for d in selfmem.decisions(tmp_path)] == ["0001", "0002"]
    assert selfmem.decisions(tmp_path / "none") == []


def test_every_decision_in_the_repo_says_what_why_and_what_came_second():
    records = selfmem.decisions()
    assert records, "docs/decisions/ holds no decision records"
    incomplete = [r["file"] for r in records
                  if not (r["title"] and r["chosen"] and r["why"] and r["second"])]
    assert not incomplete, f"each needs Chosen, Why and Second choice: {incomplete}"
    numbers = [r["number"] for r in records]
    assert len(set(numbers)) == len(numbers), "two decisions share a number"
