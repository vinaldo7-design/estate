"""DETERMINISTIC EVAL: hearing as he talks (decision 0048).

  1. The chunking: pieces of 200 to 500 ms, 320 by default, and when the page
     sends one.
  2. The end of a turn, as a pure function of the quiet and Smart Turn's score,
     with the hard cap and the fallback when the model is missing.
  3. The gate started early on a stable transcript, kept or run again.
  4. A call with the [voice] extra missing says speech is off.
  5. Whisper is gone: one speech model on the machine.
  6. Before and after on a fixture WAV, with fakes on a fake clock.

No model is downloaded: the recogniser and the turn model are fakes.
"""

from __future__ import annotations

import array
import math
import re
import tomllib
import wave
from pathlib import Path

import pytest

from estate.gateway import hearing
from estate.gateway.hearing import Hearing, end_of_turn, send_now

ROOT = Path(__file__).resolve().parents[2]
CALL_JS = (ROOT / "estate" / "ops" / "static" / "js" / "call.js").read_text(encoding="utf-8")


class Clock:
    """A fake clock, in seconds, that the fakes move on."""

    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class FakeStream:
    """A streaming recogniser that returns a script, one line per piece, and
    charges `cost` seconds of the fake clock for each."""

    def __init__(self, script, clock=None, cost=0.030):
        self.script, self.clock, self.cost, self.i, self.closed = script, clock, cost, 0, False

    def add(self, samples):
        if self.clock:
            self.clock.t += self.cost
        text = self.script[min(self.i, len(self.script) - 1)]
        self.i += 1
        return text

    def close(self):
        self.closed = True


class FakeTurn:
    """Smart Turn, faked: a score per question, then the last one again."""

    def __init__(self, scores, clock=None, cost=0.065):
        self.scores, self.clock, self.cost, self.asked = scores, clock, cost, []

    def __call__(self, window):
        if self.clock:
            self.clock.t += self.cost
        self.asked.append(sum(len(p) for p in window))
        return self.scores[min(len(self.asked) - 1, len(self.scores) - 1)]


# ---- 1. chunking -------------------------------------------------------------------

def test_pieces_are_320_ms_and_clamped_to_200_to_500():
    assert hearing.piece_ms() == 320
    assert hearing.piece_ms(50) == 200 and hearing.piece_ms(900) == 500
    one_second = [0.0] * 16000
    assert [len(p) for p in hearing.pieces(one_second)] == [5120, 5120, 5120, 640]
    assert [len(p) for p in hearing.pieces(one_second, ms=100)] == [3200] * 5


@pytest.mark.parametrize("gathered, before, now, sent", [
    (85, 0, 0, False),        # still gathering
    (340, 0, 0, True),        # a full piece
    (170, 170, 255, True),    # quiet just reached 200 ms: ask now
    (85, 950, 1040, True),    # quiet just reached 1000 ms: ask again (decision 0069)
    (85, 255, 340, False),    # already asked at 200: wait for the piece
    (170, 2455, 2540, True),  # quiet just reached the cap
])
def test_the_page_sends_a_piece_when(gathered, before, now, sent):
    assert send_now(gathered, before, now) is sent


def test_the_call_page_uses_the_same_numbers():
    assert re.search(r"const CALL_PIECE_MS = 320;", CALL_JS)
    assert re.search(r"const CALL_ASK_MS = 200;", CALL_JS)
    assert re.search(r"const CALL_CAP_MS = 2500;", CALL_JS)
    assert re.search(rf"const CALL_CONFIRM_MS = {hearing.CONFIRM_MS};", CALL_JS)
    assert "CALL_CONFIRM_MS" in CALL_JS[CALL_JS.index("function callSendNow("):]
    assert "/api/voice/stream" in CALL_JS
    assert "CALL_END_MS" not in CALL_JS             # no fixed end-of-speech wait


# ---- 2. the end of a turn ----------------------------------------------------------

