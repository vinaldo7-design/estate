"""DETERMINISTIC EVAL -- every proposed fact's verdict (dashboard v2, outcome 3).

A batch is forced with ESTATE_CONSOLIDATE_EVERY set to 1. The consolidation
event then lists every fact the summariser proposed with the filter that
dropped it (or "kept"), the ids of the rows written, and the turns it read.
The reasons are fixed strings that name code.
"""

from __future__ import annotations

import json

from estate.memory import consolidation
from estate.ops import ledger
from evals.helpers import response, text_block
from evals.manifest_turn import events_of, memory_turn

PROPOSED = [
    # decision 0087: the turn's user row says it, so the fact has a source turn
    {"subject": "diet", "content": "Vinay has a zebra grooming routine"},
    {"subject": "api", "content": "The API returned an error 429 rate limit"},
    {"subject": "address", "content": "No address is stored in memory"},
    {"subject": "", "content": "a fact with no subject"},
    {"subject": "pets", "content": "Vinay adopted Stripe in 2021"},
]
EPISODE = "Talked about the zebra."


def _summary(facts=PROPOSED, episode=EPISODE):
    return response([text_block(json.dumps({"facts": facts, "episode": episode}))])


def _batch(home, **settings):
    settings.setdefault("consolidate_every", 1)
    return memory_turn(home, script_tail=[_summary()], **settings)


def test_every_proposed_fact_has_a_verdict_from_a_named_filter(tmp_path):
    turn = _batch(tmp_path)
    (event,) = events_of(turn, "consolidation")
    assert len(event["proposed"]) == len(PROPOSED)
    by_content = {row["content"]: row for row in event["proposed"]}
    kept = by_content["Vinay has a zebra grooming routine"]
    assert kept["verdict"] == "kept" and kept["filter"] is None
    assert kept["reason"] == consolidation.PASSED
    for content, name in (("The API returned an error 429 rate limit", "ops_state"),
                          ("No address is stored in memory", "memory_state"),
                          ("a fact with no subject", "shape"),
                          ("Vinay adopted Stripe in 2021", "restates")):
        row = by_content[content]
        assert row["verdict"] == "dropped" and row["filter"] == name, content
        assert row["reason"] == consolidation.REASONS[name]
        assert row["fact_id"] is None
    assert event["new_facts"] == 1 and len(event["kept"]) == 1
    # The filters that ran on this batch, in order. No report was saved and the
    # slot gate is off, so about_report, report_cap and slot_gate did not run.
    # Decision 0087: the grounding step runs on every batch.
    assert event["filters_run"] == ["shape", "ops_state", "memory_state", "restates", "ungrounded"]
    assert kept["quote"] == "what is the zebra grooming routine?" and kept["said_by"] == "owner"


def test_the_event_names_the_rows_it_wrote_and_the_turns_it_read(tmp_path):
    turn = _batch(tmp_path)
    (event,) = events_of(turn, "consolidation")
    conn = turn.app.conn
    (kept,) = [row for row in event["proposed"] if row["verdict"] == "kept"]
    fact = conn.execute("SELECT subject, content FROM facts WHERE id = ?",
                        (kept["fact_id"],)).fetchone()
    assert (fact["subject"], fact["content"]) == ("diet", "Vinay has a zebra grooming routine")
    assert event["kept_ids"] == [kept["fact_id"]]
    episode = conn.execute("SELECT summary FROM episodes WHERE id = ?",
                           (event["episode_id"],)).fetchone()
    assert episode["summary"] == EPISODE == event["episode"]
    # the tracer adds the running turn, whose chat row has no turn id yet
    traced = ledger.turn_context(turn.home, turn.turn_id)["consolidation"]
    assert traced["turn_ids"] == [turn.turn_id]
    assert traced["proposed"] == event["proposed"]
    assert event["exchanges"] == 1 and event["every_n"] == 1
    rows = conn.execute("SELECT id FROM chat_log ORDER BY id").fetchall()
    assert event["row_ids"] == [r["id"] for r in rows]


def test_the_filters_drop_what_they_dropped_before(tmp_path):
    turn = _batch(tmp_path)
    stored = [r["content"] for r in turn.app.conn.execute(
        "SELECT content FROM facts ORDER BY id").fetchall()]
    assert stored == ["Vinay adopted Stripe the zebra in 2021", "Vinay has a zebra grooming routine"]


def test_the_ledger_shows_the_batch_with_its_source_turn(tmp_path):
    turn = _batch(tmp_path)
    out = ledger.memory_ledger(turn.home, 1)
    (batch,) = out["consolidations"]
    assert batch["detailed"] is True and batch["new_facts"] == 1
    assert batch["counts"] == {"kept": 1, "ops_state": 1, "memory_state": 1, "shape": 1,
                               "restates": 1}
    (source,) = batch["sources"]
    assert source["turn_id"] == turn.turn_id
    assert source["user"] == "what is the zebra grooming routine?"
    assert source["assistant"] == "Brush the hooves first."
    (kept,) = batch["kept"]
    assert kept["overlap"][0]["turn_id"] == turn.turn_id
    assert batch["still_stored"] == [kept["fact_id"]]
    assert batch["episode"] == EPISODE
    assert {f["filter"] for f in out["filters"]} == set(consolidation.REASONS)


def test_the_pending_counter_counts_exchanges_until_the_next_batch(tmp_path):
    turn = memory_turn(tmp_path, consolidate_every=3)
    assert not events_of(turn, "consolidation")
    pending = ledger.memory_ledger(turn.home, 3)["pending"]
    assert (pending["exchanges"], pending["every"], pending["left"]) == (1, 3, 2)
    assert pending["turns"][0]["turn_id"] == turn.turn_id

    done = _batch(tmp_path / "second")
    pending = ledger.memory_ledger(done.home, 1)["pending"]
    assert (pending["exchanges"], pending["every"], pending["left"]) == (0, 1, 1)


def test_a_batch_that_keeps_nothing_still_writes_its_event(tmp_path):
    dropped = [PROPOSED[1], PROPOSED[2]]
    turn = memory_turn(tmp_path, script_tail=[_summary(dropped, "")], consolidate_every=1)
    (event,) = events_of(turn, "consolidation")
    assert event["new_facts"] == 0 and event["kept"] == [] and event["kept_ids"] == []
    assert [row["filter"] for row in event["proposed"]] == ["ops_state", "memory_state"]
    assert event["episode_id"] is None
    (batch,) = ledger.memory_ledger(turn.home, 1)["consolidations"]
    assert batch["counts"] == {"ops_state": 1, "memory_state": 1}


def test_a_trace_line_from_before_the_verdicts_still_reads(tmp_path):
    turn = memory_turn(tmp_path, consolidate_every=3)
    day = next((turn.home / "traces").glob("*.jsonl"))
    with day.open("a") as f:
        f.write(json.dumps({"type": "consolidation", "ts": "2026-11-01T10:00:00",
                            "turn_id": "t_old", "new_facts": 2,
                            "kept": [{"subject": "a", "content": "b"}]}) + "\n")
    (batch,) = ledger.memory_ledger(turn.home, 3)["consolidations"]
    assert batch["detailed"] is False and batch["proposed"] == [] and batch["new_facts"] == 2
