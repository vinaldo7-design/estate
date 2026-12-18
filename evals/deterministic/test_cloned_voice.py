"""The cloned voice (ESTATE_TTS=mlx) only builds a request for a server on this
Mac. These pin what that request holds and what it refuses, offline: no server,
no model and no network are needed."""

import pytest

from estate.gateway.voice import MLX_MODEL, MLX_URL, mlx_speech_request


@pytest.fixture
def clip(tmp_path):
    wav = tmp_path / "alfred.wav"
    wav.write_bytes(b"RIFF")
    return wav


def test_request_carries_the_clip_its_words_and_the_text(clip):
    clip.with_suffix(".txt").write_text("Good evening, sir.\n", encoding="utf-8")
    url, body = mlx_speech_request("Dinner is at eight.", {"ESTATE_VOICE_REF": str(clip)})
    assert url == MLX_URL + "/v1/audio/speech"
    assert body["input"] == "Dinner is at eight."
    assert body["ref_audio"] == str(clip.resolve())
    assert body["ref_text"] == "Good evening, sir."
    assert body["model"] == MLX_MODEL
    assert body["response_format"] == "wav"


def test_env_words_win_over_the_sidecar_file(clip):
    clip.with_suffix(".txt").write_text("from the file", encoding="utf-8")
    _, body = mlx_speech_request("hi", {"ESTATE_VOICE_REF": str(clip),
                                        "ESTATE_VOICE_REF_TEXT": "from the env"})
    assert body["ref_text"] == "from the env"


@pytest.mark.parametrize("url", ["http://192.168.1.5:8880", "https://tts.example.com",
                                 "http://100.64.0.10:8880"])
def test_a_server_off_this_mac_is_refused(clip, url):
    with pytest.raises(ValueError, match="on this Mac"):
        mlx_speech_request("hi", {"ESTATE_VOICE_REF": str(clip),
                                  "ESTATE_VOICE_REF_TEXT": "x", "ESTATE_TTS_URL": url})


def test_localhost_names_are_allowed(clip):
    url, _ = mlx_speech_request("hi", {"ESTATE_VOICE_REF": str(clip), "ESTATE_VOICE_REF_TEXT": "x",
                                       "ESTATE_TTS_URL": "http://localhost:9000/"})
    assert url == "http://localhost:9000/v1/audio/speech"


def test_a_missing_clip_or_transcript_is_named(clip, tmp_path):
    with pytest.raises(ValueError, match="ESTATE_VOICE_REF"):
        mlx_speech_request("hi", {"ESTATE_VOICE_REF": str(tmp_path / "none.wav")})
    with pytest.raises(ValueError, match="ESTATE_VOICE_REF_TEXT"):
        mlx_speech_request("hi", {"ESTATE_VOICE_REF": str(clip)})


# --- the dashboard's speak endpoint (speak_reply) ---------------------------

import array  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import threading  # noqa: E402
import wave  # noqa: E402
from http.server import BaseHTTPRequestHandler, HTTPServer  # noqa: E402

from estate.gateway import voice  # noqa: E402
from estate.ops.dashboard import SPEAK_MAX_CHARS, speak_reply  # noqa: E402


def _tone(levels: list[int]) -> bytes:
    """A 24 kHz mono 16-bit WAV of a 200 Hz tone, 100 ms at each level in turn."""
    pcm = array.array("h", (int(level * math.sin(2 * math.pi * 200 * i / 24000))
                            for level in levels for i in range(2400)))
    return _wav(pcm.tobytes())


# One second each, with different shapes, so the guard (decision 0152) passes
# the reply: it is not the reference clip.
REPLY_LEVELS = [9000, 2000, 12000, 4000, 15000, 1000, 8000, 3000, 11000, 5000]
REF_LEVELS = [1000, 2000, 3000, 4000, 5000, 9000, 11000, 12000, 15000, 8000]


@pytest.fixture
def ref_wav(tmp_path):
    wav = tmp_path / "ref.wav"
    wav.write_bytes(_tone(REF_LEVELS))
    return wav