@pytest.mark.parametrize("silence, score, decision", [
    (0, None, "listen"),
    (150, 0.99, "listen"),      # too soon to ask
    (200, 0.96, "end"),         # very sure: he has finished
    (200, 0.9, "hold"),         # decision 0069: early, and not sure enough
    (256, 0.847, "hold"),       # the score that cut the owner off on 2026-12-10
    (699, 0.94, "hold"),
    (1000, 0.5, "end"),         # 1000 ms of quiet: the old bar applies
    (900, 0.49, "hold"),
    (255, 0.2, "hold"),         # a pause mid-thought: keep listening
    (1900, 0.1, "hold"),
    (2500, 0.1, "end"),         # the hard cap wins over the model
    (5000, None, "end"),
    (300, None, "listen"),      # no model: the old fixed wait
    (1000, None, "end"),
])
def test_end_of_turn_is_a_function_of_quiet_and_score(silence, score, decision):
    assert end_of_turn(silence, score) == decision


def test_smart_turn_is_asked_only_between_200_ms_and_the_cap():
    assert not hearing.should_ask(150)
    assert hearing.should_ask(200) and hearing.should_ask(1999)
    assert not hearing.should_ask(2500)


def test_a_turn_model_that_always_says_not_finished_still_ends_at_the_cap():
    clock = Clock()
    turn = FakeTurn([0.1], clock)
    ears = Hearing(FakeStream(["hello there"], clock), turn, clock=clock)
    samples = _tone(1.0) + [0.0] * 16000 * 4
    out = hearing.replay(samples, ears)
    assert out["decision"] == "end" and out["score"] is None   # the cap, not the model
    assert len(turn.asked) >= 5                                 # it was asked, and said no


def test_a_broken_turn_model_falls_back_to_the_fixed_wait():
    def broken(_window):
        raise RuntimeError("bad onnx")
    ears = Hearing(FakeStream(["hello"]), broken)
    assert ears.feed([0.0] * 100, 255)["decision"] == "listen"   # asked, failed, waits
    assert ears.turn_model is None
    assert ears.feed([0.0] * 100, 1000)["decision"] == "end"


def test_smart_turn_hears_only_the_last_eight_seconds():
    turn = FakeTurn([0.1])
    ears = Hearing(FakeStream(["a"]), turn)
    for _ in range(40):                       # 40 pieces of 320 ms: 12.8 s
        ears.feed([0.0] * 5120, 255)
    assert 8 * 16000 <= turn.asked[-1] < 8 * 16000 + 5120


def test_the_end_closes_the_stream_and_reports_the_time_from_the_quiet():
    clock = Clock()
    stream = FakeStream(["what is the time"], clock)
    ears = Hearing(stream, FakeTurn([0.96], clock), clock=clock)
    ears.feed([0.0] * 100, 0)
    clock.t = 10.0
    out = ears.feed([0.0] * 100, 255)
    assert out["decision"] == "end" and out["text"] == "what is the time"
    assert out["timing_ms"] == 255 + 30 + 65 and stream.closed


# ---- 3. the gate, early ------------------------------------------------------------

def test_the_gate_is_ready_on_four_stable_words():
    assert not hearing.gate_ready(["what is on my"])
    assert not hearing.gate_ready(["what is on", "what is on"])            # too few words
    assert not hearing.gate_ready(["what is on my", "what is on my calendar"])
    assert hearing.gate_ready(["what is on my calendar", "What is on my calendar?"])


def test_only_a_change_of_words_is_material():
    assert not hearing.differs_materially("what is on my calendar", "What is on my calendar, um?")
    assert hearing.differs_materially("what is on my calendar", "what is on my calendar tomorrow")
    assert hearing.differs_materially("book dinner at eight", "book dinner at nine")


def _gated(script, scores, busy=False):
    started, kept = [], []
    ears = Hearing(FakeStream(script), FakeTurn(scores), start_gate=started.append,
                   keep_gate=lambda early, final: kept.append((early, final)))
    outs = []
    for quiet in (0, 0, 255, 0, 255):
        outs.append(ears.feed([0.0] * 100, quiet, busy=busy))
        if outs[-1]["decision"] == "end":     # the dashboard drops a hearing here
            break
    return outs, started, kept


