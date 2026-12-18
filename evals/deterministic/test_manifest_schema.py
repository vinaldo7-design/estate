"""DETERMINISTIC EVAL -- the context_manifest event (dashboard v2, outcome 1).

One manifest is written per model call. It lists every block of the request
with its type, the rule (a code path) that put it there, and its tokens. The
text is never in the event: it is in the blob store under the block's id.
"""

from __future__ import annotations

from estate.ops import blobs, manifest
from evals.manifest_turn import LONG_RESULT, events_of, memory_turn, tool_turn

EVENT_FIELDS = {
    "type": str, "ts": str, "turn_id": str, "provider": str, "call_index": int, "kind": str,
    "model": str, "params": dict, "has_system": bool, "message_shapes": list, "blocks": list,
    "outputs": list, "usage": dict, "input_total": int, "tokens_est_total": int,
    "scale": (int, float), "residual": int, "scaled": bool,
}
BLOCK_FIELDS = {"block_id": str, "type": str, "slot": str, "rule": str, "rule_detail": dict,
                "enc": str, "chars": int, "tokens_est": int, "tokens": int,
                "in_cached_prefix": bool}


def test_every_call_of_a_turn_gets_one_manifest_in_order(tmp_path):
    turn = tool_turn(tmp_path)
    assert turn.result.reply == "final answer"
    assert [(m["call_index"], m["kind"]) for m in turn.manifests] == [
        (1, "gate"), (2, "loop"), (3, "loop"), (4, "loop"), (5, "final"), (6, "consolidation")]
    assert len(turn.manifests) == len(turn.client.calls)
    assert {m["turn_id"] for m in turn.manifests} == {turn.turn_id}
    assert [m["iteration"] for m in turn.loop] == [1, 2, 3, 4]


def test_event_and_block_fields_have_their_types(tmp_path):
    for call in tool_turn(tmp_path).manifests:
        assert call["type"] == manifest.EVENT and call["kind"] in manifest.CALL_KINDS
        for name, kind in EVENT_FIELDS.items():
            assert isinstance(call[name], kind), (call["kind"], name)
        assert call["blocks"]
        for block in call["blocks"]:
            for name, kind in BLOCK_FIELDS.items():
                assert isinstance(block[name], kind), (call["kind"], block["rule"], name)
            assert block["type"] in manifest.BLOCK_TYPES
            assert block["slot"] in ("tools", "system", "messages")
            assert block["in_cached_prefix"] is False   # nothing sends cache_control
        for out in call["outputs"]:
            assert out["type"] in manifest.OUTPUT_TYPES
            assert isinstance(out["block_id"], str) and isinstance(out["chars"], int)


def test_no_text_is_in_the_event_and_every_block_is_in_the_blob_store(tmp_path):
    turn = tool_turn(tmp_path)
    for call in turn.manifests:
        for block in call["blocks"] + call["outputs"]:
            assert "text" not in block and "content" not in block
            body = blobs.get(turn.home, block["block_id"])
            assert body is not None and len(body) == block["chars"]
    assert LONG_RESULT not in (turn.home / "traces" / "manifests").glob("*.jsonl").__next__().read_text()


def test_each_block_names_the_code_that_put_it_there(tmp_path):
    turn = tool_turn(tmp_path)
    first = [(b["type"], b["rule"]) for b in turn.loop[0]["blocks"]]
    # decision 0018: the clock is last, so the stable parts lead
    assert first == [("tools", "tools.registered"), ("soul", "soul.always"),
                     ("system_other", "system.estate"),   # the Estate note, 2026-12-10
                     ("system_other", "system.self_description"),   # decision 0212
                     ("system_other", "system.model_line"), ("system_other", "system.lookup_rule"),
                     ("system_other", "system.clock"), ("user", "user.current")]
    assert [(b["type"], b["rule"]) for b in turn.loop[1]["blocks"]][8:] == [
        ("tool_use", "loop.assistant"), ("tool_result", "loop.tool_result")]
    assert ("system_other", "loop.limit_note") in [
        (b["type"], b["rule"]) for b in turn.loop[3]["blocks"]]
    for call in turn.manifests:
        assert not [b for b in call["blocks"] if b["rule"] == "unattributed"], call["kind"]
    assert {b["rule"] for m in turn.manifests if m["kind"] in ("gate", "consolidation")
            for b in m["blocks"]} == {"side.prompt"}


def test_a_trimmed_result_names_the_rule_and_both_sizes(tmp_path):
    turn = tool_turn(tmp_path)
    # the first result is whole on the call after it and cut from the next one on
    whole = [b for b in turn.loop[1]["blocks"] if b["type"] == "tool_result"]
    assert [b["rule"] for b in whole] == ["loop.tool_result"] and whole[0]["chars"] == 5000
    cut = [b for b in turn.loop[2]["blocks"] if b["rule"] == "trim.shrink_seen"]
    assert len(cut) == 1 and cut[0]["ref"] == "tu_a"
    detail = cut[0]["rule_detail"]
    assert detail["before_chars"] == 5000 and detail["after_chars"] == cut[0]["chars"] < 5000
    assert detail["original_block_id"] == whole[0]["block_id"]
    assert blobs.get(turn.home, detail["original_block_id"]) == LONG_RESULT


def test_outputs_list_the_text_and_the_tool_calls(tmp_path):
    turn = tool_turn(tmp_path)
    call = turn.loop[0]
    assert [(o["type"], o["name"], o["tool_use_id"]) for o in call["outputs"]] == [
        ("tool_use", "big", "tu_a")]
    assert call["stop_reason"] == "tool_use"
    final = turn.loop[3]
    assert [o["type"] for o in final["outputs"]] == ["text"]
    assert blobs.get(turn.home, final["outputs"][0]["block_id"]) == "final answer"


def test_a_skill_and_a_fact_carry_why_they_entered(tmp_path):
    turn = memory_turn(tmp_path)
    blocks = turn.loop[0]["blocks"]
    skill = next(b for b in blocks if b["type"] == "skill")
    assert skill["rule"] == "skill.match" and skill["ref"] == "zebra-care"
    assert skill["rule_detail"]["terms"] == ["grooming", "routine", "zebra"]
    assert skill["rule_detail"]["score"] == 3 and skill["rule_detail"]["threshold"] == 2
    assert skill["source"].endswith("skills/zebra-care/SKILL.md")
    fact = next(b for b in blocks if b["type"] == "fact")
    assert fact["rule"] == "gate.retrieve"
    assert fact["rule_detail"]["query"] == "zebra"
    assert fact["rule_detail"]["gate_reason"] == "asks about something stored"
    assert fact["rule_detail"]["rank"] == 1
    assert "Stripe the zebra" in blobs.get(turn.home, fact["block_id"])
    assert not [b for b in blocks if b["rule"] == "unattributed"]


def test_the_live_stream_gets_each_manifest_too(tmp_path):
    turn = tool_turn(tmp_path)
    live = events_of(turn, manifest.EVENT)
    assert [e["call_index"] for e in live] == [1, 2, 3, 4, 5, 6]


def test_the_off_switch_writes_nothing(tmp_path):
    turn = tool_turn(tmp_path, context_manifest=False)
    assert turn.result.reply == "final answer"
    assert turn.manifests == [] and not events_of(turn, manifest.EVENT)
    assert not (turn.home / "traces" / "blobs").exists()
