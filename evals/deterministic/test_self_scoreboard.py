"""DETERMINISTIC EVAL — the scoreboard: one row per whole `make eval` run.

Alfred's self-memory (estate/runtime/selfmem.py) keeps every whole run of the
deterministic tier: when, which commit and branch, how many passed and failed,
which tests failed and how long it took. evals/conftest.py writes the row when
pytest ends, through evals/scoreboard.py. A filtered run is not a score for the
suite, so it is not recorded.
"""

from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

import pytest

from estate.runtime.selfmem import Refused
from evals import scoreboard
from evals.helpers import self_store as _store

OWNER = ("Morgan", "Vale")


def test_the_database_is_self_db_in_its_own_folder(tmp_path):
    _store(tmp_path)
    assert (tmp_path / "self" / "self.db").is_file()
    assert not (tmp_path / "state.db").exists()


def test_a_run_is_stored_with_every_field(tmp_path):
    store = _store(tmp_path)
    store.record_eval_run(passed=1687, failed=2, skipped=207,
                          failing=["evals/deterministic/test_a.py::test_one",
                                   "evals/deterministic/test_b.py::test_two"],
                          duration_s=48.368, commit="125785c", branch="alfred/scoreboard",
                          dirty=True, ran_at="2026-12-08T00:40:00+00:00")
    assert store.eval_runs() == [{
        "id": 1, "ran_at": "2026-12-08T00:40:00+00:00", "commit_sha": "125785c",
        "branch": "alfred/scoreboard", "dirty": True, "passed": 1687, "failed": 2,
        "skipped": 207, "duration_s": 48.37, "suite": "regression", "passing": [], "hashes": {},
        "failing": ["evals/deterministic/test_a.py::test_one",
                    "evals/deterministic/test_b.py::test_two"]}]


def test_runs_come_back_newest_first_and_survive_reopening(tmp_path):
    store = _store(tmp_path)
    for passed in (10, 11, 12):
        store.record_eval_run(passed=passed, failed=0)
    assert [r["passed"] for r in _store(tmp_path).eval_runs()] == [12, 11, 10]
    assert [r["passed"] for r in store.eval_runs(limit=2)] == [12, 11]


def test_a_run_without_counts_or_with_a_bad_commit_is_refused(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(Refused, match="whole number"):
        store.record_eval_run(passed=-1, failed=0)
    with pytest.raises(Refused, match="git hash"):
        store.record_eval_run(passed=1, failed=0, commit="not a hash")
    assert store.eval_runs() == []


def test_a_failing_test_id_with_a_person_in_its_parameters_loses_them(tmp_path):
    store = _store(tmp_path)
    store.record_eval_run(passed=0, failed=1,
                          failing=["evals/deterministic/test_mail.py::test_send[pat@example.com]"])
    assert store.eval_runs()[0]["failing"] == ["evals/deterministic/test_mail.py::test_send"]


# ---- which pytest runs count

def test_only_the_whole_unfiltered_suite_counts(tmp_path):
    suite = tmp_path / "evals" / "deterministic"
    suite.mkdir(parents=True)

    def whole(args, **kw):
        return scoreboard.is_whole_suite(args, tmp_path, suite=suite, **kw)

    assert whole(["evals/deterministic"])
    assert whole([str(suite)])
    assert not whole(["evals/deterministic/test_a.py"])
    assert not whole(["evals/deterministic::test_a"])
    assert not whole(["evals"])
    assert not whole(["evals/deterministic", "evals/judge"])
    assert not whole(["evals/deterministic"], keyword="scoreboard")
    assert not whole(["evals/deterministic"], markexpr="slow")
    assert not whole(["evals/deterministic"], collect_only=True)
    assert not whole(["evals/deterministic"], last_failed=True)
    assert not whole(["evals/deterministic"], max_fail=1)


def _repo(path: Path) -> Path:
    path.mkdir()
    for args in (["init", "-q", "-b", "alfred/scoreboard"],
                 ["-c", "user.name=T", "-c", "user.email=t@example.com",
                  "commit", "-q", "--allow-empty", "-m", "first"]):
        subprocess.run(["git", *args], cwd=path, check=True)
    return path


def test_record_writes_pytests_counts_with_the_commit_and_branch(tmp_path):
    repo, home = _repo(tmp_path / "repo"), tmp_path / "home"
    home.mkdir()
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=repo,
                          capture_output=True, text=True, check=True).stdout.strip()
    (repo / "new.txt").write_text("uncommitted")
    scoreboard.record(home, {"passed": ["a", "b", "c"], "failed": ["t.py::test_x"],
                             "error": ["t.py::test_y"], "skipped": ["s"]},
                      duration_s=3.0, root=repo, owner=OWNER)
    run = _store(home).eval_runs()[0]
    assert (run["passed"], run["failed"], run["skipped"]) == (3, 2, 1)
    assert run["failing"] == ["t.py::test_x", "t.py::test_y"]
    assert (run["commit_sha"], run["branch"], run["dirty"]) == (head, "alfred/scoreboard", True)
    assert run["duration_s"] == 3.0


