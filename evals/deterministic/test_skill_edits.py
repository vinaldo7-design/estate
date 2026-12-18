"""DETERMINISTIC EVAL: skills change by named bullets (decision 0021).

ACE's finding: an agent that rewrites its whole playbook loses detail with
each rewrite. edit_skill takes named bullets to replace, delete or add, never a
body, and the approval queue shows the diff the edit would make.
"""

from __future__ import annotations

from types import SimpleNamespace

from estate.runtime import approvals
from estate.tools import memory_admin

SKILL = """---
name: garden
description: Plan a garden: beds, seeds, watering and compost.
---

Use when the person plans a garden.

## Steps

1. Measure the beds.
2. Water in the morning,
   never at noon.
- Compost weekly.
"""


def _home(tmp_path):
    path = tmp_path / "skills" / "garden" / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text(SKILL, encoding="utf-8")
    return path


def _tool(tmp_path):
    memory = SimpleNamespace(skills=SimpleNamespace(refresh=lambda: None))
    return memory_admin.make_edit_skill_tool(SimpleNamespace(home=tmp_path), memory)


def test_a_named_bullet_is_replaced_with_its_continuation_and_nothing_else_moves(tmp_path):
    path = _home(tmp_path)
    out = _tool(tmp_path).fn(name="garden", edits=[{"bullet": "water in", "text": "Water at dusk."}])
    assert out.startswith("Edited skill 'garden':") and "-2. Water in the morning," in out
    text = path.read_text()
    assert "2. Water at dusk.\n- Compost weekly." in text and "never at noon" not in text
    assert text.replace("2. Water at dusk.\n", "") == SKILL.replace(
        "2. Water in the morning,\n   never at noon.\n", "")


def test_delete_and_add_after(tmp_path):
    path = _home(tmp_path)
    _tool(tmp_path).fn(name="garden", edits=[{"bullet": "Compost", "text": ""},
                                            {"after": "Measure", "text": "Test the soil."}])
    text = path.read_text()
    assert "Compost" not in text and "1. Measure the beds.\n2. Test the soil.\n2. Water" in text


def test_nested_bullets_fences_and_an_exact_name():
    from estate.tools.memory_admin import apply_edits
    text = ("---\nname: x\ndescription: - not a bullet\n---\n\n- Check mail\n  - inbox first\n"
            "- Check mail daily\n```\n- Check mail in code\n```\n")
    new, why = apply_edits(text, [{"bullet": "Check mail", "text": ""}])
    assert why == "" and "inbox first" not in new and "- Check mail daily" in new
    assert "- Check mail in code" in new and "description: - not a bullet" in new
    new, why = apply_edits(text, [{"after": "Check mail", "text": "Then the spam folder."}])
    assert "  - inbox first\n- Then the spam folder.\n- Check mail daily" in new


def test_an_ambiguous_or_missing_bullet_changes_nothing(tmp_path):
    path = _home(tmp_path)
    tool = _tool(tmp_path)
    assert tool.fn(name="garden", edits=[{"bullet": "", "text": "x"}]).startswith("Nothing changed")
    assert "0 bullets start with 'weed'" in tool.fn(name="garden", edits=[{"bullet": "weed", "text": "x"}])
    path.write_text(SKILL + "- Compost monthly.\n")
    assert "2 bullets start with 'compost'" in tool.fn(name="garden", edits=[{"bullet": "compost", "text": "x"}])
    assert path.read_text() == SKILL + "- Compost monthly.\n"


def test_a_built_in_skill_is_not_edited_here(tmp_path):
    out = _tool(tmp_path).fn(name="schedule-meeting", edits=[{"bullet": "x", "text": "y"}])
    assert "built-in skill" in out


def test_the_approval_queue_shows_the_diff(tmp_path):
    _home(tmp_path)
    args = {"name": "garden", "edits": [{"bullet": "Measure", "text": "Measure twice."}]}
    approvals.Store(tmp_path).queue("edit_skill", args)
    [row] = approvals.listing(tmp_path)["requests"]
    assert row["detail"] == "Edit skill 'garden': 1 named bullet(s)"   # 0273: summary is the headline
    assert "-1. Measure the beds.\n+1. Measure twice.\n" in row["diff"]
    assert approvals.is_write("edit_skill", args) and "edit_skill" in approvals.PERSISTENT


def test_create_skill_points_at_edit_skill_for_an_existing_name(tmp_path):
    _home(tmp_path)
    memory = SimpleNamespace(skills=SimpleNamespace(refresh=lambda: None))
    tool = memory_admin.make_create_skill_tool(SimpleNamespace(home=tmp_path), memory)
    out = tool.fn(name="garden", description="Plan a garden: beds and seeds.", body="new body")
    assert "edit_skill" in out
