"""DETERMINISTIC EVAL: golden trajectories replay the same way (decision 0012).

Each file in evals/deterministic/golden/ is a turn's tool calls, kept by
`estate golden save <turn_id>` (estate/ops/golden.py). The replay gives the
harness a scripted model that asks for exactly those calls, one per step, and
checks the harness makes the same calls, in the same order, with the same
outcome under the same guards (ran, queued by the approval queue, or refused
by the loop guard or the secrets guard), and ends with a reply of the same
shape. It grades the harness, not a model.

The shipped fixture is synthetic: a calendar read, then the same write five
times, so the approval queue holds four and the loop guard refuses the fifth.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from estate.ops import golden
from evals.helpers import (
    ScriptedClient,
    calendar_rows,
    make_alfred,
    response,
    text_block,
    tool_block,
)

GOLDEN = Path(__file__).resolve().parent / "golden"
FIXTURES = sorted(GOLDEN.glob("*.json"))
GATE = '{"retrieve": false, "query": "", "reason": "replay"}'


def _replay(home: Path, fixture: dict):
    final = "Here it is.\n\n" + golden.REPORT_MARK if fixture["reply"]["report"] else "Here it is."
    script = [response([text_block(GATE)])]
    script += [response([tool_block(c["tool"], c["args"], f"tu_{i}")], "tool_use")
               for i, c in enumerate(fixture["calls"], 1)]
    script.append(response([text_block(final)]))
    app = make_alfred(home, client=ScriptedClient(script), approvals=fixture["approvals"])
    return app.respond(fixture["message"])


def test_a_fixture_ships():
    assert FIXTURES, "evals/deterministic/golden/ must hold at least one fixture"


@pytest.mark.parametrize("path", FIXTURES, ids=[p.stem for p in FIXTURES])
def test_the_harness_makes_the_same_calls_in_the_same_order_under_the_same_guards(path, tmp_path):
    fixture = json.loads(path.read_text(encoding="utf-8"))
    result = _replay(tmp_path / "home", fixture)
    made = [{"tool": c["tool"], "args": c["args"], "outcome": golden.outcome_of(c["output"])}
            for c in result.tool_calls]
    assert made == fixture["calls"]
    assert golden.reply_shape(result.reply) == fixture["reply"]


def test_a_saved_turn_replays_to_the_same_trajectory(tmp_path):
    """Round trip: a scripted turn writes its trace, save() keeps it, and the
    replay of the kept fixture matches it."""
    home = tmp_path / "home"
    script = [response([text_block(GATE)]),
              response([tool_block("list_events", {}, "tu_1")], "tool_use"),
              response([tool_block("create_event", {"title": "Swim", "start": "2026-03-07T08:00"}, "tu_2")],
                       "tool_use"),
              response([text_block("Booked.")])]
    make_alfred(home, client=ScriptedClient(script), approvals=False).respond("Book a swim on Saturday at 8")
    turn_id = json.loads((next((home / "traces").glob("*.jsonl"))).read_text().splitlines()[0])["turn_id"]
    path = golden.save(home, turn_id, tmp_path / "golden", approvals=False, owner=())
    fixture = json.loads(path.read_text())
    assert [(c["tool"], c["outcome"]) for c in fixture["calls"]] == [("list_events", "ran"), ("create_event", "ran")]
    assert fixture["approvals"] is False
    result = _replay(tmp_path / "again", fixture)
    assert [golden.outcome_of(c["output"]) for c in result.tool_calls] == ["ran", "ran"]
    assert [r["title"] for r in calendar_rows(tmp_path / "again")] == ["Swim"]


def test_a_turn_with_something_personal_or_no_tools_is_not_saved(tmp_path):
    home = tmp_path / "home"
    script = [response([text_block(GATE)]),
              response([tool_block("send_message", {"to": "pat@example.com", "body": "hi"}, "tu_1")], "tool_use"),
              response([text_block("Drafted.")])]
    make_alfred(home, client=ScriptedClient(script)).respond("Message pat")
    turn_id = json.loads((next((home / "traces").glob("*.jsonl"))).read_text().splitlines()[0])["turn_id"]
    with pytest.raises(golden.Refused, match="email address"):
        golden.save(home, turn_id, tmp_path / "golden", owner=())
    with pytest.raises(golden.Refused, match="No turn"):
        golden.save(home, "t_0000000000000000", tmp_path / "golden", owner=())
    assert not (tmp_path / "golden").exists()


@pytest.mark.parametrize("path", FIXTURES, ids=[p.stem for p in FIXTURES])
def test_every_fixture_calls_only_tools_a_replay_may_run(path):
    calls = json.loads(path.read_text(encoding="utf-8"))["calls"]
    assert {c["tool"] for c in calls} <= golden.REPLAYABLE


def test_a_turn_that_reached_the_network_or_a_bad_id_is_not_saved(tmp_path):
    turn = {"turn_id": "t_0123456789abcdef", "user_message": "news?", "reply": "Here.",
            "events": [{"type": "tool", "tool": "search_web", "args": {"query": "news"}, "output": "..."}]}
    with pytest.raises(golden.Refused, match="search_web"):
        golden.from_turn(turn, approvals=False)
    with pytest.raises(golden.Refused, match="not a turn id"):
        golden.save(tmp_path, "../../etc/x", tmp_path / "golden", owner=())


def test_outcomes_and_reply_shapes_are_read_plainly():
    assert golden.outcome_of("Refused by the loop guard: ...") == "refused"
    assert golden.outcome_of("Refused: the arguments to 'x' hold something shaped like a key") == "refused"
    assert golden.outcome_of("Queued for the owner's approval as request 2.") == "queued"
    assert golden.outcome_of("Created 'Swim'.") == "ran"
    assert golden.reply_shape("Done.\n\nWaiting for your approval: request 1") == {
        "report": False, "waiting_for_approval": True}
