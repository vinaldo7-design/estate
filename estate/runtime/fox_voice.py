"""Fox's voice: cloned from the owner's own impression, never an actor's clip (decision 0074).

Everything lives in Fox's folder, <home>/agents/fox/:

    voice/fox-impression.mp3     the owner's recording of his Fox impression
    voice/RECORDED_BY_OWNER.txt  the marker the owner puts there by hand
    voice/ref-half.wav, .txt     the first half of the clip, cut at a pause
    voice/ref-whole.wav, .txt    the whole clip
    voice/ref.wav, .txt          the one the owner picked; every Fox line uses it
    voice-ab/A.wav, B.wav        one reply said with each variant, blind
    voice-ab-key.json            which letter is which, beside the folder, not in it

A clip whose folder lacks the marker is refused everywhere: making the
variants, the A/B, the pick and every spoken line. No code here writes the
marker, so only the owner can vouch for a clip.

The A/B follows decision 0069's steady path: the first sentence alone, then
pairs, each chunk levelled by voice.cloned_speech, at temperature 0.15.
Transcripts come from the local Parakeet; the owner may correct the .txt
files before he picks. Converting the mp3 uses macOS's own afconvert.
"""
from __future__ import annotations

import array
import io
import json
import math
import random
import re
import shutil
import subprocess
import wave
from datetime import UTC, datetime
from pathlib import Path

from estate.runtime import agents

MARKER = "RECORDED_BY_OWNER.txt"
CLIP = "fox-impression.mp3"
VARIANTS = ("half", "whole")
LETTERS = ("A", "B")
RATE = 24000                   # Qwen3-TTS's own rate; the reference is kept at it
TEMPERATURE = "0.15"           # decision 0069
AB_LINE = ("Mr Nair, the build is green. I added three tests, and the lint is clean. "
           "I am not sure about the phone layout yet, so I left it as it was. "
           "Shall I open the pull request?")


class Refused(ValueError):
    """A voice that may not be used, with the sentence that says why. A
    ValueError, so the speak endpoint answers it as a setting that is wrong."""


def folder(home: Path, agent: str = agents.FOX) -> Path:
    return agents.folder(home, agent) / "voice"


def ab_folder(home: Path) -> Path:
    return agents.folder(home, agents.FOX) / "voice-ab"


def key_file(home: Path) -> Path:
    return agents.folder(home, agents.FOX) / "voice-ab-key.json"


def check(clip: Path) -> Path:
    """`clip`, when its folder holds the owner's marker. Refused otherwise."""
    clip = Path(clip)
    if not (clip.parent / MARKER).is_file():
        raise Refused(f"{clip.name} is refused: its folder has no {MARKER}. Fox's voice comes "
                      "only from a clip Mr Nair recorded himself.")
    return clip


# ---- the two reference variants -------------------------------------------------

def to_wav(src: Path, out: Path, run=subprocess.run) -> None:
    """The mp3 as 16-bit mono WAV at RATE, by macOS's afconvert."""
    run(["afconvert", "-f", "WAVE", "-d", f"LEI16@{RATE}", "-c", "1", str(src), str(out)],
        check=True, capture_output=True, timeout=120)


