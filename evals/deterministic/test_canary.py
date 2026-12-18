"""DETERMINISTIC EVAL: the canary replays the golden fixtures with writes stubbed (decision 0014).

`make canary` builds the current harness in a throwaway home, replays every
fixture's calls with a scripted model, and lists each call whose tool,
arguments or outcome changed. A write tool is a stub, so nothing is written.
"""

from __future__ import annotations

import json

from estate.ops import canary, golden
from evals.helpers import calendar_rows

SWIM = {"turn_id": "t_0123456789abcdef", "message": "Book a swim", "approvals": False,
        "calls": [{"tool": "list_events", "args": {}, "outcome": "ran"},
                  {"tool": "create_event", "args": {"title": "Swim", "start": "2026-03-07T08:00"},
                   "outcome": "ran"}],
        "reply": {"report": False, "waiting_for_approval": False}}


def test_the_shipped_fixtures_replay_with_nothing_changed():
    rows = canary.run()
    assert rows and all(r["changed"] == [] for r in rows)
    assert "0 changed" in canary.render(rows)


def test_writes_are_stubbed_and_count_as_ran(tmp_path):
    out = canary.replay(SWIM, tmp_path)
    assert out["changed"] == []
    assert [c["outcome"] for c in out["calls"]] == ["ran", "ran"]
    assert calendar_rows(tmp_path) == []          # the stub wrote no event


def test_a_call_whose_outcome_changed_is_listed(tmp_path):
    fixture = json.loads(json.dumps(SWIM))
    fixture["approvals"] = True                    # now the write is queued, not run
    fixture["calls"][1]["outcome"] = "ran"
    out = canary.replay(fixture, tmp_path)
    (change,) = [c for c in out["changed"] if c["call"]]
    assert change["call"] == 2 and change["was"]["outcome"] == "ran"
    assert change["now"]["outcome"] == "queued"


def test_a_tool_that_is_gone_is_named(tmp_path):
    fixture = {**SWIM, "calls": [{"tool": "no_such_tool", "args": {}, "outcome": "ran"}]}
    out = canary.replay(fixture, tmp_path)
    assert out["changed"][0]["note"] == "the tool is no longer registered"


def test_render_lists_each_change(tmp_path):
    rows = [{"fixture": "f", "calls": 2, "changed": [
        {"call": 2, "was": {"outcome": "ran"}, "now": {"outcome": "queued"}, "note": ""}]}]
    text = canary.render(rows)
    assert "f: 2 calls, 1 changed" in text and "call 2: was" in text and "1 changed." in text
    assert golden.GOLDEN_DIR.name == "golden"
