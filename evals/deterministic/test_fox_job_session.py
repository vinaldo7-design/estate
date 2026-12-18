"""DETERMINISTIC EVAL: a queued Fox job logs to its own session (decision 0224).

Offline: the dashboard house from test_two_lanes, with Fox's turn a stub that
logs its exchange the way fox.respond does. No model, no network.

Pinned here:
  - a job started from the queue writes no row to the dashboard session,
    so the thread's title stays the owner's first message
  - a message the owner types to Fox still logs to the dashboard session
  - consolidation never reads a row of a queued job's session, and never
    drops a row whose session is NULL
  - the rows already misfiled move once, nothing is deleted, and the Estate
    log row (origin fox:refile-0224) lists every id moved
"""
from __future__ import annotations

import json
import threading

import pytest

from estate.db import connect
from estate.memory import consolidation, log_chat_row
from estate.ops import dashboard
from estate.runtime import fox, jobs
from evals.deterministic.test_two_lanes import _Result, house  # noqa: F401 -- the fixture


@pytest.fixture
def logging_fox(house, monkeypatch):  # noqa: F811
    """Fox's turn logs its exchange to the session it is given, as fox.respond does."""
    seen = []

    def respond(app, message, conn=None, session_id="", **kw):
        seen.append(session_id)
        log_chat_row(conn, message, "Built.", session_id=session_id or fox.SOURCE,
                     source=fox.SOURCE)
        return _Result(reply="Built.", tool_calls=[], iterations=2)

    monkeypatch.setattr(dashboard.fox, "respond", respond)
    monkeypatch.setattr(dashboard.ship, "after_turn", lambda home, job_id: None)
    monkeypatch.setattr(dashboard.ship, "retrospect", lambda home, job_id: None)
    monkeypatch.setattr(dashboard, "_gordon_gate", lambda home, job_id, **kw: None)
    return seen


def _rows(conn, session_id):
    return conn.execute("SELECT role, content, source FROM chat_log WHERE session_id = ? "
                        "ORDER BY id", (session_id,)).fetchall()


def test_a_queued_job_writes_nothing_to_the_dashboard_thread(house, logging_fox):  # noqa: F811
    conn = connect(house.home)
    log_chat_row(conn, "What's on tomorrow?", "Nothing, sir.", session_id="dashboard-test",
                 source="dashboard")
    job = jobs.create(conn, "Names and forms of address in the persona files")

    assert dashboard._fox_next() == [job]
    for t in threading.enumerate():
        if t.name.startswith("fox-job-"):
            t.join(10)

    assert logging_fox == [fox.job_session(job)] == [f"fox-job-{job}"]
    assert [r["source"] for r in _rows(conn, "dashboard-test")] == ["dashboard", "dashboard"]
    first = _rows(conn, "dashboard-test")[0]
    assert first["role"] == "user" and first["content"] == "What's on tomorrow?"
    job_rows = _rows(conn, fox.job_session(job))
    assert [r["role"] for r in job_rows] == ["user", "assistant"]
    assert job_rows[0]["content"].startswith("Names and forms of address")
    # the chat-history picker lists his thread, titled by his words, and not the job
    picker = dashboard.session_list(conn)
    assert [s["id"] for s in picker] == ["dashboard-test"]
    assert picker[0]["title"] == "What's on tomorrow?"


def test_a_message_typed_to_fox_still_logs_to_his_thread(house, logging_fox, monkeypatch):  # noqa: F811
    monkeypatch.setattr(dashboard, "_fox_next", list)
    dashboard._fox_turn("add a test for the greeting", lambda kind, ev: None, "dashboard")
    assert logging_fox == ["dashboard-test"]
    assert [r["source"] for r in _rows(connect(house.home), "dashboard-test")] == ["fox", "fox"]


def test_consolidation_never_reads_a_queued_job_row(tmp_path):
    conn = connect(tmp_path)
    log_chat_row(conn, "I prefer tea.", "Noted.", session_id="dashboard-1", source="dashboard")
    # even a queued-job row whose flag says unread (refiled by hand, say) stays out
    conn.execute("INSERT INTO chat_log (role, content, session_id, source, consolidated) "
                 "VALUES ('user', 'His home address is ...', 'fox-job-45', 'fox', 0)")
    conn.commit()
    rows = consolidation.pending_rows(conn)
    assert [r["content"] for r in rows] == ["I prefer tea.", "Noted."]
    assert consolidation.QUEUED_JOB_SESSIONS == fox.job_session("%")