def quiet_cut(samples, rate: int) -> int:
    """The sample to cut at for the first half: the middle of the quietest
    20 ms window between 35 and 65 percent of the clip, so no word is split."""
    win = max(1, rate // 50)
    best, at = math.inf, len(samples) // 2
    for start in range(int(len(samples) * 0.35), int(len(samples) * 0.65) - win, win):
        part = samples[start:start + win]
        rms = math.sqrt(sum(s * s for s in part) / len(part))
        if rms < best:
            best, at = rms, start + win // 2
    return at


def first_half(src: Path, out: Path) -> None:
    """The first half of a 16-bit mono WAV, cut at a pause."""
    with wave.open(str(src), "rb") as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
    samples = array.array("h", frames)
    cut = quiet_cut(samples, params.framerate)
    with wave.open(str(out), "wb") as w:
        w.setparams(params)
        w.writeframes(samples[:cut].tobytes())


def make_variants(home: Path, transcribe, run=subprocess.run) -> dict:
    """ref-half and ref-whole, each with its transcript. `transcribe` takes WAV
    bytes and returns the words. Returns {variant: transcript}."""
    vf = folder(home)
    src = vf / CLIP
    if not src.is_file():
        raise Refused(f"Put the recording at {src} first, with {MARKER} beside it.")
    check(src)
    whole, half = vf / "ref-whole.wav", vf / "ref-half.wav"
    to_wav(src, whole, run)
    first_half(whole, half)
    out = {}
    for name, path in (("half", half), ("whole", whole)):
        text = " ".join(str(transcribe(path.read_bytes()) or "").split())
        if not text:
            raise Refused(f"Parakeet heard no words in {path.name}. Is the hearing server running?")
        path.with_suffix(".txt").write_text(text + "\n", encoding="utf-8")
        out[name] = text
    return out


# ---- the blind A/B ----------------------------------------------------------------

def steady_lines(text: str) -> list[str]:
    """Decision 0069: the first sentence alone, then the rest two at a time."""
    said = [s.strip() for s in re.findall(r"[^.!?]+[.!?]+[\"')\]]*|[^.!?]+$", text) if s.strip()]
    return said[:1] + [" ".join(said[i:i + 2]) for i in range(1, len(said), 2)]


def join(wavs: list[bytes]) -> bytes:
    """One WAV from several with the same format, in order."""
    frames, params = [], None
    for data in wavs:
        with wave.open(io.BytesIO(data), "rb") as w:
            params = params or w.getparams()
            frames.append(w.readframes(w.getnframes()))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams(params)
        w.writeframes(b"".join(frames))
    return buf.getvalue()


def reference_env(ref: Path, env) -> dict:
    """The speech settings for `ref`, refused without the marker."""
    ref = check(ref)
    words = ref.with_suffix(".txt")
    if not ref.is_file() or not words.is_file():
        raise Refused(f"{ref.name} or its transcript is missing.")
    return {**env, "ESTATE_VOICE_REF": str(ref),
            "ESTATE_VOICE_REF_TEXT": words.read_text(encoding="utf-8").strip()}


def say(text: str, ref: Path, env, speak=None) -> bytes:
    """`text` in the voice of `ref`, on the steady path, as one WAV."""
    if speak is None:
        from estate.gateway.voice import cloned_speech as speak  # noqa: PLC0415
    use = {**reference_env(ref, env), "ESTATE_TTS_TEMPERATURE": TEMPERATURE}
    return join([speak(line, use) for line in steady_lines(text)])


def make_ab(home: Path, env, speak=None, rng=None) -> list[str]:
    """voice-ab/A.wav and B.wav, the same line said with each variant in a
    random order, and the key in a separate file. Returns the files made."""
    order = list(VARIANTS)
    (rng or random.SystemRandom()).shuffle(order)
    ab = ab_folder(home)
    ab.mkdir(parents=True, exist_ok=True)
    made = []
    for letter, name in zip(LETTERS, order, strict=True):
        path = ab / f"{letter}.wav"
        path.write_bytes(say(AB_LINE, folder(home) / f"ref-{name}.wav", env, speak))
        made.append(str(path))
    (ab / "line.txt").write_text(AB_LINE + "\n", encoding="utf-8")
    key_file(home).write_text(json.dumps({**dict(zip(LETTERS, order, strict=True)), "line": AB_LINE,
                                          "made": datetime.now(UTC).isoformat(timespec="seconds")},
                                         indent=2), encoding="utf-8")
    return made


def pick(home: Path, letter: str) -> str:
    """The owner's pick by ear: the variant behind `letter` becomes ref.wav.
    Returns the variant's name."""
    if letter not in LETTERS:
        raise Refused("Pick A or B.")
    if not key_file(home).is_file():
        raise Refused("There is no A/B to pick from yet.")
    name = json.loads(key_file(home).read_text(encoding="utf-8"))[letter]
    vf = folder(home)
    src = check(vf / f"ref-{name}.wav")
    shutil.copyfile(src, vf / "ref.wav")
    shutil.copyfile(src.with_suffix(".txt"), vf / "ref.txt")
    (vf / "chosen.json").write_text(json.dumps(
        {"pick": letter, "variant": name, "at": datetime.now(UTC).isoformat(timespec="seconds")}),
        encoding="utf-8")
    return name


# ---- each request names its voice ---------------------------------------------------

def env_for(voice: str, home: Path, env) -> dict:
    """The speech settings for `voice`. Alfred's are his own, unchanged. Fox's
    are his picked clip, refused without the owner's marker."""
    if voice in ("", agents.ALFRED):
        return env
    if voice in VOICES:                         # decision 0157: Donna and Gordon
        return peer_env(VOICES[voice], home, env)
    if voice != agents.FOX:
        raise Refused(f"There is no voice called {voice!r}.")
    ref = folder(home) / "ref.wav"
    if not ref.is_file():
        raise Refused("Fox has no voice yet: make the A/B on his page and pick one.")
    return reference_env(ref, env)


def status(home: Path) -> dict:
    """What Fox's page shows of his voice. The key stays hidden until a pick."""
    vf, ab = folder(home), ab_folder(home)
    chosen = vf / "chosen.json"
    return {
        "folder": str(vf),
        "clip": (vf / CLIP).is_file(),
        "marker": (vf / MARKER).is_file(),
        "variants": {n: (vf / f"ref-{n}.txt").read_text(encoding="utf-8").strip()
                     for n in VARIANTS if (vf / f"ref-{n}.wav").is_file() and (vf / f"ref-{n}.txt").is_file()},
        "ab": all((ab / f"{x}.wav").is_file() for x in LETTERS),
        "ab_folder": str(ab),
        "chosen": json.loads(chosen.read_text(encoding="utf-8")) if chosen.is_file() else None,
        "ready": (vf / "ref.wav").is_file() and (vf / MARKER).is_file(),
    }


# ---- Donna's and Gordon's voices (decision 0157) -------------------------------------
#
# Each speaks from <home>/agents/<id>/voice/ref.wav and ref.txt, recorded by
# someone else who agreed to it. The marker beside it says the owner confirmed
# that, and only his click on the dashboard writes it (`consent`, by_owner).

CONSENT = "RECORDED_WITH_CONSENT.txt"
SPEAKERS = {agents.ORACLE: "Bea", agents.GORDON: "Finn"}
VOICES = {"donna": agents.ORACLE, agents.ORACLE: agents.ORACLE, agents.GORDON: agents.GORDON}


def consent_line(agent: str) -> str:
    """The words on the consent button, naming the speaker."""
    return f"{SPEAKERS[agent]} recorded these clips and agreed to be {agents.DISPLAY[agent]}'s voice"


def _peer(agent: str) -> str:
    if agent not in VOICES:
        raise Refused(f"There is no voice called {agent!r}.")
    return VOICES[agent]


def peer_env(agent: str, home: Path, env) -> dict:
    """The speech settings for Donna or Gordon: their own ref.wav and its
    transcript, refused until the owner has given consent."""
    agent = _peer(agent)
    name, vf = agents.DISPLAY[agent], folder(home, agent)
    ref, words = vf / "ref.wav", vf / "ref.txt"
    if not ref.is_file() or not words.is_file():
        raise Refused(f"{name} has no voice yet: ref.wav or ref.txt is missing from {vf}.")
    if not (vf / CONSENT).is_file():
        raise Refused(f"{name}'s voice is waiting for Mr Nair's consent. Press "
                      f"\"{consent_line(agent)}\" on the dashboard first.")
    return {**env, "ESTATE_VOICE_REF": str(ref),
            "ESTATE_VOICE_REF_TEXT": words.read_text(encoding="utf-8").strip()}


def consent(home: Path, agent: str, by_owner: bool, now: datetime | None = None) -> Path:
    """Write the consent marker, on the owner's click and nothing else.
    An existing marker is left as it is. Returns the marker's path."""
    if by_owner is not True:
        raise Refused("Only Mr Nair's click on the dashboard gives this consent.")
    agent = _peer(agent)
    vf = folder(home, agent)
    if not (vf / "ref.wav").is_file():
        raise Refused(f"{agents.DISPLAY[agent]} has no reference clip at {vf / 'ref.wav'}.")
    marker = vf / CONSENT
    if not marker.is_file():
        at = (now or datetime.now(UTC)).isoformat(timespec="seconds")
        marker.write_text(f"{consent_line(agent)}.\nConfirmed by Mr Nair's click on the "
                          f"dashboard at {at}.\n", encoding="utf-8")
    return marker


def peer_status(home: Path, agent: str) -> dict:
    """What the dashboard's voice block shows for Donna or Gordon."""
    agent = _peer(agent)
    vf = folder(home, agent)
    ref, words = vf / "ref.wav", vf / "ref.txt"
    ready = ref.is_file() and words.is_file() and (vf / CONSENT).is_file()
    return {
        "agent": agent, "name": agents.DISPLAY[agent], "speaker": SPEAKERS[agent],
        "consent": consent_line(agent), "folder": str(vf),
        "clip": ref.is_file(),
        "transcript": words.read_text(encoding="utf-8").strip() if words.is_file() else "",
        "marker": (vf / CONSENT).is_file(), "ready": ready,
        "status": "ready" if ready else "waiting for consent",
    }