def test_the_early_gate_is_kept_when_the_words_do_not_change():
    outs, started, kept = _gated(["what is on my", "what is on my calendar",
                                  "what is on my calendar", "What is on my calendar?"], [0.2, 0.96])
    assert started == ["what is on my calendar"]           # once, while he paused
    assert outs[-1]["gate"] == "kept"
    assert kept == [("what is on my calendar", "What is on my calendar?")]


def test_the_gate_runs_again_when_the_words_change():
    outs, started, kept = _gated(["what is on my", "what is on my calendar",
                                  "what is on my calendar", "what is on my calendar tomorrow"],
                                 [0.2, 0.96])
    assert started == ["what is on my calendar", "what is on my calendar tomorrow"]
    assert outs[-1]["gate"] == "rerun" and kept == []


def test_a_short_question_starts_the_gate_at_the_end_and_a_busy_call_leaves_it():
    outs, started, _ = _gated(["what time", "what's the time"], [0.96])   # under four words
    assert outs[2]["gate"] == "started" and started == ["what's the time"]
    outs, started, _ = _gated(["what time", "what time is it"], [0.96])   # four, stable at the end
    assert outs[2]["gate"] == "kept" and started == ["what time is it"]
    outs, started, _ = _gated(["what is on my calendar"] * 3, [0.96], busy=True)
    assert outs[-1]["gate"] == "none" and started == []


def test_the_memory_hands_an_early_decision_to_the_final_text(tmp_path):
    from evals.helpers import ScriptedClient, make_alfred, response, text_block

    client = ScriptedClient([response([text_block('{"retrieve": false}')])])
    memory = make_alfred(tmp_path / "home", client=client).memory
    memory.start_gate("what is on my calendar")
    first = memory._early_gate
    memory.start_gate("what is on my calendar")            # the turn starting it again
    assert memory._early_gate is first                      # is the same decision, not a second call
    memory.keep_gate("what is on my calendar", "What is on my calendar?")
    assert memory._early_gate[0] == "What is on my calendar?"
    assert memory._early_decision("What is on my calendar?", None)[0] is False


def test_a_replaced_early_gate_is_joined_and_its_call_reported(tmp_path):
    from evals.helpers import ScriptedClient, make_alfred, response, text_block

    client = ScriptedClient([response([text_block('{"retrieve": false}')]) for _ in range(2)])
    memory = make_alfred(tmp_path / "home", client=client).memory
    early, final = "tell me about the tailscale setup", "tell me about the tailscale setup please"
    memory.start_gate(early)
    memory.start_gate(final)                                # the words changed: run again
    old = memory._early_gate[2]["replaced"][0]
    assert old[0] == early
    memory._early_decision(final, None)
    assert not old[1].is_alive()                            # joined, so its call is counted now
    assert memory._early_gate is None


# ---- 4. speech off -----------------------------------------------------------------

def _off(*_a, **_k):
    raise hearing.SpeechOff(hearing.SPEECH_OFF)


def test_a_call_without_the_voice_extra_says_speech_is_off(monkeypatch):
    from estate.ops import dashboard

    monkeypatch.setattr(dashboard, "_parakeet_model", _off)
    monkeypatch.setattr(dashboard, "_hearings", {})
    monkeypatch.setattr(hearing, "available", lambda: False)
    out = dashboard.voice_stream({"call": "c1", "audio": "UklGRg==", "silence_ms": 0})
    assert out == {"error": hearing.SPEECH_OFF, "off": True}
    assert dashboard.transcribe_audio(b"RIFF....") == {"error": hearing.SPEECH_OFF, "off": True}
    assert dashboard.voice_stream({"call": "c1", "warm": True}) == {"error": hearing.SPEECH_OFF,
                                                                    "off": True}


def test_a_model_that_fails_to_load_is_an_error_not_a_crash(monkeypatch):
    from estate.ops import dashboard

    def broken():
        raise OSError("no network")
    monkeypatch.setattr(hearing, "available", lambda: True)
    monkeypatch.setattr(dashboard, "_parakeet_model", broken)
    out = dashboard.voice_stream({"call": "c1", "audio": "UklGRg=="})
    assert out == {"error": "Speech could not load: no network"}
    assert dashboard.transcribe_audio(b"RIFF") == {"error": "Speech could not load: no network"}
    warmed = []
    monkeypatch.setattr(dashboard, "warm_hearing", lambda: warmed.append(1))
    assert dashboard.voice_stream({"warm": True}) == {"ok": True} and warmed == [1]   # never waits


