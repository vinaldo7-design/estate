"""Voice gateway — talk to your laptop, it talks back.

    pip install -e '.[voice]'
    make voice

Push-to-talk MVP: press Enter, speak, press Enter again. Your speech runs
through the exact same loop/memory/eval pipeline as typed text — a gateway
only moves words in and out (that's the whole point of the gateway box).

  ears   Parakeet through parakeet-mlx (estate/gateway/hearing.py, decision
         0048); the 8-bit model, about 750 MB, downloads on first run
  voice  one voice: the clone (ESTATE_TTS=mlx). A local MLX-Audio server
         speaks in the voice of a reference clip you recorded
         (docs/integrations.md). With it off or down, the reply stays as text
         and a line says the voice is off (decision 0053)

Wake-word mode ("hey <name>, ...") is deliberately v2 — see docs/roadmap:
openWakeWord can train a custom wake word for whatever we name this thing.
"""

from __future__ import annotations

import array
import io
import json
import logging
import math
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.request
import wave
from pathlib import Path
from urllib.parse import urlparse

from estate import services
from estate.app import Alfred
from estate.config import load_settings
from estate.gateway import hearing, voice_guard
from estate.gateway.cli import _observer  # show gate/tool lines in voice mode too
from estate.ops import tracing

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000


def record_until_enter():
    """Capture mic audio between two Enter presses; returns a float32 array."""
    import numpy as np
    import sounddevice as sd

    frames: list[np.ndarray] = []

    def collect(indata, frame_count, time_info, status):
        frames.append(indata.copy())

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=collect):
        input("recording — press Enter when done… ")
    if not frames:
        return np.zeros(0, dtype="float32")
    return np.concatenate(frames)[:, 0]


class Ears:
    """Speech to text with Parakeet, the one speech model (decision 0048).
    Raises hearing.SpeechOff without the [voice] extra."""

    def __init__(self):
        self.model = hearing.load_parakeet()

    def transcribe(self, audio) -> str:
        return hearing.transcribe_clip(self.model, audio)


# Emoji and pictographs — a TTS engine reads these out loud ("rocket", "sparkles"),
# which sounds ridiculous. Strip them (plus leftover markdown bullets) before speaking.
_EMOJI = re.compile(
    "[\U0001f300-\U0001faff"  # symbols, pictographs, emoticons, transport, supplemental
    "\U00002600-\U000027bf"    # misc symbols + dingbats
    "\U0001f1e6-\U0001f1ff"    # regional-indicator flag letters
    "\U00002190-\U000021ff"    # arrows
    "\U00002b00-\U00002bff"    # stars, misc symbols-and-arrows
    "\U0000fe00-\U0000fe0f"    # variation selectors
    "\U0000200d\U000020e3\U0000fe0f]+"  # ZWJ + keycap/variation joiners
)


def _speakable(text: str) -> str:
    """What actually gets voiced: no emoji, no stray markdown markers, tidy spaces."""
    if not text:
        return ""
    text = _EMOJI.sub("", text)
    text = re.sub(r"[*_`#>]", "", text)      # markdown emphasis/heading/quote/code marks
    # "mr" or "m&r" as his merge word is said "ship", never "mister"; "Mr Nair" stays.
    text = re.sub(r"\b(?:mr|MR|m&r|M&R)\b", "ship", text)
    text = re.sub(r"[ \t]{2,}", " ", text)   # collapse gaps left by removed glyphs
    return "\n".join(ln.strip() for ln in text.splitlines()).strip()


# Decision 0250: the trailer a write adds ("Waiting for your approval: ...")
# and the "[tools used: ...]" note are for the screen, never the ear.
_TRAILER = re.compile(r"(?:^|\n)[ \t]*(?:Waiting for your approval:|Drafted for you to send yourself:)")
_TOOL_NOTE = re.compile(r"\[tools used: [^\]]*\]")


def reply_only(text: str) -> str:
    """The reply itself, cut before any approval trailer and without the tool note."""
    if not text:
        return ""
    text = _TRAILER.split(text, maxsplit=1)[0]
    return _TOOL_NOTE.sub("", text).strip()


