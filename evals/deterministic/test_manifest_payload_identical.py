"""DETERMINISTIC EVAL -- instrumentation never changes a request (dashboard v2).

The ground rule of the context ledger: the loop sends exactly the same
requests to the model with the recorder on as with it off. This runs one
scripted turn twice (tool calls, a long result that gets trimmed, the forced
final answer, the gate call before and the consolidation call after) and
compares every request the fake client was sent.
"""

from __future__ import annotations

import datetime
import json
from types import SimpleNamespace

import pytest

from estate.ops import blobs
from evals.manifest_turn import tool_turn


def _plain(value):
    if isinstance(value, SimpleNamespace):
        return {"<object>": _plain(vars(value))}
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(item) for item in value]
    return value


def _requests(turn) -> list[str]:
    """Each request as text, with the temp home's path taken out."""
    return [json.dumps(_plain(call), sort_keys=True, default=str)
            .replace(str(turn.home), "<home>") for call in turn.client.calls]


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    """The system prompt carries the time to the minute, so both runs see
    the same one."""
    class Fixed(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 10, 9, 30, tzinfo=tz)

    monkeypatch.setattr(datetime, "datetime", Fixed)


def test_requests_are_identical_with_the_recorder_on_and_off(tmp_path):
    on = tool_turn(tmp_path / "on", context_manifest=True)
    off = tool_turn(tmp_path / "off", context_manifest=False)
    assert len(on.manifests) == 6 and off.manifests == []     # it really was on, and off
    assert len(on.client.calls) == len(off.client.calls) == 6
    for sent_on, sent_off in zip(_requests(on), _requests(off), strict=True):
        assert sent_on == sent_off
    # and the turn's own results are the same
    assert on.result.reply == off.result.reply == "final answer"
    assert on.result.iterations == off.result.iterations


def test_the_compared_turn_has_a_trim_and_a_forced_final_answer(tmp_path):
    """The comparison above means something only if the scripted turn takes
    the paths the recorder watches."""
    turn = tool_turn(tmp_path, context_manifest=False)
    loop_calls = turn.client.calls[1:5]
    assert [bool(call.get("tools")) for call in loop_calls] == [True] * 4
    assert loop_calls[3]["tool_choice"] == {"type": "none"}
    first_result = loop_calls[2]["messages"][2]["content"][0]["content"]
    assert len(first_result) < 5000                     # trim.shrink_seen cut it
    assert len(loop_calls[1]["messages"][2]["content"][0]["content"]) == 5000


def test_a_recorder_fault_cannot_fail_or_change_a_turn(tmp_path, monkeypatch):
    clean = tool_turn(tmp_path / "clean", context_manifest=False)

    def broken(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(blobs, "put", broken)
    faulty = tool_turn(tmp_path / "faulty", context_manifest=True)
    assert faulty.result.reply == "final answer"
    assert _requests(faulty) == _requests(clean)