@pytest.fixture
def fake_server():
    """A stand-in MLX-Audio server on loopback that records what it was sent."""
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.end_headers()
            self.wfile.write(_tone(REPLY_LEVELS))

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.01},
                     daemon=True).start()   # shutdown() waits one poll
    yield f"http://127.0.0.1:{srv.server_port}", seen
    srv.shutdown()


def _voice_env(monkeypatch, clip, url):
    monkeypatch.setenv("ESTATE_TTS", "mlx")
    monkeypatch.setenv("ESTATE_VOICE_REF", str(clip))
    monkeypatch.setenv("ESTATE_VOICE_REF_TEXT", "Good evening, sir.")
    monkeypatch.setenv("ESTATE_TTS_URL", url)


@pytest.mark.parametrize("old", ["", "say", "kokoro"])
def test_speak_reply_is_off_unless_the_cloned_voice_is_on(monkeypatch, old):
    """A leftover `say` or `kokoro` from before decision 0053 means off."""
    monkeypatch.setenv("ESTATE_TTS", old)
    status, body, _ = speak_reply("hello")
    assert status == 409 and body["error"] == "Voice is off. Set ESTATE_TTS=mlx."


def test_speak_reply_returns_the_servers_wav_for_a_cleaned_line(monkeypatch, ref_wav, fake_server):
    url, seen = fake_server
    _voice_env(monkeypatch, ref_wav, url)
    status, body, ctype = speak_reply("**Done**, sir. 🎉")
    assert (status, ctype) == (200, "audio/wav")
    assert seen[0]["input"] == "Done, sir."
    assert body == voice.cloned_speech("Done, sir.")


def test_a_long_reply_is_cut_before_it_is_spoken(monkeypatch, ref_wav, fake_server):
    url, seen = fake_server
    _voice_env(monkeypatch, ref_wav, url)
    speak_reply("word " * 1000)
    assert len(seen[0]["input"]) <= SPEAK_MAX_CHARS


def test_only_the_reply_is_sent_to_the_voice_never_the_card_trailer(monkeypatch, ref_wav, fake_server):
    """Decision 0250: the 14 December call heard a write's trailer and tool note."""
    url, seen = fake_server
    _voice_env(monkeypatch, ref_wav, url)
    reply = ("I have redrafted the message to Priya. [tools used: send_imessage]\n\n"
             "Waiting for your approval:\n- request 89: send_imessage to Priya")
    status, _, _ = speak_reply(reply)
    assert status == 200
    assert seen[0]["input"] == "I have redrafted the message to Priya."
    assert voice.reply_only("Drafted for you to send yourself:\nhi") == ""
    assert voice.reply_only("Plain reply.") == "Plain reply."


def test_speak_reply_names_an_empty_line_and_a_silent_server(monkeypatch, clip):
    _voice_env(monkeypatch, clip, "http://127.0.0.1:9")   # nothing listens on port 9
    assert speak_reply("🎉")[0] == 400
    status, body, _ = speak_reply("hello")
    assert status == 503 and "not answering" in body["error"]


def test_request_is_steady_by_default(clip):
    """A fixed seed and a low temperature, so one call does not drift between
    sentences. Without them each line was a fresh random draw."""
    _, body = mlx_speech_request("hi", {"ESTATE_VOICE_REF": str(clip), "ESTATE_VOICE_REF_TEXT": "x"})
    assert body["temperature"] == 0.15   # decision 0069
    assert body["seed"] == 42


def test_steadiness_is_tunable_and_a_typo_falls_back(clip):
    env = {"ESTATE_VOICE_REF": str(clip), "ESTATE_VOICE_REF_TEXT": "x",
           "ESTATE_TTS_TEMPERATURE": "0.5", "ESTATE_TTS_SEED": "7"}
    _, body = mlx_speech_request("hi", env)
    assert (body["temperature"], body["seed"]) == (0.5, 7)
    _, body = mlx_speech_request("hi", env | {"ESTATE_TTS_TEMPERATURE": "warm", "ESTATE_TTS_SEED": "x"})
    assert (body["temperature"], body["seed"]) == (0.15, 42)


# --- streamed replies (decision 0034) ----------------------------------------

from estate.gateway.voice import join_wavs  # noqa: E402


