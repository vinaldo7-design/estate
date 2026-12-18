"""DETERMINISTIC EVAL -- a dropped chat stream reads the answer from the Mac,
and Alfred neither signs off nor sends the owner to look things up
(2026-12-12: the phone said "Could not reach the Mac: Load failed" while both
turns ran in full on the Mac; Alfred had said good night and told a friend to
check Google Maps)."""
from __future__ import annotations

from pathlib import Path

from estate.runtime import approvals, style

ROOT = Path(__file__).resolve().parents[2]


def test_a_dropped_stream_recovers_the_reply_from_the_history():
    js = (ROOT / "estate/ops/static/phone/phone.js").read_text()
    assert "async function phRecover(message)" in js
    assert 'phApi("/phone/api/history")' in js.split("async function phRecover", 1)[1].split("async function phSend", 1)[0]
    assert "await phRecover(message)" in js


def test_alfred_neither_signs_off_nor_sends_him_to_look_it_up():
    assert "No good-night sign-offs" in style.RULE
    assert "look facts up yourself" in style.RULE


def test_a_queued_write_names_the_phone_card_too():
    assert "a card in the phone app" in approvals.QUEUED
