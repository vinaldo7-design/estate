"""The dashboard shows several jobs building at once (decision 0211).

Offline and deterministic: made-up jobs in a temporary state.db, and a
source-text check of the Builds view's drawer.
"""

from __future__ import annotations

from pathlib import Path

from estate.db import connect
from estate.ops import buildboard, command, housekeeping
from estate.runtime import jobs, yard

VIEW = Path(__file__).resolve().parents[2] / "estate/ops/static/views/buildboard.js"
WAITING = "waiting: job 41 is changing estate/ops/dashboard.py"


def _yard(home: Path) -> tuple[int, int, int]:
    """Two jobs building and one queued job that must wait; their ids."""
    conn = connect(home)
    first = jobs.create(conn, "First made-up job.", status=jobs.QUEUED, model=jobs.OPUS)
    second = jobs.create(conn, "Second made-up job.", status=jobs.QUEUED, model=jobs.OPUS)
    jobs.move(conn, first, jobs.BUILDING)
    jobs.move(conn, second, jobs.BUILDING)
    waiting = jobs.create(conn, "Third made-up job.", status=jobs.QUEUED, model=jobs.OPUS)
    conn.execute("UPDATE jobs SET reason = ? WHERE id = ?", (WAITING, waiting))
    conn.execute("UPDATE jobs SET steps = 7 WHERE id = ?", (second,))
    conn.commit()
    conn.close()
    return first, second, waiting


def _rows(home: Path) -> list[dict]:
    return buildboard._dicts(home / "state.db", "SELECT * FROM jobs WHERE agent = 'fox' ORDER BY id DESC")


def test_builders_list_every_building_job_then_the_waiting_ones(tmp_path):
    first, second, waiting = _yard(tmp_path)
    builders = buildboard.payload(tmp_path)["builders"]
    assert [(r["who"], r["job"]) for r in builders["rows"]] == [
        ("Fox", first), ("Fox", second), ("Queued", waiting)]
    assert builders["rows"][2]["note"] == "job 41 is changing estate/ops/dashboard.py"
    assert "note" not in builders["rows"][0]
    assert builders["limit"] == yard.JOBS
    assert builders["workers"] == yard.workers_for(2)


def test_a_queued_job_with_no_waiting_reason_is_not_listed(tmp_path):
    conn = connect(tmp_path)
    jobs.create(conn, "Just queued.", status=jobs.QUEUED)
    conn.close()
    builders = buildboard._builders(_rows(tmp_path))
    assert builders["rows"] == [] and builders["workers"] == yard.workers_for(1)


def test_the_command_summary_lists_the_running_jobs_oldest_first(tmp_path):
    from datetime import UTC, datetime
    first, second, _ = _yard(tmp_path)
    summary = command.pipeline(tmp_path, None, datetime.now(UTC))
    assert summary["running"] == [{"id": first, "title": "First made-up job."},
                                  {"id": second, "title": "Second made-up job."}]
    assert summary["building"] == 2


def test_the_top_bar_counts_the_building_jobs_and_keeps_the_newest_step(tmp_path):
    _, second, _ = _yard(tmp_path)
    fox = next(a for a in housekeeping.agents_state(tmp_path)["agents"] if a["agent"] == "fox")
    assert fox["job"] == second and fox["step"] == 7 and fox["jobs"] == 2


def test_the_builders_drawer_words_the_limit_and_draws_the_note():
    source = VIEW.read_text()
    assert "jobs at once" in source and "workers each" in source
    assert "r.note" in source and "esc(r.note)" in source
