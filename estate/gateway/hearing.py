"""Hearing: words as he speaks, and knowing when he has finished (decision 0048).

  speech-to-text  parakeet-mlx (Apache-2.0) running NVIDIA's Parakeet TDT
                  0.6B v3 (CC-BY-4.0), 8-bit MLX weights, natively on Metal.
                  Words arrive as the audio does, one short piece at a time.
  end of turn     Pipecat's Smart Turn v3 (BSD-2-Clause): one ONNX file, run
                  with onnxruntime, asked "has he finished?" after a short
                  quiet. About 65 ms a question, on the last 8 s at 16 kHz.

Both come with the [voice] extra and download once, on first use, into the
Hugging Face cache (docs/integrations.md). Without the extra a call says speech
is off (SPEECH_OFF); there is no other speech model to fall back to.

The decisions are pure functions of numbers, so the evals pin them without a
model: `send_now` (when the page sends a piece), `end_of_turn` (quiet and the
model's score in, listen / hold / end out), `gate_ready` and
`differs_materially` (when the memory gate starts early, and when it runs
again). `Hearing` holds one call's running transcript and wires them together
around a recogniser and a turn model that are passed in, real or fake.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
from pathlib import Path

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
PIECE_MS = 320                         # the page sends this much audio at a time
PIECE_MIN_MS, PIECE_MAX_MS = 200, 500  # and never less or more than this
ASK_AFTER_MS = 200                     # quiet before Smart Turn is asked
HARD_CAP_MS = 2500                     # quiet that ends a turn whatever the model says
NO_MODEL_END_MS = 700                  # the old fixed wait, when the turn model is missing
FINISHED_AT = 0.5                      # a Smart Turn score at or above this: he has finished
# Decision 0069: one early score once cut the owner off (0.847 after 256 ms).
# Before CONFIRM_MS of quiet only a score of SURE_AT or more ends the turn.
CONFIRM_MS = 1000   # was 700: he was cut off mid-thought (Mr Nair, 2026-12-10)
SURE_AT = 0.95
TURN_WINDOW_S = 8                      # Smart Turn hears the last 8 s
GATE_MIN_WORDS = 4                     # the early gate needs this many words
FILLERS = frozenset({"um", "uh", "er", "erm", "hmm", "mm", "ah"})

PARAKEET_MODEL = "transcriber-app/parakeet-tdt-0.6b-v3-mlx-8bit"
SMART_TURN_REPO = "pipecat-ai/smart-turn-v3"
SMART_TURN_FILE = "smart-turn-v3.0.onnx"

SPEECH_OFF = ("Speech is off: the voice extra is not installed. "
              "Run uv sync --extra voice, then call again.")


class SpeechOff(RuntimeError):
    """The [voice] extra is not installed, so there is nothing to hear with."""


# ---- the decisions, as pure functions -------------------------------------------

def piece_ms(ms: float = PIECE_MS) -> int:
    """A piece length the page may send, clamped to 200 to 500 ms."""
    return int(min(PIECE_MAX_MS, max(PIECE_MIN_MS, ms)))


def pieces(samples, ms: float = PIECE_MS, rate: int = SAMPLE_RATE) -> list:
    """A clip cut into pieces of `ms` (clamped), the last one possibly shorter."""
    n = rate * piece_ms(ms) // 1000
    return [samples[i:i + n] for i in range(0, len(samples), n)]


def send_now(gathered_ms: float, quiet_before: float, quiet_now: float) -> bool:
    """Does the page send what it has gathered? Every PIECE_MS of audio, and
    at once when the quiet first reaches ASK_AFTER_MS or CONFIRM_MS (so Smart
    Turn is asked on time) or HARD_CAP_MS (so the cap is not a piece late)."""
    crossed = any(quiet_before < mark <= quiet_now for mark in (ASK_AFTER_MS, CONFIRM_MS, HARD_CAP_MS))
    return gathered_ms >= PIECE_MS or crossed


def bar_for(silence_ms: float) -> float:
    """The score that ends a turn after this much quiet (decision 0069):
    SURE_AT while the quiet is short, FINISHED_AT from CONFIRM_MS on."""
    return SURE_AT if silence_ms < CONFIRM_MS else FINISHED_AT


def should_ask(silence_ms: float) -> bool:
    """Is it time to ask the turn model? After a short quiet, before the cap."""
    return ASK_AFTER_MS <= silence_ms < HARD_CAP_MS


def end_of_turn(silence_ms: float, score: float | None) -> str:
    """Has he finished? "listen" (still talking, or too soon to ask), "hold"
    (paused, but the model says not finished), or "end". The hard cap wins
    over the model, so a call never hangs. With no score (the model would not
    load) the old fixed wait decides, so a call still works."""
    if silence_ms >= HARD_CAP_MS:
        return "end"
    if silence_ms < ASK_AFTER_MS:
        return "listen"
    if score is None:
        return "end" if silence_ms >= NO_MODEL_END_MS else "listen"
    return "end" if score >= bar_for(silence_ms) else "hold"


def turn_record(out: dict, silence_ms: float, door: str = "dashboard") -> dict | None:
    """What the trace keeps of one piece's end-of-turn decision (decision
    0049), so FINISHED_AT can be tuned from real calls: every piece on which
    Smart Turn was asked (a "hold" just under the bar matters as much as an
    end), and every end. None when nothing was decided. Keeps a word count,
    never the words."""
    score, decision = out.get("score"), out.get("decision")
    if score is None and decision != "end":
        return None
    by = ("cap" if silence_ms >= HARD_CAP_MS else "fixed wait" if score is None else "model")
    record = {"door": door, "decision": decision,
              "score": None if score is None else round(float(score), 3),
              "silence_ms": round(silence_ms), "by": by, "threshold": bar_for(silence_ms),
              "words": len(words(out.get("text") or ""))}
    if "timing_ms" in out:
        record["timing_ms"] = out["timing_ms"]
    return record


def words(text: str) -> list[str]:
    """The words that carry meaning: lower case, no punctuation, no fillers."""
    return [w for w in re.findall(r"[a-z0-9']+", str(text).lower()) if w not in FILLERS]


def gate_ready(texts: list[str]) -> bool:
    """Is the running transcript worth starting the gate on? At least
    GATE_MIN_WORDS words, and the same on the last two pieces."""
    return (len(texts) >= 2 and len(words(texts[-1])) >= GATE_MIN_WORDS
            and words(texts[-1]) == words(texts[-2]))


def differs_materially(early: str, final: str) -> bool:
    """Does the final text need a gate of its own? Yes unless its words are
    the early text's words, ignoring case, punctuation and fillers."""
    return words(early) != words(final)


