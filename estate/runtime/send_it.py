"""\"Send it\" means send (decision 0263).

When the agent's last reply showed the owner a text, as a waiting card or
as a draft quoted in the reply, and his next message plainly says to send
it, the agent's send_imessage with the same recipient and body sends at
once, and no new card is queued.

    consents(said)          True when his whole message is a plain "send it"
    last_exchange(history)  (his message before the last reply, the last reply)
    shown_card(gate, args)  the waiting card the last reply named, that `args` repeats
    quoted(gate, args)      True when the last reply quoted `args` itself
    waiting_for(gate, args) every waiting card in this conversation that holds `args`
    earlier(gate, args)     his words before the last reply, when "send it" applies
    send(gate, args)        send it and record the approval; "" when it does not apply

A quoted draft that already has a waiting card sends that card, not a new
row; any other waiting card for the same text is closed as declined, so one
text never goes twice.

Only `gate.user_message` is read for consent: his own typed message or call
transcript. A tool result, a web page, an iMessage or another agent never
reaches it. `gate.shown` is the agent's own last reply with its tool note
removed, so no tool output counts as shown. The send rules
(imessage.text_refusal) run before this, so a refused draft never gets here.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

TOOL = "send_imessage"
FRESH = timedelta(minutes=30)   # a card older than this is not "the text he has just seen"
SAID_MAX = 60   # a plain consent is short; anything longer is an instruction
_YES = r"(?:yes|yeah|yep|yup|ok|okay|sure|great|perfect|good|fine|looks\s+good|that'?s\s+(?:good|fine))"
CONSENT = re.compile(
    rf"^(?:{_YES}[\s,.!]*)*(?:please[\s,]+)?(?:(?:go\s+ahead|ok)(?:\s+and)?[\s,]+|just\s+)?"
    r"send(?:\s+(?:it|that|this|them|the\s+(?:text|message)))?(?:\s+(?:now|then|off))?"
    r"(?:[\s,]+please)?(?:[\s,]+(?:thanks|thank\s+you))?[\s.!]*$",
    re.IGNORECASE)
SENT = 'Sent on Mr Nair\'s word ("{said}"): request {id} is approved, with no new card. {result}'


def consents(said: str) -> bool:
    """True when the owner's whole message is a plain consent to send:
    "send it", "yes send", "go ahead and send". "Don't send it", or "send it
    but change the time", is not."""
    text = " ".join(str(said or "").replace("’", "'").split())
    return 0 < len(text) <= SAID_MAX and bool(CONSENT.match(text))


def last_exchange(history: list[dict]) -> tuple[str, str]:
    """(his message before the agent's last reply, that reply) from a
    conversation's rows, oldest first; ("", "") when there is no reply."""
    for n in range(len(history) - 1, -1, -1):
        if history[n].get("role") == "assistant":
            asked = next((str(m.get("content") or "") for m in reversed(history[:n])
                          if m.get("role") == "user"), "")
            return asked, str(history[n].get("content") or "")
    return "", ""


def _shown(gate) -> str:
    from estate.memory import tool_note  # noqa: PLC0415
    return tool_note.strip(str(getattr(gate, "shown", "") or ""))


def _sent_text(args: dict, signer: str) -> str:
    from estate.tools import imessage  # noqa: PLC0415 -- the tools load only when a text is sent
    return imessage.signed(str(args.get("body") or ""), signer)


def _now() -> datetime:
    return datetime.now(UTC)


def _fresh(card: dict) -> bool:
    try:
        return _now() - datetime.fromisoformat(card["created_at"]) <= FRESH
    except (TypeError, ValueError):   # no readable time: not fresh
        return False


def _target(args: dict) -> tuple[str, str]:
    return str(args.get("to") or "").strip(), str(args.get("chat_id") or "").strip()


def _names(text: str, word: str) -> bool:
    return bool(re.search(rf"(?<![\w+]){re.escape(word)}(?!\w)", text))


def shown_card(gate, args: dict) -> dict | None:
    """The card he just saw, when `args` repeats it byte for byte: the newest
    pending send_imessage card in this conversation, queued by an earlier
    turn in the last FRESH minutes, signed by the same agent, and named in
    the agent's last reply ("request N"), so it is the one his next message
    answers. None otherwise."""
    cards = _waiting(gate)
    if not cards:
        return None
    card = max(cards, key=lambda r: r["id"])   # only the newest is the one he just saw
    if not _fresh(card) or not _names(_shown(gate), f"request {card['id']}"):
        return None
    return card if _same(gate, card, args) else None


