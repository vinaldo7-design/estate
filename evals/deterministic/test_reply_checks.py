"""DETERMINISTIC EVAL: the reply's last checks (decision 0019).

6. Claims need evidence: "I've sent it" with no send that ran gets a plain
   correction line; one that was only queued says it is waiting.
7. Channel shaping: a spoken reply gets short, plain text; a typed phone reply
   gets plain text, whole (decision 0237); history and the dashboard keep the
   full Markdown.
8. Sources: a turn that put memory facts in the prompt names them.
9. Delivered, not generated: a stopped, streamed turn keeps what was shown.
"""

from __future__ import annotations

import pytest

from estate.loop.agent import LoopResult
from estate.runtime import approvals, stop, style
from evals.helpers import ScriptedClient, make_alfred, response, text_block

GATE_NO = response([text_block('{"retrieve": false, "query": "", "reason": "test"}')])
QUEUED = approvals.QUEUED.format(id=7)


def _call(tool, output="Drafted to the outbox.", **args):
    return {"tool": tool, "args": args, "output": output}


# ---- 6. claims need evidence ------------------------------------------------


@pytest.mark.parametrize("reply, calls, says", [
    ("Done. I've sent the note to Sam.", [], "nothing was sent"),
    ("I have booked lunch with Raj for Friday.", [], "nothing was booked"),
    ("I've added it to your calendar.", [], "nothing was booked"),
    ("Right, I've saved that.", [], "nothing was saved"),
    ("The old fact has been deleted.", [], "nothing was deleted"),
    ("I've sent it to Sam.", [_call("send_message", QUEUED)], "waiting for your approval"),
    ("I've sent it.", [_call("send_message", "error: the outbox is full")], "nothing was sent"),
])
def test_an_unbacked_claim_gets_a_correction(reply, calls, says):
    note = approvals.claims_note(reply, calls)
    assert note.startswith("\n\nCorrection: ") and says in note


@pytest.mark.parametrize("reply, calls", [
    ("I've sent the note to Sam.", [_call("send_message")]),
    ("I've booked it.", [_call("create_event", "Event created")]),
    ("Saved.", []),                                        # no first-person claim
    ("Nothing was sent; shall I?", []),
    ("I haven't sent anything yet.", []),
    ("I'll send it tomorrow.", []),
    ("Deleted fact #3, as asked. I've deleted it.", [_call("manage_memory", "Deleted fact #3.",
                                                           action="delete")]),
    ("I've saved that.", [_call("mcp__alfred__save_note", "Saved to memory")]),
    # review: someone else's action, described, is not a claim
    ("The email was sent to you by Sarah.", []),
    ("The invoice has been booked by Sarah.", []),
    ("The event was removed by the organiser.", []),
    ("I saved you some time there.", []),
    ("I've sent it.", [_call("send_message", "Drafted: 'the build failed again' to Sam.")]),
    # decision 0027 follow-up: a quoted or reported claim is not Alfred's own
    ('You asked me to check "I\'ve sent it" lines.', []),
    ("The test reply `I've saved that` is caught.", []),
    ("A reply that says “I have booked lunch” gets a line.", []),
    ("He claimed I sent it, but I did not.", []),
])
def test_a_backed_or_absent_claim_is_left_alone(reply, calls):
    assert approvals.claims_note(reply, calls) == ""


@pytest.mark.parametrize("reply", [
    'The 6" gap is fine, and I\'ve sent it to Sam, "ok"',     # an unbalanced quote hides nothing
    "As I said, I've sent it.",                                # Alfred repeating his own claim
])
def test_a_claim_near_a_quote_or_a_said_is_still_caught(reply):
    assert "nothing was sent" in approvals.claims_note(reply, [])


REAL_REPLY = (
    "The same upgrade added the `search_memory` tool, date filters for phrases like \"last week\" "
    "or \"in November\", a check that flags any reply claiming I sent, booked, saved or deleted "
    "something without a tool call to back it, and shorter replies on voice and phone.\n\n"
    "**What was hard:** twelve older tests opened with \"hi\" or \"Evening, Alfred.\" and expected "
    "the old behaviour, so they had to be fixed. The reviewer also found three bugs, all fixed with "
    "new tests before the last commit:\n"
    "- Sentences like \"was sent to you by Sarah\" were wrongly flagged as false claims.\n"
    "- \"Since March\" gave only a one-month date range.\n"
)


