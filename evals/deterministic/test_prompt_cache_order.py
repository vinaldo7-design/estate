"""DETERMINISTIC EVAL -- the prompt's stable prefix is byte-identical (decision 0018).

Prompt caching reads a request from the start until the first byte that
changed. So the request goes tools, the stable system prompt, the skills,
the memory hits, the brain block and the clock, with the messages after.
Two turns a minute apart, with different messages, must send the same
tools and the same stable system text, byte for byte.
"""

from __future__ import annotations

import datetime

import pytest

from estate.runtime import session as session_mod
from evals.helpers import response, text_block
from evals.manifest_turn import memory_turn


@pytest.fixture(autouse=True)
def ticking_clock(monkeypatch):
    """Every reading of the clock is a minute later than the last."""
    tick = [0]

    class Ticking(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            tick[0] += 1
            return cls(2026, 11, 10, 9, tick[0] % 60, tzinfo=tz)

    monkeypatch.setattr(datetime, "datetime", Ticking)


def _two_turns(tmp_path):
    turn = memory_turn(tmp_path, script_tail=[
        response([text_block('{"retrieve": true, "query": "zebra", "reason": "stored"}')]),
        response([text_block("Stripes second.")])])
    first_parts = turn.app.session.system_parts
    turn.app.respond("and the zebra stripes routine?")
    loops = [call for call in turn.client.calls if call.get("tools")]
    return turn, first_parts, loops[0], loops[-1]


def test_tools_and_the_stable_system_prompt_are_byte_identical(tmp_path):
    turn, _, first, second = _two_turns(tmp_path)
    assert first["system"] != second["system"]          # the clock did move
    assert first["tools"] == second["tools"]
    stable = "\n".join(p["text"] for p in turn.app.session.system_parts
                       if p["rule"] in session_mod.STABLE_RULES)
    assert session_mod.LOOKUP_RULE in stable and "Your model:" in stable
    assert first["system"].startswith(stable) and second["system"].startswith(stable)


def test_volatile_parts_follow_the_stable_ones_and_the_clock_is_last(tmp_path):
    _, parts, first, _ = _two_turns(tmp_path)
    rules = [p["rule"] for p in parts]
    assert rules[-1] == "system.clock"
    assert rules.index("skill.match") < rules.index("gate.retrieve") < rules.index("system.clock")
    stable_count = sum(rule in session_mod.STABLE_RULES for rule in rules)
    assert all(rule in session_mod.STABLE_RULES for rule in rules[:stable_count])
    system = first["system"]
    assert system.index("Relevant skill") < system.index("Relevant memory") < system.index("Right now")


def test_the_brain_block_sits_before_the_clock(tmp_path):
    from estate.config import Settings

    session = session_mod.Session(Settings(home=tmp_path))
    built = session.build_system(
        "research acme", brain="\nWhat the company brain already knows:\n- acme, 2026-11-01",
        brain_detail={"pages": ["p1"]})
    assert built.index("company brain") < built.index("Right now it is")
    brain = [p for p in session.system_parts if p["rule"] == "brain.read_first"]
    assert brain and brain[0]["type"] == "brain" and brain[0]["detail"] == {"pages": ["p1"]}
