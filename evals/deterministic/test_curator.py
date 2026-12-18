"""DETERMINISTIC EVAL — the curator: fade, fold and propose.

Decision 0004. estate/runtime/curator.py retires a candidate nothing has
touched for 30 days, folds lessons with the same words into the older one, and
lists confirmed lessons ready for promotion in a Markdown file. It never edits
AGENTS.md and never promotes a lesson itself.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from estate.runtime import curator
from estate.runtime.selfmem import Refused, SelfMemory

OWNER = ("Morgan", "Vale")
EVIDENCE = "make eval went from 2 failures to 0 at commit 125785c."
NOW = datetime.now(UTC)


def _store(home: Path) -> SelfMemory:
    return SelfMemory(home / "home", journal_dir=None, owner=OWNER)


def _curate(store: SelfMemory, tmp_path: Path, days: int = 0) -> dict:
    return curator.curate(store, now=NOW + timedelta(days=days),
                          promotions_path=tmp_path / "promotions.md")


def test_a_candidate_untouched_for_30_days_fades_with_a_reason(tmp_path):
    store = _store(tmp_path)
    old = store.add_lesson("Run make lint before each commit.", EVIDENCE, "commit", 0.5)
    kept = store.add_lesson("Read the gotchas file first.", EVIDENCE, "commit", 0.5)
    store.set_lesson_status(kept, "confirmed")
    done = _curate(store, tmp_path, days=31)
    assert [item["id"] for item in done["retired"]] == [old]
    lessons = {item["id"]: item for item in store.lessons()}
    assert lessons[old]["status"] == "retired"
    assert lessons[old]["reason"] == "faded: a candidate untouched for 30 days"
    assert lessons[kept]["status"] == "confirmed"


def test_a_young_candidate_stays(tmp_path):
    store = _store(tmp_path)
    store.add_lesson("Run make lint before each commit.", EVIDENCE, "commit", 0.5)
    assert _curate(store, tmp_path, days=29)["retired"] == []
    assert store.lessons()[0]["status"] == "candidate"


def _stored(store: SelfMemory, text: str, evidence: str, source: str, confidence: float) -> int:
    """A lesson written straight to the table, as rows stored before
    add_lesson folded rewordings (decision 0041) still are."""
    with store._db() as conn:
        conn.execute("INSERT INTO lessons (text, evidence, source, confidence, relates_to, created_at, "
                     "updated_at) VALUES (?,?,?,?,'[]',?,?)",
                     (text, evidence, source, confidence, "2026-12-01T00:00:00+00:00",
                      "2026-12-01T00:00:00+00:00"))
        return conn.execute("SELECT id FROM lessons WHERE text = ?", (text,)).fetchone()["id"]


def test_near_duplicates_fold_into_the_older_lesson(tmp_path):
    store = _store(tmp_path)
    older = store.add_lesson("Run make lint before each commit.", EVIDENCE, "commit", 0.5)
    newer = _stored(store, "run make lint, before each commit", "Lint failed in CI.",
                    "test_result", 0.6)
    done = _curate(store, tmp_path)
    assert done["folded"] == [{"from": newer, "into": older,
                               "text": "run make lint, before each commit"}]
    lessons = {item["id"]: item for item in store.lessons()}
    assert lessons[older]["evidence"].splitlines() == [EVIDENCE, "Lint failed in CI."]
    assert lessons[newer]["status"] == "retired"
    assert lessons[newer]["reason"] == f"folded into lesson {older}"


def test_a_confirmed_lesson_is_never_folded_into_a_candidate(tmp_path):
    store = _store(tmp_path)
    older = store.add_lesson("Run make lint before each commit.", EVIDENCE, "commit", 0.5)
    newer = _stored(store, "Run make lint before each commit!", "Lint failed.", "commit", 0.5)
    store.set_lesson_status(newer, "confirmed")
    _curate(store, tmp_path)
    lessons = {item["id"]: item for item in store.lessons()}
    assert lessons[newer]["status"] == "confirmed"
    assert lessons[older]["status"] == "retired"
    assert len(lessons[newer]["evidence"].splitlines()) == 2


def test_different_words_are_not_folded(tmp_path):
    store = _store(tmp_path)
    store.add_lesson("Run make lint before each commit.", EVIDENCE, "commit", 0.5)
    store.add_lesson("Run make eval before each commit.", EVIDENCE, "commit", 0.5)
    assert _curate(store, tmp_path)["folded"] == []


def test_promotion_proposals_are_written_for_the_owner(tmp_path):
    store = _store(tmp_path)
    proven = store.add_lesson("Pin the provider in the evals.", EVIDENCE, "test_result", 0.8)
    for line in ("Second run went green.", "Third run went green."):
        store.add_evidence(proven, line)
    thin = store.add_lesson("Keep one change in each commit.", EVIDENCE, "commit", 0.7)
    waiting = store.add_lesson("Read one traceback first.", EVIDENCE, "commit", 0.7)
    for line in ("Again.", "And again."):
        store.add_evidence(waiting, line)
    store.set_lesson_status(proven, "confirmed")
    store.set_lesson_status(thin, "confirmed")
    agents = tmp_path / "AGENTS.md"
    agents.write_text("rules\n", encoding="utf-8")
    done = _curate(store, tmp_path)
    assert [item["id"] for item in done["proposals"]] == [proven]   # a candidate never is
    text = (tmp_path / "promotions.md").read_text(encoding="utf-8")
    assert f"## Lesson {proven}" in text and "- Third run went green." in text
    assert f"## Lesson {thin}" not in text and f"## Lesson {waiting}" not in text
    assert agents.read_text(encoding="utf-8") == "rules\n"
    assert {item["status"] for item in store.lessons()} == {"confirmed", "candidate"}


def test_a_confirmed_lesson_60_days_old_is_proposed(tmp_path):
    store = _store(tmp_path)
    thin = store.add_lesson("Keep one change in each commit.", EVIDENCE, "commit", 0.7)
    store.set_lesson_status(thin, "confirmed")
    assert _curate(store, tmp_path, days=59)["proposals"] == []
    assert [item["id"] for item in _curate(store, tmp_path, days=61)["proposals"]] == [thin]


def test_a_second_run_does_nothing_more(tmp_path):
    store = _store(tmp_path)
    store.add_lesson("Run make lint before each commit.", EVIDENCE, "commit", 0.5)
    _stored(store, "Run make lint before each commit!", EVIDENCE, "commit", 0.5)
    first = _curate(store, tmp_path)
    second = _curate(store, tmp_path)
    assert len(first["folded"]) == 1
    assert second["retired"] == second["folded"] == second["proposals"] == []
    assert "No lesson is ready for promotion." in (tmp_path / "promotions.md").read_text()


def test_the_report_says_what_it_did(tmp_path):
    store = _store(tmp_path)
    store.add_lesson("Run make lint before each commit.", EVIDENCE, "commit", 0.5)
    text = curator.report(_curate(store, tmp_path, days=31))
    assert text.startswith("Faded 1 candidates.")
    assert "Folded 0 near-duplicates." in text
    assert "0 lessons proposed for promotion" in text


def test_evidence_that_names_a_person_is_refused(tmp_path):
    store = _store(tmp_path)
    lesson = store.add_lesson("Run make lint before each commit.", EVIDENCE, "commit", 0.5)
    with pytest.raises(Refused, match="the name 'morgan'"):
        store.add_evidence(lesson, "Morgan said so.")
    with pytest.raises(Refused, match="one line"):
        store.add_evidence(lesson, "one\ntwo")
    assert store.lessons()[0]["evidence"] == EVIDENCE


def test_make_curate_is_a_target_and_documented():
    root = Path(__file__).resolve().parents[2]
    assert "curate:" in (root / "Makefile").read_text(encoding="utf-8")
    assert "`make curate`" in (root / "docs" / "commands.md").read_text(encoding="utf-8")


def test_reworded_lessons_stored_before_0041_fold_too(tmp_path):
    store = _store(tmp_path)
    older = _stored(store, "A decision record needs the headings Chosen, Why and Second choice, "
                           "or the full suite fails.", "turn one", "test_result", 0.8)
    newer = _stored(store, "A decision record needs Chosen, Why and Second choice headings; write it "
                           "in that shape from the start, not as a Spec.", "turn two", "test_result", 0.7)
    other = _stored(store, "Run make eval-changed while iterating and the full make eval once, "
                           "before the commit.", "turn three", "test_result", 0.6)
    done = _curate(store, tmp_path)
    assert [(f["from"], f["into"]) for f in done["folded"]] == [(newer, older)]
    lessons = {item["id"]: item for item in store.lessons()}
    assert lessons[other]["status"] == "candidate"
    assert lessons[older]["evidence"].splitlines() == ["turn one", "turn two"]