# ---- one call's ears ----------------------------------------------------------

class Hearing:
    """The running transcript of one turn on a call, its end, and the early gate.

    `recogniser.add(samples)` returns the transcript so far; `turn_model(pieces)`
    returns Smart Turn's score for the audio pieces it is given (the last
    TURN_WINDOW_S); `start_gate(text)` starts the memory gate on `text`;
    `keep_gate(early, final)` hands an early decision to the final text.
    """

    def __init__(self, recogniser, turn_model=None, start_gate=None, keep_gate=None,
                 clock=None, rate: int = SAMPLE_RATE):
        import time

        self.recogniser, self.turn_model = recogniser, turn_model
        self.start_gate, self.keep_gate = start_gate, keep_gate
        self.clock = clock or time.monotonic
        self.rate = rate
        self.texts: list[str] = []
        self.window: list = []
        self.early: str | None = None
        self.quiet_since: float | None = None

    def _keep(self, samples) -> None:
        self.window.append(samples)
        limit = TURN_WINDOW_S * self.rate
        while len(self.window) > 1 and sum(len(p) for p in self.window[1:]) >= limit:
            self.window.pop(0)

    def feed(self, samples, silence_ms: float, busy: bool = False) -> dict:
        """One piece of audio and the page's quiet so far. `busy` says a turn is
        already running, so the gate is left alone."""
        now = self.clock()
        if silence_ms <= 0:
            self.quiet_since = None
        elif self.quiet_since is None:
            self.quiet_since = now - silence_ms / 1000
        text = str(self.recogniser.add(samples) or "").strip()
        self._keep(samples)
        self.texts.append(text)
        if self.start_gate and not busy and self.early is None and gate_ready(self.texts):
            self.early = text
            self.start_gate(text)
        score = None
        if self.turn_model is not None and should_ask(silence_ms):
            try:
                score = float(self.turn_model(self.window))
            except Exception as exc:   # a broken model falls back to the fixed wait
                log.warning("Smart Turn failed, using the fixed wait: %s", exc)
                self.turn_model = None
        decision = end_of_turn(silence_ms, score)
        out = {"text": text, "decision": decision, "score": score}
        if decision == "end":
            out["gate"] = self._settle(text, busy)
            since = self.quiet_since if self.quiet_since is not None else now
            out["timing_ms"] = round((self.clock() - since) * 1000)
            self.close()
        return out

    def _settle(self, final: str, busy: bool) -> str:
        """The gate for the final text: the early one kept, run again, or
        started now. "none" when there is no gate or a turn is running."""
        if busy or not self.start_gate or not final:
            return "none"
        if self.early is not None and not differs_materially(self.early, final):
            if self.keep_gate:
                self.keep_gate(self.early, final)
            return "kept"
        self.start_gate(final)
        return "rerun" if self.early is not None else "started"

    def close(self) -> None:
        closer = getattr(self.recogniser, "close", None)
        if closer:
            try:
                closer()
            except Exception:   # noqa: BLE001 -- closing never fails a call
                pass


