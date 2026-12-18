"""DETERMINISTIC EVAL: each test's last result in self.db, its JSON export, and the self card's line (decision 0014).

A whole `make eval` run writes one row per test (its last result, the commit
and the date) into self.db's `test_results`, replacing the run before, and
exports them to <home>/self/scoreboard.json. The self card cites the run.
"""

from __future__ import annotations

import json

import pytest

from estate.runtime import self_card
from estate.runtime.selfmem import Refused, SelfMemory
from evals import scoreboard

OWNER = ("Morgan",)


def _store(home):
    return SelfMemory(home, journal_dir=None, owner=OWNER)


def test_each_test_keeps_only_its_last_result(tmp_path):
    store = _store(tmp_path)
    store.record_test_results({"t.py::a": "pass", "t.py::b": "fail"}, commit="aaa1111",
                              ran_at="2026-12-07T10:00:00+00:00")
    store.record_test_results({"t.py::b": "pass", "t.py::c": "skip"}, commit="bbb2222",
                              ran_at="2026-12-08T10:00:00+00:00")
    assert store.test_results() == [
        {"test": "t.py::a", "result": "pass", "commit": "aaa1111", "date": "2026-12-07"},
        {"test": "t.py::b", "result": "pass", "commit": "bbb2222", "date": "2026-12-08"},
        {"test": "t.py::c", "result": "skip", "commit": "bbb2222", "date": "2026-12-08"}]
    assert store.test_results("capability") == []


def test_a_bad_result_or_a_private_id_is_refused_or_cut(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(Refused, match="pass, fail or skip"):
        store.record_test_results({"t.py::a": "maybe"})
    store.record_test_results({"t.py::test_x[morgan]": "pass"})
    assert [r["test"] for r in store.test_results()] == ["t.py::test_x"]


def test_cut_ids_keep_the_worst_result_and_a_whole_run_drops_deleted_tests(tmp_path):
    store = _store(tmp_path)
    store.record_test_results({"t.py::x[morgan-a]": "fail", "t.py::x[morgan-b]": "pass", "t.py::old": "pass"})
    assert {r["test"]: r["result"] for r in store.test_results()} == {"t.py::x": "fail", "t.py::old": "pass"}
    store.record_test_results({"t.py::x": "pass"}, replace=True)
    assert [r["test"] for r in store.test_results()] == ["t.py::x"]


def test_a_whole_run_records_every_test_and_writes_the_export(tmp_path):
    scoreboard.record(tmp_path, {"passed": ["t.py::a", "t.py::b"], "failed": ["t.py::c"],
                                 "skipped": ["t.py::d"]}, 2.0, owner=OWNER)
    store = _store(tmp_path)
    assert {r["test"]: r["result"] for r in store.test_results()} == {
        "t.py::a": "pass", "t.py::b": "pass", "t.py::c": "fail", "t.py::d": "skip"}
    data = json.loads((tmp_path / "self" / "scoreboard.json").read_text())
    assert data["run"]["passed"] == 2 and data["run"]["failing"] == ["t.py::c"]
    assert {t["test"] for t in data["tests"]} == {"t.py::a", "t.py::b", "t.py::c", "t.py::d"}
    assert set(data["tests"][0]) == {"test", "result", "commit", "date"}


def test_the_self_card_cites_the_latest_run(tmp_path):
    run = {"ran_at": "2026-12-08T10:00:00+00:00", "commit_sha": "abc1234", "passed": 2213,
           "failed": 4, "failing": ["a.py::x", "b.py::y", "c.py::z", "d.py::w"]}
    line = self_card.scoreboard_line(run)
    assert line.startswith("Scoreboard (last make eval, 2026-12-08, commit abc1234): 2213 passed, 4 failing")
    assert "a.py::x, b.py::y, c.py::z and 1 more" in line
    assert self_card.scoreboard_line(None) == ""
    (tmp_path / "AGENTS.md").write_text("# A\n\nThe repo.\n", encoding="utf-8")
    card = self_card.build(tmp_path, [], run)
    assert "2213 passed" in card and len(card) <= self_card.MAX_CHARS
