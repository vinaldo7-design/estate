"""DETERMINISTIC EVAL: handset mode on the phone call (decision 0047).

1. the Speaker / Handset toggle is on the call screen, Speaker pressed by default
2. the barge-in constants sit at the top of phone.js, with their comment
3. Speaker keeps the half-duplex call: the mic is released and the chunk is
   dropped while he speaks; Handset never releases it and checks for barge-in
4. barge-in is a pure function of the levels (phBargeStep), run in node
5. the choice is kept on the phone, and a switch mid-call opens or closes the mic

The node tests skip where node is not installed. The browser e2e test in
evals/e2e/test_dashboard.py pins the session type set and restored.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from estate.ops import phone
from evals.helpers import js_function as _body
from evals.helpers import run_node as _node

PHONE_JS = (phone.APP / "phone.js").read_text(encoding="utf-8")
INDEX = (phone.APP / "index.html").read_text(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]


# ---- 1. the toggle ---------------------------------------------------------------

def test_the_call_screen_has_the_toggle_with_speaker_pressed():
    oncall = INDEX[INDEX.index('id="ph-oncall"'):INDEX.index('id="ph-chat"')]
    speaker = re.search(r'<button[^>]*data-route="speaker"[^>]*>', oncall)
    handset = re.search(r'<button[^>]*data-route="handset"[^>]*>', oncall)
    assert speaker and handset
    assert 'data-act="route"' in speaker.group(0) and 'data-act="route"' in handset.group(0)
    assert 'aria-pressed="true"' in speaker.group(0)
    assert 'aria-pressed="false"' in handset.group(0)
    assert 'act === "route"' in PHONE_JS and "phSetRoute(b.dataset.route)" in PHONE_JS


# ---- 2. the constants -------------------------------------------------------------

def test_the_barge_in_constants_are_at_the_top_with_a_comment():
    top = PHONE_JS[:PHONE_JS.index("\nfunction ")]
    for name in ("PH_BARGE_RATIO", "PH_BARGE_MS", "PH_BARGE_MIN", "PH_BARGE_LEARN_MS"):
        assert re.search(rf"^const {name} = [\d.]+;", top, re.MULTILINE), name
    comment = top[:top.index("const PH_BARGE_LEARN_MS")].rsplit("\n\n", 1)[-1]
    assert "Barge-in" in comment and "PH_BARGE_RATIO" in comment and "PH_BARGE_MS" in comment


# ---- 3. Speaker unchanged, Handset full-duplex -----------------------------------

def test_handset_never_releases_the_mic():
    release = _body(PHONE_JS, "phRelease")
    guard = release.splitlines()[2]
    assert "PHC.handset" in guard and guard.strip().endswith("return;")


def test_speaker_still_drops_the_chunk_and_handset_checks_for_barge_in():
    chunk = _body(PHONE_JS, "phChunk")
    held = chunk[chunk.index("if (phHoldsFloor()"):]
    held = held[:held.index("\n  }\n")]
    assert "if (PHC.handset) return phBargeChunk(chunk, rms, ms);" in held
    assert "PHC.heard = 0; PHC.quiet = 0; PHC.speech = []; PHC.pre = [];" in held


def test_the_decision_record_says_it_is_untested_on_an_iphone():
    record = (ROOT / "docs" / "decisions" / "0047-phone-handset-mode.md").read_text(encoding="utf-8")
    assert "Untested on a real iPhone." in record
    for heading in ("## Chosen", "## Why", "## Second choice"):
        assert heading in record


# ---- 4. barge-in, as a pure function of levels ------------------------------------

def _barge(levels, floor=0.004, ms=90):
    consts = "\n".join(line for line in PHONE_JS.splitlines() if line.startswith("const PH_BARGE"))
    fresh = re.search(r"^function phBargeFresh\(.*$", PHONE_JS, re.MULTILINE).group(0)
    return _node(consts + "\n" + fresh + "\n" + _body(PHONE_JS, "phBargeStep") + f"""
let st = phBargeFresh({floor}); const out = [];
for (const rms of {json.dumps(levels)}){{ st = phBargeStep(st, rms, {ms}); out.push(st.barge); }}
console.log(JSON.stringify({{barge: out, echo: st.echo}}));""")


ECHO = [0.01] * 4   # 360 ms of his voice as the mic hears it: the learning window, and one more


def test_a_loud_start_is_learned_as_echo_not_taken_as_a_barge_in():
    got = _barge([0.3, 0.3, 0.3])
    assert got["barge"] == [False, False, False]
    assert got["echo"] == 0.3


def test_his_own_steady_echo_never_cuts_him_off():
    assert not any(_barge(ECHO + [0.012, 0.009, 0.011] * 10)["barge"])


def test_your_voice_held_over_the_window_cuts_in_on_the_third_check():
    got = _barge(ECHO + [0.05, 0.05, 0.05])["barge"]
    assert got[-3:] == [False, False, True]   # 180 ms is not enough; 270 ms is


def test_a_short_burst_is_not_a_barge_in():
    assert not any(_barge(ECHO + [0.05, 0.05, 0.01, 0.05, 0.05, 0.01])["barge"])


def test_a_voice_under_the_ratio_is_not_a_barge_in():
    assert not any(_barge([0.02] * 4 + [0.05] * 6)["barge"])   # bar is 0.06


def test_a_pause_between_his_sentences_never_lowers_the_bar():
    got = _barge([0.02] * 4 + [0.001] * 20 + [0.05] * 5)
    assert not any(got["barge"])
    assert got["echo"] >= 0.02


def test_the_floor_is_never_below_the_minimum():
    assert not any(_barge([0.001] * 4 + [0.015] * 6)["barge"])   # 3 x echo is 0.012; the minimum is 0.02
    assert _barge([0.001] * 4 + [0.025] * 3)["barge"][-1]


def _chunks(script: str):
    consts = "\n".join(line for line in PHONE_JS.splitlines() if line.startswith("const PH_BARGE"))
    helpers = [re.search(rf"^function {n}\(.*$", PHONE_JS, re.MULTILINE).group(0)
               for n in ("phBargeFresh", "phBargeLine")]
    return _node(consts + "\n" + "\n".join(helpers) + "\n" + _body(PHONE_JS, "phBargeStep")
                 + _body(PHONE_JS, "phBargeChunk") + """
