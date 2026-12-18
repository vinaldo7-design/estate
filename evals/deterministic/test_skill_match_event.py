"""DETERMINISTIC EVAL -- the skill_match event (dashboard v2, outcome 2).

One event per turn lists every skill with the words it shares with the
message, the threshold and whether it loaded. The rows are the matcher's own
(`SkillLoader.ranked`, which `match` picks from), and "this skill should have
fired" writes one row to the skill_miss table.
"""

from __future__ import annotations

from estate.memory.procedural.loader import MATCH_THRESHOLD, MAX_LOADED
from estate.ops import ledger
from evals.manifest_turn import MEMORY_MESSAGE, events_of, memory_turn, tool_turn

# The trace names each skill and leaves its description to the skill files
# (ledger.skill_match_of puts it back when a turn is opened).
ROW_FIELDS = {"name", "terms", "score", "matched", "loaded", "rank"}


def test_one_event_lists_every_skill_with_its_result(tmp_path):
    turn = memory_turn(tmp_path)
    (event,) = events_of(turn, "skill_match")
    assert event["message"] == MEMORY_MESSAGE
    assert event["threshold"] == MATCH_THRESHOLD == 2 and event["cap"] == MAX_LOADED == 2
    assert set(event["message_terms"]) == {"what", "the", "zebra", "grooming", "routine"}
    assert len(event["skills"]) == len(turn.app.memory.skills.skills) > 1
    for row in event["skills"]:
        assert set(row) == ROW_FIELDS
        assert row["score"] == len(row["terms"])
        assert row["matched"] is (row["score"] >= event["threshold"])
        assert set(row["terms"]) <= set(event["message_terms"])
    zebra = next(r for r in event["skills"] if r["name"] == "zebra-care")
    assert zebra["terms"] == ["grooming", "routine", "zebra"]
    assert zebra["score"] == 3 and zebra["loaded"] is True and zebra["rank"] == 1


def test_the_loaded_rows_are_what_the_matcher_returns(tmp_path):
    turn = memory_turn(tmp_path)
    (event,) = events_of(turn, "skill_match")
    loaded = [row["name"] for row in event["skills"] if row["loaded"]]
    assert loaded == [s.name for s in turn.app.memory.skills.match(MEMORY_MESSAGE)]
    assert len(loaded) <= event["cap"]
    # and the skills in the prompt are those rows, no others
    in_prompt = [b["ref"] for b in turn.loop[0]["blocks"] if b["type"] == "skill"]
    assert in_prompt == loaded


def test_a_message_that_matches_nothing_still_gets_an_event(tmp_path):
    turn = tool_turn(tmp_path)
    (event,) = events_of(turn, "skill_match")
    assert not [row for row in event["skills"] if row["loaded"]]
    assert not [b for b in turn.loop[0]["blocks"] if b["type"] == "skill"]


def test_the_event_is_in_the_trace_and_the_turn_context(tmp_path):
    turn = memory_turn(tmp_path)
    context = ledger.turn_context(turn.home, turn.turn_id)
    assert context["found"] is True
    traced = events_of(turn, "skill_match")[0]["skills"]
    served = context["skill_match"]["skills"]
    assert [{k: v for k, v in s.items() if k != "description"} for s in served] == traced
    known = {s.name: s.description for s in turn.app.memory.skills.skills}
    assert all(s["description"] == known[s["name"]] for s in served)
    assert next(s for s in served if s["name"] == "zebra-care")["description"]


def test_an_old_trace_keeps_its_own_descriptions(tmp_path):
    event = {"type": "skill_match", "skills": [{"name": "x", "description": "kept"}]}
    assert ledger.skill_match_of(tmp_path, [event]) is event


def test_flagging_a_miss_writes_one_row_and_clearing_removes_it(tmp_path):
    turn = memory_turn(tmp_path)
    (event,) = events_of(turn, "skill_match")
    missed = next(r for r in event["skills"] if not r["loaded"])
    out = ledger.set_skill_miss(turn.home, {"turn_id": turn.turn_id, "skill": missed["name"],
                                            "flagged": True})
    assert out["ok"] is True and out["flagged"] is True
    ledger.set_skill_miss(turn.home, {"turn_id": turn.turn_id, "skill": missed["name"],
                                      "flagged": True})            # a second click adds nothing
    (row,) = ledger.skill_misses(turn.home)["misses"]
    assert row["turn_id"] == turn.turn_id and row["skill"] == missed["name"]
    assert row["message"] == MEMORY_MESSAGE
    assert row["score"] == missed["score"] and row["terms"] == missed["terms"]
    assert ledger.turn_context(turn.home, turn.turn_id)["misses"] == [missed["name"]]

    out = ledger.set_skill_miss(turn.home, {"turn_id": turn.turn_id, "skill": missed["name"],
                                            "flagged": False})
    assert out["flagged"] is False and out["misses"] == []


def test_a_miss_cannot_be_written_for_a_skill_the_turn_never_scored(tmp_path):
    turn = memory_turn(tmp_path)
    for payload in ({"turn_id": turn.turn_id, "skill": "no-such-skill"},
                    {"turn_id": "t_unknown", "skill": "zebra-care"}, {"skill": "zebra-care"}, None):
        assert "error" in ledger.set_skill_miss(turn.home, payload)
    assert ledger.skill_misses(turn.home)["misses"] == []
