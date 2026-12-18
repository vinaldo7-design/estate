"""DETERMINISTIC EVAL: the skill usage log (decision 0021).

Each skill on disk gets a row: how often it loaded, how many of those turns
went well (no thumbs down, no claim correction), and its last load. A skill
with no load in 30 days is flagged unused, and nothing is ever removed.
"""

from __future__ import annotations

from estate.ops import ledger


def _turn(turn_id, day, loaded, *extra):
    match = {"type": "skill_match", "skills": [{"name": n, "loaded": True} for n in loaded]
             + [{"name": "research-report", "loaded": False}]}
    return {"turn_id": turn_id, "ts": f"{day}T09:00:00", "events": [match, *extra]}


def test_loads_outcomes_and_the_unused_flag(tmp_path, monkeypatch):
    turns = [
        _turn("t1", "2026-12-01", ["schedule-meeting"]),
        _turn("t2", "2026-12-05", ["schedule-meeting", "weekly-brief"]),
        _turn("t3", "2026-12-06", ["schedule-meeting"], {"type": "correction", "note": "x"}),
        _turn("t4", "2026-10-01", ["interview-prep"]),
        _turn("t5", "2026-12-07", ["a-deleted-skill"]),
    ]
    monkeypatch.setattr(ledger, "_turns", lambda home: ([], turns))
    monkeypatch.setattr(ledger, "_signals", lambda home: ({"t2": "down"}, {}))
    out = ledger.skill_usage(tmp_path, today="2026-12-08")
    rows = {r["skill"]: r for r in out["skills"]}

    assert rows["schedule-meeting"] == {**rows["schedule-meeting"], "loads": 3, "went_well": 1,
                                        "thumbs_down": 1, "corrected": 1,
                                        "last_loaded": "2026-12-06", "unused": False}
    assert rows["weekly-brief"]["thumbs_down"] == 1 and rows["weekly-brief"]["went_well"] == 0
    assert rows["interview-prep"]["unused"] and rows["interview-prep"]["days_since"] == 68
    # a skill never loaded is listed and flagged; one not on disk is marked gone
    assert rows["meeting-prep"]["loads"] == 0 and rows["meeting-prep"]["unused"]
    assert rows["a-deleted-skill"]["gone"]
    # an unloaded match row is not a load
    assert rows["research-report"]["loads"] == 0
    # interview-prep, meeting-prep, research-report, da-anomaly-analysis, first-interview, texting
    assert out["unused"] == 6


def test_the_flag_never_removes_a_skill(tmp_path, monkeypatch):
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "skills"
    before = sorted(p.as_posix() for p in root.rglob("SKILL.md"))
    monkeypatch.setattr(ledger, "_turns", lambda home: ([], []))
    monkeypatch.setattr(ledger, "_signals", lambda home: ({}, {}))
    out = ledger.skill_usage(tmp_path, today="2026-12-08")
    assert all(r["unused"] for r in out["skills"])
    assert sorted(p.as_posix() for p in root.rglob("SKILL.md")) == before
