"""The voice guard refuses a line that holds the reference clip, runs far too
long or cannot be read, and passes a normal one (decision 0152)."""

import array
import io
import math
import random
import sys
import wave

from estate.gateway import voice_guard

RATE = 16000


def speech(seed: int, secs: float, rate: int = RATE) -> list[int]:
    """Speech-like audio: a 200 Hz tone in bursts of 100 to 300 ms, each at its
    own loudness."""
    rng = random.Random(seed)
    tone = [math.sin(2 * math.pi * 200 * i / rate) for i in range(rate // 200)]
    total, out = int(secs * rate), []
    while len(out) < total:
        amp = 20000 * 10 ** (-rng.uniform(0, 35) / 20)
        start = len(out)
        out += [int(amp * tone[(start + i) % len(tone)]) for i in range(int(rng.uniform(0.1, 0.3) * rate))]
    return out[:total]


def resample(samples: list[int], old: int, new: int) -> list[int]:
    out = []
    for i in range(len(samples) * new // old):
        at = i * old / new
        low = int(at)
        high = min(low + 1, len(samples) - 1)
        out.append(int(samples[low] + (samples[high] - samples[low]) * (at - low)))
    return out


def wav(samples: list[int], rate: int = RATE) -> bytes:
    pcm = array.array("h", samples)
    if sys.byteorder == "big":
        pcm.byteswap()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


CLIP = speech(1, 6.0)
# Long enough that the length bound never fires in the clip tests.
LONG_TEXT = "Your first meeting is at nine, and the car will be outside at half past eight. " * 2


def quieter(samples: list[int]) -> list[int]:
    return [x // 2 for x in samples]


def wav24(samples: list[int], rate: int = RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(3)
        w.setframerate(rate)
        w.writeframes(b"".join((x << 8).to_bytes(3, "little", signed=True) for x in samples))
    return buf.getvalue()


def test_a_24_bit_reference_clip_is_still_found():
    out = speech(7, 2.0) + CLIP + speech(8, 2.0)
    assert voice_guard.refusal_reason(wav(out), LONG_TEXT, wav24(CLIP)) == "reference_clip"


def test_a_reference_clip_that_cannot_be_read_refuses_every_line():
    normal = wav(speech(6, 8.0))
    assert voice_guard.refusal_reason(normal, LONG_TEXT, b"") == "reference_unreadable"
    assert voice_guard.refusal_reason(normal, LONG_TEXT, b"RIFFnot a wav") == "reference_unreadable"


def test_output_holding_the_reference_clip_is_refused():
    out = speech(2, 1.0) + quieter(CLIP) + speech(3, 1.0)
    assert voice_guard.refusal_reason(wav(out), LONG_TEXT, wav(CLIP)) == "reference_clip"
    other_rate = wav(resample(out, RATE, 24000), 24000)
    assert voice_guard.refusal_reason(other_rate, LONG_TEXT, wav(CLIP)) == "reference_clip"


def test_output_holding_part_of_the_clip_is_refused():
    out = speech(4, 1.0) + CLIP[-int(2.5 * RATE):] + speech(5, 1.0)
    assert voice_guard.refusal_reason(wav(out), LONG_TEXT, wav(CLIP)) == "reference_clip"


def test_a_normal_line_passes():
    assert voice_guard.refusal_reason(wav(speech(6, 8.0)), LONG_TEXT, wav(CLIP)) is None


def test_a_stuttering_over_long_line_is_refused():
    out = wav(speech(7, 20.0))
    assert voice_guard.refusal_reason(out, "Yes, sir.", wav(CLIP)) == "too_long"


def test_unreadable_audio_is_refused():
    eight_bit = io.BytesIO()
    with wave.open(eight_bit, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(1)
        w.setframerate(RATE)
        w.writeframes(bytes(RATE))
    for data in (b"RIFFfake", eight_bit.getvalue(), wav([])):
        assert voice_guard.refusal_reason(data, "Yes, sir.", wav(CLIP)) == "unreadable"
        assert voice_guard.envelope(data) is None
        assert voice_guard.seconds(data) is None


def test_a_silent_clip_piece_is_skipped():
    silence = [0] * (2 * RATE)
    silent_env = voice_guard.envelope(wav(silence))
    out_env = voice_guard.envelope(wav(silence + speech(8, 3.0)))
    assert not voice_guard.contains_clip(out_env, silent_env)
    # The sounding piece after a silent one is still found.
    ref_env = voice_guard.envelope(wav(silence + CLIP[:2 * RATE]))
    held = voice_guard.envelope(wav(speech(9, 1.0) + CLIP[:2 * RATE]))
    assert voice_guard.contains_clip(held, ref_env)


def test_a_short_burst_of_the_clip_cut_from_its_middle_is_caught():
    """Gordon's finding on PR 121: pieces were cut every 2 s from the clip's start,
    so a shorter burst, or one straddling a cut, was never matched."""
    import random

    from estate.gateway import voice_guard as vg
    rnd = random.Random(7)
    ref = [rnd.uniform(-60, -10) for _ in range(400)]          # 8 s of clip loudness
    burst = ref[35:115]                                         # 1.6 s from mid-clip, off the old 2 s cuts
    other = [rnd.uniform(-60, -10) for _ in range(300)]
    assert vg.contains_clip(other[:150] + burst + other[150:], ref)
    assert not vg.contains_clip(other, ref)


def test_a_clip_too_short_or_too_flat_to_check_refuses_every_line():
    """Gordon's finding on PR 121: such a clip let every line through unchecked."""
    line = wav(speech(6, 8.0))
    for clip in ([0] * (2 * RATE), CLIP[: RATE // 4]):
        assert voice_guard.refusal_reason(line, LONG_TEXT, wav(clip)) == "reference_unreadable"
    assert voice_guard.refusal_reason(line, LONG_TEXT, wav(CLIP)) is None