def test_a_row_with_no_session_is_never_dropped_from_the_batch(tmp_path):
    """Gordon, PR 178: `session_id NOT LIKE ?` is NULL for a NULL session,
    which would drop the row silently; it must stay in the batch."""
    conn = connect(tmp_path)
    conn.execute("INSERT INTO chat_log (role, content, session_id, source, consolidated) "
                 "VALUES ('user', 'I take my coffee black.', NULL, 'dashboard', 0)")
    conn.execute("INSERT INTO chat_log (role, content, session_id, source, consolidated) "
                 "VALUES ('assistant', 'Noted, sir.', NULL, 'dashboard', 0)")
    conn.execute("INSERT INTO chat_log (role, content, session_id, source, consolidated) "
                 "VALUES ('user', 'Build the brief', 'fox-job-9', 'fox', 0)")
    conn.commit()
    assert [r["content"] for r in consolidation.pending_rows(conn)] == [
        "I take my coffee black.", "Noted, sir."]
    # and the chat-history picker still lists the NULL session's rows
    [listed] = dashboard.session_list(conn)
    assert listed["messages"] == 2
    assert listed["title"] == "I take my coffee black."
    assert listed["sources"] == ["dashboard"]
    assert listed["last"].endswith("Noted, sir.")


def _put(conn, row_id, role, content, session, source):
    conn.execute("INSERT INTO chat_log (id, role, content, session_id, source) "
                 "VALUES (?, ?, ?, ?, ?)", (row_id, role, content, session, source))


CREATED = "2026-12-13T05:00:00+00:00"
AT_ONCE = "2026-12-13T05:00:02+00:00"     # typed, or a go: started the moment it was made
WAITED = "2026-12-13T05:40:00+00:00"      # sat in the queue until a lane freed


def _job(conn, job_id, brief, contract="", started=None, created=CREATED):
    jobs.ensure(conn)
    conn.execute("INSERT INTO jobs (id, brief, status, contract, created_at, updated_at, "
                 "started_at) VALUES (?, ?, 'live', ?, ?, '', ?)",
                 (job_id, brief, contract, created, started))


def _logged(conn) -> tuple[str, dict]:
    """The refile's Estate log row: its summary and its links."""
    summary, links = conn.execute("SELECT summary, links FROM estate_log WHERE origin = ?",
                                  (fox.REFILE_ORIGIN,)).fetchone()
    return summary, json.loads(links)


def test_rows_already_misfiled_move_to_their_job_sessions_once(tmp_path):
    conn = connect(tmp_path)
    s = "dashboard-20261213-131653"
    _job(conn, 43, "Names and forms of address")
    _job(conn, 44, "Fix the phone cards")
    _job(conn, 46, "Passed by Alfred",
         contract='{"checks": [], "confirmed_at": "2026-12-13T05:10:00+00:00"}', started=WAITED)
    _job(conn, 47, "add a test for the greeting", started=AT_ONCE)   # typed to Fox: stays
    _put(conn, 785, "user", "Names and forms of address\n\nrecipe", s, "fox")
    _put(conn, 786, "assistant", "Done, sir.", s, "fox")
    _put(conn, 787, "user", "What's on tomorrow?", s, "dashboard")
    _put(conn, 788, "assistant", "Nothing.", s, "dashboard")
    _put(conn, 797, "user", "Fix the phone cards", s, "fox")
    _put(conn, 798, "assistant", "Fixed.", s, "fox")
    _put(conn, 801, "user", "Passed by Alfred", "dashboard-20261214-090000", "fox")
    _put(conn, 802, "assistant", "Built.", "dashboard-20261214-090000", "fox")
    _put(conn, 803, "user", "add a test for the greeting", s, "fox")
    _put(conn, 804, "assistant", "Added.", s, "fox")
    conn.commit()
    before = conn.execute("SELECT COUNT(*) FROM chat_log").fetchone()[0]

    moved = fox.refile_misfiled(conn)

    assert moved == {43: [785, 786], 44: [797, 798], 46: [801, 802]}
    assert [r[0] for r in conn.execute(
        "SELECT id FROM chat_log WHERE session_id = ? ORDER BY id", (s,))] == [787, 788, 803, 804]
    assert {r[0] for r in conn.execute(
        "SELECT id FROM chat_log WHERE session_id = 'fox-job-43'")} == {785, 786}
    assert conn.execute("SELECT COUNT(*) FROM chat_log").fetchone()[0] == before   # nothing deleted
    summary, _ = _logged(conn)
    assert "job 43: rows 785, 786" in summary and "job 44: rows 797, 798" in summary
    # once only: a later go turn in his thread is left where it is
    _put(conn, 900, "user", "Passed by Alfred", s, "fox")
    conn.commit()
    assert fox.refile_misfiled(conn) == {}
    assert conn.execute("SELECT session_id FROM chat_log WHERE id = 900").fetchone()[0] == s