def test_make_voice_without_the_extra_says_speech_is_off(monkeypatch):
    from estate.gateway import voice

    monkeypatch.setattr(hearing, "load_parakeet", _off)
    with pytest.raises(hearing.SpeechOff, match="Speech is off"):
        voice.Ears()


def test_the_stream_keeps_one_hearing_per_turn_and_drops_it_at_the_end(monkeypatch):
    from estate.ops import dashboard

    made = []

    def new_hearing():
        made.append(Hearing(FakeStream(["hello", "hello there"]), FakeTurn([0.96])))
        return made[-1]
    monkeypatch.setattr(hearing, "available", lambda: True)
    monkeypatch.setattr(dashboard, "_parakeet_model", lambda: object())
    monkeypatch.setattr(dashboard, "_new_hearing", new_hearing)
    monkeypatch.setattr(dashboard, "pcm_wav_16k", lambda raw: [0.0] * 100)
    monkeypatch.setattr(dashboard, "_hearings", {})
    first = dashboard.voice_stream({"call": "c1-1", "audio": "UklGRg==", "silence_ms": 0})
    assert first["decision"] == "listen" and first["text"] == "hello"
    last = dashboard.voice_stream({"call": "c1-1", "audio": "UklGRg==", "silence_ms": 255})
    assert last["decision"] == "end" and last["text"] == "hello there"
    assert len(made) == 1 and dashboard._hearings == {}
    assert dashboard.voice_stream({"audio": "UklGRg=="})["error"]           # no call id
    # turns a hang-up left open are dropped, oldest first, and closed
    for n in range(dashboard.HEARINGS_MAX + 2):
        dashboard.voice_stream({"call": f"c2-{n}", "audio": "UklGRg==", "silence_ms": 0})
    assert len(dashboard._hearings) == dashboard.HEARINGS_MAX
    assert "c2-0" not in dashboard._hearings and made[1].recogniser.closed


def test_a_piece_that_fails_closes_its_turn(monkeypatch):
    from estate.ops import dashboard

    class Broken(FakeStream):
        def add(self, samples):
            raise RuntimeError("metal")
    stream = Broken(["x"])
    monkeypatch.setattr(hearing, "available", lambda: True)
    monkeypatch.setattr(dashboard, "_parakeet_model", lambda: object())
    monkeypatch.setattr(dashboard, "_new_hearing", lambda: Hearing(stream))
    monkeypatch.setattr(dashboard, "pcm_wav_16k", lambda raw: [0.0] * 100)
    monkeypatch.setattr(dashboard, "_hearings", {})
    out = dashboard.voice_stream({"call": "c3", "audio": "UklGRg=="})
    assert out == {"error": "transcription failed: metal"}
    assert stream.closed and dashboard._hearings == {}


# ---- 5. one speech model -----------------------------------------------------------

def test_whisper_is_gone_and_the_voice_extra_carries_the_new_models():
    extras = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    voice = " ".join(extras["project"]["optional-dependencies"]["voice"])
    assert "whisper" not in voice
    for name in ("parakeet-mlx", "onnxruntime", "huggingface-hub", "numpy"):
        assert name in voice
    core = " ".join(extras["project"]["dependencies"])
    assert not any(n in core for n in ("parakeet", "onnxruntime", "huggingface"))
    # Smart Turn's input is Whisper's log-mel, so the word may be named in
    # hearing.py; the model, its settings and its functions may not appear.
    gone = re.compile(r"faster.whisper|WhisperModel|ESTATE_WHISPER|_whisper|Local Whisper|Mac's Whisper")
    for path in (ROOT / "estate").rglob("*"):
        if path.suffix in {".py", ".js", ".html"}:
            assert not gone.search(path.read_text(encoding="utf-8")), path


def test_the_log_mel_has_smart_turns_shape():
    np = pytest.importorskip("numpy")   # the [voice] extra; CI installs only .[dev]
    spec = hearing.log_mel(np.sin(np.arange(16000) / 5).astype("float32"))
    assert spec.shape == (80, 800) and spec.dtype == np.float32
    bank = hearing._mel_filters()
    assert bank.shape == (80, 201) and (bank >= 0).all()


