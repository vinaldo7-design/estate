"""DETERMINISTIC EVAL: call turns are told their reply is spoken (decision 0032).

style.SPOKEN joins the prompt only on a spoken turn, right after the lookup
and style rule, labelled system.spoken. Every other turn's prompt is what it
was. Alfred.respond(spoken=True) sets it on the session for the turn and
clears it after; chat_stream passes it on to respond. No model, no key.
"""

from __future__ import annotations

from types import SimpleNamespace

from estate.config import Settings
from estate.runtime import session as session_mod
from estate.runtime import style
from evals.helpers import ScriptedClient, make_alfred, response, text_block


def _parts(tmp_path, **kw) -> list[dict]:
    session = session_mod.Session(Settings(home=tmp_path))
    session.build_system("hi", **kw)
    # the clock is last and may change between two builds
    return session.system_parts[:-1]


def test_spoken_adds_the_rule_after_the_lookup_rule(tmp_path):
    off, on = _parts(tmp_path), _parts(tmp_path, spoken=True)
    rules = [p["rule"] for p in on]
    at = rules.index("system.spoken")
    assert rules[at - 1] == "system.lookup_rule"
    # decision 0069: the call's own ask rule rides with it
    assert on[at]["text"] == style.SPOKEN + style.CALL_ASKS and on[at]["type"] == "system_other"
    assert on[:at] + on[at + 1:] == off       # nothing else moves or changes


def test_spoken_off_leaves_the_prompt_as_it_was(tmp_path):
    session = session_mod.Session(Settings(home=tmp_path))
    assert session.spoken is False
    system = session.build_system("hi")
    assert style.SPOKEN not in system
    assert "system.spoken" not in [p["rule"] for p in session.system_parts]


def test_the_session_flag_turns_it_on(tmp_path):
    session = session_mod.Session(Settings(home=tmp_path))
    session.spoken = True
    assert style.SPOKEN in session.build_system("hi")


def test_spoken_has_no_em_dash_and_is_the_owners_text():
    assert style.DASH not in style.SPOKEN
    assert style.SPOKEN.startswith("\nThis turn is a phone call: your reply is spoken aloud")
    assert "say in one sentence what you will do, then do it." in style.SPOKEN
    assert style.SPOKEN.endswith("the manner is the point, not the lines.")
    assert "Speak as Alfred the butler would on the telephone" in style.SPOKEN
    assert "(thirty degrees, not 30.5°C)" in style.SPOKEN


def _respond_seeing_spoken(tmp_path, **kw) -> tuple[list, object]:
    client = ScriptedClient([response([text_block('{"retrieve": false}')]),
                             response([text_block("Thirty degrees, sir.")])])
    app = make_alfred(tmp_path / "home", client=client)
    seen = []
    build = app.session.build_system

    def spy(*a, **k):
        seen.append(app.session.spoken)
        return build(*a, **k)

    app.session.build_system = spy
    app.respond("weather?", **kw)
    return seen, app


def test_respond_marks_the_turn_spoken_and_clears_it_after(tmp_path):
    seen, app = _respond_seeing_spoken(tmp_path, source="voice", spoken=True)
    assert seen and all(seen)
    assert app.session.spoken is False


def test_respond_is_not_spoken_by_default(tmp_path):
    seen, _ = _respond_seeing_spoken(tmp_path)
    assert seen and not any(seen)


def test_chat_stream_passes_spoken_to_respond(monkeypatch):
    from estate.ops import dashboard

    seen = []

    class Agent:
        settings = SimpleNamespace(provider="anthropic", model="m", small_model="s")

        def respond(self, message, **kw):
            seen.append(kw.get("spoken", False))
            return SimpleNamespace(reply="ok", tool_calls=[], iterations=1,
                                   read_first=[], used=[], receipt=None)

    monkeypatch.setattr(dashboard, "get_agent", Agent)
    monkeypatch.setattr(dashboard, "maybe_rotate_session", lambda agent: None)
    monkeypatch.setattr(dashboard, "_switched", lambda agent: False)
    dashboard.chat_stream("weather one", lambda kind, ev: None, source="voice", spoken=True)
    dashboard.chat_stream("weather two", lambda kind, ev: None)
    assert seen == [True, False]


def test_every_call_door_asks_for_spoken():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    dash = (root / "estate/ops/dashboard.py").read_text(encoding="utf-8")
    assert 'source="voice" if call_turn else "dashboard", spoken=call_turn' in dash
    voice = (root / "estate/gateway/voice.py").read_text(encoding="utf-8")
    assert voice.count('source="voice",\n') == voice.count("spoken=True)") == 2
