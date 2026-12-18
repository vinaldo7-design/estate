"""DETERMINISTIC EVAL: the release gate's baseline and release record (decision 0014).

The gate reads each case's result from pytest's junit XML and closes on any
case that passed at the last open gate and fails now, even when the total is
unchanged. Every run appends a release record to <home>/releases.jsonl, and
the Evals page reads them back.
"""

from __future__ import annotations

import json

from estate.ops import observability, release_gate

JUNIT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest">
<testcase classname="evals.deterministic.test_a" name="test_one"/>
<testcase classname="evals.deterministic.test_a" name="test_two"><failure message="x"/></testcase>
<testcase classname="evals.deterministic.test_b" name="test_three[p]"><skipped/></testcase>
<testcase classname="evals.deterministic.test_b" name="test_four"><error message="y"/></testcase>
</testsuite></testsuites>"""


def _runner(plan):
    """A fake `run` that answers each deterministic run from `plan`, in turn."""
    plan = list(plan)

    def runner(suite, junit):
        code, cases = plan.pop(0)
        passed = sum(v == "pass" for v in cases.values())
        failed = sum(v == "fail" for v in cases.values())
        return code, {"passed": passed, "failed": failed}, cases
    return runner


def test_each_case_is_read_from_the_junit_xml(tmp_path):
    path = tmp_path / "junit.xml"
    path.write_text(JUNIT, encoding="utf-8")
    assert release_gate.cases_from_junit(path) == {
        "evals.deterministic.test_a::test_one": "pass",
        "evals.deterministic.test_a::test_two": "fail",
        "evals.deterministic.test_b::test_three[p]": "skip",
        "evals.deterministic.test_b::test_four": "fail"}
    assert release_gate.cases_from_junit(tmp_path / "missing.xml") == {}


def test_only_a_pass_that_became_a_fail_is_a_flip():
    before = {"a": "pass", "b": "fail", "c": "pass", "d": "skip"}
    after = {"a": "fail", "b": "fail", "c": "pass", "d": "fail", "e": "fail"}
    assert release_gate.flipped(before, after) == ["a"]


def test_a_flip_closes_the_gate_even_when_the_total_is_the_same(tmp_path):
    """Baseline: a passes, b fails (the exit code says ok, as an xfail would).
    Then a fails and b passes: same total, one flip, the gate closes."""
    runner = _runner([(0, {"a": "pass", "b": "skip"}), (0, {"a": "fail", "b": "pass"}),
                      (0, {"a": "fail", "b": "pass"})])
    commits = iter(["aaa1111", "bbb2222", "bbb2222"])
    assert release_gate.gate(tmp_path, runner, commit=lambda: next(commits)) == 0
    assert release_gate.gate(tmp_path, runner, commit=lambda: next(commits)) == 1
    # A closed gate keeps the old baseline, so the same tree stays closed.
    assert release_gate.gate(tmp_path, runner, commit=lambda: next(commits)) == 1
    baseline = json.loads((tmp_path / "gate_cases.json").read_text())
    assert baseline["commit"] == "aaa1111" and baseline["cases"]["a"] == "pass"


def test_every_run_appends_a_release_record_with_a_rollback(tmp_path, capsys):
    runner = _runner([(0, {"a": "pass"}), (0, {"a": "pass", "b": "pass"}), (1, {"a": "pass", "b": "fail"})])
    commits = iter(["aaa1111", "bbb2222", "ccc3333"])
    for _ in range(3):
        release_gate.gate(tmp_path, runner, commit=lambda: next(commits))
    rows = release_gate.releases(tmp_path)
    assert [r["commit"] for r in rows] == ["ccc3333", "bbb2222", "aaa1111"]
    assert [r["verdict"] for r in rows] == ["closed", "open", "open"]
    newest = rows[0]
    assert newest["deterministic"] == {"passed": 1, "failed": 1}
    assert newest["rollback"] == "git revert --no-edit bbb2222..ccc3333"
    assert rows[2]["rollback"] == ""
    assert set(newest) >= {"ran_at", "config_hash", "turns", "judge", "flipped"}
    assert set(newest["turns"]) == {"turns", "median_latency_ms", "median_tokens", "cost_per_turn_usd"}
    out = capsys.readouterr().out
    assert "before" in out and "tokens per turn" in out and "median latency ms" in out


def test_an_unread_result_keeps_the_baseline_and_a_skip_keeps_its_pass(tmp_path):
    runner = _runner([(0, {"a": "pass", "b": "pass"}), (0, {}), (0, {"a": "skip", "b": "pass"}),
                      (0, {"a": "fail", "b": "pass"})])
    for _ in range(3):
        assert release_gate.gate(tmp_path, runner, commit=lambda: "aaa1111") == 0
    assert json.loads((tmp_path / "gate_cases.json").read_text())["cases"] == {"a": "pass", "b": "pass"}
    assert release_gate.gate(tmp_path, runner, commit=lambda: "aaa1111") == 1   # a: pass, skip, fail


def test_the_comparison_prints_both_sides():
    before = {"deterministic": {"passed": 10, "failed": 0}, "turns": {"median_tokens": 900}}
    after = {"deterministic": {"passed": 11, "failed": 1}, "turns": {"median_tokens": 1200}}
    lines = release_gate.comparison(before, after).splitlines()
    assert lines[1].split() == ["passed", "10", "11"]
    assert lines[4].split() == ["tokens", "per", "turn", "900", "1200"]
    assert release_gate.comparison(None, after).splitlines()[1].split() == ["passed", "-", "11"]


def test_the_evals_page_lists_the_release_records(tmp_path):
    release_gate.gate(tmp_path, _runner([(0, {"a": "pass"})]), commit=lambda: "aaa1111")
    info = observability.evals_info(tmp_path)
    assert [r["commit"] for r in info["releases"]] == ["aaa1111"]