def replay(samples, hearing: Hearing, step_ms: int = 85, rate: int = SAMPLE_RATE,
           bar: float = 0.012, busy: bool = False) -> dict:
    """Play a recorded clip through `hearing` as the call page does: a level
    check every `step_ms`, pieces sent by `send_now`. Returns how long after
    the end of speech (the end of the last loud step) the final text was
    ready, counting each feed's own time on `hearing.clock` (seconds), and the
    server never working on two pieces at once."""
    step = rate * step_ms // 1000
    heard, quiet, gathered, buf = False, 0.0, 0.0, []
    speech_end, server_free, out, feeds = 0.0, 0.0, {}, []
    for i in range(0, len(samples), step):
        chunk = samples[i:i + step]
        ms = 1000 * len(chunk) / rate
        t = 1000 * (i + len(chunk)) / rate
        loud = math.sqrt(sum(x * x for x in chunk) / max(1, len(chunk))) > bar
        if not heard and not loud:
            continue
        heard = True
        buf.extend(chunk)
        gathered += ms
        before, quiet = quiet, 0.0 if loud else quiet + ms
        if loud:
            speech_end = t
        if not send_now(gathered, before, quiet):
            continue
        start = max(t, server_free)
        c0 = hearing.clock()
        feeds.append((start, c0))   # each feed's start on the clip, and on the clock
        out = hearing.feed(buf, quiet, busy=busy)
        server_free = start + 1000 * (hearing.clock() - c0)
        buf, gathered = [], 0.0
        if out["decision"] == "end":
            return {**out, "speech_end_ms": speech_end, "final_ms": round(server_free - speech_end),
                    "feeds": feeds}
    return {**out, "speech_end_ms": speech_end, "final_ms": None, "feeds": feeds}


# ---- the real parts (the [voice] extra) ----------------------------------------

VOICE_MODULES = ("parakeet_mlx", "onnxruntime", "huggingface_hub", "numpy")


def available() -> bool:
    """Is the [voice] extra installed? Checked without importing anything."""
    from importlib.util import find_spec

    return all(find_spec(name) is not None for name in VOICE_MODULES)


def _download(repo: str, filename: str) -> str:
    """One file from the Hugging Face hub, fetched once into its cache.

    The cache is read first, with no network: asked plainly, the hub client
    checks the file online at every load, which costs a round trip per file
    and logged "unauthenticated requests to the HF Hub" at each dashboard
    start. Only a file the cache does not hold is downloaded."""
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as exc:
        raise SpeechOff(SPEECH_OFF) from exc
    try:
        return hf_hub_download(repo, filename, local_files_only=True)
    except Exception:   # not in the cache yet (LocalEntryNotFoundError and kin)
        return hf_hub_download(repo, filename)


def load_parakeet(model_id: str | None = None):
    """Parakeet, downloaded on first use. The default 8-bit build carries a
    `quantization` block that parakeet-mlx's own loader does not read, so the
    layers whose weights come with `.scales` are quantised before loading."""
    try:
        import mlx.core as mx
        from mlx import nn
        from parakeet_mlx.utils import from_config
    except ImportError as exc:
        raise SpeechOff(SPEECH_OFF) from exc
    model_id = model_id or os.getenv("ESTATE_PARAKEET_MODEL", "").strip() or PARAKEET_MODEL
    config = json.loads(Path(_download(model_id, "config.json")).read_text(encoding="utf-8"))
    weights_path = _download(model_id, "model.safetensors")
    model = from_config(config)
    quant = config.get("quantization")
    if quant:
        weights = mx.load(weights_path)
        nn.quantize(model, group_size=quant["group_size"], bits=quant["bits"],
                    class_predicate=lambda path, _module: f"{path}.scales" in weights)
        model.load_weights(list(weights.items()))
    else:
        model.load_weights(weights_path)
    mx.eval(model.parameters())
    return model


