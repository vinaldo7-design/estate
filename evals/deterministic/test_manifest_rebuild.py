"""DETERMINISTIC EVAL -- a manifest and the blob store rebuild the request.

Ablation reruns a recorded call, so the manifest has to hold enough to put
the request back together exactly. This compares the rebuilt request of every
call of two scripted turns with what the fake client was sent.
"""

from __future__ import annotations

import pytest

from estate.ops import blobs, manifest
from evals.manifest_turn import memory_turn, tool_turn


def _sent(call: dict) -> dict:
    sent = manifest.normalise(call)
    return {k: v for k, v in sent.items() if k != "stream" and v is not None}


@pytest.mark.parametrize("scripted", [tool_turn, memory_turn])
def test_every_call_rebuilds_to_the_request_that_was_sent(tmp_path, scripted):
    turn = scripted(tmp_path)
    assert len(turn.manifests) == len(turn.client.calls) >= 2
    for call, sent in zip(turn.manifests, turn.client.calls, strict=True):
        assert manifest.rebuild(call, turn.home) == _sent(sent), call["kind"]


def test_a_swept_block_is_reported_not_guessed(tmp_path):
    turn = tool_turn(tmp_path)
    call = turn.loop[0]
    (blobs.blob_dir(turn.home) / call["blocks"][1]["block_id"]).unlink()
    with pytest.raises(manifest.MissingBody):
        manifest.rebuild(call, turn.home)


def test_leaving_blocks_out_leaves_only_their_text_out(tmp_path):
    turn = tool_turn(tmp_path)
    call = turn.loop[0]
    soul = next(b for b in call["blocks"] if b["type"] == "soul")
    rest = [b for b in call["blocks"] if b is not soul]
    whole = manifest.rebuild(call, turn.home)
    without = manifest.rebuild(call, turn.home, blocks=rest, drop_empty=True)
    soul_text = blobs.get(turn.home, soul["block_id"])
    assert soul_text in whole["system"] and soul_text not in without["system"]
    assert without["messages"] == whole["messages"] and without["tools"] == whole["tools"]
