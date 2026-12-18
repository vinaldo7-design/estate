"""DETERMINISTIC EVAL: a turn stops at its token or time budget and says what it has (decision 0016).

Checked between steps only, so a finished answer is never thrown away. The
reply keeps what was written, lists the tools that ran with the start of
their results, and says what is left. A workshop turn gets no budget. The
plan route's stopped reply is rewritten so it does not claim the owner
pressed Stop. Fake clock, fake model.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from estate.runtime import budget, stop
from estate.tools.registry import Tool
from evals.helpers import make_alfred, response, text_block, tool_block


def _llm(n_in, n_out, stop_reason="tool_use", **kw):
    return {"usage": {"in": n_in, "out": n_out}, "stop_reason": stop_reason, **kw}


def test_tokens_trip_only_between_steps():
    b = budget.TurnBudget(max_tokens=1000, max_seconds=0)
    b.observe("llm", _llm(900, 200, "end_turn"))
    assert b.tripped == ""          # the call that ends the turn is never cut off
    b.observe("llm", _llm(0, 0))
    assert "token budget (1,100 of 1,000 tokens)" == b.tripped
    with pytest.raises(budget.Spent):
        b.check()


def test_a_long_healthy_turn_is_not_cut_off_by_its_resent_prompt():
    """30 steps each resending a 30,000-token prompt: 900,000 if input were
    added up, but the turn's real size is the prompt plus its outputs."""
    b = budget.TurnBudget(max_tokens=600_000, max_seconds=0)
    for _ in range(30):
        b.observe("llm", _llm(30_000, 500))
    assert b.tokens == 45_000 and b.tripped == ""


def test_side_calls_do_not_count():
    b = budget.TurnBudget(max_tokens=100, max_seconds=0)
    b.observe("llm", _llm(500, 500, kind="gate"))
    b.observe("tool", {"tool": "x", "output": "y"})
    assert (b.tokens, b.tripped) == (0, "")


def test_time_trips_at_the_next_step_and_due_polls_it():
    now = [0.0]
    b = budget.TurnBudget(max_tokens=0, max_seconds=60, clock=lambda: now[0])
    assert not b.due()
    now[0] = 61.0
    assert b.due() and b.tripped.startswith("time budget (61 of 60 seconds)")


def test_zero_switches_a_budget_off(monkeypatch):
    monkeypatch.setenv(budget.TOKENS_ENV, "0")
    monkeypatch.setenv(budget.SECONDS_ENV, "0")
    b = budget.TurnBudget()
    b.observe("llm", _llm(10**9, 0))
    assert b.tripped == "" and not b.due()


def test_a_workshop_turn_gets_no_budget():
    assert budget.for_turn(workshop=True) is None
    assert budget.for_turn(workshop=False) is not None


def test_the_plan_routes_stopped_reply_is_rewritten():
    b = budget.TurnBudget(max_tokens=1, max_seconds=0)
    b.observe("tool", {"tool": "list_events", "output": "dentist 15:00"})
    b.observe("llm", _llm(5, 5))
    text = b.from_stopped(stop.reply("Checking your week."))
    assert stop.NOTE not in text and text.startswith("Checking your week.")
    assert "- list_events: dentist 15:00" in text and "Left:" in text


class Script:
    def __init__(self, items):
        self.items = list(items)
        self.messages = SimpleNamespace(create=lambda **kw: self.items.pop(0))


def _big(blocks, stop_reason="tool_use"):
    r = response(blocks, stop_reason)
    r.usage = SimpleNamespace(input_tokens=800, output_tokens=300)
    return r


def test_a_whole_turn_over_its_token_budget_replies_instead_of_failing(tmp_path, monkeypatch):
    monkeypatch.setenv(budget.TOKENS_ENV, "1300")
    client = Script([response([text_block('{"retrieve": false}')]),
                     _big([tool_block("ping", {"n": 1}, "t1")]),
                     _big([tool_block("ping", {"n": 2}, "t2")]),
                     response([text_block("never reached")])])
    app = make_alfred(tmp_path / "home", client=client, model="my-model")
    app.tools.register(Tool("ping", "Ping.", {"type": "object"}, lambda **a: f"pong {a['n']}"))
    result = app.respond("ping the server twice and tell me what it says")

    # input counted once at its largest (800), output each step (300 + 300)
    assert "token budget (1,400 of 1,300 tokens)" in result.reply
    assert "- ping: pong 1" in result.reply and "Left:" in result.reply
    assert len(client.items) == 1      # the call after the budget was never made
    assert result.budget.startswith("token budget")
    meta = json.loads(app.memory.conn.execute(
        "SELECT meta FROM chat_log WHERE role='assistant'").fetchone()[0])
    assert meta["budget"].startswith("token budget") and meta["stopped"] is False


def test_a_turn_under_budget_is_unchanged(tmp_path):
    client = Script([response([text_block('{"retrieve": false}')]),
                     response([text_block("Hello.")])])
    # not "hi": a greeting skips the gate's call by rule (decision 0019)
    result = make_alfred(tmp_path / "home", client=client, model="m").respond("what can you do?")
    assert result.reply == "Hello." and not getattr(result, "budget", "")
