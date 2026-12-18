"""DETERMINISTIC EVAL -- block tokens add up to the call's total (dashboard v2).

A block's size is estimated at four characters a token, then every block of a
call is scaled so the blocks sum to the input tokens the provider reported.
`residual` keeps how far the estimate was off before scaling.
"""

from __future__ import annotations

from estate.ops import manifest
from evals.manifest_turn import tool_turn


def test_block_tokens_sum_to_the_reported_input_total(tmp_path):
    turn = tool_turn(tmp_path, usage=(1000, 20))
    assert len(turn.manifests) == 6
    for call in turn.manifests:
        assert call["input_total"] == 1000 and call["scaled"] is True
        assert sum(b["tokens"] for b in call["blocks"]) == 1000
        estimated = sum(b["tokens_est"] for b in call["blocks"])
        assert call["tokens_est_total"] == estimated
        assert call["residual"] == 1000 - estimated
        assert call["scale"] == round(1000 / estimated, 4)
        assert call["usage"]["input_tokens"] == 1000 and call["usage"]["output_tokens"] == 20


def test_each_estimate_is_four_characters_a_token(tmp_path):
    for call in tool_turn(tmp_path).manifests:
        for block in call["blocks"]:
            assert block["tokens_est"] == manifest.estimate("x" * block["chars"])
    assert manifest.CHARS_PER_TOKEN == 4
    assert manifest.estimate("") == 0 and manifest.estimate("abcde") == 2


def test_with_no_usage_reported_the_estimates_stand(tmp_path):
    turn = tool_turn(tmp_path, usage=None)      # the scripted reply reports zero tokens
    for call in turn.manifests:
        assert call["scaled"] is False and call["scale"] == 1.0 and call["residual"] == 0
        assert [b["tokens"] for b in call["blocks"]] == [b["tokens_est"] for b in call["blocks"]]


def test_scale_tokens_is_exact_and_proportional():
    assert manifest.scale_tokens([1, 1, 1], 10) == [4, 3, 3]
    assert manifest.scale_tokens([100, 300], 40) == [10, 30]
    assert manifest.scale_tokens([5, 7], 0) == [5, 7]
    assert manifest.scale_tokens([0, 0], 9) == [0, 0]
    for estimates, total in ([3, 5, 11, 2], 97), ([1] * 7, 5), ([250, 1, 1], 13):
        scaled = manifest.scale_tokens(estimates, total)
        assert sum(scaled) == total and all(n >= 0 for n in scaled)
