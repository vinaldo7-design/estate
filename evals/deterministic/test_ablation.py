"""DETERMINISTIC EVAL -- ablation (dashboard v2, outcome 7).

Ablation reruns one recorded call with one block left out. It is the only
dashboard feature that spends tokens, so: the first request returns an
estimate and calls nothing, and only `confirm: true` makes the one call.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

from estate.ops import ablation, ledger
from evals.helpers import response, text_block, tool_block
from evals.manifest_turn import RecordingClient, memory_turn, tool_turn


def _no_client(settings):
    raise AssertionError("an estimate must not build a client")


def _index(call: dict, **want) -> int:
    return next(i for i, b in enumerate(call["blocks"])
                if all(b.get(k) == v for k, v in want.items()))


def _payload(turn, call: dict, index: int, **extra) -> dict:
    return {"turn_id": turn.turn_id, "call_index": call["call_index"], "block": index, **extra}


def test_the_first_request_is_an_estimate_and_calls_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(ablation, "get_client", _no_client)
    turn = memory_turn(tmp_path)
    call = turn.loop[0]
    index = _index(call, type="skill")
    out = ablation.ablate(turn.app.settings, _payload(turn, call, index))
    assert out["ran"] is False and out["removable"] is True
    assert [r["index"] for r in out["removed"]] == [index]
    assert out["removed"][0]["type"] == "skill"
    estimate = out["estimate"]
    assert estimate["removed_tokens"] == call["blocks"][index]["tokens"]
    assert estimate["input_tokens"] == call["input_total"] - estimate["removed_tokens"]
    assert estimate["usd"] >= 0
    assert len(turn.client.calls) == 2                     # the turn's own gate and loop call
    assert not (turn.home / "traces" / "ablations").exists()


def test_anything_but_true_is_not_a_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(ablation, "get_client", _no_client)
    turn = memory_turn(tmp_path)
    call = turn.loop[0]
    for confirm in ("true", 1, "yes", None, False):
        out = ablation.ablate(turn.app.settings,
                              _payload(turn, call, _index(call, type="soul"), confirm=confirm))
        assert out["ran"] is False


def test_the_current_message_cannot_be_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(ablation, "get_client", _no_client)
    turn = memory_turn(tmp_path)
    call = turn.loop[0]
    out = ablation.ablate(turn.app.settings,
                          _payload(turn, call, _index(call, rule="user.current"), confirm=True))
    assert out["removable"] is False and out["ran"] is False and out["reason"]


def test_tool_schemas_stay_while_the_messages_hold_tool_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(ablation, "get_client", _no_client)
    turn = tool_turn(tmp_path)
    first, third = turn.loop[0], turn.loop[2]
    assert ablation.ablate(turn.app.settings,
                           _payload(turn, first, _index(first, type="tools")))["removable"] is True
    out = ablation.ablate(turn.app.settings, _payload(turn, third, _index(third, type="tools")))
    assert out["removable"] is False and "tool" in out["reason"]


def test_a_tool_result_leaves_with_its_tool_call(tmp_path, monkeypatch):
    monkeypatch.setattr(ablation, "get_client", _no_client)
    turn = tool_turn(tmp_path)
    call = turn.loop[2]
    result = _index(call, type="tool_result")
    out = ablation.ablate(turn.app.settings, _payload(turn, call, result))
    removed = {r["type"] for r in out["removed"]}
    assert removed == {"tool_use", "tool_result"} and len(out["removed"]) == 2
    refs = {call["blocks"][r["index"]]["ref"] for r in out["removed"]}
    assert len(refs) == 1                                  # the same tool call id


def test_a_confirmed_run_makes_one_call_without_the_block(tmp_path, monkeypatch):
    turn = memory_turn(tmp_path)
    rerun = RecordingClient([response([text_block("Brush the mane first.")])], usage=(700, 9))
    monkeypatch.setattr(ablation, "get_client", lambda settings: rerun)
    call = turn.loop[0]
    index = _index(call, type="skill")
    out = ablation.ablate(turn.app.settings, _payload(turn, call, index, confirm=True))

    assert out["ran"] is True and "error" not in out
    (sent,) = rerun.calls                                  # exactly one model call
    original = turn.client.calls[1]
    assert "Brush the zebra every morning" in original["system"]
    assert "Brush the zebra every morning" not in sent["system"]
    assert sent["messages"] == original["messages"]
    assert sent["model"] == original["model"]
    assert out["original"] == "Brush the hooves first."
    assert out["ablated"] == "Brush the mane first." and out["same"] is False
    assert {"delete", "insert"} <= {piece["op"] for piece in out["diff"]}
    assert out["usage"] == {"input_tokens": 700, "output_tokens": 9}
    assert len(turn.client.calls) == 2                     # the turn's client was not used

    spend = [json.loads(line) for line in (turn.home / "usage.jsonl").read_text().splitlines()]
    (row,) = [r for r in spend if r["kind"] == "ablation"]
    assert row["in"] == 700 and row["out"] == 9 and row["turn_id"] == turn.turn_id
    (kept,) = ledger.turn_context(turn.home, turn.turn_id)["ablations"]
    assert kept["block"] == index and kept["ablated"] == "Brush the mane first."


def test_a_run_reports_a_tool_call_and_never_executes_it(tmp_path, monkeypatch):
    turn = tool_turn(tmp_path)
    rerun = RecordingClient([response([tool_block("big", {"n": 1}, "tu_z")], "tool_use")])
    monkeypatch.setattr(ablation, "get_client", lambda settings: rerun)
    call = turn.loop[0]
    out = ablation.ablate(turn.app.settings,
                          _payload(turn, call, _index(call, type="soul"), confirm=True))
    assert out["ran"] is True and len(rerun.calls) == 1
    assert out["tool_calls"] == 1 and "[tool call] big" in out["ablated"]
    assert out["stop_reason"] == "tool_use"


def test_a_call_recorded_on_another_provider_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(ablation, "get_client", _no_client)
    turn = memory_turn(tmp_path)
    call = turn.loop[0]
    other = dataclasses.replace(turn.app.settings, provider="openai")
    out = ablation.ablate(other, _payload(turn, call, _index(call, type="soul"), confirm=True))
    assert out["ran"] is False and "anthropic" in out["error"] and "openai" in out["error"]


def test_a_missing_body_is_an_error_and_no_call(tmp_path, monkeypatch):
    turn = memory_turn(tmp_path)
    rerun = RecordingClient([response([text_block("unused")])])
    monkeypatch.setattr(ablation, "get_client", lambda settings: rerun)
    call = turn.loop[0]
    soul = _index(call, type="soul")
    (turn.home / "traces" / "blobs" / call["blocks"][soul]["block_id"]).unlink()
    out = ablation.ablate(turn.app.settings,
                          _payload(turn, call, _index(call, type="skill"), confirm=True))
    assert out["ran"] is False and out["error"] and rerun.calls == []


@pytest.mark.parametrize("payload", [
    None, {}, {"turn_id": "t_nope", "call_index": 1, "block": 0},
    {"call_index": 99, "block": 0}, {"call_index": 2, "block": 999},
    {"call_index": 2, "block": "soul"}, {"call_index": 2, "block": -1},
])
def test_a_bad_request_is_an_error_not_a_crash(tmp_path, monkeypatch, payload):
    monkeypatch.setattr(ablation, "get_client", _no_client)
    turn = memory_turn(tmp_path)
    if isinstance(payload, dict) and "call_index" in payload and "turn_id" not in payload:
        payload = {"turn_id": turn.turn_id, **payload}
    out = ablation.ablate(turn.app.settings, payload)
    assert out.get("error") and not out.get("ran")


def test_the_word_diff_marks_what_changed():
    assert ablation.word_diff("same words", "same words") == [{"op": "equal", "text": "same words"}]
    diff = ablation.word_diff("brush the hooves first", "brush the mane first")
    assert "".join(p["text"] for p in diff if p["op"] != "insert") == "brush the hooves first"
    assert "".join(p["text"] for p in diff if p["op"] != "delete") == "brush the mane first"
    assert [p["text"].strip() for p in diff if p["op"] == "delete"] == ["hooves"]
    assert [p["text"].strip() for p in diff if p["op"] == "insert"] == ["mane"]
    assert ablation.word_diff("", "") == []
