"""DETERMINISTIC EVAL: faster calls (decision 0046).

  1. A call turn is answered by the call model (ESTATE_CALL_MODEL, default
     Sonnet 5.5) even in shadow mode, with no thinking budget; the router's
     own rules still step it up to Opus; a model chosen by hand still wins;
     routing off still turns it off; a call is never sticky.
  2. The dashboard call (call.js) and the phone call (phone.js) hand each
     finished sentence to speech as it streams, not the whole reply at the end.
  3. The phone's end-of-speech wait is the one the decision record lists, and
     speech is warmed when a call starts (Parakeet since decision 0048).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from estate import integrations
from estate.ops import dashboard
from estate.runtime import model_router as mr
from evals.helpers import ScriptedClient, make_alfred, response, text_block
from evals.helpers import js_function as _body

STATIC = Path(dashboard.__file__).parent / "static"
CALL_JS = (STATIC / "js" / "call.js").read_text(encoding="utf-8")
PHONE_JS = (STATIC / "phone" / "phone.js").read_text(encoding="utf-8")
NODE = shutil.which("node")
SONNET, OPUS, HAIKU = "claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    for name in (mr.MODE_ENV, mr.MANUAL_ENV, mr.CALL_ENV):
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / ".env"
    path.write_text("", encoding="utf-8")
    monkeypatch.setattr(integrations, "_env_path", lambda: path)


def _decide(message, home, **kw):
    return mr.decide(message, home=home, provider="claude-plan", **kw)


# ---- 1. the call tier ------------------------------------------------------------

def test_a_call_turn_picks_sonnet_and_it_answers_in_shadow_mode(tmp_path):
    d = _decide("what's on my calendar tomorrow afternoon please", tmp_path, call=True)
    assert d.mode == "shadow" and d.call and d.pick == SONNET
    assert mr.applies(d)
    # the same message typed, not spoken, is only recorded, as before
    assert not mr.applies(_decide("what's on my calendar tomorrow afternoon please", tmp_path))


def test_a_quick_call_turn_is_sonnet_too(tmp_path):
    assert _decide("hi", tmp_path, call=True).pick == SONNET


def test_a_deep_call_turn_steps_up_to_opus(tmp_path):
    d = _decide("design a better retrieval gate for my memory", tmp_path, call=True)
    assert d.size == "deep" and d.pick == OPUS and mr.applies(d)


def test_an_escalation_steps_a_call_up_to_opus(tmp_path):
    (tmp_path / mr.LEDGER).write_text(json.dumps(
        {"ts": "2026-12-09T10:00:00+0800", "size": "standard", "escalated": False,
         "limit_reached": True}) + "\n", encoding="utf-8")
    d = _decide("what's on my calendar tomorrow afternoon please", tmp_path, call=True)
    assert d.escalated and d.size == "deep" and d.pick == OPUS


def test_the_call_model_is_a_setting(tmp_path, monkeypatch):
    monkeypatch.setenv(mr.CALL_ENV, HAIKU)
    assert _decide("what's on my calendar tomorrow afternoon please", tmp_path, call=True).pick == HAIKU
    # a deep task still goes to the deep tier
    assert _decide("debug why the dashboard hangs", tmp_path, call=True).pick == OPUS


def test_a_model_chosen_by_hand_wins_on_a_call(tmp_path, monkeypatch):
    monkeypatch.setenv(mr.MANUAL_ENV, "1")
    assert not mr.applies(_decide("hello there, how is the weather", tmp_path, call=True))


def test_routing_off_turns_the_call_tier_off(tmp_path, monkeypatch):
    monkeypatch.setenv(mr.MODE_ENV, "off")
    assert _decide("hello there", tmp_path, call=True) is None


def test_a_call_is_never_sticky(tmp_path, monkeypatch):
    monkeypatch.setenv(mr.MODE_ENV, "on")
    (tmp_path / mr.LEDGER).write_text(json.dumps(
        {"ts": "2026-12-09T10:00:00+0800", "size": "deep", "applied": True,
         "session": "s1", "escalated": False}) + "\n", encoding="utf-8")
    row_time = datetime.strptime("2026-12-09T10:00:00+0800", "%Y-%m-%dT%H:%M:%S%z").timestamp()
    now = row_time + 60   # one minute after the row
    typed = _decide("what's on my calendar tomorrow afternoon please", tmp_path,
                    session="s1", now=now)
    spoken = _decide("what's on my calendar tomorrow afternoon please", tmp_path,
                     session="s1", now=now, call=True)
    assert typed.sticky and typed.pick == OPUS
    assert not spoken.sticky and spoken.pick == SONNET


def test_a_call_turn_has_no_thinking_unless_deep(tmp_path):
    d = _decide("what's on my calendar tomorrow afternoon please", tmp_path, call=True)
    assert mr.effort_size(d) == "quick"
    assert mr.effort_env(mr.effort_size(d))["MAX_THINKING_TOKENS"] == "0"
    assert mr.receipt(d)["effort"]["thinking"] == 0 and mr.receipt(d)["call"] is True
    deep = _decide("debug why the dashboard hangs", tmp_path, call=True)
    assert mr.effort_size(deep) == "deep"
    typed = _decide("what's on my calendar tomorrow afternoon please", tmp_path)
    assert mr.effort_size(typed) == "standard"


def _turn(tmp_path, message, spoken):
    client = ScriptedClient([response([text_block('{"retrieve": false}')]),
                             response([text_block("Hello.")])])
    app = make_alfred(tmp_path / "home", client=client, model=OPUS)
    return app, app.respond(message, source="voice", spoken=spoken)


def test_a_spoken_turn_runs_on_the_call_model_and_puts_the_model_back(tmp_path):
    app, result = _turn(tmp_path, "what's on my calendar tomorrow afternoon please", True)
    routing = result.receipt["routing"]
    assert routing["applied"] is True and routing["call"] is True
    assert result.receipt["model"]["id"] == SONNET
    assert app.settings.model == OPUS


def test_a_typed_turn_still_runs_on_its_own_model(tmp_path):
    _, result = _turn(tmp_path, "what's on my calendar tomorrow afternoon please", False)
    assert result.receipt["routing"]["applied"] is False
    assert result.receipt["model"]["id"] == OPUS


# ---- 2. speech as the reply streams -------------------------------------------

def test_both_pages_cut_sentences_the_same_way():
    call_cut = _body(CALL_JS, "callSpeechCut").split("\n", 1)[1]
    phone_cut = _body(PHONE_JS, "phSpeechCut").split("\n", 1)[1]
    assert call_cut == phone_cut


def test_the_watchers_speak_on_text_not_only_at_the_end():
    watcher = _body(CALL_JS, "callWatcher")
    text = watcher[watcher.index('ev.kind === "text"'):watcher.index('ev.kind === "step"')]
    assert "callSpeechCut(" in text and "callTell(" in text
    assert 'ev.stop_reason === "end_turn"' in watcher       # the rest, before the stream closes
    send = _body(PHONE_JS, "phCallSend")
    text = send[send.index('ev.kind === "text"'):send.index('ev.kind === "llm"')]
    assert "phSpeechCut(" in text and "tell(cut.ready)" in text


def _node(script: str) -> dict:
    if not NODE:
        pytest.skip("node is not installed")
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True, timeout=30)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_the_cut_waits_for_a_sentence_to_finish():
    got = _node(_body(CALL_JS, "callSpeechCut") + """
