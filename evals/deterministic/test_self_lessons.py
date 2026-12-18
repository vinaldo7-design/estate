"""DETERMINISTIC EVAL — lessons: one sentence, with evidence, a source and a status.

A lesson is something Alfred learned about his own code. It needs evidence and
one of five sources. The set is closed, so text from a web page, an email or a
tool result has no way in. A lesson starts as a candidate and moves only along
LESSON_MOVES (estate/runtime/selfmem.py).
"""

from __future__ import annotations

import pytest

from estate.runtime.selfmem import Refused
from evals.helpers import self_store as _store

TEXT = "Pin the provider in the evals before trusting a red baseline."
EVIDENCE = "make eval went from 130 failures to 0 at commit 125785c."


def test_a_lesson_is_stored_as_a_candidate_with_its_evidence(tmp_path):
    store = _store(tmp_path)
    lesson_id = store.add_lesson(TEXT, EVIDENCE, "test_result", 0.8,
                                 relates_to=["evals/conftest.py"])
    (lesson,) = store.lessons()
    assert lesson["id"] == lesson_id
    assert lesson["text"] == "Pin the provider in the evals before trusting a red baseline."
    assert lesson["evidence"] == EVIDENCE and lesson["source"] == "test_result"
    assert lesson["confidence"] == 0.8 and lesson["status"] == "candidate"
    assert lesson["relates_to"] == ["evals/conftest.py"]


@pytest.mark.parametrize("source", ["test_result", "commit", "merge", "decline", "owner_words"])
def test_the_five_sources_are_accepted(tmp_path, source):
    store = _store(tmp_path)
    store.add_lesson(TEXT, EVIDENCE, source, 0.5)
    assert store.lessons()[0]["source"] == source


@pytest.mark.parametrize("source", ["web", "web_page", "email", "search", "tool_result",
                                    "model", "", "Test_Result"])
def test_text_from_anywhere_else_cannot_become_a_lesson(tmp_path, source):
    store = _store(tmp_path)
    with pytest.raises(Refused, match="source must be one of"):
        store.add_lesson(TEXT, EVIDENCE, source, 0.9)
    assert store.lessons() == []


