"""DETERMINISTIC EVAL: on the Claude plan the retrieval gate asks no model (decision 0125).

The gate's model call took two seconds before a typed turn could start. On
the plan the local search now runs on his own words: a rule still skips a
greeting, only what matches goes in, and nothing is asked of a model.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from estate.config import Settings
from estate.db import connect
from estate.memory import Memory


class _Explodes:
    messages = SimpleNamespace(create=lambda **kw: pytest.fail("the local gate made a model call"))


def _memory(tmp_path, provider="claude-plan", client=None) -> Memory:
    settings = Settings(home=tmp_path, provider=provider, small_model="small")
    tmp_path.mkdir(parents=True, exist_ok=True)
    memory = Memory(connect(tmp_path), settings, client or _Explodes())
    memory.facts.add("Mum", "lives in Lyon and visits every March")
    return memory


def _events(memory, message):
    seen = []
    text = memory.gated_retrieve(message, notify=lambda kind, ev: seen.append((kind, ev)))
    return text, seen


def test_on_the_plan_a_question_is_searched_locally_with_no_model_call(tmp_path):
    memory = _memory(tmp_path)
    text, seen = _events(memory, "When is Mum visiting?")
    gate = next(ev for kind, ev in seen if kind == "gate")
    assert (gate["decision"], gate["by"], gate["query"]) == ("retrieve", "local", "When is Mum visiting?")
    assert "Lyon" in text
    assert not any(kind == "llm" for kind, _ in seen)


def test_a_question_that_matches_nothing_puts_nothing_in(tmp_path):
    memory = _memory(tmp_path)
    text, seen = _events(memory, "Explain quantum tunnelling briefly")
    assert text == ""
    injected = next(ev for kind, ev in seen if kind == "memory_injected")
    assert injected["facts"] == 0 and injected["episodes"] == 0


def test_a_greeting_is_still_skipped_by_rule_and_starting_early_starts_nothing(tmp_path):
    memory = _memory(tmp_path)
    text, seen = _events(memory, "Hello Alfred!")
    gate = next(ev for kind, ev in seen if kind == "gate")
    assert text == "" and (gate["decision"], gate["by"]) == ("skip", "rule")
    memory.start_gate("When is Mum visiting?")     # a call used to start a model call here
    assert memory._early_gate is None


def test_the_api_route_and_the_switch_keep_the_model_gate(tmp_path, monkeypatch):
    calls = []

    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text='{"retrieve": false, "reason": "general"}')],
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1), model="small",
                               stop_reason="end_turn")
    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    api = _memory(tmp_path / "api", provider="anthropic", client=client)
    assert api.local_gate() is False
    api.gated_retrieve("When is Mum visiting?")
    assert len(calls) == 1
    monkeypatch.setenv("ESTATE_GATE", "model")
    assert _memory(tmp_path / "plan", client=client).local_gate() is False
    monkeypatch.setenv("ESTATE_GATE", "local")
    assert api.local_gate() is True