const r = [callSpeechCut("Hello there. How"), callSpeechCut("It is 29.6"),
           callSpeechCut("Take an umbrella\\nAnd"), callSpeechCut("Yes!")];
console.log(JSON.stringify(r));""")
    assert got[0] == {"ready": "Hello there. ", "rest": "How"}
    assert got[1] == {"ready": "", "rest": "It is 29.6"}            # no cut inside a number
    assert got[2] == {"ready": "Take an umbrella\n", "rest": "And"}
    assert got[3] == {"ready": "", "rest": "Yes!"}                  # the end waits for end_turn


DASH_STUBS = """
let callOn = true, callSay = [], callBuf = "", callTold = false, callStepTold = false, callHushed = false;
const spoken = [], marks = [];
const CHAT = [{role: "alfred", reply: "The whole reply. Spoken twice if wrong."}];
function callSpeak(t){ spoken.push(t); }
function postJSON(){ spoken.push("NARRATED"); return Promise.resolve({}); }
function callAfterTurn(){}
"""


DASH_FNS = ("callSpeechCut", "callTell", "callWatcher", "callBeforeNote")   # callBeforeNote since 0069


def test_the_dashboard_call_speaks_the_first_sentence_as_it_streams():
    js = DASH_STUBS + "".join(_body(CALL_JS, n) for n in DASH_FNS)
    got = _node(js + """
callWatcher({kind: "text", delta: "Rain at three. Take"}); marks.push(spoken.length);
callWatcher({kind: "text", delta: " an umbrella."}); marks.push(spoken.length);
callWatcher({kind: "llm", stop_reason: "end_turn", iteration: 0}); marks.push(spoken.length);
callWatcher({kind: "turn_end"}); marks.push(spoken.length);
console.log(JSON.stringify({spoken, marks}));""")
    assert got["marks"] == [1, 1, 2, 2]
    assert got["spoken"] == ["Rain at three. ", "Take an umbrella."]


def test_the_dashboard_call_still_narrates_a_tool_with_no_plan_and_hushes_after_a_talk_over():
    js = DASH_STUBS + "".join(_body(CALL_JS, n) for n in DASH_FNS)
    got = _node(js + """
callWatcher({kind: "step", tool: "get_weather"});
callWatcher({kind: "text", delta: "Checking now. "});
callWatcher({kind: "step", tool: "list_events"});
callHushed = true;
callWatcher({kind: "text", delta: "Not heard. "});
callWatcher({kind: "turn_end"});
console.log(JSON.stringify({spoken}));""")
    assert got["spoken"] == ["NARRATED", "Checking now. "]


def test_a_hushed_turn_that_never_streamed_is_not_spoken_and_a_list_marker_is_skipped():
    js = DASH_STUBS + "".join(_body(CALL_JS, n) for n in DASH_FNS)
    got = _node(js + """
