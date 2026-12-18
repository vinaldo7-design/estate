"""The Studio's live reads: memory pressure, the GPU, loaded models, Fox's job (decision 0159).

Every read is time-boxed and read-only, and gives None (or an empty list) when
its source is missing or cannot be understood. Nothing here raises, and nothing
here starts, stops or loads anything.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from estate.runtime import jobs

COMMAND_TIMEOUT = 1.0    # seconds for `sysctl` or `ioreg`
HTTP_TIMEOUT = 0.3       # seconds to wait for a model server on this Mac
BODY_MAX = 1_000_000
TITLE_MAX = 100
PRESSURE_LEVELS = {"1": "normal", "2": "warning", "4": "critical"}
VOICE_MODELS_URL = "http://127.0.0.1:8880/v1/models"   # GET lists; POST would load a model
OLLAMA_PS_URL = "http://127.0.0.1:11434/api/ps"
_LOOPBACK = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _output(args: list[str]) -> str | None:
    """What a command printed, or None when it could not run or failed."""
    try:
        done = subprocess.run(args, capture_output=True, text=True,
                              timeout=COMMAND_TIMEOUT, check=False)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def pressure() -> str | None:
    """The macOS memory pressure level: "normal", "warning" or "critical"."""
    out = _output(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"])
    return PRESSURE_LEVELS.get(out.strip()) if out else None


def gpu() -> int | None:
    """GPU use as a percentage, from the IO registry, which needs no sudo."""
    out = _output(["ioreg", "-r", "-d", "1", "-w", "0", "-c", "AGXAccelerator"])
    found = [int(n) for n in re.findall(r'"Device Utilization %"\s*=\s*(\d+)', out or "")]
    return min(100, max(found)) if found else None


def _listed(url: str, key: str, name: str) -> list[dict]:
    """The entries under `key` in a local server's JSON that carry a `name`."""
    try:
        with _LOOPBACK.open(url, timeout=HTTP_TIMEOUT) as reply:
            body = json.loads(reply.read(BODY_MAX))
        return [e for e in body[key] if isinstance(e, dict) and isinstance(e.get(name), str)]
    except Exception:   # not running, slow, or not the shape expected
        return []


def _weights_size(hub: Path, model_id: str) -> int | None:
    """The bytes a model's files take in a Hugging Face cache, or None."""
    if model_id.startswith(("/", ".")) or ".." in model_id:
        return None
    blobs = hub / ("models--" + model_id.replace("/", "--")) / "blobs"
    try:
        total = sum(f.stat().st_size for f in blobs.iterdir() if f.is_file())
    except OSError:
        return None
    return total or None


def _cached(source: str, hub: Path, model_id: str) -> dict:
    return {"name": model_id.rsplit("/", 1)[-1], "from": source,
            "bytes": _weights_size(hub, model_id)}


def models(stt: str | None = None) -> list[dict]:
    """The models loaded in memory, each {"name", "from", "bytes"}. `stt` is the
    speech-to-text model's id when the caller holds one loaded."""
    voice_home = os.getenv("ESTATE_TTS_HOME") or "~/.local/share/alfred-tts"
    voice_hub = Path(voice_home).expanduser() / "hf" / "hub"
    own_hub = Path(os.getenv("HF_HUB_CACHE") or Path(
        os.getenv("HF_HOME") or "~/.cache/huggingface") / "hub").expanduser()
    found = [_cached("Voice", voice_hub, e["id"])
             for e in _listed(VOICE_MODELS_URL, "data", "id")]
    if stt:
        found.append(_cached("Speech to text", own_hub, stt))
    for e in _listed(OLLAMA_PS_URL, "models", "name"):
        size = e.get("size")
        found.append({"name": e["name"], "from": "Ollama",
                      "bytes": size if isinstance(size, int) else None})
    return found


def _elapsed(since: str | None, now: datetime) -> int | None:
    try:
        begun = datetime.fromisoformat(since)
    except (TypeError, ValueError):
        return None
    begun = begun if begun.tzinfo else begun.replace(tzinfo=UTC)
    return max(0, int((now - begun).total_seconds()))


def _title(brief: str, contract: str) -> str:
    """The brief's goal where it has one, else its text, as one short line."""
    try:
        goal = json.loads(contract).get("goal") if contract else None
    except (ValueError, AttributeError):
        goal = None
    line = " ".join(str(goal or brief).split())
    return line if len(line) <= TITLE_MAX else line[:TITLE_MAX - 3] + "..."


def fox_job(home: Path, now: datetime) -> dict | None:
    """The job Fox is building: {"id", "title", "elapsed_s"}. The board is
    opened read-only, so a home with none stays without one."""
    path = Path(home).resolve() / "state.db"
    try:
        conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.5)
        try:
            row = conn.execute(
                "SELECT id, brief, contract, started_at, created_at FROM jobs "
                "WHERE agent = 'fox' AND status = ? ORDER BY id DESC LIMIT 1",
                (jobs.BUILDING,)).fetchone()
        finally:
            conn.close()
    except (sqlite3.Error, OSError):
        return None
    if row is None:
        return None
    job_id, brief, contract, started, created = row
    return {"id": job_id, "title": _title(brief or "", contract or ""),
            "elapsed_s": _elapsed(started or created, now)}
