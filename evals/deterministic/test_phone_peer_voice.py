"""Donna and Gordon speak on the phone (decision 0157): a Play button on each
readout and under each of their chat replies, all through the one speak route,
and a refusal shown as a toast.

The two spoken readouts are pure and run in node, as does the speak call with
the phone's own functions stubbed. Without node those tests skip.
"""

from __future__ import annotations

import json
import subprocess

from estate.ops import phone
from evals.deterministic.test_indepth_wing_works import NODE, needs_node  # the same node check

PEERS = (phone.APP / "peers.js").read_text(encoding="utf-8")
DONNA = (phone.APP / "donna.js").read_text(encoding="utf-8")
GORDON = (phone.APP / "gordon.js").read_text(encoding="utf-8")


def _node(script: str):
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _call(file: str, expression: str):
    return _node(f"const m = require({json.dumps(str(phone.APP / file))});"
                 f"process.stdout.write(JSON.stringify({expression}));")


def test_peer_replies_have_a_play_button():
    assert 'b.dataset.act = "peer-play"' in PEERS
    assert 'b.setAttribute("aria-label", "Play")' in PEERS
    assert 'b.textContent = "Play"' in PEERS
    assert 'phApi("/phone/api/voice/speak", {text, voice: agent})' in PEERS
    assert 'act === "peer-play"' in PEERS
    # the stored log gets buttons, and so does a reply that has just arrived
    chat = PEERS[PEERS.index("async function phPeerChat"):PEERS.index("async function phPeerBadges")]
    assert "phPeerPlayButtons()" in chat
    assert "function phPeerLoad(face){ phPeerPlayButtons();" in PEERS
    # each readout has its own button, in that agent's voice
    assert 'data-act="sel-play"' in DONNA and 'phPeerSpeak("oracle", selSpoken(SEL.data))' in DONNA
    assert 'data-act="gor-play"' in GORDON and 'phPeerSpeak("gordon", gorSpoken(GOR.data))' in GORDON


def test_donna_and_gordon_are_called_from_their_page():
    # Decision 0157 held the call back; the owner asked for it on 2026-12-12.
    # The bar calls whoever's page it is (peers.js names it), never the typed chat.
    html = (phone.APP / "index.html").read_text(encoding="utf-8")
    assert 'data-act="call" aria-label="Call Donna"' in html
    assert "`Call ${p.name}`" in PEERS


def _speak(response: str):
    """Run phPeerSpeak against one answer from the Mac; what was sent, played and said."""
    return _node(f"""
const src = require("fs").readFileSync({json.dumps(str(phone.APP / "peers.js"))}, "utf8");
const seen = {{sent: [], played: 0, toasts: []}};
globalThis.PHC = {{audio: {{play: () => Promise.resolve()}}}};
globalThis.PH_RATE = 16000;
globalThis.phWav = () => new Blob([]);
globalThis.phStopVoice = () => {{}};
globalThis.phToast = t => seen.toasts.push(t);
globalThis.phPlayElement = async () => {{ seen.played++; return true; }};
globalThis.phApi = async (path, body) => {{ seen.sent.push([path, body]); return {response}; }};
const speak = new Function(src + "; return phPeerSpeak;")();
speak("gordon", "All quiet.").then(() => process.stdout.write(JSON.stringify(seen)));
""")


@needs_node
def test_speaking_plays_the_wav_in_that_agents_voice():
    seen = _speak("{ok: true, arrayBuffer: async () => new ArrayBuffer(8)}")
    assert seen["sent"] == [["/phone/api/voice/speak", {"text": "All quiet.", "voice": "gordon"}]]
    assert seen["played"] == 1 and seen["toasts"] == []


@needs_node
def test_a_refused_voice_is_shown_as_a_toast():
    seen = _speak('{ok: false, status: 409, json: async () => ({ok: false, error: "Waiting for consent."})}')
    assert seen["played"] == 0 and seen["toasts"] == ["Waiting for consent."]


@needs_node
def test_donnas_readout_is_short_plain_text():
    data = {"run": {"status": "done", "read": 9, "kept": 2}, "shown": 5, "brief": [
        {"title": "Models", "headline": "A smaller model <ships>", "why": "It costs less. More detail."},
        {"title": "Tools", "headline": "A new build tool.", "why": ""},
    ]}
    said = _call("donna.js", f"m.selSpoken({json.dumps(data)})")
    assert said == "Tonight's brief. A smaller model <ships>. It costs less. A new build tool."
    long = {"run": {}, "shown": 50, "brief": [{"headline": "word " * 40, "why": ""}] * 50}
    assert len(_call("donna.js", f"m.selSpoken({json.dumps(long)})")) <= 1100
    for empty in (None, {}, {"run": {}, "brief": []}):
        assert _call("donna.js", f"m.selSpoken({json.dumps(empty)})")
    page = _call("donna.js", f"m.selPage({json.dumps(data)}, {{desk: '', all: false}})")
    assert 'data-act="sel-play" aria-label="Play">Play</button>' in page


@needs_node
def test_gordons_readout_is_his_verdict_and_findings():
    data = {"inspection": {"at": "2026-12-11T06:00:00Z", "stale": False, "segments": [
        {"key": "a", "label": "Files", "verdict": "pass", "reason": "", "rows": []},
        {"key": "b", "label": "Builds", "verdict": "fail", "reason": "one broke", "rows": []},
        {"key": "c", "label": "Spend", "verdict": "nonsense", "reason": "", "rows": []},
    ]}, "failing": [{"kind": "build", "what": "phone", "reason": "a test failed"}]}
    said = _call("gordon.js", f"m.gorSpoken({json.dumps(data)})")
    assert said == ("This morning, of 3 checks: 1 failed, 1 can't tell, 1 passed. "
                    "Failing now: 1. phone: a test failed.")
    for empty in (None, {}):
        assert _call("gordon.js", f"m.gorSpoken({json.dumps(empty)})")
    page = _call("gordon.js", f"m.gorPage({json.dumps(data)}, {{open: '', check: ''}})")
    assert 'data-act="gor-play" aria-label="Play">Play</button>' in page