# ---- 6. before and after on a fixture WAV ------------------------------------------

STEP_MS, WHISPER_MS, GATE_MS = 85, 300, 2100


def _tone(seconds, amp=0.3):
    return [amp * math.sin(2 * math.pi * 220 * i / 16000) for i in range(int(16000 * seconds))]


def _fixture(tmp_path, parts) -> list[float]:
    """Write the clip as a 16-bit WAV, then read it back as the page would."""
    samples = []
    for kind, seconds in parts:
        samples += _tone(seconds) if kind == "speech" else [0.0] * int(16000 * seconds)
    path = tmp_path / "fixture.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(array.array("h", (int(x * 32767) for x in samples)).tobytes())
    with wave.open(str(path)) as w:
        pcm = array.array("h", w.readframes(w.getnframes()))
    return [x / 32768 for x in pcm]


def _fixed_wait(samples, wait_ms=700, bar=0.012):
    """The old page: from the end of speech until the quiet reaches `wait_ms`."""
    step, quiet, speech_end = 16000 * STEP_MS // 1000, 0.0, 0.0
    for i in range(0, len(samples), step):
        chunk = samples[i:i + step]
        t = 1000 * (i + len(chunk)) / 16000
        if math.sqrt(sum(x * x for x in chunk) / len(chunk)) > bar:
            quiet, speech_end = 0.0, t
        elif speech_end:
            quiet += 1000 * len(chunk) / 16000
            if quiet >= wait_ms:
                return t - speech_end
    raise AssertionError("never ended")


def _after(samples, script, scores):
    clock, gate_at = Clock(), []
    ears = Hearing(FakeStream(script, clock), FakeTurn(scores, clock),
                   start_gate=lambda text: gate_at.append(clock()), keep_gate=lambda *_: None,
                   clock=clock)
    out = hearing.replay(samples, ears)
    # the gate's start, from the fake clock to the clip's time
    start_ms, c0 = next((s, c) for s, c in reversed(out["feeds"]) if c <= gate_at[-1])
    gate_done = start_ms + 1000 * (gate_at[-1] - c0) + GATE_MS - out["speech_end_ms"]
    return out, max(out["final_ms"], round(gate_done))


def test_latency_on_the_fixture(tmp_path):
    """The numbers in decision 0048's table."""
    one_breath = _fixture(tmp_path, [("speech", 1.2), ("quiet", 2.5)])
    before_final = _fixed_wait(one_breath) + WHISPER_MS
    assert (before_final, before_final + GATE_MS) == (1065, 3165)

    script = ["what is", "what is on my", "what is on my calendar",
              "what is on my calendar today", "what is on my calendar today"]
    out, handoff = _after(one_breath, script, [0.96])
    assert out["gate"] == "kept"
    assert (out["final_ms"], handoff) == (350, 2385)

    # a pause mid-thought: Smart Turn holds, the gate starts in the pause and
    # is kept, because all he added was "um"
    paused = _fixture(tmp_path, [("speech", 1.2), ("quiet", 0.6), ("speech", 0.4), ("quiet", 2.5)])
    assert _fixed_wait(paused) + WHISPER_MS == 1065      # 600 ms never split the old wait either
    script = script + ["what is on my calendar today um"] * 4
    out, handoff = _after(paused, script, [0.2, 0.96])
    assert out["gate"] == "kept"
    assert (out["final_ms"], handoff) == (350, 1450)


def test_a_middling_score_now_waits_for_the_confirm_mark(tmp_path):
    """Decision 0069's cost: a 0.9 score no longer ends the turn at 350 ms,
    only once the quiet reaches CONFIRM_MS (the piece after 1000 ms; 700 until 2026-12-10)."""
    one_breath = _fixture(tmp_path, [("speech", 1.2), ("quiet", 2.5)])
    script = ["what is", "what is on my", "what is on my calendar",
              "what is on my calendar today", "what is on my calendar today"]
    out, _ = _after(one_breath, script, [0.9])
    assert out["final_ms"] == 1125