def _item(marked: bool):
    from types import SimpleNamespace
    return SimpleNamespace(get_closest_marker=lambda name: object() if marked and name == "capability" else None)


def test_the_regression_suite_leaves_capability_tests_out_and_the_flag_keeps_only_them():
    """Decision 0012: `make eval`, CI and a bare pytest are the regression
    suite; `--capability` runs the tests expected to fail today."""
    plain, marked = _item(False), _item(True)
    assert scoreboard.split_suite([plain, marked], capability=False) == ([plain], [marked])
    assert scoreboard.split_suite([plain, marked], capability=True) == ([marked], [plain])


def test_the_conftest_leaves_an_explicit_marker_expression_alone_and_survives_no_option():
    """`-m capability` chooses for itself; a bare `pytest` from the repo root
    has no --capability option registered, and must not abort collection."""
    from types import SimpleNamespace

    from evals import conftest

    plain, marked = _item(False), _item(True)

    def config(markexpr):
        def getoption(name, default=None):
            if default is None:
                raise ValueError(name)
            return default
        return SimpleNamespace(option=SimpleNamespace(markexpr=markexpr), getoption=getoption,
                               hook=SimpleNamespace(pytest_deselected=lambda items: None))
    items = [plain, marked]
    conftest.pytest_collection_modifyitems(config("capability"), items)
    assert items == [plain, marked]
    conftest.pytest_collection_modifyitems(config(""), items)
    assert items == [plain]


def test_a_capability_run_is_kept_apart_from_the_regression_trend(tmp_path):
    store = _store(tmp_path)
    store.record_eval_run(passed=10, failed=0)
    store.record_eval_run(passed=1, failed=2, suite="capability",
                          passing=["evals/deterministic/test_c.py::test_one"])
    assert [r["passed"] for r in store.eval_runs()] == [10]
    (run,) = store.eval_runs(suite="capability")
    assert (run["suite"], run["passing"], run["failed"]) == (
        "capability", ["evals/deterministic/test_c.py::test_one"], 2)
    with pytest.raises(Refused, match="suite"):
        store.record_eval_run(passed=1, failed=0, suite="smoke")


def test_a_capability_test_passing_five_runs_in_a_row_is_ready_to_graduate(tmp_path):
    store = _store(tmp_path)
    steady, late = "t.py::test_steady", "t.py::test_late"
    store.record_eval_run(passed=1, failed=1, suite="capability", passing=[steady])
    for _ in range(4):
        store.record_eval_run(passed=2, failed=0, suite="capability", passing=[steady, late])
    assert store.ready_to_graduate() == [steady]    # late has passed only 4 in a row
    store.record_eval_run(passed=2, failed=0, suite="capability", passing=[steady, late])
    assert store.ready_to_graduate() == [late, steady]
    store.record_eval_run(passed=1, failed=1, suite="capability", passing=[steady])
    assert store.ready_to_graduate() == [steady]


def test_record_stores_a_capability_runs_passing_ids(tmp_path):
    scoreboard.record(tmp_path, {"passed": ["c.py::test_a"], "failed": ["c.py::test_b"]}, 1.0,
                      root=_repo(tmp_path / "repo"), owner=OWNER, suite="capability")
    (run,) = _store(tmp_path).eval_runs(suite="capability")
    assert (run["passing"], run["failing"]) == (["c.py::test_a"], ["c.py::test_b"])
    assert scoreboard.pass_rate({"passed": ["a"], "failed": ["b", "c"], "error": ["d"]}) == (
        "capability: 1 of 4 passed (25%)")


def test_the_red_scoreboard_nudge_ignores_capability_runs(tmp_path):
    from datetime import UTC, datetime

    from estate.runtime import scheduler
    store = _store(tmp_path)
    store.record_eval_run(passed=10, failed=0)
    store.record_eval_run(passed=0, failed=3, suite="capability")
    assert scheduler.scoreboard_red(tmp_path, datetime.now(UTC)) == []