def _waiting(gate) -> list[dict]:
    """Pending send_imessage cards in this conversation, from earlier turns."""
    from estate.runtime import approvals  # noqa: PLC0415 -- approvals imports this module
    if not gate.conversation:
        return []
    return [r for r in approvals.Store(gate.home).all()
            if r["tool"] == TOOL and r["status"] == approvals.PENDING
            and r.get("conversation") == gate.conversation and r["turn_id"] != gate.turn_id]


def _same(gate, card: dict, args: dict) -> bool:
    """True when `card` holds this text: same agent, recipient and body byte for byte."""
    old = card["args"] or {}
    if str(old.get("agent") or "alfred") != gate.signer or _target(old) != _target(args):
        return False
    return (str(old.get("body") or "") == str(args.get("body") or "")   # byte for byte, as written
            and _sent_text(old, gate.signer) == _sent_text(args, gate.signer))   # and as Messages sends it


def waiting_for(gate, args: dict) -> list[dict]:
    """Every waiting card in this conversation that holds this very text,
    newest first: a quoted draft's own card, and any duplicate of it."""
    return sorted((r for r in _waiting(gate) if _same(gate, r, args)),
                  key=lambda r: r["id"], reverse=True)


def quoted(gate, args: dict) -> bool:
    """True when the agent's last reply, his own words and not a tool's,
    quoted this body byte for byte, as a quotation, and named this
    recipient: the `to` address, or the chat_id of a group. A quotation
    is the whole body in quote marks or on its own line, so a body of "ok"
    never matches the word "ok" in a sentence."""
    shown, body = _shown(gate), str(args.get("body") or "")
    if not body or not _as_quote(shown, body):
        return False
    to, chat_id = _target(args)
    return bool(to or chat_id) and all(_names(shown, t) for t in (to, chat_id) if t)


_OPEN, _CLOSE = "\"'“‘", "\"'”’"


def _as_quote(shown: str, body: str) -> bool:
    """The body stands whole in the reply: in quote marks, or as its own
    line (a block quote's "> " allowed)."""
    if any(f"{o}{body}{c}" in shown for o in _OPEN for c in _CLOSE):
        return True
    lines = {line.strip().removeprefix(">").strip() for line in shown.splitlines()}
    return body.strip() in lines and body == body.strip()


def _applies(gate) -> str:
    """His plain consent, once per gate, on a message that is his own; or ""."""
    said = " ".join(str(gate.user_message or "").split())
    if gate.consent_used or "shared" in gate.tainted or not consents(said):
        return ""
    return said


def earlier(gate, args: dict) -> str:
    """His message before the last reply, when his "send it" covers `args`:
    the words that named a group (decision 0239) still count for the send
    they asked for. "" otherwise; the agent's own words never count."""
    if not _applies(gate) or not (shown_card(gate, args) or quoted(gate, args)):
        return ""
    return str(getattr(gate, "asked", "") or "")


def said(gate, name: str, args: dict) -> str:
    """His words the send rules read: this message, and for a send his
    "send it" covers, the message before it too."""
    before = earlier(gate, args) if name == TOOL else ""
    return f"{gate.user_message}\n{before}" if before else gate.user_message


def send(gate, args: dict) -> str:
    """Send the text `args` repeats on the owner's own words, record it as
    approved with his words as the reason, and return what the model reads;
    "" when this does not apply, and the send is queued as before. Used once
    per gate: a later send in the turn waits."""
    from estate.runtime import approvals  # noqa: PLC0415
    said = _applies(gate)
    if not said:
        return ""
    card = shown_card(gate, args)
    if card is None and not quoted(gate, args):
        return ""
    gate.consent_used = True
    store = approvals.Store(gate.home)
    same = waiting_for(gate, args)
    if card is None and same:   # the quoted draft already has a waiting card: that card is sent
        card = same[0]
    if card is None:   # the draft quoted in his reply, with no card: kept as a request, approved at once
        card = {"id": store.queue(TOOL, args, gate.turn_id, "", origin=gate._origin() or "",
                                  taint=",".join(gate.tainted), said=said,
                                  conversation=gate.conversation)}

    def run(tool: str, run_args: dict, origin: str) -> str:
        return gate._registry.execute(tool, run_args)

    # any other card for this same text is held while it sends, so no verdict can send it too
    held = [d["id"] for d in same if d["id"] != card["id"] and store.claim(d["id"])]
    row = None
    try:
        row = approvals.decide(gate.home, card["id"], "approve", run, reason=said)
    except approvals.Refused:   # a verdict landed first: that card is decided already
        pass
    went = row is not None and not str(row["result"] or "").startswith("Error")
    for dup in held:   # closed once the text went; otherwise left waiting as before
        if went:
            store.finish(dup, "declined", reason=f"sent as request {row['id']}")
        else:
            store.finish(dup, approvals.PENDING)
    if row is None:
        return ""
    return SENT.format(said=said, id=row["id"], result=row["result"] or "")