# The cloned voice (ESTATE_TTS=mlx). A separate MLX-Audio server, run by the
# owner on this Mac, turns text into speech in the voice of a reference clip.
# Alfred only POSTs to it, with the stdlib, so the core gains no dependency.
MLX_URL = "http://127.0.0.1:8880"
MLX_MODEL = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
# One line at a time to the voice server: two streams at once mixed up the
# clone, which then played the reference clip (decision 0152).
SPEECH_LOCK = threading.Lock()


# Steady voice. The model samples every line afresh, so at its own default
# (0.7, a new random draw each time) the voice drifts from sentence to sentence.
# A fixed seed makes each draw repeatable and a lower temperature keeps it near
# the clip; measured on one line said four times, the pitch spread went from
# about 22 Hz to none. Decision 0069: across a five-sentence reply 0.15 halved
# the loudness spread of 0.3 (1.41 dB against 2.42) at the same first audio.
TTS_TEMPERATURE = 0.15
TTS_SEED = 42

# Decision 0069: every spoken chunk is brought to one loudness, so a reply does
# not jump in level from one line to the next whatever the model does. The
# level is the RMS of the voiced part; the gain is capped so no peak passes
# PEAK_DBFS, which means a very spiky line can land a little under the target.
LOUDNESS_DBFS = -18.0
PEAK_DBFS = -1.0
VOICED_DBFS = -45.0     # 20 ms frames quieter than this are pauses, left out of the level
MAX_GAIN_DB = 24.0      # a chunk of faint noise is never lifted further than this


def mlx_speech_request(text: str, env=os.environ) -> tuple[str, dict]:
    """The URL and JSON body for one line in the cloned voice. The server must
    be on this Mac: a reply is never sent off it. The clip's transcript comes
    from ESTATE_VOICE_REF_TEXT, else a .txt beside the clip."""
    base = (env.get("ESTATE_TTS_URL") or MLX_URL).rstrip("/")
    if urlparse(base).hostname not in LOOPBACK:
        raise ValueError(f"ESTATE_TTS_URL must be on this Mac (127.0.0.1), not {base}")
    ref = env.get("ESTATE_VOICE_REF", "")
    if not ref or not Path(ref).is_file():
        raise ValueError("Set ESTATE_VOICE_REF to your recorded reference clip (a .wav).")
    ref_text = env.get("ESTATE_VOICE_REF_TEXT", "")
    if not ref_text and Path(ref).with_suffix(".txt").is_file():
        ref_text = Path(ref).with_suffix(".txt").read_text(encoding="utf-8").strip()
    if not ref_text:
        raise ValueError("Set ESTATE_VOICE_REF_TEXT to the exact words in your clip.")
    body = {"model": env.get("ESTATE_TTS_MODEL") or MLX_MODEL, "input": text,
            "ref_audio": str(Path(ref).resolve()), "ref_text": ref_text,
            "lang_code": "en", "response_format": "wav",
            "temperature": _number(env, "ESTATE_TTS_TEMPERATURE", TTS_TEMPERATURE, float),
            "seed": _number(env, "ESTATE_TTS_SEED", TTS_SEED, int),
            # Decision 0270: a babbling line stops where the guard would
            # refuse it, not at the model's default, about 12 s later.
            "max_tokens": voice_guard.max_tokens(text),
            # Streamed, the server decodes the audio a few seconds at a time
            # and its memory stays near 4.7 GB however long the line. Whole,
            # it decodes the line in one pass: 8 GB for a sentence, 12 GB for
            # a minute (decision 0034). The parts are joined in cloned_speech.
            "stream": True}
    return base + "/v1/audio/speech", body


def _number(env, name: str, default, kind):
    """A number from the environment, or the default when it is unset or not a
    number, so a typo in .env never silences the voice."""
    try:
        return kind(env.get(name) or default)
    except ValueError:
        return default


class VoiceRefused(OSError):
    """The server answered twice with audio that must not be played (decision
    0152). An OSError, so every caller that shows the text when the server is
    down does so here too."""


