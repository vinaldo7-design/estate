"""A refused line costs little (decision 0270, on top of 0276).

1. the speech request's max_tokens follows the text and the guard's limit
2. speak_reply's 503 for a refusal carries `refused: true`; a server that is
   down does not
3. the "call timing" lines have a stderr handler at INFO
The phone's handling of a failed line is decision 0276's, tested in
test_call_voice_and_apple_prompt.py; this file only checks the phone still
has no second hint for a refused line.
"""

from __future__ import annotations

import logging
import math

import pytest

from estate.gateway import voice, voice_guard
from estate.ops import dashboard, phone

PHONE_JS = (phone.APP / "phone.js").read_text(encoding="utf-8")


@pytest.fixture
def clip(tmp_path):
    path = tmp_path / "ref.wav"
    path.write_bytes(b"RIFF")
    return {"ESTATE_VOICE_REF": str(path), "ESTATE_VOICE_REF_TEXT": "Good evening, sir."}


@pytest.mark.parametrize("text", ["Yes.", "x" * 53, "y" * 170, "  padded line  "])
def test_max_tokens_follows_the_text_and_the_guards_limit(clip, text):
    _, body = voice.mlx_speech_request(text, clip)
    limit = voice_guard.SECONDS_BASE + voice_guard.SECONDS_PER_CHAR * len(text.strip())
    assert body["max_tokens"] == math.ceil(12 * limit) + voice_guard.TOKEN_MARGIN
    # the cap runs just past the guard's limit, so a capped line is refused, not cut
    capped_s = body["max_tokens"] / voice_guard.TOKENS_PER_SECOND
    assert voice_guard.too_long(capped_s, text)
    assert not voice_guard.too_long(voice_guard.limit_seconds(text), text)


def test_a_longer_line_is_allowed_more_tokens(clip):
    _, short = voice.mlx_speech_request("Yes.", clip)
    _, long = voice.mlx_speech_request("Yes. " * 30, clip)
    assert long["max_tokens"] > short["max_tokens"]


def test_the_refusal_503_says_refused(monkeypatch):
    monkeypatch.setenv("ESTATE_TTS", "mlx")

    def refuse(text, env):
        raise voice.VoiceRefused("the voice was refused: too_long")

    monkeypatch.setattr(voice, "cloned_speech", refuse)
    status, body, _ = dashboard.speak_reply("A line.")
    assert status == 503 and body["refused"] is True


def test_a_server_that_is_down_is_not_refused(monkeypatch):
    monkeypatch.setenv("ESTATE_TTS", "mlx")

    def down(text, env):
        raise ConnectionRefusedError("no server")

    monkeypatch.setattr(voice, "cloned_speech", down)
    status, body, _ = dashboard.speak_reply("A line.")
    assert status == 503 and "refused" not in body


def test_the_phone_keeps_one_hint_for_a_failed_line():
    """Decision 0276's PH_VOICE_SLOW covers a refused line; 0270 adds none."""
    assert "const PH_VOICE_SLOW " in PHONE_JS
    assert "PH_REFUSED" not in PHONE_JS


def test_call_timing_lines_reach_stderr_at_info():
    timing = logging.getLogger("estate.ops.phone.timing")
    assert timing.isEnabledFor(logging.INFO)
    assert any(isinstance(h, logging.StreamHandler) and h.level <= logging.INFO
               for h in timing.handlers)
