"""Donna's and Gordon's voices on the dashboard (decision 0157): status, the
reference clip, and the consent POST that alone writes the marker. Offline."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.ops import dashboard
from estate.runtime import fox_voice

VIEW = Path(__file__).resolve().parents[2] / "estate/ops/static/views/indepth.js"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    return tmp_path


def _clip(home, agent):
    voice = home / "agents" / agent / "voice"
    voice.mkdir(parents=True)
    (voice / "ref.wav").write_bytes(b"RIFF-" + agent.encode())
    (voice / "ref.txt").write_text("Good evening.")
    return voice


@pytest.mark.parametrize("agent", ["oracle", "gordon"])
def test_consent_route_writes_marker_only_from_post(home, agent):
    voice = _clip(home, agent)
    marker = voice / fox_voice.CONSENT

    assert dashboard.peer_voice_status(agent)["status"] == "waiting for consent"
    assert dashboard.peer_voice_ref(agent) is not None
    assert not marker.exists()

    out = dashboard.peer_voice_consent({"agent": agent})
    assert out["ok"] is True
    assert out["status"] == "ready"
    assert marker == home / "agents" / agent / "voice" / "RECORDED_WITH_CONSENT.txt"
    assert marker.is_file()
    assert dashboard.peer_voice_status(agent)["status"] == "ready"


@pytest.mark.parametrize("payload", [{}, {"agent": "nobody"}, {"agent": "oracle"}])
def test_consent_refuses_an_unknown_agent_or_a_missing_clip(home, payload):
    out = dashboard.peer_voice_consent(payload)
    assert out["ok"] is False
    assert out["error"]
    assert not list(home.rglob(fox_voice.CONSENT))


def test_the_ref_is_the_clip_bytes_or_none(home):
    assert dashboard.peer_voice_ref("oracle") is None
    _clip(home, "oracle")
    assert dashboard.peer_voice_ref("oracle") == b"RIFF-oracle"
    assert dashboard.peer_voice_ref("gordon") is None
    assert dashboard.peer_voice_ref("nobody") is None


def test_the_page_has_the_voice_block():
    code = VIEW.read_text()
    assert 'postJSON("/api/voice/consent", {agent})' in code
    assert "waiting for consent" in code
    assert "indValue(v.status)" in code
    for agent in ("oracle", "gordon"):
        assert f'"/api/voice/{agent}/ref"' in code
    assert '<audio controls preload="none"' in code
    assert "A/B" not in code
