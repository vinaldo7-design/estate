"""Groups, several people and the recipient on every card (decision 0239).

Offline and 0/1. The chat.db fixture is test_imessage's: chat 3 is the group
"Weekend plans", with Sam and a boss in it. A send to a group chat id is
queued only when Mr Nair's own message names the group; every agent's card
names the contact and number, or the group.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from estate.runtime import agents, approvals
from estate.tools import imessage
from evals.deterministic.test_imessage import MUM
from evals.deterministic.test_imessage import messages as _chat_db
from evals.deterministic.test_texting import _alfred_gate, _denied, _run

messages = _chat_db   # the chat.db fixture, under the name the tests ask for

SKILL = Path(__file__).resolve().parents[2] / "skills" / "texting" / "SKILL.md"
GROUP = {"chat_id": 3, "body": "Hi all, it's Alfred. The table is booked for eight on Saturday."}


def _gate(tmp_path, said):
    gate = _alfred_gate(tmp_path)
    gate.user_message = said
    return gate


# ---- 1. a group needs its name in Mr Nair's message -------------------------------

@pytest.mark.parametrize("said", ["text Sam that the table is booked", "reply to her", ""])
def test_a_group_send_he_did_not_name_is_refused(tmp_path, messages, said):
    out = _gate(tmp_path, said).execute("send_imessage", dict(GROUP))
    assert out.startswith("Not queued: chat_id 3 is the group chat \"Weekend plans\"")
    assert approvals.Store(tmp_path).pending() == 0


@pytest.mark.parametrize("said", ["tell the weekend plans lot the table is booked",
                                  "send a text to the group", "reply in the weekend chat"])
def test_a_group_he_named_is_queued(tmp_path, messages, said):
    _gate(tmp_path, said).execute("send_imessage", dict(GROUP))
    assert approvals.Store(tmp_path).pending() == 1


def test_a_short_form_of_the_name_names_it(messages):
    assert imessage.group_unnamed(3, "reply in the week chat") == ""   # "week" names "Weekend"
    assert imessage.group_unnamed(3, "send a text to the family group") == ""   # "group" names one
    assert imessage.group_unnamed(3, "reply in the fam chat") != ""   # not this group's name


def test_a_to_beside_a_chat_id_does_not_skip_the_check(tmp_path, messages):
    out = _gate(tmp_path, "text Sam").execute("send_imessage", {**GROUP, "to": "sam@example.com"})
    assert out.startswith("Not queued: chat_id 3") and approvals.Store(tmp_path).pending() == 0
    assert "conversation 3 (Weekend plans)" in imessage.card({**GROUP, "to": MUM})


def test_a_longer_word_does_not_name_a_shorter_title(messages):
    assert "Not queued" in imessage.group_unnamed(3, "text the weekenders")


def test_a_group_of_sams_is_not_named_by_sams_name(messages):
    assert "Not queued" in imessage.group_unnamed(2, "text sam")   # chat 2 has no title


def test_a_one_person_send_needs_no_group_named(tmp_path, messages):
    _gate(tmp_path, "text Sam").execute("send_imessage", {"to": "sam@example.com", "body": "Alfred here. On my way."})
    assert approvals.Store(tmp_path).pending() == 1


def test_foxs_talk_turn_is_held_to_it_too(tmp_path, messages):
    from estate.runtime import texting

    class App:
        settings = type("S", (), {"home": tmp_path})()
        tracer = None
    hook = texting.hook(App(), agents.FOX, "text Sam")
    reason = _denied(_run(hook, "send_imessage", dict(GROUP)))
    assert "did not name a group" in reason and approvals.Store(tmp_path).pending() == 0


# ---- 2. the recipient on every card -----------------------------------------------

@pytest.mark.parametrize("agent", ["alfred", "fox", "oracle"])
def test_every_agents_card_names_the_contact_and_number(messages, agent):
    line = imessage.card({"to": MUM, "body": "On my way.", "agent": agent})
    assert f"Mum ({MUM})" in line


@pytest.mark.parametrize("agent", ["alfred", "fox"])
def test_every_agents_card_names_the_group(messages, agent):
    assert "conversation 3 (Weekend plans)" in imessage.card({**GROUP, "agent": agent})


# ---- 3. the skill says it ---------------------------------------------------------

def test_the_skill_has_the_register_and_group_rules():
    text = SKILL.read_text()
    for words in ("one main point", "no textspeak", "active sentences", "One person, one text",
                  "ask him in one line", "| He names several people at once |",
                  "| He names a person who is also in a group chat |",
                  "| He asks for a text with no message in it |",
                  "| He has not said what to reply |"):
        assert words in text, words
    assert text.index("in the second person") < text.index("one main point")
