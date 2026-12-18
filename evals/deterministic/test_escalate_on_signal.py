"""DETERMINISTIC EVAL: a signal from the last turn moves the next one up a size (decision 0016).

The signals: the last turn hit the loop guard, had two tool errors, hit its
step limit, got a thumbs down, or the new message says the last answer was
wrong. The next turn goes one size up from the last turn's size (never twice
in a row), and the ledger row keeps the signal. In shadow mode the pick is
only recorded: the owner's model still answers. No model calls but a fake.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from estate.ops import corpus
from estate.runtime import model_router as mr
from estate.tools.registry import Tool
from evals.helpers import make_alfred, response, text_block, tool_block

EVERYDAY = "can you remind me who I met in London last week"   # standard


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(mr.MODE_ENV, raising=False)
    monkeypatch.delenv(mr.MANUAL_ENV, raising=False)


def _last(home, **row):
    (home / mr.LEDGER).write_text(json.dumps({"size": "standard", "escalated": False,
                                              "turn_id": "t1", **row}) + "\n")


def _decide(home, message=EVERYDAY):
    return mr.decide(message, home=home, provider="claude-plan")


def test_a_loop_guard_hit_moves_the_next_turn_up(tmp_path):
    _last(tmp_path, loop_guard=1)
    d = _decide(tmp_path)
    assert (d.size, d.escalated) == ("deep", True)
    assert "loop guard" in d.signal and "loop guard" in d.reason


def test_a_thumbs_down_moves_the_next_turn_up(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "thumbs", lambda home: {"t1": "down"})
    _last(tmp_path)
    d = _decide(tmp_path)
    assert d.escalated and "thumbs down" in d.signal
    monkeypatch.setattr(corpus, "thumbs", lambda home: {"t1": "up"})
    assert not _decide(tmp_path).escalated


@pytest.mark.parametrize("message", ["you're wrong about that meeting",
                                     "that's incorrect, it was Tuesday", "wrong answer"])
def test_saying_it_is_wrong_moves_the_next_turn_up(tmp_path, message):
    _last(tmp_path)
    d = _decide(tmp_path, message)
    assert d.escalated and d.signal


def test_two_tool_errors_still_do(tmp_path):
    _last(tmp_path, tool_failures=2)
    assert "2 tools failed" in _decide(tmp_path).signal


def test_no_signal_records_none(tmp_path):
    _last(tmp_path)
    d = _decide(tmp_path)
    assert (d.escalated, d.signal) == (False, "")


def test_an_unreadable_thumbs_record_is_no_signal(tmp_path, monkeypatch):
    def broken(home):
        raise OSError("disk")
    monkeypatch.setattr(corpus, "thumbs", broken)
    _last(tmp_path)
    assert not _decide(tmp_path).escalated


class Script:
    def __init__(self, items):
        self.items = list(items)
        self.messages = SimpleNamespace(create=lambda **kw: (self.items.pop(0) if self.items
                                                             else response([text_block("ok")])))


def test_a_turn_that_hits_the_loop_guard_escalates_the_next_in_shadow_only_on_paper(tmp_path):
    ping = [response([tool_block("ping", {"x": 1}, f"t{i}")], stop_reason="tool_use")
            for i in range(3)]
    app = make_alfred(tmp_path / "home", model="my-model", client=Script(
        [response([text_block('{"retrieve": false}')]), *ping, response([text_block("Done.")]),
         response([text_block('{"retrieve": false}')]), response([text_block("Again.")])]))
    app.tools.register(Tool("ping", "Ping.", {"type": "object"}, lambda **a: "pong"))
    app.respond(EVERYDAY)
    second = app.respond(EVERYDAY)

    rows = [json.loads(x) for x in (tmp_path / "home" / mr.LEDGER).read_text().splitlines()]
    assert rows[0]["loop_guard"] == 1
    assert rows[1]["escalated"] is True and "loop guard" in rows[1]["signal"]
    assert rows[1]["size"] == "deep" and rows[1]["mode"] == "shadow"
    # shadow: the pick is recorded, the owner's model answered
    assert second.receipt["model"]["id"] == "my-model"
