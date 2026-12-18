"""DETERMINISTIC EVAL -- each of Gordon's checks opens and closes a case (decision 0218).

A fail or cannot_tell opens a case for its check, subject and item; a later
pass closes it, with the time of each, in the same write as the verdict. The
rule matches the one the Precinct already derives from verdict order.
"""

from __future__ import annotations

from estate.runtime.gordon import store


def test_a_fail_opens_a_case_and_a_later_pass_closes_it(tmp_path):
    failed = store.record(tmp_path, "review", "PR 41", store.FAIL, deterministic=True)
    (case,) = store.cases(tmp_path)
    assert case["status"] == "open" and case["opened_by"] == failed
    assert case["opened_at"] and case["closed_at"] is None

    passed = store.record(tmp_path, "review", "PR 41", store.PASS, deterministic=True)
    (case,) = store.cases(tmp_path)
    assert case["status"] == "closed" and case["closed_by"] == passed
    assert case["closed_at"] >= case["opened_at"]


def test_a_second_fail_does_not_open_a_second_case(tmp_path):
    store.record(tmp_path, "eval", "nightly", store.FAIL, deterministic=True)
    store.record(tmp_path, "eval", "nightly", store.CANNOT_TELL, deterministic=True)
    assert len(store.cases(tmp_path, status="open")) == 1


def test_a_pass_with_nothing_open_opens_nothing(tmp_path):
    store.record(tmp_path, "claim", "t_1", store.PASS, deterministic=True)
    assert store.cases(tmp_path) == []


def test_cases_are_kept_per_item(tmp_path):
    store.record(tmp_path, "review", "PR 7", store.FAIL, deterministic=True, item="done 1")
    store.record(tmp_path, "review", "PR 7", store.FAIL, deterministic=True, item="done 2")
    store.record(tmp_path, "review", "PR 7", store.PASS, deterministic=True, item="done 1")
    states = {c["item"]: c["status"] for c in store.cases(tmp_path)}
    assert states == {"done 1": "closed", "done 2": "open"}


def test_the_average_time_to_close_is_read_from_closed_cases():
    rows = [{"status": "closed", "opened_at": "2026-12-12T09:00:00+00:00",
             "closed_at": "2026-12-12T09:30:00+00:00"},
            {"status": "closed", "opened_at": "2026-12-12T10:00:00+00:00",
             "closed_at": "2026-12-12T11:30:00+00:00"},
            {"status": "open", "opened_at": "2026-12-12T08:00:00+00:00", "closed_at": None}]
    assert store.average_minutes_to_close(rows) == 60.0
    assert store.average_minutes_to_close([]) is None
