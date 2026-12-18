"""DETERMINISTIC EVAL: the measuring scripts of decision 0069, offline.

scripts/voice_steadiness.py needs the voice server to run; its measuring parts
do not, so they are checked here on a synthetic tone. scripts/turn_scores.py
is checked on a fixture trace. No network, no audio device.
"""

from __future__ import annotations

import importlib.util
import io
import json
import math
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tone(hz: float, level: float, rate: int = 24000, seconds: float = 0.5) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(int(level * 32767 * math.sin(2 * math.pi * hz * i / rate)).to_bytes(2, "little", signed=True)
                               for i in range(int(rate * seconds))))
    return buf.getvalue()


def test_pitch_and_loudness_of_a_known_tone():
    vs = _load("voice_steadiness")
    xs, rate = vs.samples(_tone(150, 0.5))
    assert abs(vs.pitch_hz(xs, rate) - 150) < 5
    assert abs(vs.loudness_db(xs) - 20 * math.log10(0.5 / math.sqrt(2))) < 0.5   # a sine's RMS


def test_the_variants_make_the_requests_they_say():
    vs = _load("voice_steadiness")
    assert len(vs.REPLY) == 5
    assert vs.lines_for("old") == vs.REPLY
    assert len(vs.lines_for("pairs")) == 3 and vs.lines_for("pairs")[0] == " ".join(vs.REPLY[:2])
    assert vs.VARIANTS["cooler"] == {"ESTATE_TTS_TEMPERATURE": "0.15"}
    # the old path is pinned at 0.3, whatever the default now is
    assert vs.VARIANTS["old"] == vs.VARIANTS["pairs"] == {"ESTATE_TTS_TEMPERATURE": "0.3"}


def test_the_new_variant_is_the_path_the_phone_now_takes():
    vs = _load("voice_steadiness")
    assert vs.lines_for("new") == [vs.REPLY[0], " ".join(vs.REPLY[1:3]), " ".join(vs.REPLY[3:5])]
    assert vs.VARIANTS["new"] == {"ESTATE_TTS_TEMPERATURE": "0.15"} and vs.NORMALISED == {"new"}
    # the blind pair is old against new by default
    src = (ROOT / "scripts" / "voice_steadiness.py").read_text(encoding="utf-8")
    assert 'default="new"' in src and 'pair = ["old", args.pick]' in src


def test_turn_scores_marks_the_ends_the_new_bars_hold(tmp_path):
    ts = _load("turn_scores")
    (tmp_path / "traces").mkdir()
    rows = [{"type": "end_of_turn", "decision": "end", "score": 0.847, "silence_ms": 256, "by": "model"},
            {"type": "end_of_turn", "decision": "end", "score": 0.97, "silence_ms": 230, "by": "model"},
            {"type": "end_of_turn", "decision": "end", "score": 0.6, "silence_ms": 1060, "by": "model"},
            {"type": "llm"}]
    (tmp_path / "traces" / "2026-12-10.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    got = ts.records(tmp_path)
    assert len(got) == 3
    assert [ts.delayed(r) for r in got] == [True, False, False]
