"""Fox's retrospectives (decision 0079), on fixture jobs: each rule fires on
its evidence, a lesson needs evidence, and no brief text reaches self.db."""
from __future__ import annotations

import sqlite3

import pytest

from estate.db import connect
from estate.runtime import approvals, jobs, retro, ship
from estate.runtime.selfmem import Refused
from evals.helpers import ownerless_self_store as _store

BRIEF = "Mr Nair's private words: the watch for my father"


def _job(home, status_path, **fields):
    conn = connect(home)
    jid = jobs.create(conn, BRIEF, model=jobs.OPUS)
    for to in status_path:
        jobs.move(conn, jid, to, **(fields if to == status_path[-1] else {}))
    conn.close()
    return jid


def test_a_rollback_review_and_rework_each_propose_a_lesson(tmp_path):
    jid = _job(tmp_path, [jobs.BUILDING, jobs.IN_REVIEW, jobs.BUILDING, jobs.IN_REVIEW, jobs.AWAITING_MR,
                          jobs.MERGING, jobs.RESTARTING, jobs.FAILED],
               reason="the smoke check failed (HTTP 500); rolled back")
    card = approvals.Store(tmp_path).queue(ship.MERGE_TOOL, {"pr": 40, "review": "changes",
                                                             "tests": {"passed": 9, "failed": 2}})
    conn = connect(tmp_path)
    conn.execute("UPDATE jobs SET card = ?, pr = 40, attempts = 2 WHERE id = ?", (card, jid))
    conn.commit()
    conn.close()
    store = _store(tmp_path)
    kept = retro.run(tmp_path, jid, store=store)
    assert {k["text"] for k in kept} == {retro.REVIEW_CHANGES, retro.ROLLED_BACK, retro.REWORKED,
                                         retro.STEPPED_UP, retro.RED_AT_PR}
    assert all(f"Job {jid} (PR 40)" in k["evidence"] for k in kept)
    assert {lesson["status"] for lesson in store.lessons()} == {"candidate"}   # Mr Nair confirms


def test_a_clean_job_proposes_nothing_and_an_open_one_is_not_read(tmp_path):
    clean = _job(tmp_path, [jobs.BUILDING, jobs.IN_REVIEW, jobs.AWAITING_MR, jobs.MERGING,
                            jobs.RESTARTING, jobs.LIVE])
    still = _job(tmp_path, [jobs.BUILDING])
    store = _store(tmp_path)
    assert retro.run(tmp_path, clean, store=store) == [] and retro.run(tmp_path, still, store=store) == []


def test_a_lesson_without_evidence_is_refused(tmp_path):
    with pytest.raises(Refused):
        _store(tmp_path).add_lesson(retro.REWORKED, "", "rework", 0.5)


def test_no_brief_text_reaches_self_db(tmp_path):
    jid = _job(tmp_path, [jobs.BUILDING, jobs.CANCELLED])
    conn = connect(tmp_path)
    conn.execute("UPDATE jobs SET attempts = 2 WHERE id = ?", (jid,))
    conn.commit()
    conn.close()
    store = _store(tmp_path)
    assert retro.run(tmp_path, jid, store=store)
    raw = sqlite3.connect(store.path).execute("SELECT group_concat(text || evidence) FROM lessons").fetchone()[0]
    assert "watch" not in raw and "father" not in raw and "Mr Nair's private" not in raw
