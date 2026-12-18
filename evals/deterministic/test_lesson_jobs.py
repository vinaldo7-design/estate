"""Lessons and recipes point to the jobs they came from (decision 0087)."""
from __future__ import annotations

import sqlite3

import pytest

from estate.db import connect
from estate.runtime import jobs, reflector, retro
from estate.runtime.selfmem import Refused, SelfMemory, jobs_of
from evals.helpers import ownerless_self_store as _store

TEXT = "Run make lint before each commit."
STEPS = ["Read the view.", "Write the test.", "Run the suite."]


def _reworked_job(home) -> dict:
    conn = connect(home)
    jid = jobs.create(conn, "A brief.", model=jobs.OPUS)
    conn.execute("UPDATE jobs SET attempts = 2 WHERE id = ?", (jid,))
    conn.commit()
    job = jobs.get(conn, jid)
    conn.close()
    return job


def test_retro_lesson_points_to_its_job(tmp_path):
    job = _reworked_job(tmp_path)
    store = _store(tmp_path)
    assert reflector.propose(store, retro.candidates(job, None))
    assert store.lessons()[0]["jobs"] == [job["id"]]


def test_second_job_adds_to_the_same_lesson(tmp_path):
    first, second = _reworked_job(tmp_path), _reworked_job(tmp_path)
    store = _store(tmp_path)
    reflector.propose(store, retro.candidates(second, None))
    reflector.propose(store, retro.candidates(first, None))
    (lesson,) = store.lessons()
    assert lesson["jobs"] == [first["id"], second["id"]]


def test_given_and_parsed_jobs_are_merged_without_repeats(tmp_path):
    store = _store(tmp_path)
    lesson_id = store.add_lesson(TEXT, "Job 5: lint was red.", "review", 0.5, jobs=[8, 5])
    assert store.lessons()[0]["jobs"] == [5, 8]
    assert store.add_lesson(TEXT, "Job 2: lint was red.", "review", 0.5, jobs=[11]) == lesson_id
    assert store.lessons()[0]["jobs"] == [2, 5, 8, 11]
    assert store.add_evidence(lesson_id, "Job 3 (PR 4) was red.")["jobs"] == [2, 3, 5, 8, 11]


@pytest.mark.parametrize("bad", [[-1], ["7"], [True], [1.5], "7", 7])
def test_a_job_that_is_not_a_whole_number_is_refused(tmp_path, bad):
    store = _store(tmp_path)
    with pytest.raises(Refused):
        store.add_lesson(TEXT, "Commit 125785c.", "commit", 0.5, jobs=bad)
    assert store.lessons() == []


def test_jobs_of_reads_only_lines_that_begin_with_a_job():
    assert jobs_of("Job 9.\nJob 7, PR 3.\nJob 9 again.\nSee Job 4.\nJobs 5.") == [7, 9]


def test_a_journal_lesson_may_name_its_jobs(tmp_path):
    folder = tmp_path / "journal"
    folder.mkdir()
    (folder / "one.json").write_text(
        '{"asked": "Tidy.", "changed": "Tidied.", "outcome": "Done.", "lessons": [{"text": '
        f'"{TEXT}", "evidence": "Commit 125785c.", "source": "commit", "confidence": 0.5, '
        '"jobs": [6]}]}', encoding="utf-8")
    store = SelfMemory(tmp_path, journal_dir=folder, owner=[])
    assert store.lessons()[0]["jobs"] == [6]


def test_recipe_points_to_its_jobs(tmp_path):
    store = _store(tmp_path)
    recipe_id = store.add_recipe("add a panel", "A new panel.", STEPS, "Job 7, PR 3.")
    assert store.recipe(recipe_id)["jobs"] == [7]
    assert store.revise_recipe(recipe_id, evidence="Job 9.")["jobs"] == [7, 9]
    assert store.revise_recipe(recipe_id)["jobs"] == [7, 9]
    assert store.skills()[0]["jobs"] == [7, 9]


OLD_SCHEMA = """
CREATE TABLE lessons (
    id INTEGER PRIMARY KEY, text TEXT NOT NULL UNIQUE, evidence TEXT NOT NULL,
    source TEXT NOT NULL, confidence REAL NOT NULL, status TEXT NOT NULL DEFAULT 'candidate',
    reason TEXT NOT NULL DEFAULT '', relates_to TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE skills (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, when_to_use TEXT NOT NULL,
    steps TEXT NOT NULL, evidence TEXT NOT NULL, relates_to TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL, pitfalls TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT '',
    stale TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
);
"""


def test_old_self_db_is_backfilled_and_keeps_every_row(tmp_path):
    path = tmp_path / "self" / "self.db"
    path.parent.mkdir()
    conn = sqlite3.connect(path)
    conn.executescript(OLD_SCHEMA)
    when = "2026-12-01T00:00:00+00:00"
    conn.executemany(
        "INSERT INTO lessons (text, evidence, source, confidence, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?)",
        [("First.", "Job 4 (PR 2): red.\nJob 3: red again.", "review", 0.5, when, when),
         ("Second.", "Commit 125785c.", "commit", 0.5, when, when)])
    conn.executemany(
        "INSERT INTO skills (name, when_to_use, steps, evidence, created_at) VALUES (?,?,?,?,?)",
        [("a recipe", "Often.", "[]", "Job 7, PR 3.", when),
         ("a skill", "Rarely.", "[]", "It worked.", when)])
    conn.commit()

    def rows(table):
        conn.row_factory = sqlite3.Row
        return [{k: r[k] for k in r.keys() if k != "jobs"}  # noqa: SIM118
                for r in conn.execute(f"SELECT * FROM {table} ORDER BY id")]

    before = {table: rows(table) for table in ("lessons", "skills")}
    for _ in range(2):   # a second open changes nothing
        store = _store(tmp_path)
        assert {r["text"]: r["jobs"] for r in store.lessons()} == {"First.": [3, 4], "Second.": []}
        assert {r["name"]: r["jobs"] for r in store.skills()} == {"a recipe": [7], "a skill": []}
        assert {table: rows(table) for table in before} == before
    conn.close()


def test_lesson_without_a_job_has_none_and_says_who_said_it(tmp_path):
    store = _store(tmp_path)
    store.add_lesson(TEXT, "Commit 125785c.", "commit", 0.5)
    store.add_lesson("Read the gotchas file first.", "Said on the Self-memory page.", "owner_words", 0.9)
    said = {r["text"]: (r["jobs"], r["said_by"]) for r in store.lessons()}
    assert said == {TEXT: ([], "inferred"), "Read the gotchas file first.": ([], "owner")}
