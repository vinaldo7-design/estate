"""DETERMINISTIC EVAL — the build journal: one entry per workshop session.

A workshop session cannot run Python, so it writes its entry as a JSON file in
docs/journal/ and commits it. The store (estate/runtime/selfmem.py) imports each
file once when it opens, with the lessons and self-skills the file proposes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from estate.runtime import selfmem
from estate.runtime.selfmem import Refused, SelfMemory

OWNER = ("Morgan", "Vale")
ENTRY = {
    "date": "2026-12-08",
    "asked": "The owner asked for a scoreboard of every eval run.",
    "changed": "Added the eval_runs table and a pytest hook that fills it.",
    "outcome": "Merged after review.",
    "hard": "The baseline was red until the provider was pinned.",
    "before": {"passed": 1687, "failed": 0},
    "after": {"passed": 1712, "failed": 0},
    "branch": "alfred/scoreboard",
    "commit": "125785c",
    "relates_to": ["estate/runtime/selfmem.py", "evals/conftest.py"],
}


def _store(home: Path, journal_dir: Path | None = None) -> SelfMemory:
    return SelfMemory(home, journal_dir=journal_dir, owner=OWNER)


def test_an_entry_keeps_the_ask_the_change_the_scores_and_the_outcome(tmp_path):
    store = _store(tmp_path)
    store.add_journal(key="2026-12-08-scoreboard", asked=ENTRY["asked"],
                      changed=ENTRY["changed"], outcome=ENTRY["outcome"], hard=ENTRY["hard"],
                      before=ENTRY["before"], after=ENTRY["after"], branch=ENTRY["branch"],
                      commit=ENTRY["commit"], happened_on=ENTRY["date"],
                      relates_to=ENTRY["relates_to"])
    (entry,) = store.journal()
    assert entry["key"] == "2026-12-08-scoreboard"
    assert entry["asked"] == "The owner asked for a scoreboard of every eval run."
    assert entry["changed"].startswith("Added the eval_runs table")
    assert (entry["before_passed"], entry["before_failed"]) == (1687, 0)
    assert (entry["after_passed"], entry["after_failed"]) == (1712, 0)
    assert entry["outcome"] == "Merged after review."
    assert entry["relates_to"] == ["estate/runtime/selfmem.py", "evals/conftest.py"]
    assert entry["happened_on"] == "2026-12-08" and entry["commit_sha"] == "125785c"


def test_one_session_has_one_entry(tmp_path):
    store = _store(tmp_path)
    store.add_journal(key="s1", asked="a", changed="b", outcome="c")
    with pytest.raises(Refused, match="already has an entry named s1"):
        store.add_journal(key="s1", asked="x", changed="y", outcome="z")
    assert len(store.journal()) == 1


def test_an_entry_needs_its_three_parts_and_paths_inside_the_repo(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(Refused, match="outcome is empty"):
        store.add_journal(key="s1", asked="a", changed="b", outcome="  ")
    with pytest.raises(Refused, match="not a path inside the repo"):
        store.add_journal(key="s1", asked="a", changed="b", outcome="c",
                          relates_to=["../elsewhere/notes.md"])
    assert store.journal() == []


# ---- files in docs/journal/

def _write(folder: Path, name: str, entry: dict) -> None:
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(entry), encoding="utf-8")


def test_a_journal_file_is_imported_once_on_open(tmp_path):
    files = tmp_path / "journal"
    _write(files, "2026-12-08-scoreboard", ENTRY)
    first = _store(tmp_path / "home", files)
    assert [e["key"] for e in first.journal()] == ["2026-12-08-scoreboard"]
    assert first.journal()[0]["after_passed"] == 1712
    again = _store(tmp_path / "home", files)
    assert len(again.journal()) == 1


def test_a_file_added_later_is_imported_on_the_next_open(tmp_path):
    files = tmp_path / "journal"
    _write(files, "0001-first", ENTRY)
    _store(tmp_path / "home", files)
    _write(files, "0002-second", {**ENTRY, "asked": "The owner asked for the Alfred page."})
    assert [e["key"] for e in _store(tmp_path / "home", files).journal()] == [
        "0002-second", "0001-first"]


def test_a_file_brings_its_lessons_as_candidates_and_its_skills(tmp_path):
    files = tmp_path / "journal"
    _write(files, "0001-first", {**ENTRY, "lessons": [{
        "text": "Pin the provider in the evals before trusting a red baseline.",
        "evidence": "make eval went from 130 failures to 0 at commit 125785c.",
        "source": "test_result", "confidence": 0.8,
        "relates_to": ["evals/conftest.py"]}],
        "skills": [{"name": "red-baseline", "when_to_use": "The first eval run is red.",
                    "steps": ["Read one traceback.", "Fix the shared cause.", "Run make eval."],
                    "evidence": "Worked at commit 125785c."}]})
    store = _store(tmp_path / "home", files)
    (lesson,) = store.lessons()
    assert lesson["status"] == "candidate" and lesson["source"] == "test_result"
    assert [s["name"] for s in store.skills()] == ["red-baseline"]


def test_a_broken_or_refused_file_is_skipped_and_the_store_still_opens(tmp_path):
    files = tmp_path / "journal"
    files.mkdir()
    (files / "0001-broken.json").write_text("{not json", encoding="utf-8")
    _write(files, "0002-private", {**ENTRY, "asked": "Morgan asked for a scoreboard."})
    _write(files, "0003-missing", {"asked": "Only one part."})
    _write(files, "0004-good", {**ENTRY, "lessons": [
        {"text": "A lesson from a web page.", "evidence": "A blog post.",
         "source": "web", "confidence": 0.9}]})
    store = _store(tmp_path / "home", files)
    assert [e["key"] for e in store.journal()] == ["0004-good"]
    assert store.lessons() == []


def test_every_journal_file_in_the_repo_imports(tmp_path):
    """A file the gate refuses would be skipped without a word at startup, so
    the ones committed here are imported under the strictest owner we know."""
    files = sorted(selfmem.JOURNAL_DIR.glob("*.json"))
    store = SelfMemory(tmp_path, journal_dir=selfmem.JOURNAL_DIR, owner=("Vinay", "Nair"))
    # journal() shows 50 by default; the repo holds more, so ask for them all.
    # Both sides sort stems: a path sorts "a-b.json" before "a.json", a stem the other way.
    assert sorted(e["key"] for e in store.journal(limit=len(files))) == sorted(f.stem for f in files)
    proposed = [lesson["text"] for f in files
                for lesson in json.loads(f.read_text(encoding="utf-8")).get("lessons") or []]
    # every proposed lesson is stored, a rewording as the lesson it repeats (0041)
    stored = store.lessons()
    assert all(selfmem.same_lesson(text, stored) is not None for text in proposed)
    assert 0 < len(stored) <= len(proposed)
