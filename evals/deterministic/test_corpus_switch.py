"""DETERMINISTIC EVAL -- the training record's off switch (decision 0003).

  1. ESTATE_RECORD reads as on by default, and off for 0, false, no and off
  2. with recording off a turn writes no episode; with it on, one
  3. /record off and /record on write ESTATE_RECORD to .env, set it for the
     process and the live agent, and answer in the chat; /record alone says
     which it is, and a wrong word changes nothing
  4. the dashboard's settings carry `record`, and the chat dock has the tag
     that says recording is off
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.config import Settings
from estate.ops import corpus, dashboard, record_switch
from estate.ops.settings_api import settings_info
from evals.helpers import ScriptedClient, make_alfred, text_block

STATIC = Path(dashboard.__file__).parent / "static"


def _response(text):
    return SimpleNamespace(stop_reason="end_turn", content=[text_block(text)],
                           usage=SimpleNamespace(input_tokens=10, output_tokens=5))


@pytest.mark.parametrize(("value", "on"), [(None, True), ("1", True), ("0", False),
                                            ("false", False), ("No", False), (" off ", False)])
def test_alfred_record_is_read_from_the_environment(monkeypatch, value, on):
    if value is None:
        monkeypatch.delenv("ESTATE_RECORD", raising=False)
    else:
        monkeypatch.setenv("ESTATE_RECORD", value)
    assert Settings().record is on


@pytest.mark.parametrize("record", [True, False])
def test_a_turn_writes_an_episode_only_while_recording_is_on(tmp_path, record):
    app = make_alfred(tmp_path / "home", model="claude-sonnet-5", small_model="claude-haiku-5",
                      record=record,
                      client=ScriptedClient([_response('{"retrieve": false, "query": "", '
                                                       '"reason": "chat"}'),
                                             _response("Good evening.")]))
    result = app.respond("Evening, Alfred. Anything new?")   # a bare greeting skips the gate (0019)

    assert result.reply == "Good evening."
    assert len(list(corpus.episodes(tmp_path / "home"))) == (1 if record else 0)


def _chat(message):
    replies = []
    dashboard.chat_stream(message, lambda kind, ev: replies.append(ev) if kind == "done" else None)
    return replies[-1]["reply"]


def test_record_off_and_on_write_the_env_the_process_and_the_live_agent(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("ESTATE_PROVIDER=anthropic\n")
    monkeypatch.setattr(record_switch, "env_write_path", lambda: env)
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("ESTATE_RECORD", "1")
    live = SimpleNamespace(settings=SimpleNamespace(record=True))
    monkeypatch.setattr(dashboard.browser_agent, "current", lambda: live)

    reply = _chat("/record off")
    assert reply.startswith("Recording is off.") and str(env) in reply
    assert "ESTATE_RECORD='0'" in env.read_text() or "ESTATE_RECORD=0" in env.read_text()
    assert "ESTATE_PROVIDER=anthropic" in env.read_text()
    assert Settings().record is False and live.settings.record is False
    assert settings_info()["record"] is False
    assert _chat("/record").startswith("Recording is off.")

    assert _chat("/record maybe") == record_switch.USAGE
    assert live.settings.record is False

    assert _chat("/record on").startswith("Recording is on.")
    assert Settings().record is True and live.settings.record is True
    assert settings_info()["record"] is True


def test_the_chat_dock_shows_when_recording_is_off():
    for page in ("index.html", "embed.html"):
        html = (STATIC / page).read_text()
        assert 'id="recoff"' in html and "Recording off" in html
    dock = (STATIC / "js" / "dock.js").read_text()
    assert 'getElementById("recoff")' in dock and "st.record !== false" in dock