const PHC = {floor: 0.004, barge: null, pre: [], speech: [], heard: 0, quiet: 0,
             utt: 0, gather: [], gathered: 0};
let stopped = 0;
function phInterrupt(){ stopped++; }
function phCoreState(){}
const marks = [];
const feed = levels => levels.forEach((rms, i) => { phBargeChunk("c" + i, rms, 90); marks.push(stopped); });
""" + script)


def test_a_barge_in_stops_him_and_keeps_your_first_words():
    got = _chunks("""phBargeLine();
feed([0.01, 0.01, 0.01, 0.01, 0.05, 0.05, 0.05]);
console.log(JSON.stringify({marks, speech: PHC.speech, heard: PHC.heard, barge: PHC.barge,
                            utt: PHC.utt, gather: PHC.gather, gathered: PHC.gathered}));""")
    assert got["marks"] == [0, 0, 0, 0, 0, 0, 1]
    # only the chunks over the bar: c3 was his echo, and never reaches Parakeet (decision 0049)
    assert got["speech"] == ["c4", "c5", "c6"] and got["gather"] == ["c4", "c5", "c6"]
    assert got["heard"] == 270 and got["gathered"] == 270 and got["barge"] is None
    assert got["utt"] == 1   # a new utterance, with its own Hearing


def test_the_echo_is_learned_only_once_a_line_plays():
    """The reviewer's case: the WAV takes a second to arrive, the room is quiet
    meanwhile, and his echo then must not count as you cutting in."""
    got = _chunks("""feed([0.002, 0.002, 0.002, 0.002, 0.002, 0.002, 0.002, 0.002]);
const waiting = stopped;
phBargeLine();
feed([0.05, 0.05, 0.05, 0.05, 0.05, 0.05]);
console.log(JSON.stringify({waiting, stopped, echo: PHC.barge.echo}));""")
    assert got == {"waiting": 0, "stopped": 0, "echo": 0.05}


def test_every_way_he_plays_a_line_starts_the_learning():
    for name, start in (("phPlay", "src.start();"), ("phPlayElement", "a.play()")):
        body = _body(PHONE_JS, name)
        assert "phBargeLine();" in body, name
        assert body.index("phBargeLine();") < body.index(start), name


# ---- 5. the stored choice, and a switch mid-call ----------------------------------

def _route_js(store: str) -> str:
    return (f"const PH_ROUTE_STORE = 'alfred-phone-route';\nconst kept = {store};\n"
            "const localStorage = {getItem: k => kept[k] ?? null, setItem: (k, v) => { kept[k] = v; }};\n"
            "const document = {querySelectorAll: () => []};\n"
            "let calls = [];\nfunction phReopen(){ calls.push('reopen'); }\n"
            "function phRelease(){ calls.push('release'); }\n"
            + _body(PHONE_JS, "phRoute") + _body(PHONE_JS, "phRouteView") + _body(PHONE_JS, "phSetRoute"))


def test_speaker_is_the_default_and_handset_is_remembered():
    got = _node(_route_js("{}") + """
const PHC = {on: false};
const first = phRoute();
phSetRoute("handset");
const after = phRoute();
kept["alfred-phone-route"] = "nonsense";
console.log(JSON.stringify({first, after, odd: phRoute(), calls}));""")
    assert got == {"first": "speaker", "after": "handset", "odd": "speaker", "calls": []}


def test_a_switch_mid_call_opens_or_closes_the_mic():
    got = _node(_route_js("{}") + """
const PHC = {on: true, released: true, saying: true, say: [], handset: false,
             barge: {t: 900, echo: 0.01, over: 90}, heard: 180, quiet: 0, speech: ["a"], pre: ["b"]};
phSetRoute("handset");
const toHandset = calls.slice(); calls = [];
const slate = [PHC.barge, PHC.heard, PHC.speech.length, PHC.pre.length];
PHC.released = false;
phSetRoute("speaker");
console.log(JSON.stringify({toHandset, toSpeaker: calls, handset: PHC.handset, slate}));""")
    assert got == {"toHandset": ["reopen"], "toSpeaker": ["release"], "handset": False,
                   "slate": [None, 0, 0, 0]}


def test_a_failed_reopen_in_handset_leaves_the_session_alone():
    reopen = _body(PHONE_JS, "phReopen")
    failed = reopen[reopen.index("} catch (e){"):]
    assert '!PHC.handset && navigator.audioSession' in failed[:failed.index('"playback"')]