# The reference clip's bytes by path, with the mtime they were read at.
_REF_CACHE: dict[str, tuple[int, bytes]] = {}


def _reference_clip(env) -> bytes:
    """The bytes of the clip in ESTATE_VOICE_REF, or b"" when it cannot be
    read: the guard then refuses every line, since it cannot look for the clip."""
    path = env.get("ESTATE_VOICE_REF", "")
    try:
        mtime = os.stat(path).st_mtime_ns
        cached = _REF_CACHE.get(path)
        if cached is None or cached[0] != mtime:
            cached = _REF_CACHE[path] = (mtime, Path(path).read_bytes())
    except OSError:
        return b""
    return cached[1]


def _trace_refusal(reason: str, attempt: int, chars: int) -> None:
    """One `voice_refused` trace line. It holds the length of the text, never
    the words. A trace that fails never lets the audio out."""
    try:
        tracing.append(load_settings().home, "voice_refused",
                       {"reason": reason, "attempt": attempt, "chars": chars})
    except Exception as exc:
        log.warning("the voice_refused trace line was not written: %s", type(exc).__name__)


def cloned_speech(text: str, env=os.environ) -> bytes:
    """WAV bytes for one line in the cloned voice, from the local server. Raises
    ValueError for a setting that is wrong and OSError when the server is not
    answering. The voice gateway and the dashboard both speak through this.
    Lines queue one at a time: only one request is open to the server.

    Every answer goes through voice_guard before it is returned. A refused one
    is asked for once more with the next seed; a second refusal raises
    VoiceRefused (decision 0152)."""
    url, body = mlx_speech_request(text, env)
    services.ensure("voice")   # with ESTATE_ON_DEMAND=on, starts a stopped server
    ref = _reference_clip(env)
    try:
        for attempt in (1, 2):
            data = {**body, "seed": body["seed"] + attempt - 1}
            req = urllib.request.Request(url, data=json.dumps(data).encode(),
                                         headers={"Content-Type": "application/json"})
            with SPEECH_LOCK:
                with urllib.request.urlopen(req, timeout=120) as reply:
                    resp = io.BytesIO(reply.read())   # all of it, before the next line may start
                audio = trim_silence(normalise(join_wavs(resp.read())))
            reason = voice_guard.refusal_reason(audio, text, ref)
            if reason is None:
                return audio
            _trace_refusal(reason, attempt, len(text))
        log.warning("the voice was refused twice: %s (%d characters)", reason, len(text))
        raise VoiceRefused(f"the voice was refused: {reason}")
    finally:
        services.touch_if_enabled("voice")


