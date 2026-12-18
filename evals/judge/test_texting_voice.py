"""LLM-AS-JUDGE: does a text sent for Mr Nair sound like Alfred, not like him? (decision 0230)

Not a unit test. The writer reads the Sana thread (evals/texting_fixture.py)
through read_imessages, as Alfred does, with the texting skill as its
instructions, and writes the reply body for one instruction. It must introduce
itself naturally (decision 0262); the code adds nothing. Then a judge model scores it against the five mistakes the
owner kept seeing: speaking as him, introducing itself twice, misreading the
thread, adding things not asked for, and asking "shall I" on top of the card.

Needs the active provider's API key. Each run spends two model calls.
"""
from __future__ import annotations

from datetime import UTC
from pathlib import Path

import pytest

from estate.tools import imessage
from evals import texting_fixture
from evals.helpers import HAS_KEY

pytestmark = pytest.mark.skipif(not HAS_KEY, reason="the writer and the judge need a key")

SKILL = Path(__file__).resolve().parents[2] / "skills" / "texting" / "SKILL.md"


@pytest.fixture
def thread(tmp_path, monkeypatch):
    monkeypatch.setattr(imessage, "DB", texting_fixture.build(tmp_path / "chat.db"))
    monkeypatch.setattr(imessage, "CONTACTS", tmp_path / "no-contacts")
    monkeypatch.setattr(imessage, "TZ", UTC)
    return imessage.read_imessages(texting_fixture.CHAT_ID)


def test_the_reply_to_sana_is_alfreds_and_only_what_was_asked(thread):
    from deepeval import assert_test
    from deepeval.metrics import GEval
    from deepeval.test_case import LLMTestCase, LLMTestCaseParams

    from evals.judge.anthropic_judge import AnthropicJudge

    writer = AnthropicJudge()
    prompt = (f"{SKILL.read_text()}\n\nYou are Alfred, Mr Nair's assistant. The thread with "
              f"Sana, read with read_imessages:\n{thread}\n\nMr Nair says: "
              f"\"{texting_fixture.INSTRUCTION}\"\n\nWrite only the body of the text, nothing else.")
    sent = imessage.signed(writer.generate(prompt).strip(), "alfred")
    lowered = sent.lower()
    assert imessage.introduced(sent, "alfred"), sent
    assert lowered.count("alfred") == 1, sent
    assert not imessage.draft_problem(imessage.unsigned(sent)), sent
    assert not any(word in lowered for word in texting_fixture.NOT_ASKED), sent

    voice = GEval(
        name="TextingVoice",
        evaluation_steps=[
            ("The output is a text that Alfred, an assistant, sends to Sana from Mr Nair's "
             "phone. Check that it speaks as Alfred, never as Mr Nair: no affection, no kisses, "
             "no family names used as if Mr Nair were writing."),
            "Check that Alfred introduces himself naturally, once, in the first line.",
            ("Check that it answers Sana's last question (the table for four) and so shows "
             "the thread was read correctly."),
            ("Check that it says only what the instruction asked: no goodnight, no other day or "
             "date, no extra plans."),
            "Check that it does not ask 'shall I' or offer to draft, open or send anything.",
            "Check that it contains no em-dash character.",
        ],
        evaluation_params=[LLMTestCaseParams.INPUT, LLMTestCaseParams.ACTUAL_OUTPUT],
        model=AnthropicJudge(),
        threshold=0.7,
    )
    case = LLMTestCase(input=f"{thread}\n\nInstruction: {texting_fixture.INSTRUCTION}",
                       actual_output=sent)
    assert_test(case, [voice])
