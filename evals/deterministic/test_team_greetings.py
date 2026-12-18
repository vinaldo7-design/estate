"""Decision 0216: a hello to the whole team is answered by all four agents,
and the agents' prompts and tool descriptions carry only the current names.
Offline and 0/1; every model call is a stub."""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from estate.ops import dashboard, phone
from estate.runtime import agents, fox, greeting, peers, roster, self_desc
from estate.runtime.gordon import profile as gordon_profile
from estate.runtime.oracle import profile as donna_profile

# Lucius is a current name again: Fox answers to Lucius or Fox (decision 0219).
OLD = re.compile(r"oracle|selina", re.IGNORECASE)
IDENT = re.compile(r"\b\w*_oracle\w*|\boracle_\w+")   # tool names such as ask_oracle may stay


def _door(monkeypatch, tmp_path, message, **kw):
    """The message through chat_stream with every model call stubbed. Returns
    (events, who answered, whether Alfred's ordinary turn ran)."""
    events, ran = [], []
    reply = lambda who: SimpleNamespace(reply=f"{who} says hello", iterations=1)  # noqa: E731

    monkeypatch.setattr(dashboard, "load_settings",
                        lambda: SimpleNamespace(provider="claude-plan", home=tmp_path))
    monkeypatch.setattr(dashboard, "get_agent", lambda: SimpleNamespace(settings=None))
    monkeypatch.setattr(dashboard, "dash_session", lambda: "greet-test")
    monkeypatch.setattr(dashboard, "maybe_rotate_session", lambda agent: None)
    monkeypatch.setattr(greeting, "alfred_reply",
                        lambda app, m, **k: ran.append("alfred") or reply("alfred"))
    monkeypatch.setattr(fox, "talk", lambda app, m, **k: ran.append("fox") or reply("fox"))
    monkeypatch.setattr(peers, "respond",
                        lambda app, who, m, **k: ran.append(who) or reply(who))
    monkeypatch.setattr(dashboard, "_chat_turn",
                        lambda m, emit, *a, **k: (ran.append("alfred-turn"),
                                                  emit("done", {"reply": "alfred", "agent": "alfred"})))
    monkeypatch.setattr(fox, "talk_problem", lambda text, provider: None)
    monkeypatch.setattr(peers, "talk_problem", lambda who, text, provider: None)
    dashboard.chat_stream(message, lambda kind, ev: events.append((kind, ev)), source="phone", **kw)
    return events, ran


@pytest.mark.parametrize("message,kw", [
    ("hello", {"to": "all"}),
    ("Good morning", {"to": "all"}),
    ("hello team", {}),
    ("Morning everyone!", {}),
    ("hi all of you, how are you", {}),
])
def test_a_hello_to_the_team_gets_an_answer_from_each_of_the_four(monkeypatch, tmp_path, message, kw):
    events, ran = _door(monkeypatch, tmp_path, message, **kw)
    assert ran == ["alfred", "fox", "oracle", "gordon"]
    dones = [ev for kind, ev in events if kind == "done"]
    assert [d["agent"] for d in dones] == ["alfred", "fox", "oracle", "gordon"]
    assert [bool(d.get("more")) for d in dones] == [True, True, True, False]
    assert all(d["tools"] == [] and "approval" not in d and not d.get("error") for d in dones)
    assert not any(kind in ("approval", "tool_call") for kind, _ in events)


@pytest.mark.parametrize("message,kw", [
    ("What is on the calendar tomorrow?", {"to": "all"}),
    ("hello team, please draft an approval request to Fox", {}),
    ("hello", {}),                 # no team named, none picked: Alfred as before
])
def test_anything_else_goes_to_alfred_only(monkeypatch, tmp_path, message, kw):
    _, ran = _door(monkeypatch, tmp_path, message, **kw)
    assert ran == ["alfred-turn"]


def test_the_phone_endpoint_passes_the_to_field_on(monkeypatch):
    seen = {}
    monkeypatch.setattr(dashboard, "chat_stream", lambda message, emit, **kw: seen.update(kw))
    phone.chat({"message": "hello", "to": "all"}, lambda *a: None)
    assert seen["to"] == "all"
    seen.clear()
    phone.chat({"message": "hello"}, lambda *a: None)
    assert "to" not in seen


def test_greeting_words():
    for yes in ("hello", "Hi!", "good morning", "how are you all", "hey, how's everyone", "yo team"):
        assert greeting.is_greeting(yes), yes
    for no in ("hello, what is on today", "status", "draft a note to Fox", "book a table"):
        assert not greeting.is_greeting(no), no


# ---- no old names in anything an agent reads ----------------------------------

def _app(tmp_path):
    from evals.helpers import ScriptedClient, make_alfred

    (tmp_path / "home").mkdir()
    return make_alfred(tmp_path / "home", client=ScriptedClient([]))


def _schema_text(registry) -> list[tuple[str, str]]:
    """Every tool's description and schema, bar its identifier (`ask_oracle`
    may stay a name; what the model reads about it must say Donna)."""
    return [(s["name"], json.dumps({k: v for k, v in s.items() if k != "name"}))
            for s in registry.schemas()]


def test_no_agent_sees_an_old_name(tmp_path):
    app = _app(tmp_path)
    seen = _schema_text(app.tools)
    seen += _schema_text(donna_profile.tools(tmp_path))
    seen += _schema_text(gordon_profile.tools(tmp_path, gh=lambda cmd: ""))
    seen.append(("alfred system prompt", app.session.build_system("hello")))
    seen.append(("alfred roster", roster.for_alfred()))
    seen.append(("fox roster", roster.for_fox()))
    for who in (agents.FOX, agents.ORACLE, agents.GORDON):
        seen.append((f"{who} persona", agents.persona(tmp_path, who)))
        seen.append((f"{who} self description", self_desc.section(who)))
    seen.append(("fox build note", fox.BUILD_NOTE))
    seen.append(("fox talk prompt", fox.talk_prompt(SimpleNamespace(settings=SimpleNamespace(home=tmp_path),
                                                                    memory=app.memory))))
    for who in agents.PEERS:
        seen.append((f"{who} talk prompt", peers.talk_prompt(app, who)))
    leaks = [(name, m.group(0)) for name, text in seen for m in OLD.finditer(IDENT.sub("", text))]
    assert leaks == []


def test_alfreds_roster_names_the_other_three_as_agents_not_tools():
    text = roster.for_alfred()
    for name in ("Fox", "Donna", "Gordon"):
        assert re.search(rf"^- {name} is ", text, re.MULTILINE), name
    assert "fellow agents" in text and "not tools" in text


def test_the_estate_log_filter_takes_donna_for_her_old_key():
    from estate.tools import estate_log_tool
    src = Path(estate_log_tool.__file__).read_text()
    assert 'if agent_filter == "donna":' in src and '"donna" if a == "oracle"' in src
