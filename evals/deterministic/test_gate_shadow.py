"""DETERMINISTIC EVAL -- the gate audit's shadow retrieval (dashboard v2, outcome 4).

When the retrieval gate says no, the same local search still runs and its
result is logged as `gate_shadow`. It is never put in the prompt and it calls
no model. When the gate says yes, `gate_retrieved` logs what was injected.
"""

from __future__ import annotations

from estate.ops import ledger
from evals.helpers import make_alfred, response, text_block
from evals.manifest_turn import RecordingClient, events_of, memory_turn

FACT = "Vinay adopted Stripe the zebra in 2021"
SKIP = '{"retrieve": false, "query": "", "reason": "small talk"}'


def _skipped_turn(home, **settings):
    client = RecordingClient([response([text_block(SKIP)]), response([text_block("Hello.")])])
    app = make_alfred(home, client=client, **settings)
    app.memory.facts.add("pets", FACT)
    events = []
    app.respond("tell me about the zebra", observer=lambda k, e: events.append((k, e)))
    return app, client, events


def test_a_no_turn_logs_what_retrieval_would_have_found(tmp_path):
    app, _, events = _skipped_turn(tmp_path)
    (gate,) = [e for k, e in events if k == "gate"]
    # decision 0013: the gate event also carries its query, empty on a skip
    assert gate == {"decision": "skip", "reason": "small talk", "query": "",
                    # decision 0019: how it was decided, and any date window
                    "by": "model", "window": None}
    (shadow,) = [e for k, e in events if k == "gate_shadow"]
    assert shadow["facts"] == [f"[pets] {FACT}"]
    assert shadow["injected"] is False and shadow["ran"] is True
    assert shadow["query"] == "tell me about the zebra" and shadow["query_from"] == "message"
    assert shadow["slot_gate"] == "not run"
    assert shadow["top_k"] == app.settings.retrieval_top_k


def test_the_shadow_result_never_reaches_the_prompt_and_calls_no_model(tmp_path):
    _, client, _ = _skipped_turn(tmp_path)
    assert len(client.calls) == 2                       # the gate and one loop call
    loop_call = client.calls[1]
    assert "Stripe" not in loop_call["system"] and "Relevant memory" not in loop_call["system"]
    assert "Stripe" not in str(loop_call["messages"])


def test_requests_are_the_same_with_the_shadow_off(tmp_path):
    _, on, _ = _skipped_turn(tmp_path / "on")
    _, off, events = _skipped_turn(tmp_path / "off", context_manifest=False)
    assert not [e for k, e in events if k == "gate_shadow"]
    assert [c["messages"] for c in on.calls] == [c["messages"] for c in off.calls]
    assert len(on.calls) == len(off.calls)


def test_a_yes_turn_logs_what_was_injected_and_no_shadow(tmp_path):
    turn = memory_turn(tmp_path)
    assert not events_of(turn, "gate_shadow")
    (found,) = events_of(turn, "gate_retrieved")
    assert found["query"] == "zebra" and found["injected"] is True
    assert found["facts"] == [f"[pets] {FACT}"]
    assert FACT in turn.client.calls[1]["system"]


def test_the_gate_audit_reads_both_kinds_of_turn(tmp_path):
    turn = memory_turn(tmp_path)
    client = RecordingClient([response([text_block(SKIP)]), response([text_block("Hello.")])])
    turn.app.client = client
    turn.app.memory.client = client
    turn.app.respond("tell me about the zebra")
    audit = ledger.gate_audit(turn.home)
    assert audit["summary"]["turns"] == 2
    assert audit["summary"]["yes"] == 1 and audit["summary"]["no"] == 1
    assert audit["summary"]["no_with_hits"] == 1
    by_verdict = {row["gate"]["decision"]: row["gate"] for row in audit["turns"]}
    assert by_verdict["retrieve"]["injected"] is True
    assert by_verdict["retrieve"]["facts"] == [f"[pets] {FACT}"]
    assert by_verdict["skip"]["injected"] is False
    assert by_verdict["skip"]["facts"] == [f"[pets] {FACT}"]
    assert by_verdict["skip"]["reason"] == "small talk"
