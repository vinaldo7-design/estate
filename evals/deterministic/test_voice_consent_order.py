"""DETERMINISTIC EVAL — the voice block draws the consent button above the
voice itself, as job 34's brief places it (decision 0157)."""
from __future__ import annotations

from pathlib import Path

JS = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static" / "views" / "indepth.js"


def test_the_consent_button_comes_before_the_status_and_the_clip():
    src = JS.read_text(encoding="utf-8")
    body = src[src.index("function indVoiceBody"):src.index("function indVoice(")]
    assert body.index("indConsent(") < body.index("id-voice-state") < body.index("<audio")
