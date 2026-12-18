"""Decision 0081: the release gate reads Fox's build speed. Over his last
finished builds the median must be under 8 minutes and 80 steps, with at
most one full eval run; fewer than 3 builds never close the gate."""
from __future__ import annotations

from estate.ops import release_gate, workshop_stats


def _rows(n, minutes=5.0, steps=40, full=1, agent="fox", finished=True):
    return [{"agent": agent, "finished": finished, "minutes": minutes, "steps": steps,
             "full_evals": full, "start": "2026-12-12T09:00:00+00:00"} for _ in range(n)]


def test_fast_builds_pass_and_slow_ones_fail():
    assert workshop_stats.build_gate(_rows(5))["ok"] is True
    slow = workshop_stats.build_gate(_rows(5, minutes=12.5, steps=120, full=3))
    assert slow["ok"] is False and len(slow["reasons"]) == 3
    assert "12.5 min" in slow["reasons"][0]


def test_only_foxs_finished_builds_count_and_few_never_close_it():
    rows = _rows(2) + _rows(9, minutes=30, agent="alfred") + _rows(4, minutes=30, finished=False)
    verdict = workshop_stats.build_gate(rows)
    assert verdict["ok"] is None and verdict["builds"] == 2


def test_the_last_ten_are_read():
    verdict = workshop_stats.build_gate(_rows(20, minutes=30) + _rows(10))
    assert verdict["ok"] is True and verdict["builds"] == 10


def test_a_slow_build_record_closes_the_release_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(release_gate, "build_verdict",
                        lambda home: workshop_stats.build_gate(_rows(5, minutes=9)))
    runner = lambda suite, junit: (0, {"passed": 1, "failed": 0}, {"a::b": "pass"})  # noqa: E731
    assert release_gate.gate(tmp_path, runner=runner, commit=lambda: "abc") == 1
    monkeypatch.setattr(release_gate, "build_verdict",
                        lambda home: workshop_stats.build_gate(_rows(1)))
    assert release_gate.gate(tmp_path, runner=runner, commit=lambda: "abd") == 0


def test_the_plans_own_phase_builds_are_not_read():
    old = [{**r, "start": "2026-12-10T12:04:00+00:00"} for r in _rows(5, minutes=17, steps=194)]
    assert workshop_stats.build_gate(old)["ok"] is None
