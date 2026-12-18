"""DETERMINISTIC EVAL: the skill lint (decision 0021).

A skill's body loads into the prompt, so it has a length cap, and it says when
to use it in a line that starts "Use when". `loader.lint` is the one rule set:
CI runs it over skills/ (scripts/validate_skills.py) and create_skill runs it
on what the model writes. Each failure is a sentence saying what to fix.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from estate.memory.procedural.loader import MAX_BODY_LINES, SkillLoader, _parse_text, lint

ROOT = Path(__file__).resolve().parents[2]


def _skill(body: str, description: str = "Plan a garden: beds, seeds, watering and compost."):
    return _parse_text(f"---\nname: garden\ndescription: {description}\n---\n\n{body}\n",
                       Path("SKILL.md"))


def _validator():
    spec = importlib.util.spec_from_file_location("validate_skills", ROOT / "scripts" / "validate_skills.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_repo_skill_passes_the_lint():
    for skill in SkillLoader([ROOT / "skills"]).skills:
        assert lint(skill) == [], f"{skill.name}: {lint(skill)}"


def test_a_body_without_a_when_line_fails_with_what_to_fix():
    [problem] = lint(_skill("## Steps\n\n1. Dig."))
    assert "no when-to-use line" in problem and "'Use when'" in problem


def test_a_long_body_fails_with_its_length_and_what_to_fix():
    body = "Use when the garden needs planning.\n" + "\n".join(f"- step {i}" for i in range(MAX_BODY_LINES))
    [problem] = lint(_skill(body))
    assert f"{MAX_BODY_LINES + 1} lines" in problem and "cut it" in problem


def test_a_short_description_fails():
    [problem] = lint(_skill("Use when gardening.", description="Garden."))
    assert "description has under 5 words" in problem


def test_the_ci_script_reports_each_problem_by_file(tmp_path):
    root = tmp_path / "skills"
    (root / "garden").mkdir(parents=True)
    (root / "garden" / "SKILL.md").write_text(
        "---\nname: garden\ndescription: Plan a garden: beds, seeds, watering and compost.\n---\n\n1. Dig.\n")
    problems, names = _validator().problems_in(root)
    assert names == {"garden": Path("skills/garden/SKILL.md")}
    assert problems and problems[0].startswith("skills/garden/SKILL.md: The body has no when-to-use line")


def test_create_skill_adds_the_when_line_and_refuses_a_long_body(tmp_path):
    from types import SimpleNamespace

    from estate.tools.memory_admin import make_create_skill_tool
    memory = SimpleNamespace(skills=SimpleNamespace(refresh=lambda: None))
    tool = make_create_skill_tool(SimpleNamespace(home=tmp_path), memory)
    out = tool.fn(name="garden", description="Plan a garden: beds, seeds and watering.", body="1. Dig.")
    assert out.startswith("Created skill 'garden'")
    text = (tmp_path / "skills" / "garden" / "SKILL.md").read_text()
    assert "Use when: Plan a garden" in text
    long_body = "\n".join(f"- step {i}" for i in range(MAX_BODY_LINES + 5))
    out = tool.fn(name="garden-two", description="Plan a garden: beds, seeds and watering.", body=long_body)
    assert out.startswith("That skill did not pass the skill lint") and "cut it" in out
    assert not (tmp_path / "skills" / "garden-two").exists()
