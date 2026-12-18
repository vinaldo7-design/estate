"""DETERMINISTIC EVAL -- why a turn's loop ended (dashboard v2, outcome 5).

The reason is read from trace fields that already exist: the last loop call's
stop reason, the forced final call, the fixed limit reply.
"""

from __future__ import annotations

from estate.loop.agent import LIMIT_REPLY
from estate.ops import ledger, observability
from estate.runtime.style import no_em_dashes
from estate.tools.registry import Tool
from evals.helpers import make_alfred, response, text_block, tool_block
from evals.manifest_turn import RecordingClient, memory_turn, tool_turn

SKIP = '{"retrieve": false, "query": "", "reason": "small talk"}'


def _exit(turn) -> dict:
    return ledger.turn_context(turn.home, turn.turn_id)["exit"]


def test_a_call_with_no_tool_call_ends_the_loop(tmp_path):
    out = _exit(memory_turn(tmp_path))
    assert out["reason"] == "no_tool_call" and out["iterations"] == 1
    assert out["detail"] == observability.EXIT_REASONS["no_tool_call"]


def test_the_step_limit_forces_a_final_answer(tmp_path):
    out = _exit(tool_turn(tmp_path, max_iterations=3))
    assert out["reason"] == "max_iterations_final_answer"
    assert out["detail"] == observability.EXIT_REASONS["max_iterations_final_answer"]


def test_a_forced_answer_with_no_text_sends_the_limit_reply(tmp_path):
    client = RecordingClient([
        response([text_block(SKIP)]),
        response([tool_block("small", {}, "tu_a")], "tool_use"),
        response([]),
    ])
    app = make_alfred(tmp_path, client=client, max_iterations=1)
    app.tools.register(Tool(name="small", description="Returns ok.",
                            input_schema={"type": "object", "properties": {}},
                            fn=lambda **_: "ok"))
    result = app.respond("do the thing")
    assert result.reply == no_em_dashes(LIMIT_REPLY)   # house style, estate/runtime/style.py
    (row,) = ledger.turn_list(tmp_path)["turns"]
    assert row["exit"]["reason"] == "max_iterations_no_answer"


def test_a_turn_with_no_end_line_is_unfinished(tmp_path):
    turn = memory_turn(tmp_path)
    for path in (turn.home / "traces").glob("*.jsonl"):
        lines = [line for line in path.read_text().splitlines() if '"turn_end"' not in line]
        path.write_text("\n".join(lines) + "\n")
    assert _exit(turn)["reason"] == "unfinished"


def test_every_reason_has_a_sentence_and_the_turn_list_carries_it(tmp_path):
    assert set(observability.EXIT_REASONS) == {
        "no_tool_call", "max_iterations_final_answer", "max_iterations_no_answer",
        "quick_reply", "unfinished", "unknown"}
    turn = tool_turn(tmp_path)
    (row,) = ledger.turn_list(turn.home)["turns"]
    assert row["turn_id"] == turn.turn_id
    assert row["exit"]["reason"] == "max_iterations_final_answer"
    assert row["loop_calls"] == 4 and row["calls"] == 6 and row["recorded"] is True
