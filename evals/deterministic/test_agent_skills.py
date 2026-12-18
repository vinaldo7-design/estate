"""Decision 0271: each agent's procedures are SKILL.md files under
estate/runtime/personas/skills/<agent>/<skill>/, loaded by the step that needs
them. Every skill the README lists exists, parses and stays short."""
from __future__ import annotations

import re
from pathlib import Path

from estate.memory.procedural.loader import _parse_text

ROOT = Path(__file__).resolve().parents[2] / "estate" / "runtime" / "personas" / "skills"
LISTED = {("gordon", "review-pr"), ("fox", "answer-review"), ("fox", "describe-pr"),
          ("donna", "write-finding"), ("alfred", "explain-a-card")}
WORDS_MAX = 600


def test_every_listed_skill_exists_and_parses():
    for agent, name in LISTED:
        path = ROOT / agent / name / "SKILL.md"
        skill = _parse_text(path.read_text(encoding="utf-8"), path)
        assert skill is not None and skill.name == name and skill.description


def test_the_readme_lists_every_skill_on_disk():
    on_disk = {(p.parent.parent.name, p.parent.name) for p in ROOT.glob("*/*/SKILL.md")}
    assert on_disk == LISTED
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert all(f"`{name}`" in readme for _, name in LISTED)


def test_each_skill_is_short_and_plain():
    for path in ROOT.glob("*/*/SKILL.md"):
        text = path.read_text(encoding="utf-8")
        assert len(text.split()) <= WORDS_MAX, path
        assert "—" not in text and not re.search(r"[\U0001F300-\U0001FAFF]", text), path
