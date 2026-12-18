"""DETERMINISTIC EVAL -- each Alfred turn's route is on its turn_end line (decision 0218).

The model router may swap the model during a turn, so the route (plan or api)
and the model that served the turn are written when it ends, on turn_end. The
configured model on turn_start keeps its meaning.
"""

from __future__ import annotations

import json

from estate.config import Settings
from estate.loop import plan_route
from estate.ops.tracing import Tracer
from evals.helpers import make_alfred, response, text_block

SKIP = '{"retrieve": false, "query": "", "reason": "small talk"}'


def _lines(home) -> list[dict]:
    out = []
    for path in sorted((home / "traces").glob("*.jsonl")):
        out += [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return out


def test_end_turn_writes_what_served_the_turn(tmp_path):
    settings = Settings(home=tmp_path, provider="anthropic", model="claude-sonnet-5")
    settings.ensure_home()
    tracer = Tracer(settings)
    with tracer.turn("hello"):
        pass
    tracer.end_turn("hi", 1, {"route": "api", "served_model": "claude-sonnet-5"})
    (end,) = [e for e in _lines(tmp_path) if e["type"] == "turn_end"]
    assert end["route"] == "api" and end["served_model"] == "claude-sonnet-5"


def test_end_turn_without_a_route_still_writes_its_line(tmp_path):
    settings = Settings(home=tmp_path, provider="anthropic", model="claude-sonnet-5")
    settings.ensure_home()
    tracer = Tracer(settings)
    with tracer.turn("hello"):
        pass
    tracer.end_turn("hi", 1)
    (end,) = [e for e in _lines(tmp_path) if e["type"] == "turn_end"]
    assert "route" not in end and end["reply"] == "hi"


def test_an_alfred_turn_records_its_route_and_model(tmp_path):
    from evals.manifest_turn import RecordingClient
    client = RecordingClient([response([text_block(SKIP)]), response([text_block("Hello.")])])
    app = make_alfred(tmp_path, client=client)
    app.respond("hello there")
    (end,) = [e for e in _lines(tmp_path) if e["type"] == "turn_end"]
    assert end["route"] == plan_route.route_of(app.settings.provider)
    assert end["route"] in ("plan", "api")
    assert end["served_model"] == app.settings.model
