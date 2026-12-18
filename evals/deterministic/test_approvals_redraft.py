"""DETERMINISTIC EVAL: a redraft replaces the pending card (decision 0250).

The owner's call of 2026-12-14: card 88 was a text to one person, the
redraft queued card 89, Alfred said it replaced 88, and 88 stayed pending
until he declined it by hand. Offline: no model, no Messages, no network.
"""

from __future__ import annotations

import pytest

from estate.runtime import approvals, card_headline, redraft
from estate.runtime.approvals import Gate, Store

BODY = "Dinner is on Friday at eight, are you free?"
REDRAFT = "Dinner is on Friday at half past eight, are you free?"
INTRO = {"alfred": "Alfred here. ", "fox": "Lucius here. ", "oracle": "Donna here. "}


def named(agent, body):
    """Each text opens with its sender's name, or the gate refuses it (decision 0262)."""
    return INTRO[agent] + body


def _gate(home, turn, signer="alfred", seen=None, conversation="phone:s1"):
    gate = Gate(None, home, turn_id=turn, conversation=conversation,
                notify=(lambda kind, ev: seen.append((kind, ev))) if seen is not None else None)
    gate.signer = signer
    return gate


def _send(gate, **args):
    return gate.check("send_imessage", {**args, "body": named(gate.signer, args["body"])})


def test_a_redraft_to_the_same_person_withdraws_the_earlier_card(tmp_path):
    action, _ = _send(_gate(tmp_path, "t1"), to="+65 9123 4567", body=BODY)
    assert action == "stop"
    (first,) = [r for r in Store(tmp_path).all() if r["status"] == approvals.PENDING]
    seen: list = []
    _, text = _send(_gate(tmp_path, "t2", seen=seen), to="+6591234567", body=REDRAFT)
    rows = {r["id"]: r for r in Store(tmp_path).all()}
    second = max(rows)
    assert rows[first["id"]]["status"] == "declined"
    assert rows[first["id"]]["reason"] == f"replaced by request {second}"
    assert rows[second]["status"] == approvals.PENDING
    assert f"It replaces request {first['id']}, which is withdrawn." in text
    assert Store(tmp_path).pending() == 1
    # the phone and the dashboard reload on this event, and see what went
    assert seen[-1][0] == "approval_queued" and seen[-1][1]["replaced"] == [first["id"]]


def test_a_text_to_someone_else_or_from_another_signer_is_left_alone(tmp_path):
    _send(_gate(tmp_path, "t1"), to="+6591234567", body=BODY)
    _, other = _send(_gate(tmp_path, "t2"), to="+6598765432", body=BODY)
    _, fox = _send(_gate(tmp_path, "t3", signer="fox"), to="+6591234567", body=BODY)
    assert Store(tmp_path).pending() == 3
    assert "replaces" not in other and "replaces" not in fox


def test_a_group_chat_redraft_replaces_by_chat_id(tmp_path):
    # past the draft checks, straight to the queue: a named group's card
    _gate(tmp_path, "t1").queue("send_imessage", {"chat_id": "chat123", "body": BODY, "agent": "alfred"})
    text = _gate(tmp_path, "t2").queue("send_imessage", {"chat_id": "chat123", "body": REDRAFT,
                                                         "agent": "alfred"})
    assert Store(tmp_path).pending() == 1 and "replaces request 1" in text


def test_a_card_already_decided_is_never_reopened_or_relabelled(tmp_path):
    _send(_gate(tmp_path, "t1"), to="+6591234567", body=BODY)
    store = Store(tmp_path)
    store.finish(1, "approved", result="sent")
    _, text = _send(_gate(tmp_path, "t2"), to="+6591234567", body=REDRAFT)
    assert store.get(1)["status"] == "approved" and store.get(1)["reason"] is None
    assert "replaces" not in text


def test_an_old_pending_card_in_the_same_conversation_is_replaced(tmp_path):
    # Gordon, PR 203 point 1a: no time window, the conversation is the bound
    from contextlib import closing

    _send(_gate(tmp_path, "t1"), to="+6591234567", body=BODY)
    with closing(Store(tmp_path)._connect()) as conn, conn:
        conn.execute("UPDATE requests SET created_at = ? WHERE id = 1", ("2026-01-01T00:00:00+00:00",))
    _, text = _send(_gate(tmp_path, "t2"), to="+6591234567", body=REDRAFT)
    assert "It replaces request 1, which is withdrawn." in text
    assert Store(tmp_path).get(1)["reason"] == "replaced by request 2"