def test_the_real_reply_that_described_the_check_gets_no_correction():
    """The 2026-12-08 dashboard reply ended "Correction: nothing was sent this turn."
    because it described the claim check and quoted its test cases."""
    assert approvals.claims_note(REAL_REPLY, []) == ""
    # and the same reply with a genuine unbacked claim added is still caught
    assert "nothing was saved" in approvals.claims_note(REAL_REPLY + "I've saved your notes.", [])


def test_a_turn_that_claims_a_send_it_never_made_says_so(tmp_path):
    client = ScriptedClient([GATE_NO, response([text_block("I've sent the invoice to Acme.")])])
    result = make_alfred(tmp_path / "home", client=client).respond("send the invoice to Acme")
    assert result.reply.startswith("I've sent the invoice to Acme.")
    assert "Correction: nothing was sent" in result.reply


# ---- 7. channel shaping -----------------------------------------------------

MARKDOWN = ("## Your week\n\n**Monday**: lunch with [Raj](https://example.com).\n\n"
            "| Day | Plan |\n|---|---|\n| Tue | `gym` |\n\n- one\n- two\n\n" + "More words. " * 200)


@pytest.mark.parametrize("channel, spoken", [("voice", False), ("phone", True)])
def test_a_spoken_reply_gets_short_plain_text(channel, spoken):
    out = style.for_channel(MARKDOWN, channel, spoken)
    assert len(out) <= style.SHORT["voice"]
    assert not any(mark in out for mark in ("**", "##", "|", "`", "](", "---"))
    assert "Monday: lunch with Raj." in out and "Tue, gym" in out
    assert out.endswith(style.SHORTENED)


def test_a_typed_phone_reply_is_plain_and_whole():
    """Decision 0237: the phone's typed chat is never cut."""
    out = style.for_channel(MARKDOWN, "phone")
    assert not any(mark in out for mark in ("**", "##", "|", "`", "](", "---"))
    assert style.SHORTENED not in out and out.endswith("More words.")


def test_the_dashboard_keeps_full_markdown():
    assert style.for_channel(MARKDOWN, "dashboard") == MARKDOWN
    assert style.for_channel("Short and plain.", "voice") == "Short and plain."


def test_a_voice_turn_is_shaped_and_history_keeps_the_markdown(tmp_path):
    client = ScriptedClient([GATE_NO, response([text_block("**Yes.** It is on `Friday`.")])])
    app = make_alfred(tmp_path / "home", client=client)
    result = app.respond("is it on friday", source="voice")
    assert result.reply == "Yes. It is on Friday."
    stored = app.conn.execute("SELECT content FROM chat_log WHERE role='assistant'").fetchone()[0]
    assert stored.startswith("**Yes.** It is on `Friday`.")


# ---- 8. sources -------------------------------------------------------------


def test_a_turn_that_used_memory_facts_names_them(tmp_path):
    gate_yes = response([text_block('{"retrieve": true, "query": "Raj", "reason": "a person"}')])
    client = ScriptedClient([gate_yes, response([text_block("Raj is your accountant.")])])
    app = make_alfred(tmp_path / "home", client=client)
    app.memory.facts.add("raj", "Raj is the owner's accountant")
    result = app.respond("who is Raj?")
    assert any("Raj is the owner's accountant" in s for s in result.sources)
    meta = app.conn.execute("SELECT meta FROM chat_log WHERE role='assistant'").fetchone()[0]
    assert "Raj is the owner's accountant" in meta


def test_a_turn_without_memory_has_no_sources(tmp_path):
    client = ScriptedClient([GATE_NO, response([text_block("Four.")])])
    assert make_alfred(tmp_path / "home", client=client).respond("what is 2+2?").sources == []


# ---- 9. delivered, not generated --------------------------------------------


def test_a_stopped_stream_keeps_what_was_delivered(tmp_path, monkeypatch):
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]))

    def turn(user_message, notify, stream, workshop=False):
        notify("text", {"delta": "Hello, "})
        notify("text", {"delta": "Master Na"})
        notify("stopped", {"iterations": 1, "tools": 0})
        # the plan route keeps the longer text it generated, shown or not
        return LoopResult(reply=stop.reply("Hello, Master Nair. Here is the rest nobody saw."))
    monkeypatch.setattr(app, "_run_full_turn", turn)
    result = app.respond("hello there, what is new?", stream=True)
    assert result.reply == stop.reply("Hello, Master Na")
    stored = app.conn.execute("SELECT content FROM chat_log WHERE role='assistant'").fetchone()[0]
    assert stored.startswith(stop.reply("Hello, Master Na"))