callWatcher({kind: "text", delta: "1. "});
callWatcher({kind: "text", delta: "Milk.\\n"});
callHushed = true; callTold = false; callBuf = "";
callWatcher({kind: "turn_end"});
console.log(JSON.stringify({spoken}));""")
    assert got["spoken"] == ["Milk.\n"]


def test_a_tap_hushes_the_phone_reply_at_done_too():
    done = _body(PHONE_JS, "phCallSend")
    done = done[done.index('ev.kind === "done"'):]
    assert 'PHC.cut !== cut0 ? ""' in done


def test_a_reply_that_never_streamed_is_spoken_whole():
    js = DASH_STUBS + "".join(_body(CALL_JS, n) for n in DASH_FNS)
    got = _node(js + """
callWatcher({kind: "turn_end"});
console.log(JSON.stringify({spoken}));""")
    assert got["spoken"] == ["The whole reply. Spoken twice if wrong."]


PHONE_STUBS = """
const PH = {busy: false}, PHC = {on: true, cut: 0, say: [], queue: [], replied: false};
const spoken = [], marks = [];
function phRail(){} function phCoreState(){} function phCount(){} async function phAfterTurn(){}
function phLoadApprovals(){} function phSpeak(t){ spoken.push(t); }
function phSpeakReply(t){ spoken.push(t); }
function phApi(){ spoken.push("NARRATED"); return Promise.resolve({json: () => ({})}); }
"""


def test_the_phone_call_speaks_the_first_sentence_as_it_streams():
    # phBeforeNote (decision 0069) is real code here, not a stub: the note cut runs too
    js = PHONE_STUBS + _body(PHONE_JS, "phSpeechCut") + _body(PHONE_JS, "phBeforeNote") \
        + _body(PHONE_JS, "phCallVoice") + "async " + _body(PHONE_JS, "phCallSend")
    got = _node(js + """
const events = [
  {kind: "text", delta: "Rain at three. Take"}, "mark",
  {kind: "text", delta: " an umbrella."}, "mark",
  {kind: "llm", stop_reason: "end_turn", iteration: 0}, "mark",
  {kind: "done", reply: "Rain at three. Take an umbrella."}, "mark"];
async function phStream(_payload, onEvent){
  for (const ev of events){ if (ev === "mark") marks.push(spoken.length); else onEvent(ev); }
}
phCallSend("will it rain").then(() => console.log(JSON.stringify({spoken, marks})));""")
    assert got["marks"] == [1, 1, 2, 2]
    assert got["spoken"] == ["Rain at three. ", "Take an umbrella."]


# ---- 3. the waits ------------------------------------------------------------------

def test_the_phone_no_longer_waits_a_fixed_700_ms():
    # it streams to Parakeet and asks Smart Turn, as the dashboard does
    # (decision 0049, test_phone_hearing.py)
    assert "PH_END_MS" not in PHONE_JS and '"/phone/api/voice/stream"' in PHONE_JS


def test_speech_is_warmed_once_when_a_call_starts(monkeypatch):
    loads = []
    monkeypatch.setattr(dashboard, "_parakeet", None)
    monkeypatch.setattr(dashboard, "_smart_turn", None)
    monkeypatch.setattr(dashboard, "_parakeet_model", lambda: loads.append("parakeet"))
    monkeypatch.setattr(dashboard, "_turn_model", lambda: loads.append("turn"))
    thread = dashboard.warm_hearing()
    thread.join(5)
    assert loads == ["parakeet", "turn"]
    monkeypatch.setattr(dashboard, "_parakeet", object())
    monkeypatch.setattr(dashboard, "_smart_turn", False)   # tried, would not load
    assert dashboard.warm_hearing() is None          # loaded already: nothing to do
    src = Path(dashboard.__file__).read_text(encoding="utf-8")
    greeting = src[src.index('elif self.path == "/phone/api/call/greeting":'):]
    assert "warm_hearing()" in greeting[:200]


def test_a_failed_warm_is_logged_not_raised(monkeypatch, caplog):
    def broken():
        raise ImportError("no parakeet_mlx")
    monkeypatch.setattr(dashboard, "_parakeet", None)
    monkeypatch.setattr(dashboard, "_parakeet_model", broken)
    with caplog.at_level("WARNING", logger=dashboard.__name__):
        dashboard.warm_hearing().join(5)
    assert "Speech could not be warmed" in caplog.text


def test_a_turn_model_that_will_not_load_is_tried_once(monkeypatch, caplog):
    from estate.gateway import hearing

    tries = []

    def broken():
        tries.append(1)
        raise OSError("no network")
    monkeypatch.setattr(dashboard, "_smart_turn", None)
    monkeypatch.setattr(hearing, "SmartTurn", broken)
    with caplog.at_level("WARNING", logger=dashboard.__name__):
        assert dashboard._turn_model() is None
        assert dashboard._turn_model() is None
    assert tries == [1] and "using the fixed wait" in caplog.text
