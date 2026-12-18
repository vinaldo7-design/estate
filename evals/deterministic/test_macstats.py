"""DETERMINISTIC EVAL: the Studio's live reads (decision 0159).

Every source is faked: no sysctl, no ioreg, no network, no real home. Each
field parses, a missing source shows as absent, and nothing raises.
"""

from __future__ import annotations

import io
import json
import sqlite3
import subprocess
from datetime import UTC, datetime, timedelta

import pytest

from estate.ops import macstats
from estate.runtime import jobs

NOW = datetime(2026, 1, 2, 12, 0, tzinfo=UTC)
IOREG = ('    "PerformanceStatistics" = {"Tiler Utilization %"=3,'
         '"Device Utilization %"=37,"Renderer Utilization %"=36}\n')


def _command(monkeypatch, stdout="", code=0, error=None):
    seen = []

    def run(args, **kwargs):
        seen.append((args, kwargs))
        if error:
            raise error
        return subprocess.CompletedProcess(args, code, stdout, "")

    monkeypatch.setattr(macstats.subprocess, "run", run)
    return seen


@pytest.mark.parametrize(("out", "level"), [("1\n", "normal"), ("2\n", "warning"),
                                            ("4\n", "critical"), ("9\n", None), ("junk", None)])
def test_pressure_parses_the_macos_level(monkeypatch, out, level):
    _command(monkeypatch, out)
    assert macstats.pressure() == level


def test_gpu_parses_device_utilisation(monkeypatch):
    seen = _command(monkeypatch, IOREG)
    assert macstats.gpu() == 37
    args, kwargs = seen[0]
    assert "sudo" not in args
    assert kwargs["timeout"] <= 1


@pytest.mark.parametrize("error", [FileNotFoundError(), subprocess.TimeoutExpired("x", 1)])
def test_a_command_that_cannot_run_is_absent(monkeypatch, error):
    _command(monkeypatch, error=error)
    assert macstats.pressure() is None
    assert macstats.gpu() is None


def test_a_failed_command_or_no_figure_is_absent(monkeypatch):
    _command(monkeypatch, IOREG, code=1)
    assert macstats.gpu() is None
    _command(monkeypatch, "nothing useful")
    assert macstats.gpu() is None


def _server(monkeypatch, replies):
    """Fake the loopback opener: `replies` maps a URL to a body."""
    asked = []

    def fetch(url, timeout):
        asked.append((url, timeout))
        if url not in replies:
            raise OSError("refused")
        return io.BytesIO(replies[url])

    monkeypatch.setattr(macstats._LOOPBACK, "open", fetch)
    return asked


def _weights(hub, model_id, size):
    blobs = hub / ("models--" + model_id.replace("/", "--")) / "blobs"
    blobs.mkdir(parents=True)
    (blobs / "a").write_bytes(b"x" * size)


@pytest.fixture
def caches(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTATE_TTS_HOME", str(tmp_path / "tts"))
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    return tmp_path


def test_each_loaded_model_is_listed_with_its_size(monkeypatch, caches):
    _weights(caches / "tts" / "hf" / "hub", "org/voice-model", 30)
    _weights(caches / "hf" / "hub", "org/ears", 20)
    asked = _server(monkeypatch, {
        macstats.VOICE_MODELS_URL: json.dumps({"data": [{"id": "org/voice-model"}]}).encode(),
        macstats.OLLAMA_PS_URL: json.dumps({"models": [{"name": "llama:8b", "size": 99}]}).encode(),
    })
    assert macstats.models("org/ears") == [
        {"name": "voice-model", "from": "Voice", "bytes": 30},
        {"name": "ears", "from": "Speech to text", "bytes": 20},
        {"name": "llama:8b", "from": "Ollama", "bytes": 99},
    ]
    assert all(timeout <= 0.5 for _, timeout in asked)


def test_a_server_that_does_not_answer_is_left_out(monkeypatch, caches):
    _server(monkeypatch, {})
    assert macstats.models() == []
    assert macstats.models("org/ears") == [
        {"name": "ears", "from": "Speech to text", "bytes": None}]


@pytest.mark.parametrize("body", [b"not json", b"[]", b'{"data": 3, "models": 3}',
                                  b'{"data": [1, {}], "models": [null, {}]}', b"\xff"])
def test_an_odd_answer_is_left_out(monkeypatch, caches, body):
    _server(monkeypatch, {macstats.VOICE_MODELS_URL: body, macstats.OLLAMA_PS_URL: body})
    assert macstats.models() == []


def test_a_model_id_cannot_walk_out_of_the_cache(caches):
    assert macstats._weights_size(caches, "../../etc") is None
    assert macstats._weights_size(caches, "/etc") is None


def _board(home, **row):
    conn = sqlite3.connect(home / "state.db")
    conn.row_factory = sqlite3.Row
    jobs.ensure(conn)
    values = {"brief": "Add the thing\nplease", "status": jobs.BUILDING, "contract": "",
              "created_at": NOW.isoformat(), "updated_at": NOW.isoformat(), **row}
    conn.execute(f"INSERT INTO jobs ({', '.join(values)}) "
                 f"VALUES ({', '.join('?' for _ in values)})", tuple(values.values()))
    conn.commit()
    conn.close()


def test_the_running_job_has_its_id_title_and_elapsed_time(tmp_path):
    _board(tmp_path, started_at=(NOW - timedelta(minutes=7)).isoformat())
    assert macstats.fox_job(tmp_path, NOW) == {
        "id": 1, "title": "Add the thing please", "elapsed_s": 420}


def test_the_title_is_the_goal_of_the_brief_when_there_is_one(tmp_path):
    _board(tmp_path, contract=json.dumps({"goal": "g" * 200}), started_at="junk")
    job = macstats.fox_job(tmp_path, NOW)
    assert job["title"] == "g" * 97 + "..."
    assert job["elapsed_s"] is None


def test_no_board_or_no_running_job_is_absent_and_nothing_is_written(tmp_path):
    assert macstats.fox_job(tmp_path, NOW) is None
    assert not (tmp_path / "state.db").exists()
    _board(tmp_path, status=jobs.QUEUED)
    assert macstats.fox_job(tmp_path, NOW) is None


def test_a_broken_board_is_absent(tmp_path):
    (tmp_path / "state.db").write_bytes(b"not a database")
    assert macstats.fox_job(tmp_path, NOW) is None
