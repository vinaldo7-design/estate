"""DETERMINISTIC EVAL -- every new Fox job gets a short title (decision 0218).

The title is made once, when the job is created: the contract's goal, else the
first sentence of the brief's first real line, at most eight words. It is kept
in a nullable `title` column, and the Builds board and the Wing page show it
before the cut brief. An old job with no title still draws from its brief.
"""

from __future__ import annotations

import json
import sqlite3

from estate.ops import buildboard, indepth_wing
from estate.runtime import jobs

PREAMBLE = ("Names since the Estate rename: Alfred is the butler,\n"
            "Fox is the builder.\n\n")


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    return conn


def _row(conn, job_id) -> dict:
    return dict(conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())


def test_the_title_comes_from_the_contracts_goal():
    contract = json.dumps({"goal": "Record the route each Alfred turn took. And more.",
                           "done_means": []})
    assert jobs.make_title("A long brief about many things.", contract) == \
        "Record the route each Alfred turn took"


def test_the_title_is_the_briefs_first_sentence_at_most_eight_words():
    brief = PREAMBLE + "Job 41: Start recording four things so the In depth pages fill. Then ship."
    title = jobs.make_title(brief)
    assert title == "Start recording four things so the In depth"
    assert len(title.split()) <= jobs.TITLE_WORDS == 8


def test_an_empty_brief_has_no_title():
    assert jobs.make_title("") is None
    assert jobs.make_title(PREAMBLE) is None


def test_create_stores_the_title_in_a_nullable_column():
    conn = _conn()
    job_id = jobs.create(conn, "Fix the typo in the README.")
    assert _row(conn, job_id)["title"] == "Fix the typo in the README"
    column = next(r for r in conn.execute("PRAGMA table_info(jobs)") if r[1] == "title")
    assert column[3] == 0   # notnull is 0: NULL means no title was recorded


def test_an_old_jobs_table_gains_the_column():
    conn = _conn()
    conn.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, agent TEXT NOT NULL "
                 "DEFAULT 'fox', brief TEXT NOT NULL, status TEXT NOT NULL, model TEXT NOT NULL "
                 "DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
    jobs.ensure(conn)
    assert "title" in {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}


def test_the_builds_board_shows_the_title_before_the_cut_brief():
    job = {"id": 3, "brief": "A brief that runs on and on.", "contract": "", "status": jobs.QUEUED,
           "title": "Short stored title", "updated_at": "2026-12-12T09:00:00+00:00"}
    assert buildboard._card_job(job)["title"] == "Short stored title"
    assert buildboard._card_job({**job, "title": None})["title"] == "A brief that runs on and on."


def test_the_wing_shows_the_title_before_the_cut_brief():
    job = {"id": 3, "brief": "A brief that runs on and on.", "title": "Short stored title",
           "card": None, "pr": None, "status": jobs.QUEUED}
    assert indepth_wing._title(job, []) == "Short stored title"
    assert indepth_wing._title({**job, "title": None}, []) == "A brief that runs on and on"
    assert indepth_wing._job(job)["title"] == "Short stored title"
