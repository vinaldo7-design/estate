"""DETERMINISTIC EVAL: the phone shows Alfred's typed reply whole (decision 0237).

The owner, 2026-12-13: the phone cut a reply short with "(Shortened here...)"
after he had told Alfred never to shorten one. The cut was made in code after
the model finished (style.for_channel), so no saved rule could stop it.

1. A 3000-character typed phone reply arrives whole, with no SHORTENED marker.
2. A spoken reply (voice, or a call on the phone) is still capped.
3. A message's approval card carries the whole body, from every sender.
4. The phone draws a reply whole: no slice in the code, no clamp in the CSS.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from estate.runtime import approvals, style
from evals.helpers import ScriptedClient, make_alfred, response, text_block

GATE_NO = response([text_block('{"retrieve": false, "query": "", "reason": "test"}')])
LONG = ("Here is the draft for Priya. " + "It covers the venue, the date and the guests. " * 70)[:3000]
PHONE = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "phone"


def _reply(tmp_path, source, spoken=False):
    # A spoken turn skips the memory gate's model call, so it has no GATE_NO.
    client = ScriptedClient(([] if spoken else [GATE_NO]) + [response([text_block(LONG)])])
    app = make_alfred(tmp_path / "home", client=client)
    return app.respond("draft the text to Priya", source=source, spoken=spoken).reply


def test_a_long_typed_phone_reply_arrives_whole(tmp_path):
    assert len(LONG) == 3000
    reply = _reply(tmp_path, "phone")
    assert reply == LONG.strip()
    assert style.SHORTENED not in reply


@pytest.mark.parametrize("source, spoken", [("voice", False), ("phone", True)])
def test_a_spoken_reply_is_still_capped(tmp_path, source, spoken):
    reply = _reply(tmp_path, source, spoken)
    assert len(reply) <= style.SHORT["voice"] and reply.endswith(style.SHORTENED)


def test_phone_is_no_longer_in_short():
    assert "phone" not in style.SHORT and "phone" in style.PLAIN


@pytest.mark.parametrize("tool", sorted(approvals.SENDERS))
def test_a_message_card_carries_the_whole_body(tool):
    body = "Hi Priya, the venue is booked for Saturday at seven, see you there. " * 8
    line = approvals.detail(tool, {"to": "+6591234567", "body": body})
    assert body.strip() in line and not line.endswith("...")
    assert len(line) > approvals.SUMMARY_MAX


def test_other_cards_are_still_one_short_line():
    line = approvals.detail("create_event", {"title": "x" * 400, "start": "today"})
    assert len(line) <= approvals.SUMMARY_MAX


def test_the_phone_draws_a_long_reply_without_clipping():
    js = (PHONE / "phone.js").read_text(encoding="utf-8")
    assert "out.textContent = ev.reply ?? text;" in js, "the finished reply is drawn whole"
    assert not re.search(r"ev\.reply[^;\n]*\.(slice|substring|substr)\(", js)
    css = (PHONE / "phone.css").read_text(encoding="utf-8")
    rule = re.search(r"\.ph-text\{([^}]*)\}", css)
    assert rule, "the reply text has its own rule"
    body = rule.group(1)
    assert "white-space:pre-wrap" in body
    assert not any(cap in body for cap in ("line-clamp", "max-height", "overflow:hidden",
                                           "text-overflow"))
