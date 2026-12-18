"""DETERMINISTIC EVAL: the release gate's edges (decision 0043).

test_release_gate.py pins the baseline and the release record. This pins the
rest: how a suite's counts are read, the judge's three verdicts, a broken
baseline or release log, an unknown commit, and turn stats that must never
fail the gate. No pytest subprocess runs here; `run` is given a fake.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from estate.ops import observability, release_gate


def _runner(det, judge=()):
    """A fake `run`: each deterministic run answers from `det`, each judge run
    with the next exit code in `judge`."""
    det, judge = list(det), list(judge)

    def runner(suite, junit):
        if suite == "judge":
            return judge.pop(0), {"passed": 3, "failed": 0}, {}
        code, cases = det.pop(0)
        return code, {"passed": sum(v == "pass" for v in cases.values()),
                      "failed": sum(v == "fail" for v in cases.values())}, cases
    return runner


def _gate(home, runner, sha="aaa1111", **kw):
    return release_gate.gate(home, runner, commit=lambda: sha, **kw)


# --- reading a suite ---------------------------------------------------------

def test_a_broken_junit_file_reads_as_no_cases(tmp_path):
    path = tmp_path / "junit.xml"
    path.write_text("<testsuites><testcase", encoding="utf-8")
    assert release_gate.cases_from_junit(path) == {}


def test_run_reads_the_counts_and_the_cases(monkeypatch, tmp_path, capsys):
    junit = tmp_path / "junit.xml"

    def fake_run(cmd, **kw):
        assert f"--junitxml={junit}" in cmd
        junit.write_text('<testsuites><testcase classname="c" name="t"/></testsuites>',
                         encoding="utf-8")
        return SimpleNamespace(returncode=1, stdout="2 failed, 40 passed in 3.1s\n", stderr="")

    monkeypatch.setattr(release_gate.subprocess, "run", fake_run)
    assert release_gate.run("deterministic", junit) == (1, {"passed": 40, "failed": 2}, {"c::t": "pass"})
    capsys.readouterr()


def test_a_run_with_no_summary_line_counts_zero(monkeypatch, capsys):
    monkeypatch.setattr(release_gate.subprocess, "run", lambda cmd, **kw: SimpleNamespace(
        returncode=4, stdout="ERROR: file or directory not found\n", stderr=""))
    assert release_gate.run("judge") == (4, {"passed": 0, "failed": 0}, {})
    capsys.readouterr()


# --- the verdicts ------------------------------------------------------------

def test_a_failing_exit_code_closes_the_gate_without_a_flip(tmp_path, capsys):
    assert _gate(tmp_path, _runner([(1, {"a": "pass"})])) == 1
    assert not (tmp_path / "gate_cases.json").exists()
    record = release_gate.releases(tmp_path)[0]
    assert (record["verdict"], record["judge"], record["flipped"]) == ("closed", "not run", [])
    report = json.loads((tmp_path / "eval_report.json").read_text(encoding="utf-8"))
    assert (report["deterministic"], report["judge"]) == ("fail", "not run")
    assert "GATE CLOSED" in capsys.readouterr().out


def test_the_judge_runs_after_a_pass_and_its_failure_closes_the_gate(tmp_path, capsys):
    runner = _runner([(0, {"a": "pass"}), (0, {"a": "pass"})], judge=[0, 1])
    assert _gate(tmp_path, runner, "aaa1111", judge=True) == 0
    assert _gate(tmp_path, runner, "bbb2222", judge=True) == 1
    rows = release_gate.releases(tmp_path)
    assert [r["verdict"] for r in rows] == ["closed", "open"]
    assert rows[0]["judge"] == {"passed": 3, "failed": 0}
    assert "judge scores below threshold" in capsys.readouterr().out
    # A closed gate leaves the baseline at the last open one.
    assert json.loads((tmp_path / "gate_cases.json").read_text(encoding="utf-8"))["commit"] == "aaa1111"


def test_without_a_key_the_judge_is_skipped_and_says_so(tmp_path, capsys):
    assert _gate(tmp_path, _runner([(0, {"a": "pass"})])) == 0
    assert release_gate.releases(tmp_path)[0]["judge"] == "skipped"
    assert "judge suite skipped" in capsys.readouterr().out


def test_no_rollback_when_the_last_open_gate_is_this_commit_or_the_commit_is_unknown(tmp_path, capsys):
    runner = _runner([(0, {"a": "pass"}), (1, {"a": "fail"}), (1, {"a": "fail"})])
    _gate(tmp_path, runner, "aaa1111")
    _gate(tmp_path, runner, "aaa1111")
    _gate(tmp_path, runner, "")
    assert [r["rollback"] for r in release_gate.releases(tmp_path)] == ["", "", ""]
    capsys.readouterr()


# --- broken files ------------------------------------------------------------

def test_an_unreadable_baseline_counts_as_none(tmp_path, capsys):
    """Valid JSON of the wrong shape used to crash the gate on `.get`."""
    for bad in ("{broken", "[]", '"text"', '{"cases": [1, 2]}'):
        (tmp_path / "gate_cases.json").write_text(bad, encoding="utf-8")
        assert _gate(tmp_path, _runner([(0, {"a": "fail"})])) == 0, bad
        kept = json.loads((tmp_path / "gate_cases.json").read_text(encoding="utf-8"))
        assert kept["cases"] == {"a": "fail"}, bad
    capsys.readouterr()


def test_releases_keep_only_records_and_a_missing_file_is_empty(tmp_path):
    assert release_gate.releases(tmp_path) == []
    (tmp_path / "releases.jsonl").write_text(
        '{"commit": "a"}\nnot json\n[1, 2]\n"text"\n\n{"commit": "b"}\n', encoding="utf-8")
    assert [r["commit"] for r in release_gate.releases(tmp_path)] == ["b", "a"]
    assert [r["commit"] for r in release_gate.releases(tmp_path, 1)] == ["b"]


def test_a_release_log_with_a_stray_line_does_not_stop_the_gate(tmp_path, capsys):
    (tmp_path / "releases.jsonl").write_text('[1]\n"open"\n', encoding="utf-8")
    assert _gate(tmp_path, _runner([(0, {"a": "pass"})])) == 0
    capsys.readouterr()


# --- turn stats --------------------------------------------------------------

def test_turn_stats_on_an_empty_home_are_blank(tmp_path):
    assert release_gate.turn_stats(tmp_path) == {
        "turns": 0, "config_hash": None, "median_latency_ms": None,
        "median_tokens": None, "cost_per_turn_usd": None}


def test_turn_stats_never_fail_the_gate_on_a_broken_trace(tmp_path, monkeypatch, capsys):
    def boom(home):
        raise RuntimeError("bad trace")

    monkeypatch.setattr(observability, "read_events", boom)
    assert release_gate.turn_stats(tmp_path)["turns"] == 0
    assert "turn stats not read: bad trace" in capsys.readouterr().err


def test_turn_stats_read_only_the_latest_turns(tmp_path, monkeypatch):
    turns = [{"config_hash": "h1"}, {"config_hash": "h2"}, {"config_hash": "h3"}]
    built = {"h2": {"latency_ms": 100, "tokens_in": 10, "tokens_out": 5, "usd": 0.01},
             "h3": {"latency_ms": 300, "tokens_in": 30, "tokens_out": 5, "usd": 0.03}}
    monkeypatch.setattr(observability, "read_events", lambda home: ([], [], []))
    monkeypatch.setattr(observability, "group_turns", lambda events: turns)
    monkeypatch.setattr(observability, "build_turn", lambda t: built[t["config_hash"]])
    assert release_gate.turn_stats(tmp_path, limit=2) == {
        "turns": 2, "config_hash": "h3", "median_latency_ms": 200,
        "median_tokens": 25, "cost_per_turn_usd": 0.02}
