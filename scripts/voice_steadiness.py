"""How steady is the cloned voice from sentence to sentence? (decision 0069)

Generates one five-sentence reply the way the phone speaks it, one request per
line, twice for each variant, and reports per sentence the median pitch (Hz)
and loudness (dBFS), their spread across the reply, and the time to the first
audio byte. Then it writes a blind A/B pair of the same reply to
~/.estate/voice-ab/ (A.wav and B.wav), with the key in key.txt beside them.

Variants:
  old      the path before decision 0069's fix: per sentence, temperature 0.3, seed 42
  cooler   the same at temperature 0.15
  pairs    two sentences per request, temperature 0.3
  new      the path now: first sentence alone, then pairs, temperature 0.15,
           each chunk loudness-normalised (voice.normalise)

The blind A/B pair is old against new unless --pick names another.

Needs the voice server up (scripts/voice_server.sh) and ESTATE_VOICE_REF set,
as for ESTATE_TTS=mlx. Stdlib only. Run:

  uv run python scripts/voice_steadiness.py [--pick new] [--out ~/.estate/voice-ab]
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import random
import statistics
import sys
import time
import urllib.request
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from estate.gateway import voice  # noqa: E402

REPLY = [
    "Good evening, sir, and welcome back.",
    "Your train leaves at a quarter past eight from platform four.",
    "It looks like rain later, so take the umbrella by the door.",
    "I have moved your call with the team to Thursday morning.",
    "Shall I put the kettle on before you go?",
]
VARIANTS = {"old": {"ESTATE_TTS_TEMPERATURE": "0.3"}, "cooler": {"ESTATE_TTS_TEMPERATURE": "0.15"},
            "pairs": {"ESTATE_TTS_TEMPERATURE": "0.3"}, "new": {"ESTATE_TTS_TEMPERATURE": "0.15"}}
NORMALISED = {"new"}


def _pairs(lines: list[str]) -> list[str]:
    return [" ".join(lines[i:i + 2]) for i in range(0, len(lines), 2)]


def lines_for(variant: str) -> list[str]:
    """The requests one variant makes for REPLY."""
    if variant == "pairs":
        return _pairs(REPLY)
    if variant == "new":   # as phone.js phPair and call.js callTake send it
        return REPLY[:1] + _pairs(REPLY[1:])
    return list(REPLY)


def speak(text: str, env: dict) -> tuple[bytes, float]:
    """One line's WAV, and the seconds until its first byte arrived."""
    url, body = voice.mlx_speech_request(text, env)
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    start = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as resp:
        first = resp.read(1)
        took = time.perf_counter() - start
        data = first + resp.read()
    return voice.join_wavs(data), took


def samples(wav: bytes) -> tuple[list[float], int]:
    """Mono 16-bit PCM samples in -1..1, and the rate."""
    with wave.open(io.BytesIO(wav)) as w:
        rate, width, chans, raw = w.getframerate(), w.getsampwidth(), w.getnchannels(), w.readframes(w.getnframes())
    if width != 2:
        raise ValueError(f"expected 16-bit audio, got {8 * width}-bit")
    ints = memoryview(raw).cast("h")
    return [ints[i] / 32768 for i in range(0, len(ints), chans)], rate


def loudness_db(xs: list[float]) -> float:
    """RMS level of the voiced part, in dBFS (frames under -45 dBFS left out)."""
    frame = 1024
    levels = [math.sqrt(sum(x * x for x in xs[i:i + frame]) / frame) for i in range(0, len(xs) - frame, frame)]
    loud = [v for v in levels if v > 10 ** (-45 / 20)] or levels or [1e-9]
    return 20 * math.log10(math.sqrt(sum(v * v for v in loud) / len(loud)))


def pitch_hz(xs: list[float], rate: int) -> float:
    """Median F0 over voiced 40 ms frames, by autocorrelation at about 8 kHz,
    searched from 70 to 350 Hz. 0 when nothing was voiced."""
    step = max(1, rate // 8000)
    xs, rate = xs[::step], rate // step
    n, lo, hi = int(0.04 * rate), int(rate / 350), int(rate / 70)
    found = []
    for i in range(0, len(xs) - n - hi, n):
        f = xs[i:i + n + hi]
        energy = sum(x * x for x in f[:n])
        if energy < 1e-3:
            continue
        best, lag = 0.0, 0
        for k in range(lo, hi):
            c = sum(f[j] * f[j + k] for j in range(n))
            if c > best:
                best, lag = c, k
        if lag and best / energy > 0.5:
            found.append(rate / lag)
    return statistics.median(found) if found else 0.0


def measure(variant: str, env: dict) -> dict:
    """One pass of one variant: the WAVs, and per-line pitch and loudness."""
    env = {**env, **VARIANTS[variant]}
    wavs, firsts, rows = [], [], []
    for text in lines_for(variant):
        wav, first = speak(text, env)
        if variant in NORMALISED:
            wav = voice.normalise(wav)
        xs, rate = samples(wav)
        wavs.append(wav)
        firsts.append(first)
        rows.append({"pitch_hz": round(pitch_hz(xs, rate), 1), "loud_db": round(loudness_db(xs), 1)})
    sd = (lambda key: round(statistics.pstdev([r[key] for r in rows]), 2))
    return {"rows": rows, "first_s": round(firsts[0], 3), "pitch_sd": sd("pitch_hz"),
            "loud_sd": sd("loud_db"), "wavs": wavs}


def report(variant: str, passes: list[dict]) -> str:
    out = [f"\n{variant}: {len(lines_for(variant))} requests"]
    for n, p in enumerate(passes, 1):
        cells = ", ".join(f"{r['pitch_hz']} Hz {r['loud_db']} dB" for r in p["rows"])
        out.append(f"  pass {n}: {cells}")
        out.append(f"          pitch spread {p['pitch_sd']} Hz, loudness spread {p['loud_sd']} dB, "
                   f"first audio {p['first_s']} s")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pick", default="new", choices=sorted(set(VARIANTS) - {"old"}),
                    help="the variant to set against 'old' in the blind A/B pair")
    ap.add_argument("--out", default="~/.estate/voice-ab")
    args = ap.parse_args(argv)
    env = dict(os.environ)
    results = {}
    for variant in VARIANTS:
        try:
            results[variant] = [measure(variant, env), measure(variant, env)]
        except (OSError, ValueError) as exc:
            print(f"The voice server did not answer for {variant}: {exc}")
            return 1
        print(report(variant, results[variant]))
    base = results["old"][0]["first_s"]
    for variant in VARIANTS:
        delta = results[variant][0]["first_s"] - base
        flag = "  over the 0.2 s budget" if delta > 0.2 else ""
        print(f"first audio, {variant} against old: {delta:+.3f} s{flag}")

    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    pair = ["old", args.pick]
    random.shuffle(pair)
    for label, variant in zip("AB", pair):
        (out / f"{label}.wav").write_bytes(voice.join_wavs(b"".join(results[variant][0]["wavs"])))
    (out / "key.txt").write_text(f"A = {pair[0]}\nB = {pair[1]}\n", encoding="utf-8")
    print(f"\nBlind pair: {out / 'A.wav'} and {out / 'B.wav'}. The key is in {out / 'key.txt'}; listen first.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
