"""DETERMINISTIC EVAL: the live reads reach the Studio panel (decision 0159).

The readers are faked. A reader that fails leaves its field absent, the
dashboard names the speech-to-text model only while it holds one, and the page
draws each field only when it is there.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from estate.gateway import hearing
from estate.ops import command, dashboard, macstats

NOW = datetime(2026, 1, 2, 12, 0, tzinfo=UTC)
VIEWS = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "views"


def _fake(monkeypatch):
    monkeypatch.setattr(macstats, "pressure", lambda: "warning")
    monkeypatch.setattr(macstats, "gpu", lambda: 41)
    monkeypatch.setattr(macstats, "models",
                        lambda stt=None: [{"name": stt, "from": "Speech to text", "bytes": 5}])
    monkeypatch.setattr(macstats, "fox_job",
                        lambda home, now: {"id": 7, "title": "A job", "elapsed_s": 60})


def test_the_studio_block_carries_the_live_reads(tmp_path, monkeypatch):
    _fake(monkeypatch)
    got = command.payload(tmp_path, now=NOW, stt="org/ears")["studio"]
    assert got["pressure"] == "warning"
    assert got["gpu"] == 41
    assert got["models"] == [{"name": "org/ears", "from": "Speech to text", "bytes": 5}]
    assert got["job"] == {"id": 7, "title": "A job", "elapsed_s": 60}


def test_a_reader_that_fails_is_absent_and_nothing_raises(tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("no")

    for name in ("pressure", "gpu", "models", "fox_job"):
        monkeypatch.setattr(macstats, name, broken)
    got = command.studio(tmp_path, NOW, None)
    assert (got["pressure"], got["gpu"], got["models"], got["job"]) == (None, None, [], None)


def test_the_dashboard_names_speech_to_text_only_while_loaded(monkeypatch):
    seen = []
    monkeypatch.setattr(command, "payload", lambda home, **kw: seen.append(kw["stt"]) or {})
    monkeypatch.delenv("ESTATE_PARAKEET_MODEL", raising=False)
    monkeypatch.setattr(dashboard, "_parakeet", None)
    dashboard.command_data()
    monkeypatch.setattr(dashboard, "_parakeet", object())
    dashboard.command_data()
    assert seen == [None, hearing.PARAKEET_MODEL]


def test_the_page_draws_each_live_field_only_when_it_is_there():
    source = (VIEWS / "command.js").read_text(encoding="utf-8")
    studio = source[source.index("function cmdStudio(s){"):source.index("// ---- the skeleton")]
    assert 'meter("GPU", s.gpu)' in studio
    assert "s.pressure ?" in studio
    assert "Models in memory" in studio
    assert "(s.models || [])" in studio
    assert "s.job ?" in studio
    for text in ("m.from", "m.name", "s.job.title", "s.job.id", "s.pressure"):
        assert f"esc({text})" in studio, text
    assert "fetch" not in studio and "setInterval" not in studio
    # cm-model is the talk-model list's class; a Studio row must not take it
    assert "cm-model" not in studio
