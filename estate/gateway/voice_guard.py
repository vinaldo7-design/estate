"""Checks on a spoken line before anyone hears it (decision 0152).

A voice-clone model that goes wrong can stutter and then play its prompt, which
is the owner's reference clip. A line is refused when it cannot be read, when it
runs far longer than its text could take, or when it holds the clip.

The clip is found by its loudness envelope: one dB value per 20 ms frame, which
does not depend on the sample rate or the level. Stdlib only.
"""

from __future__ import annotations

import array
import functools
import io
import math
import sys
import wave

FRAME_MS = 20
PIECE_S = 1.5               # the clip is searched for in pieces of this length, overlapping
MATCH = 0.95                # Pearson correlation that counts as the clip
SECONDS_BASE = 4.0
SECONDS_PER_CHAR = 0.12     # about half normal speaking speed
# Decision 0270: the request asks for no more audio than the guard would let
# through. Qwen3-TTS-12Hz makes 12 codec tokens per second of audio; the margin
# lets a capped babble run just past the limit, so it is refused, not played cut.
TOKENS_PER_SECOND = 12
TOKEN_MARGIN = 12

_PIECE_FRAMES = round(PIECE_S * 1000 / FRAME_MS)
_MIN_FRAMES = 25            # a clip shorter than this has too little shape to match
_FLOOR_DB = -90.0
_FLAT_VARIANCE = 1.0        # dB squared; a stretch this even is silence or a drone


SPOKEN_WIDTHS = (2,)            # what the voice server's answer must be
REFERENCE_WIDTHS = (1, 2, 3, 4)  # a recorded clip may be any integer PCM


def read_pcm(data: bytes, widths=SPOKEN_WIDTHS) -> tuple[list[int], int, int] | None:
    """Mono samples on the 16-bit scale, the frame rate and the number of
    samples, or None when the data is not a PCM WAV of one of these sample
    widths (in bytes) with sound in it. Channels are averaged."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            params, raw = w.getparams(), w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        return None
    width = params.sampwidth
    if width not in widths or params.framerate <= 0:
        return None
    raw = raw[:len(raw) - len(raw) % (width * params.nchannels)]
    if width == 2:
        xs = array.array("h")
        xs.frombytes(raw)
        if sys.byteorder == "big":
            xs.byteswap()
    elif width == 1:   # 8-bit WAV is unsigned
        xs = array.array("h", ((b - 128) << 8 for b in raw))
    else:
        shift = 8 * (width - 2)
        xs = array.array("h", (int.from_bytes(raw[i:i + width], "little", signed=True) >> shift
                               for i in range(0, len(raw), width)))
    if not xs:
        return None
    n = params.nchannels
    mono = xs.tolist() if n == 1 else [sum(xs[i:i + n]) // n for i in range(0, len(xs), n)]
    return mono, params.framerate, len(mono)


def envelope(data: bytes, widths=SPOKEN_WIDTHS) -> list[float] | None:
    """The loudness in dB of each 20 ms frame, or None when unreadable."""
    pcm = read_pcm(data, widths)
    if pcm is None:
        return None
    samples, rate, count = pcm
    per_second = 1000 // FRAME_MS
    env = []
    # Frame edges come from the frame number, so odd rates such as 11025 do not drift.
    for i in range(math.ceil(count * per_second / rate)):
        frame = samples[i * rate // per_second:(i + 1) * rate // per_second]
        if not frame:
            break
        rms = math.sqrt(sum(x * x for x in frame) / len(frame))
        env.append(max(_FLOOR_DB, 20 * math.log10(rms / 32768)) if rms else _FLOOR_DB)
    return env


def seconds(data: bytes) -> float | None:
    """How long the WAV plays, or None when unreadable."""
    pcm = read_pcm(data)
    return None if pcm is None else pcm[2] / pcm[1]


def _centred(values: list[float]) -> tuple[list[float], float]:
    """The values less their mean, and the sum of their squares."""
    mean = sum(values) / len(values)
    diffs = [v - mean for v in values]
    return diffs, sum(d * d for d in diffs)


def _pieces(ref_env: list[float]) -> list[list[float]]:
    if len(ref_env) < _PIECE_FRAMES:
        return [ref_env] if len(ref_env) >= _MIN_FRAMES else []
    # Pieces start every quarter piece, so any stretch of the clip at least one and
    # a quarter pieces long holds a whole piece, wherever in the clip it was cut.
    step = max(1, _PIECE_FRAMES // 4)
    starts = range(0, len(ref_env) - _PIECE_FRAMES + 1, step)
    return [ref_env[i:i + _PIECE_FRAMES] for i in starts]


def checkable(ref_env: list[float]) -> bool:
    """Whether the clip has at least one piece with enough shape to match.
    A clip too short or too flat would let every line through (Gordon's
    finding on PR 121), so refusal_reason refuses instead."""
    return any(_centred(p)[1] / len(p) >= _FLAT_VARIANCE for p in _pieces(ref_env))


def contains_clip(out_env: list[float], ref_env: list[float]) -> bool:
    """True when any piece of the clip's envelope appears anywhere in the output's."""
    for piece in _pieces(ref_env):
        size = len(piece)
        a, a_squares = _centred(piece)
        if a_squares / size < _FLAT_VARIANCE:
            continue
        for at in range(len(out_env) - size + 1):
            b, b_squares = _centred(out_env[at:at + size])
            if b_squares / size < _FLAT_VARIANCE:
                continue
            if sum(x * y for x, y in zip(a, b)) / math.sqrt(a_squares * b_squares) >= MATCH:
                return True
    return False


def limit_seconds(text: str) -> float:
    """The longest a spoken line of this text may run before it is refused."""
    return SECONDS_BASE + SECONDS_PER_CHAR * len(text.strip())


def too_long(duration_s: float, text: str) -> bool:
    """True when the audio runs far longer than its text could take to say."""
    return duration_s > limit_seconds(text)


def max_tokens(text: str) -> int:
    """The codec tokens to ask the server for: the guard's limit and a margin,
    so a babbling line stops about where it would be refused (decision 0270)."""
    return math.ceil(TOKENS_PER_SECOND * limit_seconds(text)) + TOKEN_MARGIN


@functools.lru_cache(maxsize=4)
def _reference_envelope(ref: bytes) -> tuple[float, ...] | None:
    """The clip's envelope, worked out once per clip rather than once per line."""
    env = envelope(ref, REFERENCE_WIDTHS)
    return None if env is None else tuple(env)


def refusal_reason(out: bytes, text: str, ref: bytes | None) -> str | None:
    """Why this line must not be played: 'unreadable', 'too_long',
    'reference_unreadable' or 'reference_clip'. None when it may be. Pass
    ref=None only where there is no clip at all; a clip that is given but
    cannot be read refuses every line, since the clip check could not run."""
    duration = seconds(out)
    if duration is None:
        return "unreadable"
    if too_long(duration, text):
        return "too_long"
    if ref is None:
        return None
    ref_env = _reference_envelope(ref)
    if ref_env is None or not checkable(list(ref_env)):
        return "reference_unreadable"     # fail closed: a clip the check cannot use refuses every line
    if contains_clip(envelope(out), ref_env):
        return "reference_clip"
    return None
