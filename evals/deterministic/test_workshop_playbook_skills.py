"""DETERMINISTIC EVAL: the playbook's two self-skills are stored (decision 0011).

`frame-and-slice` and `tdd-slice` are proposed in this session's journal
file, so a self-memory opened on docs/journal/ records them in its skills
table, with steps and evidence, and the Alfred page shows them.
"""

from __future__ import annotations

from pathlib import Path

from estate.runtime.selfmem import SelfMemory

JOURNAL = Path(__file__).resolve().parents[2] / "docs" / "journal"


def test_both_playbook_skills_are_stored_with_steps_and_evidence(tmp_path):
    store = SelfMemory(tmp_path, journal_dir=JOURNAL, owner=("Morgan", "Vale"))
    skills = {item["name"]: item for item in store.skills()}
    for name in ("frame-and-slice", "tdd-slice"):
        assert name in skills, name
        skill = skills[name]
        assert len(skill["steps"]) >= 3 and skill["when_to_use"]
        assert "commit" in skill["evidence"].lower()
        assert "docs/workshop-playbook.md" in skill["relates_to"]
    assert any("failing test" in step for step in skills["tdd-slice"]["steps"])
    assert any("decision record" in step for step in skills["frame-and-slice"]["steps"])
