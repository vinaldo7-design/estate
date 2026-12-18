"""The Estate note (Mr Nair, 2026-12-10): both agents carry the same facts about
who does what, and each uses the names Mr Nair set for the other."""
from __future__ import annotations

from estate.config import Settings
from estate.runtime import roster
from estate.runtime import session as session_mod


def test_both_notes_share_the_roles_and_name_the_estate():
    for note in (roster.for_alfred(), roster.for_fox()):
        assert "## The Estate" in note and roster.ROLES in note
        assert "butler" in note and "engineer" in note


def test_alfred_calls_fox_mr_fox_and_fox_calls_alfred_sir_alfred():
    assert '"Mr Fox"' in roster.for_alfred() and 'Lucius' not in roster.for_alfred()
    assert '"Sir Alfred"' in roster.for_fox() and "Sir Alfred" not in roster.for_alfred()
    assert '"Mr Fox"' not in roster.for_fox()


def test_alfreds_prompt_carries_the_note_in_its_stable_part(tmp_path):
    session = session_mod.Session(Settings(home=tmp_path))
    system = session.build_system("hi")
    assert roster.for_alfred().strip() in system
    assert system.index("## The Estate") < system.index("Right now")
    assert "system.estate" in session_mod.STABLE_RULES


def test_the_note_has_no_em_dash():
    assert "—" not in roster.for_alfred() + roster.for_fox()
