"""DETERMINISTIC EVAL: a call never waits on a withdrawn card, and logs its
timing (decision 0250). Offline: no model, no network, no audio.

The owner's call of 2026-12-14: card 88 was replaced by a redraft, the call
kept asking about it, and the audio played only after he declined it by hand.

1. phDropGoneAsk closes an ask whose card is no longer pending, and asks
   about the next one; a card still pending keeps its ask
2. the phone sends since_turn_end_ms with each line and reports when one
   plays, and the Mac logs both as "call timing"
The node tests skip where node is not installed; the source checks always run.
"""

from __future__ import annotations

import logging

from estate.ops import dashboard, phone
from evals.helpers import js_function as _body
from evals.helpers import run_node as _node

PHONE_JS = (phone.APP / "phone.js").read_text(encoding="utf-8")


def _drop(ask: dict, requests: list) -> dict:
    import json

    return _node(_body(PHONE_JS, "phDropGoneAsk") + f"""
const PH = {{busy: false}};
const PHC = {{ask: {json.dumps(ask)}, asked: new Set(), on: true}};
let drawn = 0, next = 0;
function phAskCard(){{ drawn++; }}
function phNextAsk(){{ next++; }}
const dropped = phDropGoneAsk({{requests: {json.dumps(requests)}}});
console.log(JSON.stringify({{dropped, ask: PHC.ask, drawn, next, asked: [...PHC.asked]}}));""")


def test_an_ask_on_a_withdrawn_card_closes_and_the_call_moves_on():
    got = _drop({"id": 88}, [{"id": 88, "status": "declined"}, {"id": 89, "status": "pending"}])
    assert got == {"dropped": True, "ask": None, "drawn": 1, "next": 1, "asked": [88]}


def test_an_ask_on_a_card_still_pending_is_kept():
    got = _drop({"id": 89}, [{"id": 89, "status": "pending"}])
    assert got["dropped"] is False and got["ask"] == {"id": 89} and got["next"] == 0


def test_the_phone_checks_its_ask_whenever_the_cards_reload():
    assert "phDropGoneAsk(PH.approvals)" in _body(PHONE_JS, "phLoadApprovals")


def test_each_line_carries_its_timing_and_reports_when_it_plays():
    assert "...phTiming()" in _body(PHONE_JS, "phSay")
    assert "...phTiming()" in _body(PHONE_JS, "phAhead")
    play = _body(PHONE_JS, "phPlay")
    assert play.index("src.start()") < play.index("phPlayed()")
    assert "played_ms" in _body(PHONE_JS, "phPlayed")


def test_a_speak_request_that_never_answers_shows_the_line_as_text():
    # Decision 0250, the cause of the hang: phPlay caps resume and decode, so
    # the one wait with no bound was the speak request. Now it has one.
    got = _node(_body(PHONE_JS, "phWithin") + "\nasync " + _body(PHONE_JS, "phSay") + """
const PH_SPEAK_WAIT_MS = 30;
const PHC = {cut: 0, on: true, voiceOff: ""};
let shown = null, played = 0;
function phApi(){ return new Promise(() => {}); }   // the Mac holds the request
function phCallVoice(){ return "v"; }
function phTiming(){ return {}; }
function phShowAsText(t){ shown = t; }
function phHintNow(){}
async function phPlay(){ played++; return true; }
function phUnheard(){}
phSay("Hello").then(() => console.log(JSON.stringify({shown, played, off: PHC.voiceOff})));""")
    assert got == {"shown": "Hello", "played": 0, "off": "down"}


def _seen_queued(events: list) -> dict:
    import json
    from pathlib import Path

    diagram = (Path(dashboard.__file__).parent / "static" / "js" / "diagram.js").read_text(encoding="utf-8")
    return _node(_body(diagram, "apSeenQueued") + f"""
const calls = [];
function lgStale(k){{ calls.push("stale:" + k); }}
function lgApprovalsBadge(){{ calls.push("badge"); }}
const did = apSeenQueued({json.dumps(events)});
console.log(JSON.stringify({{did, calls}}));""")


def test_a_card_queued_on_any_channel_redraws_the_dashboard_on_the_event_poll():
    # Gordon, PR 203 point 1c: a phone call's card reaches the trace, and the
    # 450 ms event poll redraws the approvals, not the view's own 4 s poll
    assert _seen_queued([{"type": "tool"}, {"type": "approval_queued", "id": 2}]) == {
        "did": True, "calls": ["stale:approvals", "badge"]}
    assert _seen_queued([{"type": "tool"}]) == {"did": False, "calls": []}


def test_a_card_on_screen_never_stops_the_voice():
    # Gordon, PR 203 point 2: the real phAskCard draws a card, then the real
    # phSay and phPlay speak a line: the audio starts and the card stays.
    got = _node(_body(PHONE_JS, "phWithin") + "\n" + _body(PHONE_JS, "phAskCard")
                + "\nasync " + _body(PHONE_JS, "phSay") + "\nasync " + _body(PHONE_JS, "phPlay") + """
const PH_SPEAK_WAIT_MS = 500, PH_RESUME_MS = 50, PH_DECODE_MS = 50, PH_STALL_MS = 10;
const PHA = {voice: null};
let started = 0;
const box = {innerHTML: ""};
const ctx = {state: "running", destination: {},
  decodeAudioData(w, ok){ ok({duration: 0.01}); },
  createBufferSource(){ const s = {connect(){}, stop(){}, start(){ started++; setTimeout(() => s.onended(), 1); }};
                        return s; }};
const PHC = {cut: 0, on: true, voiceOff: "", ctx, ask: {id: 89}};
function phEl(){ return box; }
function phFileCard(r){ return "card " + r.id; }
function phApi(){ return Promise.resolve({ok: true, arrayBuffer: async () => new ArrayBuffer(4)}); }
function phCallVoice(){ return "v"; }
function phTiming(){ return {}; }
function phShowAsText(){}
function phHintNow(){}
function phUnheard(){}
function phBargeLine(){}
function phPlayed(){}
function phFirstWord(){}
function phLightWords(){}
phAskCard();
phSay("Done, sir.").then(() => console.log(JSON.stringify({started, card: box.innerHTML})));""")
    assert got == {"started": 1, "card": "card 89"}


def test_a_played_report_is_logged_and_never_spoken(monkeypatch, caplog):
    monkeypatch.setattr(dashboard, "speak_reply", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    with caplog.at_level(logging.INFO, logger="estate.ops.phone"):
        status, body, _ = phone.speak({"played_ms": 1234})
    # the route hands a 200 body to _send, which takes bytes only
    assert (status, body, _) == (200, b'{"ok": true}', "application/json")
    assert "call timing: played 1234 ms after turn end" in caplog.text


def test_a_spoken_line_logs_when_it_was_asked_and_how_long_the_voice_took(monkeypatch, caplog):
    monkeypatch.setattr(dashboard, "speak_reply", lambda text, **k: (200, b"RIFF", "audio/wav"))
    with caplog.at_level(logging.INFO, logger="estate.ops.phone"):
        got = phone.speak({"text": "Done, sir.", "since_turn_end_ms": 420})
        phone.speak({"text": "Done.", "since_turn_end_ms": "<script>"})
    assert got == (200, b"RIFF", "audio/wav")
    assert "call timing: tts asked 420 ms after turn end" in caplog.text
    assert "status 200, 10 chars" in caplog.text
    assert "tts asked - ms" in caplog.text and "<script>" not in caplog.text