def test_a_lesson_needs_evidence(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(Refused, match="evidence is empty"):
        store.add_lesson(TEXT, "   ", "commit", 0.5)
    assert store.lessons() == []


@pytest.mark.parametrize("text", [
    "Pin the provider. Then run the evals again.",
    "Pin the provider\nand run the evals.",
    "word " * 60,
])
def test_a_lesson_is_one_sentence(tmp_path, text):
    store = _store(tmp_path)
    with pytest.raises(Refused, match="one sentence"):
        store.add_lesson(text, EVIDENCE, "commit", 0.5)


@pytest.mark.parametrize("confidence", [-0.1, 1.01, "0.5", None, True])
def test_confidence_runs_from_0_to_1(tmp_path, confidence):
    store = _store(tmp_path)
    with pytest.raises(Refused, match="from 0 to 1"):
        store.add_lesson(TEXT, EVIDENCE, "commit", confidence)


def test_the_same_lesson_twice_is_one_lesson(tmp_path):
    store = _store(tmp_path)
    first = store.add_lesson(TEXT, EVIDENCE, "commit", 0.5)
    store.set_lesson_status(first, "confirmed")
    assert store.add_lesson(TEXT, "Other evidence.", "merge", 0.9) == first
    (lesson,) = store.lessons()
    assert lesson["status"] == "confirmed" and lesson["evidence"] == EVIDENCE


def test_a_lesson_moves_candidate_confirmed_promoted_retired(tmp_path):
    store = _store(tmp_path)
    lesson_id = store.add_lesson(TEXT, EVIDENCE, "commit", 0.5)
    assert store.set_lesson_status(lesson_id, "confirmed")["status"] == "confirmed"
    assert store.set_lesson_status(lesson_id, "promoted")["status"] == "promoted"
    assert store.set_lesson_status(lesson_id, "retired")["status"] == "retired"


@pytest.mark.parametrize(("path", "move"), [
    ((), "promoted"),                    # a candidate is confirmed first
    ((), "candidate"),
    (("confirmed",), "candidate"),
    (("retired",), "confirmed"),         # retired stays retired
    (("retired",), "candidate"),
    ((), "approved"),                    # not a status at all
])
def test_no_other_move_is_allowed(tmp_path, path, move):
    store = _store(tmp_path)
    lesson_id = store.add_lesson(TEXT, EVIDENCE, "commit", 0.5)
    for step in path:
        store.set_lesson_status(lesson_id, step)
    before = store.lessons()[0]["status"]
    with pytest.raises(Refused, match="cannot become"):
        store.set_lesson_status(lesson_id, move)
    assert store.lessons()[0]["status"] == before


def test_a_lesson_that_does_not_exist_cannot_be_moved(tmp_path):
    with pytest.raises(Refused, match="no lesson 7"):
        _store(tmp_path).set_lesson_status(7, "confirmed")


def test_lessons_list_by_status_with_the_most_confident_first(tmp_path):
    store = _store(tmp_path)
    low = store.add_lesson("Run make lint before each commit.", EVIDENCE, "commit", 0.4)
    high = store.add_lesson("Read the gotchas file before a dashboard change.", EVIDENCE,
                            "owner_words", 0.9)
    store.add_lesson("Keep one logical change in each commit.", EVIDENCE, "decline", 0.7)
    store.set_lesson_status(low, "confirmed")
    store.set_lesson_status(high, "confirmed")
    assert [item["confidence"] for item in store.lessons()] == [0.9, 0.7, 0.4]
    assert [item["id"] for item in store.lessons("confirmed")] == [high, low]
    assert [item["confidence"] for item in store.lessons("candidate")] == [0.7]


# ---- a reworded lesson is the same lesson (decision 0041) --------------------
# The four wordings of one rule he wrote on 2026-12-07 and 2026-12-08, and the
# two closest different lessons from the same night.
REWORDED = (
    "A decision record needs the headings Chosen, Why and Second choice, or the full suite fails.",
    ("Give a new decision record its Chosen, Why and Second choice headings when it is first "
    "written, because test_self_skills rejects any record without them."),
    ("A decision record needs Chosen, Why and Second choice headings; write it in that shape "
    "from the start, not as a Spec."),
    ("A decision record needs the headings Chosen, Why and Second choice; a Spec heading fails "
    "test_self_skills."),
)
DIFFERENT = (
    ("A new trace event kind must be placed in interchange.py EVENT_STATION or NO_STATION; make "
    "eval-changed does not pick test_interchange.py for a change in estate/memory, so run the "
    "full make eval before committing."),
    "Run make eval-changed while iterating and the full make eval once, before the commit.",
)


def test_a_reworded_lesson_folds_into_the_first(tmp_path):
    store = _store(tmp_path)
    ids = {store.add_lesson(text, f"evidence {n}", "test_result", 0.7) for n, text in enumerate(REWORDED)}
    assert len(ids) == 1
    assert len(store.lessons()) == 1


def test_close_but_different_lessons_stay_apart(tmp_path):
    store = _store(tmp_path)
    ids = {store.add_lesson(text, "evidence", "test_result", 0.7) for text in DIFFERENT}
    assert len(ids) == 2


def test_the_reflector_adds_a_rewording_as_evidence(tmp_path):
    from estate.runtime import reflector

    store = _store(tmp_path)
    first = store.add_lesson(REWORDED[0], "turn one", "test_result", 0.8)
    kept = reflector.propose(store, [{"text": REWORDED[2], "evidence": "turn two", "source": "test_result",
                                      "confidence": 0.7, "relates_to": ()}])
    assert [item["id"] for item in kept] == [first]
    (lesson,) = store.lessons()
    assert lesson["text"] == REWORDED[0]
    assert lesson["evidence"].splitlines() == ["turn one", "turn two"]