def test_the_estate_log_row_lists_every_moved_id(tmp_path):
    """Line 3: the ids moved are known only when the refile runs on the live
    database, so the Estate log row is their record and holds each one,
    by job, even when the summary is cut at 300 characters."""
    conn = connect(tmp_path)
    s = "dashboard-20261213-131653"
    _job(conn, 43, "Names and forms of address")
    _job(conn, 44, "Fix the phone cards")
    _put(conn, 785, "user", "Names and forms of address", s, "fox")
    _put(conn, 786, "assistant", "Done, sir.", s, "fox")
    _put(conn, 797, "user", "Fix the phone cards", s, "fox")
    _put(conn, 798, "assistant", "Fixed.", s, "fox")
    expected = {43: [785, 786], 44: [797, 798]}
    row_id = 1000
    for job_id in range(100, 130):   # enough jobs that the summary is cut
        brief = f"Queued job number {job_id}"
        _job(conn, job_id, brief, started=WAITED)
        _put(conn, row_id, "user", brief, s, "fox")
        _put(conn, row_id + 1, "assistant", "Built.", s, "fox")
        expected[job_id] = [row_id, row_id + 1]
        row_id += 2
    conn.commit()

    moved = fox.refile_misfiled(conn)

    assert moved == expected
    summary, links = _logged(conn)
    assert links["moved"] == {str(j): ids for j, ids in expected.items()}
    logged_ids = {i for ids in links["moved"].values() for i in ids}
    assert logged_ids == {i for ids in moved.values() for i in ids}
    for job_id, ids in moved.items():   # each moved id sits in its job's session
        assert {r[0] for r in conn.execute("SELECT id FROM chat_log WHERE session_id = ?",
                                           (fox.job_session(job_id),))} == set(ids)
    assert len(summary) <= 300


def test_a_queued_job_without_a_contract_is_refiled_too(tmp_path):
    """Gordon, PR 178 point 1: a job typed while the lane was busy (no
    contract) later ran from the queue into his thread; it must move."""
    conn = connect(tmp_path)
    s = "dashboard-20261214-090000"
    _job(conn, 50, "Queued while busy", started=WAITED)             # fox_talk, no contract
    _job(conn, 51, "Typed and built at once", started=AT_ONCE)      # stays: he typed it
    _job(conn, 52, "Passed and said go",                            # a go that started at once
         contract='{"confirmed_at": "2026-12-13T05:39:58+00:00"}', started=WAITED)
    _job(conn, 53, "Never started")                                 # no started_at
    _put(conn, 900, "user", "Queued while busy\n\nrecipe", s, "fox")
    _put(conn, 901, "assistant", "Built.", s, "fox")
    _put(conn, 902, "user", "Typed and built at once", s, "fox")
    _put(conn, 903, "assistant", "Done.", s, "fox")
    _put(conn, 904, "user", "Passed and said go", s, "fox")
    _put(conn, 905, "assistant", "Done.", s, "fox")
    conn.commit()

    assert fox.refile_misfiled(conn) == {50: [900, 901]}
    assert [r[0] for r in conn.execute(
        "SELECT id FROM chat_log WHERE session_id = ? ORDER BY id", (s,))] == [902, 903, 904, 905]