def test_the_alfred_page_gets_the_capability_runs_and_the_graduates(tmp_path):
    from estate.ops import self_view
    store = _store(tmp_path)
    for _ in range(5):
        store.record_eval_run(passed=1, failed=0, suite="capability", passing=["t.py::test_x"])
    store.record_eval_run(passed=9, failed=0)
    data = self_view.payload(tmp_path, owner=OWNER)
    assert [r["passed"] for r in data["runs"]] == [9]
    assert len(data["capability"]["runs"]) == 5
    assert data["capability"]["ready"] == ["t.py::test_x"]


# ---- the flaky detector (decision 0012)

A, B = "evals/deterministic/test_a.py", "evals/deterministic/test_b.py"


def test_red_then_green_with_the_file_unchanged_is_flaky(tmp_path):
    store = _store(tmp_path)
    store.record_eval_run(passed=9, failed=2, failing=[f"{A}::test_one", f"{B}::test_two"],
                          hashes={A: "aaaa", B: "bbbb"})
    store.record_eval_run(passed=11, failed=0, hashes={A: "aaaa", B: "b222"})
    assert store.flaky() == [{"test": f"{A}::test_one", "red_run": 1, "green_run": 2, "times": 1}]


def test_a_test_that_stays_red_or_a_run_without_hashes_is_not_flaky(tmp_path):
    store = _store(tmp_path)
    store.record_eval_run(passed=1, failed=1, failing=[f"{A}::test_one"], hashes={A: "aaaa"})
    store.record_eval_run(passed=1, failed=1, failing=[f"{A}::test_one"], hashes={A: "aaaa"})
    store.record_eval_run(passed=2, failed=0)        # a row from before the hashes
    assert store.flaky() == []


def test_a_flake_counts_each_time_and_capability_runs_are_their_own_suite(tmp_path):
    store = _store(tmp_path)
    for _ in range(2):
        store.record_eval_run(passed=1, failed=1, failing=[f"{A}::test_one"], hashes={A: "aaaa"})
        store.record_eval_run(passed=2, failed=0, hashes={A: "aaaa"})
    store.record_eval_run(passed=0, failed=1, suite="capability", failing=[f"{B}::test_c"], hashes={B: "b"})
    assert store.flaky() == [{"test": f"{A}::test_one", "red_run": 3, "green_run": 4, "times": 2}]
    assert store.flaky(suite="capability") == []


def test_record_hashes_this_runs_failing_files_and_the_last_runs(tmp_path):
    repo = _repo(tmp_path / "repo")
    (repo / "t_a.py").write_text("one")
    (repo / "t_b.py").write_text("two")
    scoreboard.record(tmp_path, {"passed": ["x"], "failed": ["t_a.py::test_one"]}, 1.0, root=repo, owner=OWNER)
    scoreboard.record(tmp_path, {"passed": ["x"], "failed": ["t_b.py::test_two"]}, 1.0, root=repo, owner=OWNER)
    first, second = reversed(_store(tmp_path).eval_runs())
    assert set(first["hashes"]) == {"t_a.py"}
    assert set(second["hashes"]) == {"t_a.py", "t_b.py"}      # t_a.py failed the run before
    assert second["hashes"]["t_a.py"] == first["hashes"]["t_a.py"]
    assert _store(tmp_path).flaky()[0]["test"] == "t_a.py::test_one"


def test_the_alfred_page_gets_the_flaky_list(tmp_path):
    from estate.ops import self_view
    store = _store(tmp_path)
    store.record_eval_run(passed=1, failed=1, failing=[f"{A}::test_one"], hashes={A: "aaaa"})
    store.record_eval_run(passed=2, failed=0, hashes={A: "aaaa"})
    assert [f["test"] for f in self_view.payload(tmp_path, owner=OWNER)["flaky"]] == [f"{A}::test_one"]


def test_recording_a_run_imports_no_journal(tmp_path):
    """A test run from a workshop branch must not import that branch's
    unmerged journal into the real self.db."""
    scoreboard.record(tmp_path, {"passed": ["a"]}, 1.0, root=_repo(tmp_path / "repo"), owner=OWNER)
    conn = sqlite3.connect(tmp_path / "self" / "self.db")
    assert conn.execute("SELECT count(*) FROM journal").fetchone()[0] == 0
    conn.close()
