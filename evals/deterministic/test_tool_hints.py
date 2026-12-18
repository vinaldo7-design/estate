"""DETERMINISTIC EVAL: a tool his words point at is loaded for that turn (decision 0130).

With tools on demand (decision 0100) a turn that needs a tool outside the
core spends one model call finding it. A hint in the message loads it up
front for that one turn.
"""

from __future__ import annotations

import pytest

from estate import app as alfred_app
from estate.app import CORE_TOOLS, TOOL_HINTS, hinted_tools
from evals.helpers import make_alfred


@pytest.mark.parametrize(("message", "expected"), [
    ("Book dentist tomorrow at 3pm for an hour.", {"create_event"}),
    ("What's on my calendar tomorrow?", {"create_event", "list_events"}),
    ("Jot a note: the plumber comes Friday", {"save_note"}),
    ("How is Fox getting on?", {"pass_to_fox", "forward", "builds"}),
    ("Use opus for this one", {"choose_model"}),
    ("Hello Alfred", set()),
    ("What is the capital of Peru?", set()),
    ("I read a textbook about notebooks", set()),            # whole words only
    # decision 0235: texting hints the iMessage tools, never send_message
    ("reply to rosa on the text of space presents give her ideas", {"read_imessages", "send_imessage"}),
    ("Reply to Sana for me", {"read_imessages", "send_imessage"}),
    ("send an iMessage to Sam", {"read_imessages", "send_imessage"}),
    ("text Mum that I landed", {"read_imessages", "send_imessage"}),
    ("reply to the email from the landlord", set()),
    ("put a draft in the outbox for the landlord", {"send_message"}),
])
def test_a_message_hints_the_tools_its_words_name(message, expected):
    assert set(hinted_tools(message)) == expected


def test_every_hint_names_a_real_tool_outside_the_core(tmp_path, monkeypatch):
    from estate.tools import imessage  # noqa: PLC0415
    monkeypatch.setattr(imessage, "readable", lambda path=None: True)   # the iMessage tools register
    names = {s["name"] for s in make_alfred(tmp_path, client=object()).tools.schemas()}
    assert set(TOOL_HINTS) <= names, set(TOOL_HINTS) - names
    assert not set(TOOL_HINTS) & set(CORE_TOOLS)
    assert all(h == h.lower() and h.strip() == h for hints in TOOL_HINTS.values() for h in hints)


def test_a_hinted_tool_rides_with_the_core_on_a_plan_turn(tmp_path, monkeypatch):
    seen = []

    def run_turn(client, **kw):
        seen.append(kw["core"])
        raise RuntimeError("stop here")

    monkeypatch.setattr(alfred_app.plan_route, "run_turn", run_turn)
    alfred = make_alfred(tmp_path, client=object(), provider="claude-plan")
    for message in ("Book the dentist", "Hello Alfred"):
        with pytest.raises(RuntimeError, match="stop here"):
            alfred._run_plan_turn("system", [{"role": "user", "content": message}],
                                  alfred.tools, lambda kind, ev: None, False)
    assert seen == [(*CORE_TOOLS, "create_event"), CORE_TOOLS]
