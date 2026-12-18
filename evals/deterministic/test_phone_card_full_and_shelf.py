"""DETERMINISTIC EVAL -- a phone ask card opens in full, shelves to the back,
and its buttons reach their handlers (the owner, 12 Dec: "i want to see what
the full card says", and shelve a card so the others can be approved first)."""
from __future__ import annotations

from pathlib import Path

JS = (Path(__file__).resolve().parents[2] / "estate/ops/static/phone/phone.js").read_text()


def test_card_buttons_are_not_swallowed_by_the_peer_handler():
    # "else if (act) phPeerAct(b);" took every act, so Next, More and Approve did nothing
    assert "else if (act) phPeerAct(b);" not in JS
    assert "else if (act && phPeerAct(b))" in JS


def test_a_card_opens_to_every_argument_and_gordons_whole_verdict():
    assert 'data-act="open-ask"' in JS and "function phAskFull(r)" in JS
    assert 'replace("<details ", "<details open ")' in JS          # Gordon's verdict opens with the card
    assert "phOpenAsk(Number(phEl(\"ph-card\").dataset.id))" in JS  # tapping the card opens it


def test_a_shelved_card_goes_to_the_back_and_is_never_declined():
    assert 'data-act="shelve"' in JS and "function phShelve(id)" in JS
    body = JS.split("function phShelve(id){", 1)[1].split("\n}\n", 1)[0]
    assert "phVerdict" not in body and "decline" not in body
    pend = JS.split("function phPendingFor(face){", 1)[1].split("\n}\n", 1)[0]   # decision 0269
    assert "concat(shelf.map(" in pend
