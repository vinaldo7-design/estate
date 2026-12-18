"""A built slice is stored with its clocks and tokens (decision 0151), offline,
with stub workers that write the usage ledger as real ones do."""
from __future__ import annotations

import subprocess
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from estate.db import connect
from estate.loop import plan_route
from estate.runtime import job_spend, jobs, pool, tree


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "fox"
    r.mkdir()
    _git(r, "init", "-q", "-b", "fox-branch")
    _git(r, "config", "user.email", "fox@example.test")
    _git(r, "config", "user.name", "Fox")
    (r / "a.txt").write_text("a\n")
    _git(r, "add", ".")
    _git(r, "commit", "-qm", "start")
    return r


def _build(repo, home, monkeypatch, usage):
    """Run Fox's build_slices tool on one slice, with a job on the bench. The
    stub worker and reviewer each write `usage[role]` to the ledger, if given.
    Returns (the tool's report, the stored slice rows)."""
    home.mkdir()
    conn = connect(home)
    job = jobs.create(conn, "Build it in slices", model=jobs.FABLE)
    jobs.move(conn, job, jobs.BUILDING)
    conn.close()

    def spend(name, role):
        if role in usage:
            pool._usage_row(home, plan_route.PROVIDER, jobs.SONNET, name, usage[role])

    def worker(app, home):
        def build(path, sl, model, why):
            (path / sl["files"][0]).write_text(model)
            spend(sl["name"], "worker")
            return 4
        return build

    def reviewer(app, home):
        def review(path, sl, diff):
            spend(f"{sl['name']}-review", "review")
            return True, "APPROVE"
        return review

    monkeypatch.setattr(tree, "worker", worker)
    monkeypatch.setattr(tree, "reviewer", reviewer)
    monkeypatch.setattr(tree, "slice_test", lambda path, sl: True)
    app = SimpleNamespace(client=object(), settings=SimpleNamespace(provider=plan_route.PROVIDER))
    test = "evals/deterministic/test_api.py"
    said = tree.tools(app, home, repo, suite=lambda path: True).get("build_slices").fn(
        slices=[{"name": "api", "files": ["api.txt", test], "done": "api is written",
                 "test": f"{test}::test_it"}])
    conn = connect(home)
    rows = jobs.slices(conn, job)
    conn.close()
    return said, rows


def _assert_clocks(row, before):
    started, ended = (datetime.fromisoformat(row[k]) for k in ("started_at", "ended_at"))
    assert started.utcoffset() == ended.utcoffset() == timedelta(0)
    assert started.microsecond == ended.microsecond == 0
    assert before.replace(microsecond=0) <= started <= ended <= datetime.now(UTC)


def test_a_built_slice_is_stored_with_its_clocks_and_tokens(repo, tmp_path, monkeypatch):
    before = datetime.now(UTC)
    said, (row,) = _build(repo, tmp_path / "home", monkeypatch, {
        "worker": {"in": 1000, "out": 200, "cached": 600},
        "review": {"in": 300, "out": 40, "cached": 100}})
    assert "api: merged" in said
    _assert_clocks(row, before)
    assert (row["tokens_in"], row["tokens_out"], row["tokens_cached"]) == (1300, 240, 700)


def test_cached_stays_null_when_no_ledger_row_carried_it(repo, tmp_path, monkeypatch):
    _, (row,) = _build(repo, tmp_path / "home", monkeypatch, {"worker": {"in": 1000, "out": 200}})
    assert (row["tokens_in"], row["tokens_out"], row["tokens_cached"]) == (1000, 200, None)


def test_a_slice_with_no_ledger_rows_has_real_clocks_and_null_tokens(repo, tmp_path, monkeypatch):
    before = datetime.now(UTC)
    said, (row,) = _build(repo, tmp_path / "home", monkeypatch, {})
    assert "api: merged" in said
    _assert_clocks(row, before)
    assert (row["tokens_in"], row["tokens_out"], row["tokens_cached"]) == (None, None, None)


def test_a_ledger_read_that_fails_never_fails_the_build(repo, tmp_path, monkeypatch):
    def broken(*args):
        raise RuntimeError("the ledger broke")

    monkeypatch.setattr(job_spend, "slice_tokens", broken)
    said, (row,) = _build(repo, tmp_path / "home", monkeypatch, {"worker": {"in": 1, "out": 1}})
    assert "api: merged" in said and row["ended_at"]
    assert (row["tokens_in"], row["tokens_out"], row["tokens_cached"]) == (None, None, None)


def test_a_slice_whose_build_blew_up_still_has_its_clocks(repo, tmp_path, monkeypatch):
    def blow_up(*args):
        raise RuntimeError("the worktree went away")

    monkeypatch.setattr(tree, "build_one", blow_up)
    before = datetime.now(UTC)
    _, (row,) = _build(repo, tmp_path / "home", monkeypatch, {})
    assert row["verdict"] == tree.BACK
    _assert_clocks(row, before)


def test_a_slice_may_not_take_the_reviewers_ending():
    """Slice a's tokens count writer:a-review, so no slice may be named a-review."""
    with pytest.raises(tree.Refused, match="-review"):
        tree.split([{"name": "a-review", "files": ["a.py"], "done": "it works",
                     "test": "evals/deterministic/test_a.py::test_a"}])
