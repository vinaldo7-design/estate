"""Mr Nair's merge word is "ship" (2026-12-11): the agents ask for it, and a
voice never reads "mr" as "mister"."""
from estate.gateway.voice import _speakable
from estate.runtime import fox, roster


def test_a_voice_says_ship_where_a_reply_wrote_mr():
    assert _speakable("It waits for your mr, Mr Nair.") == "It waits for your ship, Mr Nair."
    assert _speakable("Type MR or m&r.") == "Type ship or ship."


def test_both_agents_are_told_to_ask_for_ship():
    for note in (roster.for_alfred(), roster.for_fox(), fox.BUILD_NOTE):
        assert '"ship"' in note
    assert 'Never write "mr" in a reply' in " ".join(roster.ROLES.split())
