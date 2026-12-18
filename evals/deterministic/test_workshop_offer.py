"""DETERMINISTIC EVAL: code work asked for in chat gets an offer, not a turn (decision 0035).

2026-12-08: an ordinary chat turn asked to "start piece 1" ran a whole turn to
say it had no files or shell and to send the message again with /workshop.
Now the dashboard answers such a message at once with one line and two
buttons, and runs nothing. Yes sends `/fox <message>` (decision 0072; it was
`/workshop`); No sends the message with `plain`, which runs an ordinary turn
that is not checked again. Alfred never starts a build himself.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.runtime import workshop_offer

ROOT = Path(__file__).resolve().parents[2]

CODE_WORK = [
    "fix the bug in the gate",
    "run the evals",
    "Start piece 1 now please",
    "Can you rename estate/app.py to main.py",
    "add a test for the consolidation step",
    "update the dashboard view for memory",
    "edit config.py to use haiku",
]
ORDINARY = [
    "add an event to my calendar for 3pm",
    "what does the gate do?",
    "How do I run the evals?",
    "build a playlist for my run",
    "remind me to call mum",
    "delete the dentist event",
    "write a note about OneMap tokens",
    "check my calendar",
    "/workshop fix the bug",
    "",
]


@pytest.mark.parametrize("message", CODE_WORK)
def test_code_work_is_offered(message):
    assert workshop_offer.asks(message)


@pytest.mark.parametrize("message", ORDINARY)
def test_everything_else_is_an_ordinary_turn(message):
    assert not workshop_offer.asks(message)


def test_the_offer_is_one_line_and_what_each_button_sends():
    done = workshop_offer.offer("  fix the bug in the gate ")
    assert done["reply"] == "That's work for Fox, sir. Shall I pass it to him?"
    # decision 0072: Yes goes to Fox; nothing offers /workshop any more
    assert done["offer"] == {"fox": "/fox fix the bug in the gate",
                             "plain": "fix the bug in the gate"}


# ---- the dashboard's door ------------------------------------------------------

class _Agent:
    settings = SimpleNamespace(model="m", small_model="s", provider="p")
    session = SimpleNamespace(session_id="thread-1")

    def __init__(self):
        self.calls = []

    def respond(self, message, observer, source, stream, **_):
        self.calls.append((message, source))
        return SimpleNamespace(reply=f"answer to {message}", tool_calls=[], iterations=1)


@pytest.fixture
def dash(monkeypatch):
    from estate.ops import browser_agent, dashboard

    agent = _Agent()
    monkeypatch.setattr(dashboard, "get_agent", lambda: agent)
    monkeypatch.setattr(browser_agent, "current", lambda: agent)
    monkeypatch.setattr(dashboard, "maybe_rotate_session", lambda a: None)
    monkeypatch.setattr(dashboard, "_switched", lambda a: False)
    return dashboard, agent


def _done(dashboard, message, **kw):
    got = []
    dashboard.chat_stream(message, lambda k, ev: got.append(ev) if k == "done" else None, **kw)
    return got[-1]


def test_a_typed_ask_for_code_work_is_offered_and_runs_nothing(dash):
    dashboard, agent = dash
    done = _done(dashboard, "fix the bug in the gate")
    assert done["offer"]["fox"] == "/fox fix the bug in the gate"
    assert agent.calls == []


def test_no_runs_the_message_as_an_ordinary_turn(dash):
    dashboard, agent = dash
    done = _done(dashboard, "fix the bug in the gate", plain=True)
    assert "offer" not in done and agent.calls == [("fix the bug in the gate", "dashboard")]


@pytest.mark.parametrize("kw", [{"source": "voice", "spoken": True}, {"source": "phone"}])
def test_a_call_or_the_phone_is_never_offered(dash, kw):
    # no buttons to press there: the turn runs as before
    dashboard, agent = dash
    done = _done(dashboard, "run the evals", **kw)
    assert "offer" not in done and [m for m, _ in agent.calls] == ["run the evals"]


def test_an_ordinary_message_runs_as_before(dash):
    dashboard, agent = dash
    assert "offer" not in _done(dashboard, "check my calendar")
    assert agent.calls == [("check my calendar", "dashboard")]


# ---- the chat card -------------------------------------------------------------

RENDER_JS = (ROOT / "estate" / "ops" / "static" / "js" / "render.js").read_text()


def test_the_card_has_yes_and_no_and_each_is_answered_once():
    assert "${offerButtons(t)}" in RENDER_JS
    body = RENDER_JS[RENDER_JS.index("function offerSend"):]
    body = body[:body.index("\n}\n")]
    assert "input.value = fox ? t.offer.fox : t.offer.plain; autogrow(input);" in body
    assert "chatPlainNext = !fox;" in body and "t.offer = null;" in body
    assert not re.search(r"[\"'`]/workshop\b", RENDER_JS)   # nothing sends it
    assert re.search(r"\.\.\.\(chatPlainNext \? \{plain: true\} : \{\}\)\};\n  chatPlainNext = false;",
                     RENDER_JS)
