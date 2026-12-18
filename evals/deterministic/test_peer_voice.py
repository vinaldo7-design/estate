"""Donna's and Gordon's voices, behind Mr Nair's consent button (decision 0157).

Offline and 0/1: the speech server is a fake, and every home is a tmp folder.
These pin the rules: no consent marker, no line; with it, the agent's own
ref.wav and transcript; Fox exactly as he was; and the marker written only on
an owner request.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.runtime import fox_voice

REPO = Path(__file__).resolve().parents[2]


def _home(tmp_path: Path) -> Path:
    """Donna's and Gordon's reference clips, as they lie on the Mac."""
    for agent, words in (("oracle", "Good evening, here is tonight's brief."),
                         ("gordon", "I checked the build against the brief.")):
        vf = tmp_path / "agents" / agent / "voice"
        vf.mkdir(parents=True)
        (vf / "ref.wav").write_bytes(b"RIFF-" + agent.encode())
        (vf / "ref.txt").write_text(words + "\n", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("voice", ["donna", "oracle", "gordon"])
def test_a_peer_voice_is_refused_without_the_consent_marker(tmp_path, voice):
    home = _home(tmp_path)
    with pytest.raises(fox_voice.Refused, match="waiting for Mr Nair's consent"):
        fox_voice.env_for(voice, home, {})


def test_the_refusal_names_the_speaker_on_the_button(tmp_path):
    home = _home(tmp_path)
    with pytest.raises(fox_voice.Refused, match="Bea recorded these clips and agreed to be Donna's voice"):
        fox_voice.env_for("donna", home, {})
    with pytest.raises(fox_voice.Refused, match="Finn recorded these clips and agreed to be Gordon's voice"):
        fox_voice.env_for("gordon", home, {})


def test_a_missing_reference_is_refused(tmp_path):
    with pytest.raises(fox_voice.Refused, match="Donna has no voice yet"):
        fox_voice.env_for("donna", tmp_path, {})


@pytest.mark.parametrize(("voice", "agent"), [("donna", "oracle"), ("oracle", "oracle"), ("gordon", "gordon")])
def test_with_the_marker_it_resolves_to_the_agents_own_ref(tmp_path, voice, agent):
    home = _home(tmp_path)
    fox_voice.consent(home, agent, by_owner=True)
    env = fox_voice.env_for(voice, home, {"X": "1", "ESTATE_VOICE_REF": "/alfred.wav"})
    vf = home / "agents" / agent / "voice"
    assert env["ESTATE_VOICE_REF"] == str(vf / "ref.wav")
    assert env["ESTATE_VOICE_REF_TEXT"] == (vf / "ref.txt").read_text(encoding="utf-8").strip()
    assert env["X"] == "1"


def test_consent_for_one_does_not_open_the_other(tmp_path):
    home = _home(tmp_path)
    fox_voice.consent(home, "oracle", by_owner=True)
    with pytest.raises(fox_voice.Refused):
        fox_voice.env_for("gordon", home, {})


def test_the_marker_is_written_only_on_an_owner_request(tmp_path):
    home = _home(tmp_path)
    marker = home / "agents" / "oracle" / "voice" / fox_voice.CONSENT
    for not_owner in (False, None, "yes", 1):
        with pytest.raises(fox_voice.Refused, match="Only Mr Nair's click"):
            fox_voice.consent(home, "oracle", by_owner=not_owner)
    assert not marker.exists()
    at = datetime(2026, 12, 11, 7, 0, tzinfo=UTC)
    fox_voice.consent(home, "donna", by_owner=True, now=at)
    text = marker.read_text(encoding="utf-8")
    assert "Bea recorded these clips and agreed to be Donna's voice" in text
    assert "2026-12-11T07:00:00+00:00" in text
    fox_voice.consent(home, "oracle", by_owner=True)              # pressed again: left as it was
    assert marker.read_text(encoding="utf-8") == text


def test_consent_is_refused_without_a_reference_or_for_another_voice(tmp_path):
    with pytest.raises(fox_voice.Refused, match="no reference clip"):
        fox_voice.consent(tmp_path, "gordon", by_owner=True)
    with pytest.raises(fox_voice.Refused, match="no voice called"):
        fox_voice.consent(_home(tmp_path), "fox", by_owner=True)


def test_only_consent_writes_the_consent_marker():
    hits = []
    for path in (REPO / "estate").rglob("*.py"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r"CONSENT\)?\s*\.\s*(write_text|write_bytes|touch)|RECORDED_WITH_CONSENT", line):
                hits.append((path.name, line.strip()))
    assert hits == [("fox_voice.py", 'CONSENT = "RECORDED_WITH_CONSENT.txt"')]


def test_status_says_ready_or_waiting_for_consent(tmp_path):
    home = _home(tmp_path)
    s = fox_voice.peer_status(home, "oracle")
    assert (s["status"], s["ready"], s["marker"], s["speaker"]) == ("waiting for consent", False, False, "Bea")
    assert s["transcript"] == "Good evening, here is tonight's brief."
    assert s["consent"] == "Bea recorded these clips and agreed to be Donna's voice"
    fox_voice.consent(home, "oracle", by_owner=True)
    assert fox_voice.peer_status(home, "oracle")["status"] == "ready"
    assert fox_voice.peer_status(home, "gordon")["status"] == "waiting for consent"


def test_fox_is_unchanged(tmp_path):
    assert fox_voice.MARKER == "RECORDED_BY_OWNER.txt"
    assert fox_voice.folder(tmp_path) == tmp_path / "agents" / "fox" / "voice"
    with pytest.raises(fox_voice.Refused, match="Fox has no voice yet"):
        fox_voice.env_for("fox", tmp_path, {})
    with pytest.raises(fox_voice.Refused, match="no voice called 'stranger'"):
        fox_voice.env_for("stranger", tmp_path, {})
    assert fox_voice.env_for("alfred", tmp_path, {"A": "1"}) == {"A": "1"}
    vf = fox_voice.folder(tmp_path)
    vf.mkdir(parents=True)
    (vf / "ref.wav").write_bytes(b"RIFF")
    (vf / "ref.txt").write_text("Right.\n", encoding="utf-8")
    (vf / fox_voice.CONSENT).write_text("not his marker\n", encoding="utf-8")
    with pytest.raises(fox_voice.Refused, match="Mr Nair recorded himself"):    # a peer marker opens nothing for Fox
        fox_voice.env_for("fox", tmp_path, {})


def test_the_speak_endpoint_uses_the_peer_voice(tmp_path, monkeypatch):
    from estate.gateway import voice
    from estate.ops import dashboard, phone

    home = _home(tmp_path)
    monkeypatch.setenv("ESTATE_TTS", "mlx")
    monkeypatch.setenv("ESTATE_VOICE_REF", "/alfreds/own.wav")
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=home))
    used = []
    monkeypatch.setattr(voice, "cloned_speech", lambda line, env: used.append(env["ESTATE_VOICE_REF"]) or b"RIFF")

    status, body, _ = dashboard.speak_reply("Tonight's brief.", "donna")
    assert status == 409 and "waiting for Mr Nair's consent" in body["error"]
    assert phone.speak({"text": "Checked.", "voice": "gordon"})[0] == 409
    assert used == []                                             # refused before the server is asked

    fox_voice.consent(home, "oracle", by_owner=True)
    fox_voice.consent(home, "gordon", by_owner=True)
    assert dashboard.speak_reply("Tonight's brief.", "donna")[0] == 200
    assert phone.speak({"text": "Checked.", "voice": "gordon"})[0] == 200
    assert used == [str(home / "agents" / "oracle" / "voice" / "ref.wav"),
                    str(home / "agents" / "gordon" / "voice" / "ref.wav")]