def normalise(data: bytes, target_dbfs: float = LOUDNESS_DBFS, peak_dbfs: float = PEAK_DBFS) -> bytes:
    """The WAV at one loudness: the RMS of its voiced 20 ms frames brought to
    target_dbfs, with the gain capped so the loudest sample stays at or under
    peak_dbfs. Only 16-bit PCM is changed; anything else, silence included,
    is returned as it came (decision 0069)."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            params, raw = w.getparams(), w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        return data
    if params.sampwidth != 2 or not raw:
        return data
    xs = array.array("h")
    xs.frombytes(raw[:len(raw) - len(raw) % 2])
    if sys.byteorder == "big":
        xs.byteswap()
    frame = max(1, params.framerate * params.nchannels // 50)
    floor = (10 ** (VOICED_DBFS / 20) * 32768) ** 2
    energies = [sum(x * x for x in xs[i:i + frame]) / len(xs[i:i + frame]) for i in range(0, len(xs), frame)]
    voiced = [e for e in energies if e > floor]
    peak = max(abs(x) for x in xs)
    if not voiced or not peak:
        return data
    rms = math.sqrt(sum(voiced) / len(voiced))
    gain = min(10 ** (target_dbfs / 20) * 32768 / rms, 10 ** (peak_dbfs / 20) * 32767 / peak,
               10 ** (MAX_GAIN_DB / 20))
    out = array.array("h", (max(-32768, min(32767, round(x * gain))) for x in xs))
    if sys.byteorder == "big":
        out.byteswap()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams(params)
        w.writeframes(out.tobytes())
    return buf.getvalue()


def join_wavs(data: bytes) -> bytes:
    """One WAV from a streamed reply, which arrives as several WAV files back
    to back, one per decoded stretch. Anything that does not read as such is
    returned as it came."""
    parts, params, at = [], None, 0
    try:
        while at < len(data):
            if data[at:at + 4] != b"RIFF":
                return data
            size = int.from_bytes(data[at + 4:at + 8], "little") + 8
            with wave.open(io.BytesIO(data[at:at + size])) as w:
                params = params or w.getparams()
                parts.append(w.readframes(w.getnframes()))
            at += size
    except (wave.Error, EOFError):
        return data
    if len(parts) < 2:
        return data
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams(params)
        w.writeframes(b"".join(parts))
    return out.getvalue()


# The dead air at each end of a clip is heard as a gap between lines: measured
# on six lines, 30 to 230 ms before the first word and up to 480 ms after the
# last (2026-12-11). A line keeps a little of each, so words are not clipped.
TRIM_KEEP_LEAD_MS = 30
TRIM_KEEP_TRAIL_MS = 90
TRIM_DBFS = -45.0


def trim_silence(data: bytes, keep_lead_ms: int = TRIM_KEEP_LEAD_MS,
                 keep_trail_ms: int = TRIM_KEEP_TRAIL_MS, floor_dbfs: float = TRIM_DBFS) -> bytes:
    """The WAV with the silence at its two ends cut down to a short margin,
    judged in 10 ms frames. A 16-bit WAV only; anything else, or a clip with
    no sound at all, is returned as it came."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            params, frames = w.getparams(), w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        return data
    if params.sampwidth != 2 or not frames:
        return data
    pcm = array.array("h", frames)
    step = max(1, params.framerate // 100) * params.nchannels
    floor = 32768 * 10 ** (floor_dbfs / 20)
    loud = [i for i in range(0, len(pcm), step)
            if math.sqrt(sum(x * x for x in pcm[i:i + step]) / len(pcm[i:i + step])) > floor]
    if not loud:
        return data
    per_ms = params.framerate * params.nchannels // 1000
    start = max(0, loud[0] - keep_lead_ms * per_ms)
    end = min(len(pcm), loud[-1] + step + keep_trail_ms * per_ms)
    start -= start % params.nchannels
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams(params)
        w.writeframes(pcm[start:end].tobytes())
    return out.getvalue()


VOICE_OFF = "(voice is off: set ESTATE_TTS=mlx to hear replies)"


def voice_on(env=os.environ) -> bool:
    """The one switch for the one voice. Any other value, a leftover `say` or
    `kokoro` included, means the voice is off (decision 0053)."""
    return env.get("ESTATE_TTS", "").strip().lower() == "mlx"


class Mouth:
    """Speech out in the one voice, the clone (decision 0053). The reply is
    always printed before it is spoken, so with the voice off or its server
    down nothing is lost: a line says the voice is off, and no other engine
    is tried."""

    def __init__(self, env=os.environ):
        self.env = env
        self.on = voice_on(env)
        self.told = False
        if self.on:
            mlx_speech_request("check", env)  # a bad setting fails at start, not mid-reply

    def speak(self, text: str) -> bool:
        """True once the line was played in the cloned voice."""
        text = _speakable(text)
        if not text:
            return False
        if not self.on:
            if not self.told:
                self.told = True
                print(VOICE_OFF)
            return False
        try:
            audio = cloned_speech(text, self.env)
        except VoiceRefused as exc:   # decision 0152: the line was not safe to play
            print(f"(the voice failed on this line, so it is text only: {exc})")
            return False
        except OSError as exc:
            print(f"(voice is off: the voice server is not answering: {exc})")
            return False
        except ValueError as exc:   # the clip moved since start: still never a crash
            print(f"(voice is off: {exc})")
            return False
        with tempfile.NamedTemporaryFile(suffix=".wav") as wav:
            wav.write(audio)
            wav.flush()
            subprocess.run(["afplay", wav.name], check=False)
        return True


def matches_wake(text: str, wake_word: str) -> bool:
    """Does a transcript contain the (customizable) wake word?

    Fuzzy on purpose: speech-to-text can drop the space ("heyalfred"), add punctuation
    ("Hey, Alfred!") or mangle a letter. `wake_word` accepts comma-separated
    variants, in any script (normalization keeps kana AND CJK), and matching
    is substring + sliding-window similarity. Pure function → deterministic evals.
    """
    import difflib
    import re

    def norm(s: str) -> str:
        # keep latin, digits, hiragana/katakana (぀-ヿ), CJK ideographs (一-鿿)
        return re.sub(r"[^a-z0-9぀-ヿ一-鿿 ]", "", s.lower()).strip()

    heard = norm(text)
    if not heard:
        return False

    for variant in (v for v in (norm(v) for v in wake_word.split(",")) if v):
        if variant in heard or variant.replace(" ", "") in heard.replace(" ", ""):
            return True
        words, n = heard.split(), len(variant.split())
        if any(
            difflib.SequenceMatcher(None, " ".join(words[i : i + n]), variant).ratio() >= 0.7
            for i in range(max(0, len(words) - n + 1))
        ):
            return True
    return False


def _mic_threshold() -> float:
    """RMS below this = silence. Mics vary wildly — tune with
    ESTATE_MIC_THRESHOLD (lower if it never hears you, higher if it
    wakes on room noise)."""
    return float(os.getenv("ESTATE_MIC_THRESHOLD", "0.005"))


def record_command(stream, max_seconds: float = 15.0, silence_after: float = 1.2):
    """After the wake word: keep reading the SAME stream until the speaker
    goes quiet. Reusing the stream matters — opening a fresh macOS audio
    stream per phase is how the first version froze."""
    import numpy as np

    block = SAMPLE_RATE // 10  # 100ms blocks
    frames, quiet, spoke = [], 0, False
    for _ in range(int(max_seconds * 10)):
        data, _ = stream.read(block)
        frames.append(data.copy())
        loud = float(np.sqrt((data**2).mean())) > _mic_threshold() * 2
        spoke = spoke or loud
        quiet = 0 if loud else quiet + 1
        if spoke and quiet >= int(silence_after * 10):
            break
    return np.concatenate(frames)[:, 0]


def wait_for_speech(stream, timeout: float) -> bool:
    """Poll the SAME stream for the onset of speech, up to `timeout` seconds.
    Returns True the moment the mic goes loud, False if it stays quiet — lets a
    conversation stay open for follow-ups (Siri-style) without the wake word."""
    import numpy as np

    block = SAMPLE_RATE // 10
    for _ in range(int(timeout * 10)):
        data, _ = stream.read(block)
        if float(np.sqrt((data**2).mean())) > _mic_threshold() * 2:
            return True
    return False


def wake_loop(alfred: Alfred, mouth: Mouth, wake_word: str, ears: Ears | None = None) -> None:
    """Always-listening mode: scan the mic in ~2.5s windows with Parakeet
    until the wake word shows up, then listen for the command with the same
    model: one speech model on the machine (decision 0048).

    This is the transparent, zero-training way to make ANY phrase a wake word.
    Trade-off vs a real wake-word engine (openWakeWord): a bit more CPU and a
    chunk boundary can occasionally split the phrase — say it with intent.

    Engineering notes from the first live freeze:
    - ONE persistent InputStream for everything. sd.rec()+sd.wait() per chunk
      re-opens the device every 2.5s and can block forever when macOS audio
      routing changes (say/AirPods/etc).
    - The scanner always shows a heartbeat, so "listening" never looks "dead".
    - The mic buffer is drained after Alfred speaks, so it doesn't wake on
      the tail of its own voice (the "mm-hmm" self-trigger in the trace).
    """
    import numpy as np
    import sounddevice as sd

    ears = ears or Ears()   # the scout and the listener: Parakeet is fast enough for both
    ack = os.getenv("ALFRED_WAKE_ACK", "Yes?")
    followup = float(os.getenv("ESTATE_FOLLOWUP_SECONDS", "8"))  # stay open, Siri-style
    block = SAMPLE_RATE // 10
    print(f'Listening for "{wake_word}" — Ctrl-C to quit.')

    def status(msg: str) -> None:
        sys.stdout.write(f"\r\x1b[2m{msg[:72]:<72}\x1b[0m")
        sys.stdout.flush()

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=block) as stream:

        def drain() -> None:
            while stream.read_available >= block:
                stream.read(block)

        window: list = []
        while True:
            data, _ = stream.read(block)
            window.append(data.copy())
            if len(window) < 25:  # gather 2.5s
                continue
            chunk = np.concatenate(window)[:, 0]
            window = window[-5:]  # keep a 0.5s tail so the phrase can straddle chunks

            if float(np.sqrt((chunk**2).mean())) < _mic_threshold():
                status("· listening…")
                continue
            heard_scan = ears.transcribe(chunk)
            if not matches_wake(heard_scan, wake_word):
                status(f'· heard: "{heard_scan}"' if heard_scan else "· listening…")
                if heard_scan:  # near-misses belong in the trace (wake tuning!)
                    alfred.tracer.event("wake_scan", {"heard": heard_scan, "matched": False})
                continue

            print("\n[wake word]")
            mouth.speak(ack)
            drain()  # don't transcribe the ack playing over the mic

            # Stay in the conversation after waking: answer, then keep listening
            # for a follow-up for `followup` seconds — no need to say "hey alfred"
            # again (like Siri). A quiet stretch drops back to wake-word mode.
            while True:
                heard = ears.transcribe(record_command(stream))
                if heard:
                    print(f"you › {heard}")
                    result = alfred.respond(heard, observer=_observer, source="voice",
                                            spoken=True)   # decision 0032
                    print(f"alfred › {result.reply}")
                    mouth.speak(result.reply)
                else:
                    print("(didn't catch that)")
                drain()  # ...and don't wake on the tail of the reply
                status(f"· still here — just talk, or I'll rest in {followup:.0f}s")
                if not wait_for_speech(stream, followup):
                    break  # quiet → back to listening for the wake word
            window = []


