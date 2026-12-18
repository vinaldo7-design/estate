"""Decision 0208: a text drafted on a call is read once, asked for once, and
"Sent, sir." is said only after the send returned and said it went.

The call of 12 Dec 2026, 00:32 SGT (approval request 31, a text to Avery):
Alfred described the draft, then the ask read its address and its opening
words again, the yes was answered "Done." whatever the send did, and on the
next turn he asked a second time whether to send a text already sent, because
his conversation never heard the verdict. Each case below pins one of those.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from estate.gateway import call
from estate.ops import dashboard
from estate.runtime import approvals, style
from estate.tools import imessage

ROOT = Path(__file__).resolve().parents[2]
SUMMARY = ("Send iMessage to amey@example.com: Hi Avery, it's Alfred, Mr Nair's assistant. Here are "
           "the details of the local model test run on the Mac Studio (report dated 11 Dec). The que...")
REQUEST = {"id": 31, "tool": "send_imessage", "summary": SUMMARY}


# ---- asked once ------------------------------------------------------------------

def test_a_draft_his_reply_just_described_is_asked_with_the_question_alone():
    assert call.ask_line(REQUEST, fresh=True) == "Shall I send it, sir?"
    assert call.ask_line({"id": 4, "tool": "create_event", "summary": "Dinner at 8."},
                         fresh=True) == "Shall I go ahead, sir?"


def test_an_older_send_is_named_by_its_recipient_never_its_text():
    line = call.ask_line(REQUEST)
    assert line == "This one needs your yes: Send iMessage to amey@example.com. Shall I go ahead?"
    assert "Hi Avery" not in line and "..." not in line


def test_other_writes_are_still_named_in_full():
    line = call.ask_line({"id": 4, "summary": "create_event: Dinner at 8."})
    assert line == "This one needs your yes: create_event: Dinner at 8. Shall I go ahead?"


def test_both_doors_say_which_writes_this_turn_queued():
    phone = (ROOT / "estate/ops/static/phone/phone.js").read_text()
    desk = (ROOT / "estate/ops/static/js/call.js").read_text()
    assert "PHC.fresh.add(ev.id)" in phone and "fresh: PHC.fresh.has(next.id)" in phone
    assert "callFresh.add(ev.id)" in desk and "fresh: callFresh.has(next.id)" in desk
    for server in ("estate/ops/dashboard.py", "estate/ops/phone.py"):
        assert 'call.ask_line(ask, bool(payload.get("fresh")))' in (ROOT / server).read_text()


def test_the_call_prompt_says_describe_once_and_never_ask():
    assert "never read it out and never ask whether to send it" in style.CALL_ASKS


# ---- "Sent, sir." only when it went ---------------------------------------------

def test_sent_is_said_only_when_the_send_reports_it_went():
    went = imessage.SENT.format(to="amey@example.com", body="Hi, it's Alfred.")
    assert call.done_line("send_imessage", went) == "Sent, sir."
    blocked = imessage.NOT_SENT.format(why="Messages did not answer within 10 seconds")
    assert call.done_line("send_imessage", blocked).startswith("That didn't send, sir.")
    assert "Automation" in call.done_line("send_imessage", imessage.NO_AUTOMATION)
    assert call.done_line("save_note", "Saved here.") == "Done, sir."
    assert call.done_line("save_note", "Error running save_note: boom").startswith("That didn't go through")


def _verdict(monkeypatch, result: str) -> dict:
    row = {"id": 31, "tool": "send_imessage", "status": "approved", "result": result}
    monkeypatch.setattr(dashboard, "approval_verdict", lambda rid, verb, body: {"ok": True, "request": row})
    return dashboard.call_verdict({"id": 31, "text": "yes, send it"})


def test_a_spoken_yes_is_answered_by_what_the_send_did(monkeypatch):
    assert _verdict(monkeypatch, imessage.SENT.format(to="x", body="y"))["line"] == "Sent, sir."
    failed = _verdict(monkeypatch, imessage.NOT_SENT.format(why="exit 1"))
    assert failed["line"].startswith("That didn't send, sir.") and "Sent, sir." not in failed["line"]


# ---- a blocked send fails fast ---------------------------------------------------

def test_a_send_that_hangs_gives_up_in_seconds_and_says_so(monkeypatch):
    assert imessage.SEND_SECONDS <= 10
    seen = {}

    def hung(cmd, **kw):
        seen["timeout"] = kw.get("timeout")
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))

    monkeypatch.setattr(imessage.subprocess, "run", hung)
    out = imessage.send_imessage(to="+6591234567", body="Hello")
    assert seen["timeout"] == imessage.SEND_SECONDS
    assert out.startswith("Messages did not send it") and "within 10 seconds" in out
    assert call.done_line("send_imessage", out).startswith("That didn't send, sir.")


# ---- the next turn knows ---------------------------------------------------------

class _Session:
    def __init__(self):
        self.added = []

    def add_exchange(self, user, reply, source=""):
        self.added.append((user, reply, source))


def test_the_verdict_joins_his_conversation(tmp_path):
    store = approvals.Store(tmp_path)
    rid = store.queue("send_imessage", {"to": "amey@example.com", "body": "Hi Avery"})
    sent = imessage.SENT.format(to="amey@example.com", body="Hi Avery, it's Alfred.")
    row = approvals.decide(tmp_path, rid, "approve", lambda tool, args, origin: sent)
    agent = type("A", (), {"session": _Session()})()
    dashboard._verdict_in_window(agent, row)
    (said, done, source), = agent.session.added
    assert said == f"[Request {rid}, send_imessage: approved]"
    assert done.startswith("Sent to amey@example.com")
    assert source == dashboard.VERDICT_SOURCE


def test_a_verdict_row_is_never_consolidated_into_his_memory(tmp_path):
    from estate.db import connect
    from estate.memory import log_chat_row

    conn = connect(tmp_path)
    conn.execute("CREATE TABLE IF NOT EXISTS chat_log (id INTEGER PRIMARY KEY, role TEXT, content TEXT, "
                 "consolidated INTEGER DEFAULT 0, session_id TEXT, created_at TEXT, source TEXT, meta TEXT)")
    log_chat_row(conn, "[Request 31, send_imessage: approved]", "Sent to x", source=dashboard.VERDICT_SOURCE)
    assert {r[0] for r in conn.execute("SELECT consolidated FROM chat_log")} == {1}
