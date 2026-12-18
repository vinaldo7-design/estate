"""Decision 0152: cloned_speech never returns a refused line. It asks once more
with the next seed, then raises VoiceRefused. Offline: the server is faked."""

import array
import io
import json
import math
import random
import sys
import wave

import pytest

from estate.gateway import voice
from estate.ops import dashboard

RATE = 24000


def _speech(seed: int, secs: float) -> bytes:
    """A WAV of a 200 Hz tone in bursts of 100 to 300 ms, each at its own loudness."""
    rng = random.Random(seed)
    tone = [math.sin(2 * math.pi * 200 * i / RATE) for i in range(RATE // 200)]
    total, out = int(secs * RATE), []
    while len(out) < total:
        amp = 20000 * 10 ** (-rng.uniform(0, 25) / 20)
        start = len(out)
        out += [int(amp * tone[(start + i) % len(tone)]) for i in range(int(rng.uniform(0.1, 0.3) * RATE))]
    pcm = array.array("h", out[:total])
    if sys.byteorder == "big":
        pcm.byteswap()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


CLIP = _speech(1, 4.0)
NORMAL = _speech(2, 3.0)
TEXT = "Your first meeting is at nine."


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    monkeypatch.setattr(voice.services, "ensure", lambda *a, **k: None)
    monkeypatch.setattr(voice.services, "touch_if_enabled", lambda *a, **k: None)
    ref = tmp_path / "ref.wav"
    ref.write_bytes(CLIP)
    return {"ESTATE_VOICE_REF": str(ref), "ESTATE_VOICE_REF_TEXT": "Good evening, sir."}


def _serve(monkeypatch, *answers: bytes) -> list[dict]:
    """Fake the server: each request gets the next answer, the last one for ever.
    Returns the request bodies as they arrive."""
    seen = []

    def urlopen(req, timeout=None):
        seen.append(json.loads(req.data))
        return io.BytesIO(answers[min(len(seen), len(answers)) - 1])

    monkeypatch.setattr(voice.urllib.request, "urlopen", urlopen)
    return seen


def _refusals(home) -> list[dict]:
    lines = [json.loads(line) for path in (home / "traces").glob("*.jsonl")
             for line in path.read_text(encoding="utf-8").splitlines()]
    return [line for line in lines if line["type"] == "voice_refused"]


def test_a_server_answering_with_the_reference_clip_is_refused(monkeypatch, tmp_path, env):
    seen = _serve(monkeypatch, CLIP)
    with pytest.raises(voice.VoiceRefused, match="reference_clip"):
        voice.cloned_speech(TEXT, env)
    assert [body["seed"] for body in seen] == [voice.TTS_SEED, voice.TTS_SEED + 1]
    refused = _refusals(tmp_path)
    assert [(r["reason"], r["attempt"], r["chars"]) for r in refused] == [
        ("reference_clip", 1, len(TEXT)), ("reference_clip", 2, len(TEXT))]
    assert TEXT not in json.dumps(refused)


def test_a_stuttering_over_long_line_is_refused(monkeypatch, tmp_path, env):
    seen = _serve(monkeypatch, _speech(3, 30.0))
    with pytest.raises(voice.VoiceRefused, match="too_long"):
        voice.cloned_speech("Yes, sir.", env)
    assert len(seen) == 2


def test_a_normal_line_passes(monkeypatch, tmp_path, env):
    seen = _serve(monkeypatch, NORMAL)
    assert voice.cloned_speech(TEXT, env) == voice.trim_silence(voice.normalise(NORMAL))
    assert len(seen) == 1
    assert not (tmp_path / "traces").exists() or _refusals(tmp_path) == []


def test_a_refused_first_answer_is_retried_and_the_second_kept(monkeypatch, tmp_path, env):
    seen = _serve(monkeypatch, CLIP, NORMAL)
    assert voice.cloned_speech(TEXT, env) == voice.trim_silence(voice.normalise(NORMAL))
    assert len(seen) == 2
    assert [r["attempt"] for r in _refusals(tmp_path)] == [1]


def test_a_trace_that_fails_lets_no_audio_out(monkeypatch, env):
    def broken(*args):
        raise RuntimeError("disk full")

    monkeypatch.setattr(voice.tracing, "append", broken)
    _serve(monkeypatch, CLIP)
    with pytest.raises(voice.VoiceRefused):
        voice.cloned_speech(TEXT, env)


def test_a_reference_clip_that_cannot_be_read_lets_no_audio_out(monkeypatch, tmp_path, env):
    (tmp_path / "ref.wav").write_bytes(b"RIFF this is not a wav")
    _serve(monkeypatch, NORMAL)
    with pytest.raises(voice.VoiceRefused, match="reference_unreadable"):
        voice.cloned_speech(TEXT, env)


def test_estate_voice_says_the_voice_failed_and_plays_nothing(monkeypatch, env, capsys):
    mouth = voice.Mouth.__new__(voice.Mouth)
    mouth.env, mouth.on, mouth.told = env, True, False
    _serve(monkeypatch, CLIP)
    assert mouth.speak(TEXT) is False
    assert "the voice failed on this line, so it is text only" in capsys.readouterr().out


def test_voice_refused_is_an_os_error():
    assert issubclass(voice.VoiceRefused, OSError)


def test_the_dashboard_says_the_voice_failed(monkeypatch, env):
    monkeypatch.setenv("ESTATE_TTS", "mlx")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    _serve(monkeypatch, CLIP)
    status, body, ctype = dashboard.speak_reply(TEXT)
    assert (status, ctype) == (503, "")
    assert "The voice failed on this line, so here is the text" in body["error"]