def transcribe_clip(model, samples) -> str:
    """A whole clip (float32 at 16 kHz) to text, with the full context."""
    import mlx.core as mx
    from parakeet_mlx.audio import get_logmel

    mel = get_logmel(mx.array(samples, dtype=mx.float32), model.preprocessor_config)
    results = model.generate(mel)
    return " ".join(r.text.strip() for r in results).strip()


class ParakeetStream:
    """A running transcript: audio in, the words so far out.

    Each new piece re-reads the whole utterance so far. Measured on the M5 Max
    with the 8-bit build, a five-second sentence takes 30 to 50 ms, so this
    costs less than one 320 ms piece and always uses the full context.
    parakeet-mlx's own streaming mode is not used: it swaps the attention
    layers for local ones and cannot load the 8-bit weights into them."""

    def __init__(self, model):
        import numpy as np

        self._np = np
        self._model = model
        self._audio = np.zeros(0, dtype=np.float32)

    def add(self, samples) -> str:
        self._audio = self._np.concatenate([self._audio, self._np.asarray(samples, dtype=self._np.float32)])
        return transcribe_clip(self._model, self._audio)

    def close(self) -> None:
        self._audio = self._np.zeros(0, dtype=self._np.float32)


def _mel_filters(n_fft: int = 400, n_mels: int = 80, rate: int = SAMPLE_RATE):
    """Whisper's mel filters (Slaney scale and norm), as (n_mels, n_fft//2+1)."""
    import numpy as np

    def to_mel(f):
        f = np.asarray(f, dtype=np.float64)
        return np.where(f >= 1000, 15 + np.log(np.maximum(f, 1e-10) / 1000) / (np.log(6.4) / 27),
                        3 * f / 200)

    def to_hz(m):
        m = np.asarray(m, dtype=np.float64)
        return np.where(m >= 15, 1000 * np.exp((np.log(6.4) / 27) * (m - 15)), 200 * m / 3)

    fft_freqs = np.linspace(0, rate / 2, n_fft // 2 + 1)
    edges = to_hz(np.linspace(to_mel(0), to_mel(rate / 2), n_mels + 2))
    slopes = edges[None, :] - fft_freqs[:, None]
    gaps = np.diff(edges)
    down = -slopes[:, :-2] / gaps[:-1]
    up = slopes[:, 2:] / gaps[1:]
    bank = np.maximum(0, np.minimum(down, up)) * (2.0 / (edges[2:] - edges[:-2]))[None, :]
    return bank.T


def log_mel(samples, rate: int = SAMPLE_RATE, seconds: int = TURN_WINDOW_S):
    """Smart Turn's input: Whisper's 80-bin log-mel of the last `seconds`,
    normalised then zero-padded at the end, as (80, 100 * seconds). The same
    steps as transformers' WhisperFeatureExtractor, in numpy."""
    import numpy as np

    n, n_fft, hop = rate * seconds, 400, 160
    x = np.asarray(samples, dtype=np.float32)[-n:]
    if len(x):
        x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)
    x = np.pad(x, (0, n - len(x)))
    padded = np.pad(x, n_fft // 2, mode="reflect")
    frames = 1 + (len(padded) - n_fft) // hop
    index = np.arange(n_fft)[None, :] + hop * np.arange(frames)[:, None]
    window = np.hanning(n_fft + 1)[:-1]
    power = np.abs(np.fft.rfft(padded[index] * window, axis=1)) ** 2
    mel = _mel_filters(n_fft, 80, rate) @ power.T
    spec = np.log10(np.maximum(mel, 1e-10))[:, :-1]
    spec = np.maximum(spec, spec.max() - 8.0)
    return ((spec + 4.0) / 4.0).astype(np.float32)


class SmartTurn:
    """Pipecat's Smart Turn v3, from its ONNX file: audio in, the chance he
    has finished out."""

    def __init__(self, path: str | None = None):
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise SpeechOff(SPEECH_OFF) from exc
        path = path or _download(SMART_TURN_REPO,
                                 os.getenv("ESTATE_SMART_TURN_FILE", "").strip() or SMART_TURN_FILE)
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = opts.intra_op_num_threads = 1
        self.session = ort.InferenceSession(path, sess_options=opts,
                                            providers=["CPUExecutionProvider"])

    def __call__(self, window) -> float:
        import numpy as np

        audio = (np.concatenate([np.asarray(p, dtype=np.float32) for p in window])
                 if window else np.zeros(SAMPLE_RATE // 10, dtype=np.float32))
        out = self.session.run(None, {"input_features": log_mel(audio)[None, :, :]})
        return float(np.asarray(out[0]).reshape(-1)[0])
