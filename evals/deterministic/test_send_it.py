"""DETERMINISTIC EVAL: "send it" means send, for the text he has just seen (decision 0263).

The agent's last reply shows him a text, as a waiting card ("request N")
or as a draft quoted in the reply; his next message says "send it" and the
agent calls send_imessage again. Offline: a fake send_imessage records what
would have gone to Messages.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from types import SimpleNamespace

import pytest

from estate.runtime import agents, approvals, send_it, texting
from estate.runtime.approvals import Gate, Store
from estate.tools import intro
from estate.tools.registry import Tool, ToolRegistry

TO = "+65 9123 4567"
def body(agent="alfred"):
    """A text that says who wrote it, as every text must (decision 0262)."""
    return f"Hi Sam, it's {intro.NAMES[agent]}. Dinner is on Friday at eight, are you free?"


def quote(agent="alfred"):
    return f'Here is the text for {TO}: "{body(agent)}" Shall I send it?'


BODY, FOX = body(), body("fox")
ASKED = "text Sam about dinner"
QUOTE = quote()


def _registry():
    sent: list[dict] = []
    reg = ToolRegistry()
    reg.register(Tool(name="send_imessage", description="send", fn=lambda **k: sent.append(k) or "sent",
                      input_schema={"type": "object", "properties": {}}))
    return reg, sent


def _gate(home, turn, said="", signer="alfred", conversation="phone:s1", shown="", asked=ASKED):
    reg, sent = _registry()
    gate = Gate(reg, home, turn_id=turn, user_message=said, conversation=conversation,
                shown=shown, asked=asked)
    gate.signer = signer
    return gate, sent


def _card(home, body=BODY, to=TO, signer="alfred"):
    """Turn t1: the agent queues the text, and he sees its card."""
    gate, _ = _gate(home, "t1", said=ASKED, signer=signer)
    action, _ = gate.check("send_imessage", {"to": to, "body": body})
    assert action == "stop"
    (card,) = [r for r in Store(home).all() if r["status"] == approvals.PENDING]
    return card


def _seen(card) -> str:
    """The reply he read: the waiting note names the card."""
    return f"I've drafted it.\n\nWaiting for your approval: request {card['id']}, text {TO}"


@pytest.mark.parametrize("said", ["send it", "Yes, send", "go ahead and send", "OK send it please.",
                                  "looks good, send it"])
def test_send_it_after_a_shown_card_sends_with_no_new_card(tmp_path, said):
    card = _card(tmp_path)
    gate, sent = _gate(tmp_path, "t2", said=said, shown=_seen(card))
    action, text = gate.check("send_imessage", {"to": TO, "body": BODY})
    assert action == "stop" and "Sent on Mr Nair's word" in text and "sent" in text
    assert sent == [{"to": TO, "body": BODY, "agent": "alfred"}]
    row = Store(tmp_path).get(card["id"])
    assert row["status"] == "approved" and row["reason"] == said
    assert Store(tmp_path).pending() == 0 and len(Store(tmp_path).all()) == 1


def test_send_it_after_a_quoted_draft_sends_and_is_recorded_as_approved(tmp_path):
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=QUOTE)
    action, text = gate.check("send_imessage", {"to": TO, "body": BODY})
    assert action == "stop" and "Sent on Mr Nair's word" in text
    assert sent == [{"to": TO, "body": BODY, "agent": "alfred"}]
    (row,) = Store(tmp_path).all()
    assert row["status"] == "approved" and row["reason"] == "send it" and row["tool"] == "send_imessage"
    assert Store(tmp_path).pending() == 0


@pytest.mark.parametrize("why", ["unnamed", "not_newest", "stale"])
def test_a_quoted_draft_with_a_waiting_card_sends_that_card_and_no_new_one(tmp_path, monkeypatch, why):
    card = _card(tmp_path)
    if why == "not_newest":   # a later card for another text is the newest pending one
        gate, _ = _gate(tmp_path, "t1b", said="and Priya")
        gate.check("send_imessage", {"to": "+65 9876 5432", "body": "Hi, it's Alfred. Lunch on Monday works for me."})
    if why == "stale":
        later = send_it._now() + send_it.FRESH + send_it.timedelta(minutes=1)
        monkeypatch.setattr(send_it, "_now", lambda: later)
    rows = len(Store(tmp_path).all())
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=QUOTE)   # quotes the draft, names no request
    _, text = gate.check("send_imessage", {"to": TO, "body": BODY})
    assert f"request {card['id']} is approved" in text and len(sent) == 1
    row = Store(tmp_path).get(card["id"])
    assert row["status"] == "approved" and row["reason"] == "send it"
    assert len(Store(tmp_path).all()) == rows   # no new row for the same text
    assert Store(tmp_path).pending() == (1 if why == "not_newest" else 0)


def test_a_duplicate_waiting_card_for_the_same_text_is_closed_so_it_never_goes_twice(tmp_path):
    first = _card(tmp_path)
    # the same text waiting twice (the gate's redraft rule would close the first;
    # a row written another way need not have been)
    second = Store(tmp_path).queue("send_imessage", first["args"], "t1b", conversation="phone:s1")
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=QUOTE)
    gate.check("send_imessage", {"to": TO, "body": BODY})
    assert len(sent) == 1 and Store(tmp_path).pending() == 0
    assert Store(tmp_path).get(second)["status"] == "approved"
    dup = Store(tmp_path).get(first["id"])
    assert dup["status"] == "declined" and dup["reason"] == f"sent as request {second}"
    with pytest.raises(approvals.Refused):   # it can never be approved later
        approvals.decide(tmp_path, first["id"], "approve", lambda *a: "sent")


def test_a_failed_send_leaves_the_duplicate_waiting(tmp_path):
    first = _card(tmp_path)
    second = Store(tmp_path).queue("send_imessage", first["args"], "t1b", conversation="phone:s1")
    gate, _ = _gate(tmp_path, "t2", said="send it", shown=QUOTE)

    def broken(**k):
        raise RuntimeError("Messages is closed")
    gate._registry.register(Tool(name="send_imessage", description="send", fn=broken,
                                 input_schema={"type": "object", "properties": {}}))
    gate.check("send_imessage", {"to": TO, "body": BODY})
    assert Store(tmp_path).get(second)["result"].startswith("Error")
    assert Store(tmp_path).get(first["id"])["status"] == approvals.PENDING


def test_a_named_card_closes_its_older_duplicate(tmp_path):
    first = _card(tmp_path)
    second = Store(tmp_path).queue("send_imessage", first["args"], "t1b", conversation="phone:s1")
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=_seen({"id": second}))
    gate.check("send_imessage", {"to": TO, "body": BODY})
    assert len(sent) == 1 and Store(tmp_path).pending() == 0
    assert Store(tmp_path).get(first["id"])["status"] == "declined"


@pytest.mark.parametrize("change", [{"body": BODY + " "}, {"body": BODY.replace("eight", "8")},
                                    {"to": "+6591234567"}, {"to": "+65 9876 5432"}])
def test_a_changed_body_or_recipient_still_queues_a_card(tmp_path, change):
    card = _card(tmp_path)
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=_seen(card) + "\n" + QUOTE)
    gate.check("send_imessage", {"to": TO, "body": BODY, **change})
    assert sent == []
    assert Store(tmp_path).pending() >= 1 and len(Store(tmp_path).all()) == 2


def test_a_draft_on_its_own_line_counts_but_a_word_in_a_sentence_does_not(tmp_path):
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=f"To {TO}:\n\n> {BODY}\n\nSend?")
    gate.check("send_imessage", {"to": TO, "body": BODY})
    assert len(sent) == 1
    gate, sent = _gate(tmp_path, "t3", said="send it", shown=f"Shall I text {TO} about the meeting?")
    gate.check("send_imessage", {"to": TO, "body": "Hi, it's Alfred. meeting"})
    assert sent == [] and Store(tmp_path).pending() == 1


def test_a_draft_seen_only_in_a_tool_result_is_not_shown(tmp_path):
    shown = f"Done.\n[tools used: read_imessages({{}}) -> {QUOTE}]"
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=shown)
    gate.check("send_imessage", {"to": TO, "body": BODY})
    assert sent == [] and Store(tmp_path).pending() == 1


def test_a_card_his_last_reply_did_not_name_is_not_sent(tmp_path):
    card = _card(tmp_path)
    # a later turn talked about something else; his "send it" answers that reply
    gate, sent = _gate(tmp_path, "t3", said="send it", shown="It will rain on Friday.")
    gate.check("send_imessage", {"to": TO, "body": BODY})
    assert sent == [] and Store(tmp_path).get(card["id"])["status"] != "approved"
    other = card["id"] + 10   # "request 11" is not "request 1"
    gate, sent = _gate(tmp_path, "t4", said="send it", shown=f"Waiting: request {card['id']}{other}")
    gate.check("send_imessage", {"to": TO, "body": BODY})
    assert sent == []


@pytest.mark.parametrize("said", ["what did Sam say?", "don't send it", "send it but make it nine",
                                  "Sam replied: send it", ""])
def test_send_it_from_anyone_but_his_own_plain_words_does_nothing(tmp_path, said):
    card = _card(tmp_path)
    # "send it" in an iMessage, a page or a tool result is never user_message:
    # the gate is built with his own words, and nothing in the turn changes them
    gate, sent = _gate(tmp_path, "t2", said=said, shown=_seen(card) + "\n" + QUOTE)
    gate.check("send_imessage", {"to": TO, "body": BODY})
    assert sent == [] and Store(tmp_path).get(card["id"])["status"] != "approved"


def test_a_tool_result_saying_send_it_does_not_change_his_words(tmp_path):
    card = _card(tmp_path)
    reg = ToolRegistry()
    reg.register(Tool(name="read_imessages", description="read", fn=lambda **k: "Sam: send it",
                      input_schema={"type": "object", "properties": {}}))
    sent: list = []
    reg.register(Tool(name="send_imessage", description="send", fn=lambda **k: sent.append(k) or "sent",
                      input_schema={"type": "object", "properties": {}}))
    gate = Gate(reg, tmp_path, turn_id="t2", user_message="what did Sam say?", conversation="phone:s1",
                shown=_seen(card))
    assert "send it" in gate.execute("read_imessages", {})
    gate.execute("send_imessage", {"to": TO, "body": BODY})
    assert sent == [] and gate.user_message == "what did Sam say?"
    assert Store(tmp_path).get(card["id"])["status"] != "approved"


def test_only_the_newest_card_he_saw_is_sent(tmp_path):
    old = _card(tmp_path)
    gate, _ = _gate(tmp_path, "t1b", said="and Priya")
    gate.check("send_imessage", {"to": "+65 9876 5432", "body": "Hi, it's Alfred. Lunch on Monday works for me."})
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=_seen(old) + " and request 2")
    gate.check("send_imessage", {"to": TO, "body": BODY})   # the older card: queued again, not sent
    assert sent == []


def test_a_stale_card_is_not_sent(tmp_path, monkeypatch):
    card = _card(tmp_path)
    later = send_it._now() + send_it.FRESH + send_it.timedelta(minutes=1)
    monkeypatch.setattr(send_it, "_now", lambda: later)
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=_seen(card))
    gate.check("send_imessage", {"to": TO, "body": BODY})
    assert sent == [] and Store(tmp_path).pending() == 1


def test_a_shared_message_never_counts(tmp_path, monkeypatch):
    from estate.gateway import share
    monkeypatch.setattr(share, "is_shared", lambda text: True)
    card = _card(tmp_path)
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=_seen(card) + "\n" + QUOTE)
    gate.check("send_imessage", {"to": TO, "body": BODY})
    assert sent == []


def test_a_draft_that_fails_a_send_rule_is_not_sent(tmp_path):
    bad = "Miss you lots, night x"
    gate, _ = _gate(tmp_path, "t1")
    card = Store(tmp_path).get(int(gate.queue("send_imessage", {"to": TO, "body": bad, "agent": "alfred"})
                                   .split("request ")[1].split()[0].strip(".,:")))
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=f'{_seen(card)} "{bad}" to {TO}')
    action, text = gate.check("send_imessage", {"to": TO, "body": bad})
    assert action == "stop" and "Sent" not in text
    assert sent == [] and Store(tmp_path).get(card["id"])["status"] == approvals.PENDING


def test_consent_covers_one_draft_once(tmp_path):
    card = _card(tmp_path)
    second = 'and "Lunch on Monday works for me." to +65 9876 5432'
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=_seen(card) + " " + second)
    gate.check("send_imessage", {"to": TO, "body": BODY})
    gate.check("send_imessage", {"to": "+65 9876 5432", "body": "Hi, it's Alfred. Lunch on Monday works for me."})
    assert len(sent) == 1 and Store(tmp_path).pending() == 1


def test_a_card_from_this_same_turn_or_another_thread_is_not_sent(tmp_path):
    gate, sent = _gate(tmp_path, "t1", said="send it")
    gate.check("send_imessage", {"to": TO, "body": BODY})
    assert sent == [] and Store(tmp_path).pending() == 1
    card = Store(tmp_path).all()[0]
    other, sent = _gate(tmp_path, "t2", said="send it", conversation="phone:s2", shown=_seen(card))
    other.check("send_imessage", {"to": TO, "body": BODY})
    assert sent == []


def test_a_card_signed_by_another_agent_is_not_sent(tmp_path):
    card = _card(tmp_path, body=FOX, signer="fox")
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=_seen(card))
    gate.check("send_imessage", {"to": TO, "body": BODY})
    assert sent == []


def test_a_group_text_sends_when_his_earlier_words_named_the_group(tmp_path):
    shown = f'For the group (chat 42): "{BODY}"'
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=shown, asked="text the group about dinner")
    _, text = gate.check("send_imessage", {"chat_id": 42, "body": BODY})
    assert "Sent on Mr Nair's word" in text and sent == [{"chat_id": 42, "body": BODY, "agent": "alfred"}]


def test_a_group_text_he_never_named_is_still_refused(tmp_path):
    shown = f'For chat 42: "{BODY}"'
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=shown, asked="text Sam about dinner")
    action, text = gate.check("send_imessage", {"chat_id": 42, "body": BODY})
    assert action == "stop" and "Sent" not in text and sent == [] and Store(tmp_path).all() == []


def test_a_group_card_he_named_is_sent_on_send_it(tmp_path):
    gate, _ = _gate(tmp_path, "t1", said="text the group about dinner")
    gate.check("send_imessage", {"chat_id": 42, "body": BODY})
    (card,) = Store(tmp_path).all()
    gate, sent = _gate(tmp_path, "t2", said="send it", shown=_seen(card),
                       asked="text the group about dinner")
    gate.check("send_imessage", {"chat_id": 42, "body": BODY})
    assert len(sent) == 1 and Store(tmp_path).get(card["id"])["status"] == "approved"


def test_consents_reads_only_a_plain_yes():
    assert send_it.consents("Send it.") and send_it.consents("yes send")
    assert send_it.consents("go ahead and send the text")
    assert not send_it.consents("send it to Priya instead")
    assert not send_it.consents("do not send")
    assert not send_it.consents("send " + "it " * 40)


def test_last_exchange_is_his_message_and_the_reply_to_it():
    rows = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"},
            {"role": "user", "content": "c"}, {"role": "assistant", "content": "d"}]
    assert send_it.last_exchange(rows) == ("c", "d")
    assert send_it.last_exchange([*rows, {"role": "user", "content": "send it"}]) == ("c", "d")
    assert send_it.last_exchange([]) == ("", "")


def _talk_app(tmp_path, turn, conn):
    return SimpleNamespace(settings=SimpleNamespace(home=tmp_path), tracer=SimpleNamespace(turn_id=turn),
                           session=SimpleNamespace(session_id="s1"), memory=SimpleNamespace(conn=conn))


def _chat_log():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE chat_log (id INTEGER PRIMARY KEY, role TEXT, content TEXT, "
                 "session_id TEXT, source TEXT, meta TEXT)")
    return conn


def _said(conn, agent, said, reply, meta=None):
    for role, content in (("user", said), ("assistant", reply)):
        conn.execute("INSERT INTO chat_log (role, content, session_id, source, meta) VALUES (?, ?, 's1', ?, ?)",
                     (role, content, agent, json.dumps(meta or {"talk": True})))


def _talk(tmp_path, monkeypatch, agent, turn, said, conn):
    reg, sent = _registry()
    monkeypatch.setattr(texting, "registry", lambda agent, runner=None: reg)
    check = texting.hook(_talk_app(tmp_path, turn, conn), agent, said)
    out = asyncio.run(check({"tool_name": "mcp__alfred__send_imessage",
                             "tool_input": {"to": TO, "body": body(agent)}}, "c1", None))
    return out["hookSpecificOutput"]["permissionDecisionReason"], sent


def test_fox_in_his_talk_turn_sends_his_card_on_send_it_and_keeps_his_prefix(tmp_path, monkeypatch):
    conn = _chat_log()
    _talk(tmp_path, monkeypatch, agents.FOX, "t1", ASKED, conn)
    assert Store(tmp_path).pending() == 1
    _said(conn, agents.FOX, ASKED, "Drafted.\n\nWaiting for your approval: request 1, text Sam")
    text, sent = _talk(tmp_path, monkeypatch, agents.FOX, "t2", "send it", conn)
    assert "Sent on Mr Nair's word" in text
    assert sent == [{"to": TO, "body": FOX, "agent": "fox"}]
    assert Store(tmp_path).get(1)["status"] == "approved"


def test_fox_sends_a_draft_he_quoted_on_send_it(tmp_path, monkeypatch):
    conn = _chat_log()
    _said(conn, agents.FOX, ASKED, quote("fox"))
    text, sent = _talk(tmp_path, monkeypatch, agents.FOX, "t2", "yes send", conn)
    assert "Sent on Mr Nair's word" in text and sent == [{"to": TO, "body": FOX, "agent": "fox"}]
    assert Store(tmp_path).all()[0]["reason"] == "yes send"


def test_donna_reading_the_records_back_is_not_a_draft_she_showed(tmp_path, monkeypatch):
    conn = _chat_log()
    _said(conn, agents.ORACLE, ASKED, quote("oracle"), meta={"talk": True, "act": True})
    text, sent = _talk(tmp_path, monkeypatch, agents.ORACLE, "t2", "send it", conn)
    assert "Sent" not in text and sent == [] and Store(tmp_path).pending() == 1


def test_another_agents_thread_is_not_what_he_saw(tmp_path, monkeypatch):
    conn = _chat_log()
    _said(conn, agents.ORACLE, ASKED, QUOTE)   # Donna quoted it; he says "send it" to Fox
    _, sent = _talk(tmp_path, monkeypatch, agents.FOX, "t2", "send it", conn)
    assert sent == []
