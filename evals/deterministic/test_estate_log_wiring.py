"""Decision 0215: the hooks that add Estate log rows, offline, in tmp_path homes."""

from contextlib import closing
from pathlib import Path

from estate import db
from estate.runtime import estate_log, jobs, ship
from estate.runtime.gordon import store as gordon_store
from estate.runtime.oracle import requests as oracle_requests

SHA = "a" * 40


def _rows(home, agent, kind):
    return estate_log.read(home, "owner", filter_agent=agent, kind=kind)


def test_a_job_status_change_is_a_row(tmp_path):
    with closing(db.connect(tmp_path)) as conn:
        job_id = jobs.create(conn, "build a thing")
        jobs.move(conn, job_id, jobs.BUILDING)
    rows = _rows(tmp_path, "fox", "build")
    assert len(rows) == 1
    assert rows[0]["links"] == {"job": job_id}
    assert f"Job {job_id} moved from {jobs.QUEUED} to {jobs.BUILDING}." == rows[0]["summary"]
    assert "build a thing" not in rows[0]["summary"]


def test_a_merged_pr_is_a_row(tmp_path, monkeypatch):
    with closing(db.connect(tmp_path)) as conn:
        job_id = jobs.create(conn, "ship it")
        conn.execute("UPDATE jobs SET status = ?, pr = 77 WHERE id = ?", (jobs.LIVE, job_id))
        conn.commit()
        monkeypatch.setattr(ship, "git", lambda *a, **k: (True, SHA + "\n"))
        assert ship._record_pr_merges(conn, tmp_path) == [job_id]
        conn.execute("UPDATE jobs SET merge_commit = '' WHERE id = ?", (job_id,))
        conn.commit()
        ship._record_pr_merges(conn, tmp_path)
    rows = _rows(tmp_path, "fox", "build")
    merged = [r for r in rows if r["summary"] == "PR #77 merged."]
    assert len(merged) == 1
    assert merged[0]["links"] == {"pr": 77, "job": job_id, "commit": SHA}


def test_a_filed_research_result_is_a_row(tmp_path):
    req = oracle_requests.ask(tmp_path, "what is the tide table?", "fox")
    oracle_requests.file_result(tmp_path, req["id"], "SECRET REPORT TEXT")
    rows = _rows(tmp_path, "oracle", "research")
    assert len(rows) == 1
    assert rows[0]["links"] == {"request": req["id"]}
    assert "SECRET" not in rows[0]["summary"] and "tide" not in rows[0]["summary"]


def test_a_gordon_verdict_is_a_row(tmp_path):
    gordon_store.record(tmp_path, "review", "PR 41", "pass", deterministic=True)
    # His wall (decision 0111): recording writes only <home>/gordon/.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["gordon"]
    assert estate_log.import_checks(tmp_path) == 1
    assert estate_log.import_checks(tmp_path) == 0
    rows = _rows(tmp_path, "gordon", "check")
    assert len(rows) == 1
    assert rows[0]["summary"] == "review on PR 41: pass."
    assert rows[0]["links"] == {"check": "review", "subject": "PR 41", "item": "overall"}


def test_no_gordon_store_means_no_checks_and_no_files(tmp_path):
    assert estate_log.import_checks(tmp_path) == 0
    assert list(tmp_path.iterdir()) == []


def test_a_direct_gordon_row_is_refused_before_state_db_opens(tmp_path):
    import pytest

    with pytest.raises(ValueError):
        estate_log.append(tmp_path, "gordon", "check", "Wrote past his wall.")
    assert estate_log.record(tmp_path, "gordon", "check", "Wrote past his wall.") is None
    assert not (tmp_path / "state.db").exists()


def test_a_log_failure_never_breaks_the_caller(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("log is down")

    monkeypatch.setattr(estate_log, "append", boom)
    with closing(db.connect(tmp_path)) as conn:
        job_id = jobs.create(conn, "still works")
        assert jobs.move(conn, job_id, jobs.BUILDING)["status"] == jobs.BUILDING
    assert estate_log.record_conn(db.connect(tmp_path), "fox", "build", "x") is None


def test_record_conn_skips_an_in_memory_database():
    import sqlite3

    assert estate_log.record_conn(sqlite3.connect(":memory:"), "fox", "build", "x") is None


def test_turn_end_row_holds_no_message_text():
    source = (Path(__file__).resolve().parents[2] / "estate" / "app.py").read_text(encoding="utf-8")
    call = source[source.index("estate_log.record("):]
    call = call[:call.index(")\n", call.index("source="))]
    assert '"alfred", "turn"' in call and "turn_id" in call
    assert "reply" not in call and "user_message" not in call
