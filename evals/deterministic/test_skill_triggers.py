"""DETERMINISTIC EVAL — skills load on the right messages, and only those.

A skill is chosen by keyword overlap (estate/memory/procedural/loader.py): it
loads when a message shares 2+ words of 3+ letters with its name +
description, at most two per turn, highest overlap first. Review of two skill
PRs (#149, #159) found the two ways that goes wrong:

  1. Precision. A description built on question words (why, what, should,
     for) matches almost any message. "why did Alex move our meeting" loaded
     a metric-anomaly skill, and 28 lines of Shapley decomposition rode along.
  2. Hijacking. A new skill ties an existing one on shared words, and the tie
     goes to folder order, not relevance — so "prep me for tomorrow's standup"
     loaded interview-prep ahead of meeting-prep.

Both checks run over EVERY skill in the repo, so a skill PR is covered without
its author writing any Python. MESSAGES is kept by reviewers: when a skill
lands, add a few messages it should answer.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from estate.memory.procedural.loader import SkillLoader

ROOT = Path(__file__).resolve().parents[2]
LOADER = SkillLoader([ROOT / "skills"])

HINT = ("Anchor the description on words specific to the skill's domain "
        "(DAU, interview, standup) — question words like why / what / should / "
        "for appear in almost every message.")

# Messages that should reach the plain loop with no skill at all. Keep this to
# things no reasonable skill would claim; anything borderline belongs in a
# per-skill decision, not here.
EVERYDAY = [
    "my weight dropped this month, why",
    "why did my package get delayed",
    "what caused the change to my flight",
    "what should I revise in this email",
    "what should I revise in my essay draft",
    "help me revise the pitch deck",
    "did I save the note about Alex",
    "remind me why I booked this",
    "what's the weather tomorrow",
    "tell me a joke",
    "thanks, that's all",
    "translate this sentence into French",
    "what is 17 times 23",
    "summarize this article for me",
    "who won the game last night",
]

# Each skill must be the FIRST one loaded for its own messages. With every
# skill loaded together, this is also what catches a new skill taking over an
# existing skill's messages.
MESSAGES = {
    "schedule-meeting": [
        "schedule coffee with Alex tomorrow at 9am",
        "book a call with Ian on Friday at 3pm",
        "put a dentist appointment on my calendar next Tuesday",
        "set up a meeting with the team on Monday",
    ],
    "meeting-prep": [
        "prep me for my call with Alex",
        "prep me for tomorrow's standup",
        "get me ready for the board meeting",
        "who am I meeting today",
        "brief me on my call with the investors",
        "what should I know before my meeting with Ian",
    ],
    "weekly-brief": [
        "brief me on my week",
        "what's on my week",
        "what should I focus on today",
        "how does my day look",
        "catch me up on this week",
        "give me my morning briefing",
    ],
    "da-anomaly-analysis": [
        "why did DAU drop last week",
        "GMV spiked yesterday, what caused it",
        "conversion rate fell 20%, help me with metric attribution",
        "retention dropped after the release",
    ],
    "interview-prep": [
        "prep me for my interview tomorrow",
        "I have a technical interview at Google on Friday",
        "help me practice behavioral interview questions",
        "mock interview me",
        "what should I revise for my placement interview",
    ],
    "research-report": [
        "research the competitors of mem0 and shared-memory.example",
        "research the market for AI note takers",
        "compare the pricing of Notion and Coda",
        "what funding have the competitors of muse.ai raised",
        # 2026-10-05: "save an audience brief" shared one word with the
        # description, so the turn saved five loose memories and no report
        "save an audience brief",
        "save a visibility snapshot",
        "save a report",
        "group what people ask for and save an audience brief to the Company brain",
    ],
    # decision 0058: "interview me" alone has one word of 3+ letters, so it
    # loads nothing; these are the phrasings that do.
    "first-interview": [
        "start my first interview",
        "run the onboarding interview",
        "continue my first interview",
        "let's do the intake interview",
    ],
    # decision 0230
    "texting": [
        "reply to Sana's text",
        "send a text to Rosa",
        "what did Mum's message say",
        "send an iMessage to Sam",
        "reply to rosa on the text of space presents give her ideas",   # request 69, 0235
        # decision 0239
        "text mum",
        "send a text to the family group",
        "reply in the fam chat",
    ],
}


# Decision 0021: near misses, messages that share a word with a skill and must
# still not load it. Every skill needs three of these and three in MESSAGES.
NOT_MESSAGES = {
    "schedule-meeting": [
        "prep me for my call with Alex",
        "what's on my calendar this week",
        "who did I have dinner with last Friday",
    ],
    "meeting-prep": [
        "schedule a meeting with Ian on Friday",
        "write a pitch deck for the investors",
        "who won the game last night",
    ],
    "weekly-brief": [
        "schedule lunch with Sam on Friday",
        "research the market for AI note takers",
        "brief me on my call with the investors",
    ],
    "da-anomaly-analysis": [
        "my weight dropped this month, why",
        "open the dashboard",
        "research the revenue of Notion",
    ],
    "interview-prep": [
        "prep me for my call with Alex",
        "what should I revise in this email",
        "practice piano tonight",
    ],
    "research-report": [
        "brief me on my week",
        "summarize this article for me",
        "save the note about Alex",
    ],
    "first-interview": [
        "mock interview me",
        "prep me for my interview tomorrow",
        "help me practice behavioral interview questions",
        "what's the first thing on my calendar",
        # the reviewer's near misses for the first wording (know, getting)
        "let me know when my interview is",
        "do you know what my first meeting is",
        "getting to know Alex, what should I ask",
        "I'm getting my first paycheck",
    ],
    "texting": [
        "translate this sentence into French",
        "summarize this article for me",
        "schedule coffee with Alex tomorrow at 9am",
    ],
}
COVERAGE = 3


def _loaded(message: str) -> list[str]:
    return [skill.name for skill in LOADER.match(message)]


@pytest.mark.parametrize("message", EVERYDAY)
def test_no_skill_loads_on_an_everyday_message(message):
    loaded = _loaded(message)
    assert loaded == [], f"{message!r} loaded {loaded}. {HINT}"


@pytest.mark.parametrize("skill,message", [(s, m) for s, ms in MESSAGES.items() for m in ms])
def test_each_skill_is_first_for_its_own_messages(skill, message):
    loaded = _loaded(message)
    assert loaded[:1] == [skill], (
        f"{message!r} should load {skill} first, got {loaded}. "
        "If another skill is first, one of the two descriptions is claiming "
        f"words that belong to the other. {HINT}"
    )


@pytest.mark.parametrize("skill,message", [(s, m) for s, ms in NOT_MESSAGES.items() for m in ms])
def test_a_near_miss_does_not_load_the_skill(skill, message):
    loaded = _loaded(message)
    assert skill not in loaded, (
        f"{message!r} should not load {skill}, got {loaded}. {HINT}")


def test_the_rosa_message_hints_send_imessage_not_send_message():
    from estate.app import hinted_tools  # noqa: PLC0415
    hinted = hinted_tools("reply to rosa on the text of space presents give her ideas")
    assert "send_imessage" in hinted and "read_imessages" in hinted
    assert "send_message" not in hinted


def test_every_skill_named_here_still_exists():
    """A renamed or deleted skill must not leave a table row passing vacuously."""
    real = {skill.name for skill in LOADER.skills}
    stale = sorted((set(MESSAGES) | set(NOT_MESSAGES)) - real)
    assert not stale, f"MESSAGES or NOT_MESSAGES names skills that no longer exist: {stale}"


def coverage_gaps(skills, should: dict, should_not: dict) -> list[str]:
    """A sentence for each skill with fewer than COVERAGE messages either way."""
    gaps = []
    for skill in sorted(s.name for s in skills):
        yes, no = len(should.get(skill, [])), len(should_not.get(skill, []))
        if yes < COVERAGE or no < COVERAGE:
            gaps.append(f"{skill} has {yes} should-load and {no} should-not-load messages; "
                        f"add at least {COVERAGE} of each to MESSAGES and NOT_MESSAGES "
                        "in evals/deterministic/test_skill_triggers.py")
    return gaps


def test_every_skill_has_three_messages_each_way():
    """Decision 0021: a skill's trigger is tested both ways, or it fails."""
    gaps = coverage_gaps(LOADER.skills, MESSAGES, NOT_MESSAGES)
    assert not gaps, "\n".join(gaps)


def test_a_skill_with_too_few_messages_is_named():
    from types import SimpleNamespace
    gaps = coverage_gaps([SimpleNamespace(name="new-skill")], {"new-skill": ["a", "b", "c"]}, {})
    assert gaps == [gaps[0]] and gaps[0].startswith("new-skill has 3 should-load and 0 should-not-load")
