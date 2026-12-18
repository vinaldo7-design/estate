"""Decision 0212: each agent's "What you can do" section comes from what it
really has, so a new tool shows up with no edit. Offline and 0/1."""
from __future__ import annotations

from estate.runtime import agents, peers, self_desc
from estate.tools.registry import Tool, ToolRegistry


def _registry(*names):
    reg = ToolRegistry()
    for name in names:
        reg.register(Tool(name, f"Does {name} things. And a second sentence.",
                          {"type": "object"}, lambda **a: ""))
    return reg


def test_alfred_lists_send_imessage_only_when_registered():
    with_it = self_desc.section("alfred", _registry("list_events", "send_imessage"))
    without = self_desc.section("alfred", _registry("list_events"))
    assert "send_imessage" in with_it and "send_imessage" not in without
    assert "list_events" in without and "butler" in without
    assert "second sentence" not in with_it          # first sentence only
    assert "tool_search" not in self_desc.section("alfred", _registry("tool_search", "x"))
    assert "do not undersell it" in with_it


def test_alfred_section_is_in_the_system_prompt(tmp_path):
    from evals.helpers import ScriptedClient, make_alfred

    (tmp_path / "home").mkdir()
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]))
    app.tools.register(Tool("send_imessage", "Send an iMessage.", {"type": "object"},
                            lambda **a: ""))
    system = app.session.build_system("who are you?", tools=app.tools)
    assert "## What you can do" in system and "send_imessage" in system
    assert any(p["rule"] == "system.self_description" for p in app.session.system_parts)
    assert "system.self_description" in __import__(
        "estate.runtime.session", fromlist=["x"]).STABLE_RULES


def test_fox_builds_and_maintains_all_three():
    text = self_desc.section(agents.FOX)
    for name in ("Alfred", "Donna", "Gordon"):
        assert name in text
    assert "build and maintain" in text


def test_fox_section_is_in_his_build_and_talk_prompts(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from estate.runtime import code_map, fox, self_card

    monkeypatch.setattr(fox.workshop_mode, "system_note", lambda root: "")
    monkeypatch.setattr(self_card, "note", lambda root, home: "")
    monkeypatch.setattr(code_map, "note", lambda *a, **k: "")
    assert "build and maintain" in fox.system_prompt(tmp_path, tmp_path)
    monkeypatch.setattr(fox, "history", lambda app: [])
    talk = fox.talk_prompt(SimpleNamespace(settings=SimpleNamespace(home=tmp_path)))
    assert "build and maintain" in talk and "## What you can do" in talk
    assert self_desc.section(agents.FOX).count("## What you can do") == 1


def test_donna_and_gordon_list_their_acts():
    assert len(peers.ACT_WORDS["oracle"]) == len(peers.ACTS["oracle"])   # one phrase per act
    for agent in (agents.ORACLE, agents.GORDON):
        text = self_desc.section(agent, acts=peers.ACT_WORDS[agent])
        assert all(a in text for a in peers.ACT_WORDS[agent])
    assert "researcher" in self_desc.section(agents.ORACLE)
    assert "inspector" in self_desc.section(agents.GORDON)


def test_peer_talk_prompt_carries_the_section(tmp_path):
    from types import SimpleNamespace
    from unittest.mock import patch

    app = SimpleNamespace(settings=SimpleNamespace(home=tmp_path))
    for agent in (agents.ORACLE, agents.GORDON):
        with patch.object(peers, "history", return_value=[]), \
             patch.dict(peers.DESK, {agent: lambda home: ""}):
            prompt = peers.talk_prompt(app, agent)
        assert "## What you can do" in prompt and peers.ACT_WORDS[agent][0] in prompt


def test_length_caps_hold_even_with_many_tools():
    reg = _registry(*[f"tool_number_{i}" for i in range(80)])
    for agent in (agents.ALFRED, agents.FOX):
        assert len(self_desc.section(agent, reg)) <= self_desc.CAP + 1
    for agent in (agents.ORACLE, agents.GORDON):
        assert len(self_desc.section(agent, acts=peers.ACT_WORDS[agent])) <= self_desc.CAP + 1
