"""DETERMINISTIC EVAL: the trace file follows the calendar, not the process.

The dashboard builds one Alfred and keeps it for days. Its Tracer used to pick
its day file once, when it was built, so every turn after midnight went on
into yesterday's file. The live diagram and the "working now" check read
today's file by name, so after midnight they saw nothing until a restart.

A turn still stays in one file: a turn that starts before midnight and ends
after it is written where it started.
"""

from __future__ import annotations

import json

from estate.config import Settings
from estate.ops import tracing
from estate.ops.tracing import Tracer


def _types(path):
    return [json.loads(line)["type"] for line in path.read_text(encoding="utf-8").splitlines()]


def test_a_long_running_tracer_writes_each_turn_to_its_own_day(tmp_path, monkeypatch):
    settings = Settings(home=tmp_path, provider="anthropic", model="m")
    settings.ensure_home()
    day = {"now": "2026-12-08"}
    monkeypatch.setattr(tracing, "_today", lambda: day["now"])
    tracer = Tracer(settings)

    with tracer.turn("before midnight"):
        tracer.event("gate", {"decision": "skip"})
    tracer.end_turn("hi", 1)

    day["now"] = "2026-12-09"
    with tracer.turn("after midnight"):
        tracer.event("gate", {"decision": "skip"})
    tracer.end_turn("hi", 1)

    traces = tmp_path / "traces"
    assert _types(traces / "2026-12-08.jsonl") == ["turn_start", "gate", "turn_end"]
    assert _types(traces / "2026-12-09.jsonl") == ["turn_start", "gate", "turn_end"]


def test_a_turn_that_crosses_midnight_stays_in_one_file(tmp_path, monkeypatch):
    settings = Settings(home=tmp_path, provider="anthropic", model="m")
    settings.ensure_home()
    day = {"now": "2026-12-08"}
    monkeypatch.setattr(tracing, "_today", lambda: day["now"])
    tracer = Tracer(settings)

    with tracer.turn("late"):
        day["now"] = "2026-12-09"
        tracer.event("gate", {"decision": "skip"})
    tracer.end_turn("done", 1)

    traces = tmp_path / "traces"
    assert _types(traces / "2026-12-08.jsonl") == ["turn_start", "gate", "turn_end"]
    assert not (traces / "2026-12-09.jsonl").exists()
    # between turns, the next line goes to the new day
    assert tracer.path.name == "2026-12-09.jsonl"


def test_a_failed_blob_sweep_is_logged_and_tracing_goes_on(tmp_path, monkeypatch, caplog):
    """2026-12-08 audit: the sweep's failure was swallowed, so blobs could pile
    up with no sign why."""
    import logging

    from estate.ops import blobs

    def broken(home, days):
        raise OSError("disk unhappy")

    monkeypatch.setattr(blobs, "sweep", broken)
    settings = Settings(home=tmp_path, provider="anthropic", model="m")
    settings.ensure_home()
    with caplog.at_level(logging.WARNING, logger="estate.ops.tracing"):
        tracer = Tracer(settings)
    assert tracer is not None
    assert "the trace blob sweep failed: OSError: disk unhappy" in caplog.text