def test_a_talk_turn_redraft_notifies_the_phone_and_dashboard(tmp_path):
    # Gordon, PR 203 point 1b: texting.hook passes the turn's notify to its Gate
    import asyncio
    from types import SimpleNamespace

    from estate.runtime import texting

    app = SimpleNamespace(settings=SimpleNamespace(home=tmp_path), tracer=SimpleNamespace(turn_id="t"),
                          session=SimpleNamespace(session_id="s1"))
    seen: list = []
    for turn, body in (("t1", BODY), ("t2", REDRAFT)):   # a redraft comes in a later turn
        app.tracer.turn_id = turn
        check = texting.hook(app, "fox", "text him", lambda kind, ev: seen.append((kind, ev)))
        asyncio.run(check({"tool_name": "send_imessage",
                           "tool_input": {"to": "+6591234567", "body": named("fox", body)}}, "c1", None))
    queued = [ev for kind, ev in seen if kind == "approval_queued"]
    assert len(queued) == 2 and queued[-1]["replaced"] == [1]


def test_two_phone_turns_on_one_alfred_replace_the_card(tmp_path):
    # Gordon, PR 203 point 1d: the real respond path, one session across turns
    from estate.tools.registry import Tool
    from evals.helpers import ScriptedClient, make_alfred, response, text_block, tool_block

    gate = '{"retrieve": false, "query": "", "reason": "chat"}'
    script = []
    for n, body in enumerate((BODY, REDRAFT)):
        script += [response([text_block(gate)]),
                   response([tool_block("send_imessage", {"to": "+6591234567", "body": named("alfred", body)}, f"tu_{n}")],
                            stop_reason="tool_use"),
                   response([text_block("Drafted for your approval.")])]
    app = make_alfred(tmp_path / "home", client=ScriptedClient(script), approvals=True)
    app.tools.register(Tool("send_imessage", "Send.", {"type": "object", "properties": {}},
                            lambda to, body: "Sent."))
    app.respond("Text him about dinner", source="phone")
    sid = app.session.session_id
    second = app.respond("Make it half past eight", source="phone")
    assert app.session.session_id == sid
    rows = {r["id"]: r for r in Store(tmp_path / "home").all()}
    assert {r["conversation"] for r in rows.values()} == {f"phone:{sid}"}
    assert rows[1]["status"] == "declined" and rows[1]["reason"] == "replaced by request 2"
    assert rows[2]["status"] == approvals.PENDING
    assert "It replaces request 1, which is withdrawn." in second.tool_calls[0]["output"]


def test_a_redraft_in_another_conversation_leaves_the_card_alone(tmp_path):
    # Gordon, PR 203: the same person texted from the phone and the dashboard
    _send(_gate(tmp_path, "t1", conversation="phone:s1"), to="+6591234567", body=BODY)
    _, text = _send(_gate(tmp_path, "t2", conversation="dashboard:s1"), to="+6591234567", body=REDRAFT)
    _, bare = _send(_gate(tmp_path, "t3", conversation=""), to="+6591234567", body=REDRAFT)
    assert Store(tmp_path).pending() == 3
    assert "replaces" not in text and "replaces" not in bare
    assert sorted(r["conversation"] for r in Store(tmp_path).all()) == ["", "dashboard:s1", "phone:s1"]


def test_lucius_and_donna_each_replace_only_their_own_card(tmp_path):
    for n, signer in enumerate(("fox", "oracle"), start=1):
        _send(_gate(tmp_path, f"a{n}", signer=signer), to="+6591234567", body=BODY)
    _, lucius = _send(_gate(tmp_path, "b1", signer="fox"), to="+6591234567", body=REDRAFT)
    _, donna = _send(_gate(tmp_path, "b2", signer="oracle"), to="+6591234567", body=REDRAFT)
    rows = {r["id"]: r for r in Store(tmp_path).all()}
    assert "It replaces request 1, which is withdrawn." in lucius
    assert "It replaces request 2, which is withdrawn." in donna
    assert rows[1]["reason"] == "replaced by request 3" and rows[2]["reason"] == "replaced by request 4"
    assert sorted(i for i, r in rows.items() if r["status"] == approvals.PENDING) == [3, 4]


def test_a_talk_turn_hook_replaces_within_its_own_thread(tmp_path):
    # Lucius's and Donna's real path: texting.hook builds its own Gate
    import asyncio
    from types import SimpleNamespace

    from estate.runtime import texting

    turns = iter(range(100))

    def app(session):
        return SimpleNamespace(settings=SimpleNamespace(home=tmp_path),
                               tracer=SimpleNamespace(turn_id=f"t{next(turns)}"),   # each send its own turn
                               session=SimpleNamespace(session_id=session))

    def send(agent, session, body):
        check = texting.hook(app(session), agent, "text him")
        asyncio.run(check({"tool_name": "send_imessage",
                           "tool_input": {"to": "+6591234567", "body": named(agent, body)}}, "c1", None))

    for agent in ("fox", "oracle"):
        send(agent, "s1", BODY)
        send(agent, "s1", REDRAFT)
    send("fox", "s2", BODY)   # another talk thread: Lucius's s1 card stays
    rows = Store(tmp_path).all()
    assert {r["conversation"] for r in rows} == {"fox talk:s1", "oracle talk:s1", "fox talk:s2"}
    assert sorted(r["id"] for r in rows if r["status"] == approvals.PENDING) == [2, 4, 5]