def test_a_contractless_queued_job_moves_on_its_brief_and_times(tmp_path):
    """Gordon's gap: with no contract (the column's empty default), a queued
    job's rows move when they start with its brief and were written while
    it built; a row of the same brief written after it ended stays."""
    conn = connect(tmp_path)
    s = "dashboard-20261214-090000"
    jobs.ensure(conn)
    conn.execute("INSERT INTO jobs (id, brief, status, created_at, updated_at, "
                 "started_at, ended_at) VALUES (80, 'Tidy the rail', 'live', ?, '', ?, ?)",
                 (CREATED, WAITED, "2026-12-13T06:00:00+00:00"))
    for row_id, role, text, at in (
            (970, "user", "Tidy the rail\n\nrecipe", "2026-12-13 05:50:00"),   # while it built
            (971, "assistant", "Tidied.", "2026-12-13 05:50:00"),
            (972, "user", "Tidy the rail", "2026-12-13 08:00:00"),             # after: typed
            (973, "assistant", "Again.", "2026-12-13 08:00:00")):
        conn.execute("INSERT INTO chat_log (id, role, content, session_id, source, created_at) "
                     "VALUES (?, ?, ?, ?, 'fox', ?)", (row_id, role, text, s, at))
    conn.commit()

    assert fox.refile_misfiled(conn) == {80: [970, 971]}
    assert [r[0] for r in conn.execute(
        "SELECT id FROM chat_log WHERE session_id = ? ORDER BY id", (s,))] == [972, 973]
    assert _logged(conn)[1]["moved"] == {"80": [970, 971]}


def test_the_named_rows_move_whatever_the_brief_now_says(tmp_path):
    """Gordon, PR 178 point 1: rows 785, 786, 797 and 798 move on the owner's
    evidence, not on a brief match, and a reply not at user id + 1 is found."""
    conn = connect(tmp_path)
    s = "dashboard-20261213-131653"
    _job(conn, 43, "A brief edited since")
    _job(conn, 44, "")
    _put(conn, 785, "user", "Names and forms of address", s, "fox")
    _put(conn, 786, "assistant", "Done, sir.", s, "fox")
    _put(conn, 797, "user", "Fix the phone cards", s, "fox")
    _put(conn, 798, "assistant", "Fixed.", s, "fox")
    _job(conn, 60, "Late reply", started=WAITED)
    _put(conn, 950, "user", "Late reply", s, "fox")
    _put(conn, 951, "user", "Mr Nair to Alfred", s, "dashboard")
    _put(conn, 953, "assistant", "Built.", s, "fox")
    conn.commit()

    assert fox.refile_misfiled(conn) == {43: [785, 786], 44: [797, 798], 60: [950, 953]}
    assert conn.execute("SELECT session_id FROM chat_log WHERE id = 951").fetchone()[0] == s


def test_a_typed_message_that_starts_like_a_queued_brief_stays(tmp_path):
    """Reviewer: a short queued brief must not pull in a typed turn that
    merely starts the same way; only rows written while the job built move."""
    conn = connect(tmp_path)
    s = "dashboard-20261213-131653"
    jobs.ensure(conn)
    conn.execute("INSERT INTO jobs (id, brief, status, contract, created_at, updated_at, "
                 "started_at, ended_at) VALUES (70, 'Add a test', 'live', '', ?, '', ?, ?)",
                 (CREATED, WAITED, "2026-12-13T06:00:00+00:00"))
    for row_id, role, text, at in (
            (960, "user", "Add a test for the greeting", "2026-12-13 04:00:00"),   # typed, before
            (961, "assistant", "Added.", "2026-12-13 04:00:05"),
            (962, "user", "Add a test", "2026-12-13 05:55:00"),                   # the queued run
            (963, "assistant", "Built.", "2026-12-13 05:55:00"),
            (964, "user", "Add a test to the phone", "2026-12-13 07:00:00")):      # typed, after
        conn.execute("INSERT INTO chat_log (id, role, content, session_id, source, created_at) "
                     "VALUES (?, ?, ?, ?, 'fox', ?)", (row_id, role, text, s, at))
    conn.commit()

    assert fox.refile_misfiled(conn) == {70: [962, 963]}
    assert [r[0] for r in conn.execute(
        "SELECT id FROM chat_log WHERE session_id = ? ORDER BY id", (s,))] == [960, 961, 964]


def test_ran_from_queue_reads_the_times():
    assert fox.ran_from_queue({"created_at": CREATED, "started_at": WAITED, "contract": ""})
    assert fox.ran_from_queue({"created_at": CREATED, "started_at": WAITED, "contract": None})
    assert not fox.ran_from_queue({"created_at": CREATED, "started_at": AT_ONCE, "contract": ""})
    assert not fox.ran_from_queue({"created_at": CREATED, "started_at": None, "contract": ""})
