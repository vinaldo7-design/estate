"""Fox's job lanes carry a title read from what the Estate keeps, never written (offline, temp dirs)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import pytest

from estate.ops import indepth_wing
from estate.runtime import approvals, jobs, ship

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
AT = "2026-12-11T09:00:00+00:00"
PREAMBLE = "Names since the Estate rename: the package is estate/, settings are ESTATE_*.\n\n"


def _job(conn, id, brief, **extra):
    cols = {"id": id, "agent": "fox", "brief": brief, "status": jobs.LIVE,
            "created_at": AT, "updated_at": AT, "started_at": AT, **extra}
    conn.execute(f"INSERT INTO jobs ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values()))


@pytest.fixture
def home(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    card = approvals.Store(home).queue(ship.MERGE_TOOL, {"pr": 41, "title": "Live Mac Studio stats"}, said="x")
    with closing(sqlite3.connect(home / "state.db")) as conn, conn:
        conn.executescript(jobs.SCHEMA)
        _job(conn, 1, "Something long.", pr=41, card=card)
        _job(conn, 2, PREAMBLE + "Job 2: Call greeting change. Then more words follow.\nSecond line.")
        _job(conn, 3, "x" * 200)
        _job(conn, 4, "   \n")
        _job(conn, 5, PREAMBLE)
    return home


def _titles(home):
    lanes = indepth_wing.sections(home, now=NOW)["sections"]["did"]["lanes"]
    return {lane["job"]: lane["title"] for lane in lanes}


def test_title_is_the_pr_title_else_the_briefs_first_sentence_else_none(home):
    got = _titles(home)
    assert got[1] == "Live Mac Studio stats", "the merge card's PR title wins over the brief"
    assert got[2] == "Call greeting change", "the standing preamble and the Job label are skipped"
    assert len(got[3]) == indepth_wing.TITLE_MAX and got[3].endswith("..."), "trimmed to 80"
    assert got[4] is None and got[5] is None, "nothing there reads None"


def test_reading_titles_writes_nothing(home):
    names = lambda: sorted((p.name, p.stat().st_size) for p in home.rglob("*") if p.is_file())  # noqa: E731
    before = names()
    _titles(home)
    assert names() == before
    json.dumps(indepth_wing.sections(home, now=NOW))
