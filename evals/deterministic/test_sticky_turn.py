"""DETERMINISTIC EVAL: a turn keeps one model for every step (decision 0016).

The router is asked once per turn, before the first model call, and every
loop call of that turn, before and after its tools, goes to the model it
picked. Routing mid-turn would break the prompt cache on every step. A fake
model, routing on.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from estate.runtime import model_router as mr
from evals.helpers import make_alfred, response, text_block, tool_block

ASK = "what's on my calendar tomorrow afternoon please"   # a standard ask


class Recording:
    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        return self.script.pop(0) if self.script else response([text_block("ok")])


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv(mr.MODE_ENV, "on")
    monkeypatch.delenv(mr.MANUAL_ENV, raising=False)


def test_the_router_is_asked_once_and_every_step_uses_its_pick(tmp_path, on, monkeypatch):
    asked = []
    real = mr.decide
    monkeypatch.setattr(mr, "decide", lambda *a, **kw: asked.append(1) or real(*a, **kw))
    client = Recording([
        response([text_block('{"retrieve": false}')]),
        response([tool_block("list_events", {}, "t1")], stop_reason="tool_use"),
        response([tool_block("list_events", {"start": "2026-12-09"}, "t2")], stop_reason="tool_use"),
        response([text_block("Nothing tomorrow afternoon.")]),
    ])
    app = make_alfred(tmp_path / "home", client=client, model="my-model")
    result = app.respond(ASK)

    assert len(asked) == 1
    loop_models = [c["model"] for c in client.calls if "tools" in c]
    assert len(loop_models) == 3
    assert set(loop_models) == {mr.TABLE["standard"]}
    assert result.receipt["routing"]["used"] == mr.TABLE["standard"]
    assert app.settings.model == "my-model"   # put back once the turn ends


def test_two_turns_ask_twice(tmp_path, on, monkeypatch):
    asked = []
    real = mr.decide
    monkeypatch.setattr(mr, "decide", lambda *a, **kw: asked.append(1) or real(*a, **kw))
    client = Recording([])
    app = make_alfred(tmp_path / "home", client=client, model="my-model")
    app.respond("hi")
    app.respond(ASK)
    assert len(asked) == 2