def test_two_texts_to_one_person_in_one_turn_keep_both_cards(tmp_path):
    # the owner, 15 Dec: a report that cannot fit one text goes as several cards
    _send(_gate(tmp_path, "t1"), to="+6591234567", body=BODY)
    _, text = _send(_gate(tmp_path, "t1"), to="+6591234567", body="Also, bring the book.")
    assert Store(tmp_path).pending() == 2 and "replaces" not in text and "alongside request 1" in text


def _replaced_after_two_approvals(home):
    for n, to in enumerate(("+6591110001", "+6591110002"), start=1):
        _send(_gate(home, f"a{n}"), to=to, body=BODY)
        Store(home).finish(n, "approved", result="sent")
    _send(_gate(home, "t1"), to="+6591234567", body=BODY)
    _send(_gate(home, "t2"), to="+6591234567", body=REDRAFT)
    assert redraft.withdrawn(Store(home).get(3))


def test_a_withdrawn_card_is_not_the_owners_decline():
    assert redraft.withdrawn({"status": "declined", "reason": "replaced by request 9"})
    assert not redraft.withdrawn({"status": "declined", "reason": "not now"})
    assert not redraft.withdrawn({"status": "approved", "reason": "replaced by request 9"})


def test_a_withdrawn_card_never_breaks_the_ladder_streak(tmp_path):
    from estate.runtime import ladder

    _replaced_after_two_approvals(tmp_path)
    klass = ladder.klass_of("send_imessage", {"to": "+6591234567", "body": BODY})
    assert ladder.streaks(tmp_path)[klass]["count"] == 2


def test_gordons_ladder_score_never_counts_a_withdrawn_card(tmp_path):
    from estate.runtime.gordon import ladder_score

    _replaced_after_two_approvals(tmp_path)
    assert [r["id"] for r in ladder_score.requests(tmp_path)] == [1, 2, 4]


def test_the_queued_text_without_a_redraft_is_unchanged(tmp_path):
    _, text = _send(_gate(tmp_path, "t1"), to="+6591234567", body=BODY)
    assert text == approvals.QUEUED.format(id=1) + card_headline.card_skill()   # 0273: the skill rides along


def test_parts_queued_in_one_turn_each_keep_their_card(tmp_path):
    """15 Dec, requests 126 to 128: three parts of one report to one person,
    queued in one turn, withdrew each other and left only the last. Parts of
    one turn are parts, not redrafts; a later turn still replaces them."""
    gate = _gate(tmp_path, "t1")
    texts = [gate.queue("send_imessage", {"to": "+6591234567", "body": f"Part {n}.", "agent": "oracle"})
             for n in (1, 2, 3)]
    assert Store(tmp_path).pending() == 3
    assert "replaces" not in "".join(texts)
    assert "alongside request 1, 2" in texts[2]
    later = _gate(tmp_path, "t2").queue("send_imessage", {"to": "+6591234567", "body": "Redone.",
                                                          "agent": "oracle"})
    assert Store(tmp_path).pending() == 1 and "replaces request 1, 2, 3" in later


def test_a_later_part_cannot_be_sent_before_an_earlier_one(tmp_path):
    """15 Dec, requests 135 and 136: part 2 was approved first and arrived first."""
    gate = _gate(tmp_path, "t1")
    for n in (1, 2):
        gate.queue("send_imessage", {"to": "+6591234567", "body": f"Part {n}.", "agent": "oracle"})
    ran = []

    def run(tool, args, origin):
        ran.append(args["body"])
        return "sent"

    with pytest.raises(approvals.Refused, match="Request 1 is an earlier part"):
        approvals.decide(tmp_path, 2, "approve", run)
    assert Store(tmp_path).get(2)["status"] == approvals.PENDING and ran == []
    approvals.decide(tmp_path, 1, "approve", run)
    approvals.decide(tmp_path, 2, "approve", run)
    assert ran == ["Part 1.", "Part 2."]
    # declining an earlier part lets the later one go
    for n in (3, 4):
        gate.queue("send_imessage", {"to": "+6598765432", "body": f"Part {n}.", "agent": "oracle"})
    approvals.decide(tmp_path, 3, "decline", run)
    approvals.decide(tmp_path, 4, "approve", run)
    assert ran[-1] == "Part 4."
