"""DETERMINISTIC EVAL: the first interview skill (decision 0058).

A Markdown skill cannot be run without a model, so this pins what the skill
depends on and what it promises:

- it passes the skill lint (a when-to-use line, a body under the cap);
- its body keeps the rules the owner asked for: one question at a time, save
  each answer with save_note before the next question, an offer to stop, health
  as an opt-in, standing rules only on his yes;
- save_note, the tool it saves through, writes a fact the owner said:
  source 'user' and confirmed (decision 0021).

Which messages load it, and which do not, lives in test_skill_triggers.py.
"""

from __future__ import annotations

from pathlib import Path

from estate.memory.procedural.loader import SkillLoader, lint

ROOT = Path(__file__).resolve().parents[2]


def _skill():
    (skill,) = [s for s in SkillLoader([ROOT / "skills"]).skills if s.name == "first-interview"]
    return skill


def test_the_skill_passes_the_lint():
    assert lint(_skill()) == []


def test_the_body_keeps_the_interview_rules():
    body = _skill().body
    for rule in ("One question per reply", "save before you ask the next question",
                 "save_note", "say \"stop\" at any time", "Never save health details",
                 "Interview, 3 of about 20", "Only on his yes, call `update_soul`",
                 "continue my first interview",
                 # approvals may queue save_note: counted as waiting, not saved
                 "Queued for the owner's approval", "waiting for approval",
                 # health may leave the Mac through Shared Memory: said first
                 "health answers would go there too"):
        assert rule in body, f"the first-interview skill lost the rule {rule!r}"


def test_the_body_covers_every_topic():
    body = _skill().body
    for heading in ("**How to address him:**", "**People who matter:**", "**Work:**",
                    "**Routines:**", "**Likes:**", "**Dislikes:**", "**Health basics (opt-in):**",
                    "**Things Alfred must never do:**"):
        assert heading in body, f"the first-interview skill no longer asks {heading}"


def test_the_queued_wording_the_skill_reads_is_the_real_one():
    """The skill tells a queued save from a kept one by this opening; if the
    approval queue rewords it, the skill must change with it."""
    from estate.runtime import approvals

    assert approvals.QUEUED.startswith("Queued for the owner's approval")


def test_save_note_writes_a_fact_the_owner_said(tmp_path):
    from estate.db import connect
    from estate.tools.notes import make_tool

    conn = connect(tmp_path)
    try:
        reply = make_tool(conn).fn(subject="Routines", content="The owner runs every morning at 6.")
        row = conn.execute("SELECT subject, source, confirmed FROM facts").fetchone()
    finally:
        conn.close()
    assert reply.startswith("Saved here.")
    assert (row["subject"], row["source"], row["confirmed"]) == ("routines", "user", 1)
