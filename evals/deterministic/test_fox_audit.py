"""Fox's overnight audit (decision 0079), on fixture logs: proposals by rule,
ranked by evidence, no message text in the report, nothing in self.db."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from estate.runtime import audit, scheduler

AT = datetime(2026, 12, 13, 3, 0, tzinfo=UTC)   # a Sunday: the weekly ranking runs too


def _turn(i, agent="alfred", ms=4000, errors=0, exit_reason="end_turn", hours_ago=2):
    return {"turn_id": f"t{i}", "ts": (AT - timedelta(hours=hours_ago)).isoformat(), "agent": agent,
            "latency_ms": ms, "tool_errors": errors, "exit": {"reason": exit_reason}, "gate": "retrieve",
            "user_message": "SECRET: remind me about the watch for dad"}


def test_proposals_follow_the_evidence_strongest_first(tmp_path):
    turns = ([_turn(i, ms=30_000) for i in range(4)] + [_turn(9, "fox", errors=5)]
             + [_turn(10, exit_reason="max_iterations (40)")] + [_turn(11, ms=90_000, hours_ago=30)])
    lessons = [{"id": 3, "text": "Run the suite once before a PR.", "evidence": "Job 1.\nJob 4."},
               {"id": 4, "text": "One piece is not enough.", "evidence": "Job 2."}]
    path, proposals = audit.run(tmp_path, AT, turns=turns, runs=[{"id": 7, "passed": 10, "failed": 2}],
                                lessons=lessons)
    titles = [p.title for p in proposals]
    assert titles[0] == "The eval scoreboard is red"                       # 2 failing x 3
    assert "Tool calls fail in Fox's turns" in titles
    assert "Alfred's replies are slow" in titles and "Turns hit the step limit" in titles
    assert "Confirm a lesson: Run the suite once before a PR." in titles
    assert not any("One piece" in t for t in titles)
    text = path.read_text()
    assert path.parent == tmp_path / "agents" / "fox" / "audits" and "/fox " in text
    assert "SECRET" not in text and "watch" not in text                    # turns are counted, not read
    assert "Alfred: 5 turns" in text                                       # the 30-hour-old turn is out


def test_a_quiet_day_proposes_nothing_and_writes_nothing_to_self_db(tmp_path):
    path, proposals = audit.run(tmp_path, AT, turns=[_turn(1)], runs=[], lessons=[])
    text = path.read_text()
    assert proposals == [] and "The house is in order" in text and "Alfred: 1 turns" in text
    audit.run(tmp_path, AT, turns=[], runs=[], lessons=[])
    assert "- No turns in the last day." in (tmp_path / "agents" / "fox" / "audits" / "2026-12-13.md").read_text()
    assert not (tmp_path / "self" / "self.db").exists()


def test_the_audit_is_a_daily_check_that_nudges_once(tmp_path, monkeypatch):
    assert scheduler.BUILTINS["fox_audit"][0] == 24 * 60
    monkeypatch.setattr(audit, "gather", lambda home, at, **kw: {
        "turns": [_turn(i, ms=30_000) for i in range(3)], "latest_run": None, "lessons": []})
    (finding,) = scheduler.fox_audit(tmp_path, AT)
    assert finding.key == "fox-audit:2026-12-13" and "Alfred's replies are slow" in finding.text


# ---- the build tree in the audit (Mr Nair, 2026-12-11) ---------------------------

def test_the_audit_reads_the_build_tree_and_proposes_routing_splits_and_briefs(tmp_path):
    tree = [{"job": 9, "name": "api", "model": "claude-opus-5-5", "minutes": 4, "step_ups": 1, "verdict": "merged", "tokens": 1000},
            {"job": 9, "name": "ui", "model": "claude-opus-5-5", "minutes": 5, "step_ups": 1, "verdict": "merged", "tokens": 2000},
            {"job": 9, "name": "docs", "model": "claude-haiku-5-5", "minutes": 3, "step_ups": 0, "verdict": "back_to_fox",
             "reason": "test failed", "tokens": 300},
            {"job": 9, "name": "evals", "model": "claude-sonnet-5-5", "minutes": 30, "step_ups": 0, "verdict": "not_merged",
             "reason": "conflict", "tokens": 9000}]
    path, proposals = audit.run(tmp_path, AT, turns=[], runs=[], lessons=[], recipes={"stale": [], "detours": []}, tree=tree)
    titles = {p.title for p in proposals}
    assert {"Route slices like these one size up from the start", "Split the slowest slices narrower",
            "Write sharper slice briefs"} <= titles
    text = path.read_text()
    assert "## The build tree" in text and "Job 9: 4 slices, 2 merged, 42 worker minutes, 12,300 tokens, 2 step-ups." in text
