"""DETERMINISTIC EVAL: a steadier cloned voice (decision 0069, the voice fix).
Offline: synthetic WAVs, no voice server, no audio device.

  1. Every spoken chunk is brought to one loudness (voice.normalise), with
     its peaks kept under PEAK_DBFS, and cloned_speech applies it.
  2. The first line of a reply is spoken alone; each later request takes two
     lines when two are waiting (phone.js phPair, call.js callTake), and the
     next request is still fetched while a line plays.
  3. The temperature is 0.15.

The node tests skip where node is not installed; the source checks always run.
"""

from __future__ import annotations

import inspect
import io
import math
import wave
from pathlib import Path

from estate.gateway import voice
from estate.ops import phone
from evals.helpers import js_function as _body
from evals.helpers import run_node as _node

ROOT = Path(__file__).resolve().parents[2]
PHONE_JS = (phone.APP / "phone.js").read_text(encoding="utf-8")
CALL_JS = (ROOT / "estate" / "ops" / "static" / "js" / "call.js").read_text(encoding="utf-8")


def _wav(samples: list[float], rate: int = 24000, width: int = 2) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(width)
        w.setframerate(rate)
        top = 2 ** (8 * width - 1) - 1
        w.writeframes(b"".join(int(s * top).to_bytes(width, "little", signed=True) for s in samples))
    return buf.getvalue()


def _tone(level: float, seconds: float = 0.5, hz: float = 150, rate: int = 24000) -> list[float]:
    return [level * math.sin(2 * math.pi * hz * i / rate) for i in range(int(rate * seconds))]


def _read(data: bytes) -> list[int]:
    with wave.open(io.BytesIO(data)) as w:
        raw = w.readframes(w.getnframes())
    return [int.from_bytes(raw[i:i + 2], "little", signed=True) for i in range(0, len(raw), 2)]


def _dbfs(xs: list[int]) -> float:
    return 20 * math.log10(math.sqrt(sum(x * x for x in xs) / len(xs)) / 32768)


# ---- 1. one loudness --------------------------------------------------------------

def test_a_quiet_line_and_a_loud_line_come_out_at_the_same_level():
    quiet, loud = voice.normalise(_wav(_tone(0.05))), voice.normalise(_wav(_tone(0.6)))
    assert abs(_dbfs(_read(quiet)) - voice.LOUDNESS_DBFS) < 0.2
    assert abs(_dbfs(_read(quiet)) - _dbfs(_read(loud))) < 0.2


def test_pauses_do_not_count_towards_the_level():
    # the same sentence with a long silence after it is not made louder
    plain = voice.normalise(_wav(_tone(0.1)))
    padded = voice.normalise(_wav(_tone(0.1) + [0.0] * 24000))
    assert abs(max(map(abs, _read(plain))) - max(map(abs, _read(padded)))) < 40


def test_the_peak_never_passes_the_limit():
    spiky = _tone(0.01) + [0.9] + _tone(0.01)       # one click in a quiet line
    xs = _read(voice.normalise(_wav(spiky)))
    assert max(map(abs, xs)) <= 10 ** (voice.PEAK_DBFS / 20) * 32767 + 1


def test_faint_noise_is_never_lifted_past_the_gain_cap():
    faint = _wav(_tone(0.009))          # RMS about -44 dBFS: just over the voiced floor, 26 dB under target
    before, after = _dbfs(_read(faint)), _dbfs(_read(voice.normalise(faint)))
    assert abs((after - before) - voice.MAX_GAIN_DB) < 0.3


def test_the_format_is_kept_and_anything_else_comes_back_as_it_came():
    data = _wav(_tone(0.2, rate=22050), rate=22050)
    with wave.open(io.BytesIO(voice.normalise(data))) as w:
        assert (w.getframerate(), w.getsampwidth(), w.getnchannels(), w.getnframes()) == (22050, 2, 1, 11025)
    silent = _wav([0.0] * 4800)
    assert voice.normalise(silent) == silent
    assert voice.normalise(b"not a wav") == b"not a wav"
    wide = _wav(_tone(0.2), width=3)   # only 16-bit PCM is changed
    assert voice.normalise(wide) == wide


def test_cloned_speech_normalises_what_it_joins():
    src = inspect.getsource(voice.cloned_speech)
    assert "normalise(join_wavs(resp.read()))" in src


# ---- 2. first alone, then pairs ---------------------------------------------------

def test_phone_pairs_only_unfetched_lines_and_never_three():
    got = _node(_body(PHONE_JS, "phPair") + """
const a = [{text: "One."}, {text: "Two."}, {text: "Three."}];
phPair(a); const once = a.map(l => l.text);
phPair(a); const twice = a.map(l => l.text);           // the pair never takes a third
const b = [{text: "One.", ahead: 1}, {text: "Two."}]; phPair(b);
const c = [{text: "One."}, {text: "Two.", wav: 1}]; phPair(c);
const d = [{text: "Only."}]; phPair(d);
console.log(JSON.stringify({once, twice, b: b.length, c: c.length, d: d.length}));""")
    assert got == {"once": ["One. Two.", "Three."], "twice": ["One. Two.", "Three."], "b": 2, "c": 2, "d": 1}


def test_phone_drain_plays_the_first_line_alone_and_pairs_before_fetching_ahead():
    drain = _body(PHONE_JS, "phDrain")
    shift = drain.index("const line = PHC.say.shift();")
    pair = drain.index("phPair(PHC.say);")
    ahead = drain.index("PHC.say.slice(0, PH_AHEAD).forEach(phAhead);")
    say = drain.index("await phSay(line.text, line.wav, line.ahead);")
    # the line being played was taken before any pairing; the one fetched ahead is the pair
    assert shift < pair < ahead < say


def test_dashboard_takes_one_line_first_then_two():
    drain = _body(CALL_JS, "callDrain")
    assert "let next = callSay.length ? voiceAudio(callSay.shift()) : null;" in drain
    assert "voiceAudio(callTake(callSay))" in drain
    got = _node(_body(CALL_JS, "callTake") + """
const s = ["Two.", "Three.", "Four."];
console.log(JSON.stringify([callTake(s), callTake(s), s.length]));""")
    assert got == ["Two. Three.", "Four.", 0]


# ---- 3. the temperature -----------------------------------------------------------

def test_the_temperature_is_the_measured_one():
    assert voice.TTS_TEMPERATURE == 0.15


# ---- the flow between sentences (Mr Nair, 2026-12-11) --------------------------

def test_a_line_arriving_mid_speech_is_made_at_once():
    js = (phone.APP / "phone.js").read_text(encoding="utf-8")
    speak = js[js.index("function phSpeak("):js.index("async function phDrain(")]
    assert "if (!PHC.saying) return phDrain();" in speak
    assert "PHC.say.slice(0, PH_AHEAD).forEach(phAhead);" in speak
    assert "const PH_AHEAD = 2;" in js


def test_clip_silence_is_trimmed_to_a_short_margin():
    import array
    import io
    import wave

    from estate.gateway import voice
    rate = 24000
    pcm = array.array("h", [0] * (rate // 2) + [8000, -8000] * (rate // 4) + [0] * (rate // 2))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm.tobytes())
    with wave.open(io.BytesIO(voice.trim_silence(buf.getvalue()))) as w:
        ms = w.getnframes() / rate * 1000
    assert 500 + voice.TRIM_KEEP_LEAD_MS <= ms <= 500 + voice.TRIM_KEEP_LEAD_MS + voice.TRIM_KEEP_TRAIL_MS + 20
    assert voice.trim_silence(b"not a wav") == b"not a wav"
