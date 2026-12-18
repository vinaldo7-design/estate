"""A text, not a report, written to the person who reads it (decision 0238).

Offline and 0/1. The fixtures are approvals request 73 (evals/rosa_fixture.py):
a numbered report about Rosa, sent to Rosa. The check refuses it before any
approval card, the owner's good example passes, and ordinary texts that
mention another woman are not mistaken for it. A send with no `to` or no
`body` (request 71, {"query": "x"}) is refused before a card too.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from estate.memory.procedural import loader
from estate.runtime import agents, approvals
from estate.tools import imessage
from evals import rosa_fixture as rosa
from evals.deterministic.test_texting import _alfred_gate, _denied, _hook, _run

SKILL = Path(__file__).resolve().parents[2] / "skills" / "texting" / "SKILL.md"


# ---- 1. the skill says it ------------------------------------------------------

def test_the_skill_has_the_second_person_and_text_register_steps():
    text = SKILL.read_text()
    assert 'in the second person: "you", "your' in text
    assert "the way a person texts" in text and "400 characters" in text
    assert '| He says "tell her X" |' in text
    assert rosa.GOOD.split(",")[0] in text   # the good example, from request 73


def test_the_skill_still_validates():
    skill = loader._parse(SKILL)
    assert skill and skill.name == "texting" and loader.lint(skill) == []


# ---- 2. request 73 is refused, the good example passes ---------------------------

def test_request_73_is_refused_as_a_report():
    assert "list of more than 3" in imessage.register_problem(rosa.BAD)


@pytest.mark.parametrize("good", [rosa.GOOD, rosa.TELL_HER_GOOD])
def test_the_good_examples_pass(good):
    assert imessage.register_problem(good) == ""
    assert imessage.draft_problem(good) == ""


@pytest.mark.parametrize("phrase", ["Best first: the binoculars.", "This is the top pick.",
                                    "I haven't checked prices or stock.",
                                    "All figures are rough."])
def test_a_report_phrase_is_refused(phrase):
    assert "reads like a report" in imessage.register_problem(phrase)


def test_the_recipient_written_about_as_her_is_refused():
    assert '"her"' in imessage.register_problem(rosa.TELL_HER_BAD)
    one_line = "Ideas for her dad: binoculars. If she wants one gift, go for those."
    assert '"her"' in imessage.register_problem(one_line)


@pytest.mark.parametrize("body", [
    "Priya is coming too, she would like the window table.",
    "Your sister said she'd bring dessert, so no need to buy any.",
    "Sana says her dad is feeling much better.",
    "Mr Nair is running late, he would like to move to 7.30.",
    "Can you ask her dad if Sunday works? She would know.",
    "Three things for Saturday: 1. the cake, 2. candles, 3. a card.",
    "Priya says she'll come and she needs a lift.",
    "Sana says her dad is better and she can drive now.",
    "My top pick for Saturday is the Thai place.",
    "I haven't checked the diary yet, will let you know.",
    "That was the best first date ever.",
])
def test_ordinary_texts_that_mention_other_people_pass(body):
    assert imessage.register_problem(body) == ""


def test_a_group_text_is_not_held_to_the_one_person_rule():
    assert imessage.register_problem(rosa.TELL_HER_BAD, one_person=False) == ""


# ---- 3. refused before any approval card -----------------------------------------

def test_alfreds_request_73_is_refused_and_nothing_queued(tmp_path):
    out = _alfred_gate(tmp_path).execute("send_imessage", {"to": rosa.ROSA, "body": rosa.BAD})
    assert "the way a person texts" in out and approvals.Store(tmp_path).pending() == 0


def test_the_good_example_is_queued(tmp_path):
    body = f"Hi Rosa, it's Alfred. {rosa.GOOD}"   # the introduction the examples leave out (0262)
    _alfred_gate(tmp_path).execute("send_imessage", {"to": rosa.ROSA, "body": body})
    assert approvals.Store(tmp_path).pending() == 1


@pytest.mark.parametrize("args", [{"query": "x"}, {"to": rosa.ROSA}, {"body": "On my way."},
                                  {"to": " ", "body": "On my way."}])
def test_a_send_without_to_and_body_is_refused_before_a_card(tmp_path, args):
    ran = []
    out = _alfred_gate(tmp_path, runner=lambda *a, **k: ran.append(a)).execute("send_imessage", args)
    assert out.startswith("Not queued: send_imessage needs `to`")
    assert ran == [] and approvals.Store(tmp_path).pending() == 0


def test_request_71_from_fox_is_refused_before_a_card(tmp_path):
    reason = _denied(_run(_hook(tmp_path, agents.FOX), "send_imessage", {"query": "x"}))
    assert "called with query" in reason and approvals.Store(tmp_path).pending() == 0


def test_a_group_send_with_chat_id_and_body_is_queued(tmp_path):
    gate = _alfred_gate(tmp_path)
    gate.user_message = "tell the group the table is booked"   # a group must be named (0239)
    gate.execute("send_imessage", {"chat_id": 4, "body": "Alfred here. Table for four is booked."})
    assert approvals.Store(tmp_path).pending() == 1