def main() -> None:
    try:
        import sounddevice  # noqa: F401
    except ImportError:
        raise SystemExit(hearing.SPEECH_OFF)
    try:
        ears = Ears()   # loads, and on first run downloads, Parakeet once
    except hearing.SpeechOff as exc:
        raise SystemExit(str(exc)) from exc

    alfred = Alfred()
    alfred.session.session_id = "voice"   # its own conversation thread in the inbox
    mouth = Mouth()

    # Hands-free by default: always-listening for "hey alfred". The default packs
    # in spelling variants the tiny scanner may produce, so it triggers more
    # reliably. Set ALFRED_WAKE_WORD="" for push-to-talk instead.
    wake_word = os.getenv(
        "ALFRED_WAKE_WORD", "hey alfred,hey alfrid,hey al fred,hey alford"
    ).strip()
    if wake_word:
        try:
            wake_loop(alfred, mouth, wake_word, ears)
        except KeyboardInterrupt:
            pass
        print("\nbye — your memory stays in state.db")
        return

    print("Voice Alfred ready. Press Enter to talk, Ctrl-C to quit.")
    while True:
        try:
            input("\npress Enter to talk… ")
            audio = record_until_enter()
        except (EOFError, KeyboardInterrupt):
            break
        if audio.size < SAMPLE_RATE // 4:  # under 250ms — probably a slip
            print("(too short, try again)")
            continue

        heard = ears.transcribe(audio)
        if not heard:
            print("(didn't catch that)")
            continue
        print(f"you › {heard}")

        result = alfred.respond(heard, observer=_observer, source="voice",
                                spoken=True)   # decision 0032
        print(f"alfred › {result.reply}")
        mouth.speak(result.reply)

    print("bye — your memory stays in state.db")


if __name__ == "__main__":
    main()