def _wav(frames: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(frames)
    return out.getvalue()


def test_the_reply_is_asked_for_streamed(clip):
    _, body = mlx_speech_request("Good evening.", {"ESTATE_VOICE_REF": str(clip),
                                                   "ESTATE_VOICE_REF_TEXT": "Hello."})
    assert body["stream"] is True


def test_streamed_parts_are_joined_into_one_wav():
    joined = join_wavs(_wav(b"\x01\x00" * 3) + _wav(b"\x02\x00" * 2))
    with wave.open(io.BytesIO(joined)) as w:
        assert w.getframerate() == 24000
        assert w.readframes(w.getnframes()) == b"\x01\x00" * 3 + b"\x02\x00" * 2


def test_a_single_wav_or_anything_else_comes_back_as_it_came():
    one = _wav(b"\x01\x00" * 4)
    assert join_wavs(one) == one
    assert join_wavs(b"RIFFfake") == b"RIFFfake"
    assert join_wavs(b"not audio") == b"not audio"


# --- one voice: the clone, or text and a note (decision 0053) -----------------

from pathlib import Path  # noqa: E402


@pytest.fixture
def ran(monkeypatch):
    """Every command the mouth runs: only afplay may ever appear."""
    seen = []
    monkeypatch.setattr(voice.subprocess, "run", lambda args, **kw: seen.append(args[0]))
    return seen


@pytest.mark.parametrize("old", ["", "say", "kokoro"])
def test_with_the_voice_off_nothing_speaks_and_one_note_says_so(capsys, ran, old):
    mouth = voice.Mouth({"ESTATE_TTS": old})
    assert mouth.speak("Good evening.") is False
    assert mouth.speak("And again.") is False
    assert capsys.readouterr().out.count(voice.VOICE_OFF) == 1
    assert ran == []


def test_a_silent_server_leaves_the_reply_as_text(monkeypatch, capsys, ran, clip):
    def down(text, env):
        raise OSError("connection refused")

    monkeypatch.setattr(voice, "cloned_speech", down)
    mouth = voice.Mouth({"ESTATE_TTS": "mlx", "ESTATE_VOICE_REF": str(clip), "ESTATE_VOICE_REF_TEXT": "x"})
    assert mouth.speak("Good evening.") is False
    assert "voice is off: the voice server is not answering" in capsys.readouterr().out
    assert ran == []   # no second engine


def test_a_clip_gone_since_start_is_said_not_raised(monkeypatch, capsys, ran, clip):
    def moved(text, env):
        raise ValueError("Set ESTATE_VOICE_REF to your recorded reference clip (a .wav).")

    monkeypatch.setattr(voice, "cloned_speech", moved)
    mouth = voice.Mouth({"ESTATE_TTS": "mlx", "ESTATE_VOICE_REF": str(clip), "ESTATE_VOICE_REF_TEXT": "x"})
    assert mouth.speak("Good evening.") is False
    assert "(voice is off: Set ESTATE_VOICE_REF" in capsys.readouterr().out
    assert ran == []


def test_the_clone_is_played(monkeypatch, ran, clip):
    monkeypatch.setattr(voice, "cloned_speech", lambda text, env: _wav(b"\x01\x00"))
    mouth = voice.Mouth({"ESTATE_TTS": "mlx", "ESTATE_VOICE_REF": str(clip), "ESTATE_VOICE_REF_TEXT": "x"})
    assert mouth.speak("**Good** evening.") is True
    assert ran == ["afplay"]


def test_a_bad_setting_still_stops_it_at_start(tmp_path):
    with pytest.raises(ValueError, match="ESTATE_VOICE_REF"):
        voice.Mouth({"ESTATE_TTS": "mlx", "ESTATE_VOICE_REF": str(tmp_path / "none.wav")})


def test_no_other_engine_is_left():
    src = Path(voice.__file__).read_text(encoding="utf-8")
    assert '["say"' not in src and "import kokoro" not in src and "from kokoro" not in src
    assert "_best_say_voice" not in src and "ESTATE_VOICE\"" not in src
    pyproject = (Path(__file__).resolve().parents[2] / "pyproject.toml").read_text(encoding="utf-8")
    assert "voice-neural" not in pyproject and "kokoro" not in pyproject.lower()
