"""Scripted turns for the dashboard v2 evals (docs/observability-v2.md).

Two fixed turns, each played by a fake client that keeps a copy of every
request it is sent:

- `tool_turn`: the gate says skip, the loop calls a tool three times (each
  result is long enough to be trimmed on a later call), the step limit forces
  a final answer, then one consolidation runs.
- `memory_turn`: a stored fact and a skill both match the message, the gate
  says retrieve, and the loop answers at once.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

from estate.ops import ledger
from estate.tools.registry import Tool
from evals.helpers import ScriptedClient, make_alfred, response, text_block, tool_block

LONG_RESULT = "x" * 5000
TOOL_MESSAGE = "hello there, what should I eat"
MEMORY_MESSAGE = "what is the zebra grooming routine?"
SKILL = """---
name: zebra-care
description: Zebra grooming routine for hooves and stripes
---
Brush the zebra every morning, hooves first.
"""


class RecordingClient(ScriptedClient):
    """A scripted client that keeps a deep copy of each request, taken when
    the call is made: the loop goes on appending to the list it passed."""

    def __init__(self, script: list, usage: tuple[int, int] | None = (1000, 20)):
        super().__init__(script)
        self.calls: list[dict] = []
        self._usage = usage

    def _create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        reply = self._script.pop(0)
        if self._usage:
            reply.usage = SimpleNamespace(input_tokens=self._usage[0],
                                          output_tokens=self._usage[1])
        return reply


def _finish(app, client, message: str) -> SimpleNamespace:
    events: list[tuple[str, dict]] = []
    result = app.respond(message, observer=lambda kind, event: events.append((kind, event)))
    home = Path(app.settings.home)
    manifests = ledger.read_manifests(home)
    return SimpleNamespace(
        app=app, client=client, events=events, result=result, home=home, manifests=manifests,
        turn_id=manifests[0]["turn_id"] if manifests else None,
        loop=[m for m in manifests if m["kind"] in ("loop", "final")])


def events_of(turn: SimpleNamespace, kind: str) -> list[dict]:
    return [event for name, event in turn.events if name == kind]


def tool_turn(home: Path, usage: tuple[int, int] | None = (1000, 20),
              **settings) -> SimpleNamespace:
    settings.setdefault("max_iterations", 3)
    settings.setdefault("consolidate_every", 1)
    client = RecordingClient([
        response([text_block('{"retrieve": false, "query": "", "reason": "small talk"}')]),
        response([tool_block("big", {}, "tu_a")], "tool_use"),
        response([tool_block("big", {}, "tu_b")], "tool_use"),
        response([tool_block("big", {}, "tu_c")], "tool_use"),
        response([text_block("final answer")]),
        response([text_block(json.dumps({
            # decision 0087: the user's row says it, so the fact has a source turn
            "facts": [{"subject": "diet", "content": "Vinay asked what he should eat"}],
            "episode": "Talked about food."}))]),
    ], usage=usage)
    app = make_alfred(home, client=client, **settings)
    app.tools.register(Tool(name="big", description="Returns a long text.",
                            input_schema={"type": "object", "properties": {}},
                            fn=lambda **_: LONG_RESULT))
    return _finish(app, client, TOOL_MESSAGE)


def memory_turn(home: Path, script_tail: list | None = None, **settings) -> SimpleNamespace:
    skill = Path(home) / "skills" / "zebra-care" / "SKILL.md"
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text(SKILL, encoding="utf-8")
    client = RecordingClient([
        response([text_block('{"retrieve": true, "query": "zebra", '
                             '"reason": "asks about something stored"}')]),
        response([text_block("Brush the hooves first.")]),
        *(script_tail or []),
    ])
    app = make_alfred(home, client=client, **settings)
    app.memory.facts.add("pets", "Vinay adopted Stripe the zebra in 2021")
    return _finish(app, client, MEMORY_MESSAGE)
