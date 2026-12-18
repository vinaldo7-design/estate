"""Gordon's gate, case closing and the nightly sourcing check (decisions 0233, 0247).

Since decision 0247 the gate has two outcomes, decided in review_gate.py:
problems fail the check (a Done means line not met, a test deleted or
switched off, a test newly failing, a failing CI check) and everything else
is a note on the owner's card (a line he could not tell, a permission
change, a protected or out-of-scope file, a moved test). Held cards ("look",
"signoff") from before it are the owner's to approve like any other.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from estate.runtime import approvals, review_gate, scheduler, ship
from estate.runtime.gordon import store

DIFFS = Path(__file__).parent / "gordon_diffs"


def _diff(path: str, *added: str) -> str:
    body = "".join(f"+{line}\n" for line in added)
    return (f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
            f"@@ -1,0 +1,{len(added)} @@\n{body}")


def _result(*verdicts, flags=None):
    lines = {n: {"verdict": v, "reason": f"the reason for {n}", "evidence": [], "deterministic": False}
             for n, v in enumerate(verdicts, 1)}
    return {"lines": lines, "flags": flags or {}}


# ---- the gate --------------------------------------------------------------

def test_a_line_he_could_not_tell_is_a_note_not_a_hold():
    gate, note = review_gate.gate_of(_result("pass", "cannot_tell"), "")
    assert gate == review_gate.PASS
    assert "I could not confirm Done means line 2" in note and "the reason for 2" in note


def test_a_failed_line_still_blocks_beside_a_cannot_tell():
    assert review_gate.gate_of(_result("fail", "cannot_tell"), "")[0] == review_gate.BLOCK


def test_a_permission_change_alone_is_a_note_for_the_owner():
    gate, note = review_gate.gate_of(_result("pass"), _diff("estate/runtime/ladder.py", "X = 1"))
    assert gate == review_gate.PASS
    assert "Changes a permission: estate/runtime/ladder.py changed" in note


def test_a_protected_file_is_a_note_not_a_block():
    # decision 0247: approvals code changing is the owner's to see, not a reason to loop Fox
    flags = {"protected": ["estate/runtime/workshop.py"]}
    diff = _diff("estate/runtime/workshop.py", "X = 1")
    gate, note = review_gate.gate_of(_result("pass", flags=flags), diff)
    assert gate == review_gate.PASS and "Touches a protected file: estate/runtime/workshop.py" in note


def test_test_files_never_raise_permissions():
    diff = _diff("evals/deterministic/test_x.py", "registry.register(Tool('x'))")
    assert review_gate.permissions(diff) == []
    # review.py's old flags are read again with the current rules
    old = _result("pass", flags={"permissions": ["old rule"], "tests": ["old rule"]})
    assert review_gate.gate_of(old, diff)[0] == review_gate.PASS


def test_only_a_registry_registration_is_a_new_tool():
    assert review_gate.permissions(_diff("estate/ops/x.py", "atexit.register(stop)")) == []
    assert review_gate.permissions(_diff("estate/ops/x.py", "signal.register(stop)")) == []
    assert review_gate.permissions(_diff("estate/tools/x.py", "registry.register(spec)")) != []


def test_a_moved_test_is_a_note_not_a_block():
    diff = (DIFFS / "pr184.diff").read_text(encoding="utf-8")
    gate, note = review_gate.gate_of(_result("pass"), diff)
    assert gate == review_gate.PASS and "Notes:" in note


def test_a_deleted_test_blocks():
    diff = ("diff --git a/evals/deterministic/test_a.py b/evals/deterministic/test_a.py\n"
            "--- a/evals/deterministic/test_a.py\n+++ b/evals/deterministic/test_a.py\n"
            "@@ -1,2 +0,0 @@\n-def test_one():\n-    assert True\n")
    gate, note = review_gate.gate_of(_result("pass"), diff)
    assert gate == review_gate.BLOCK and "A test was deleted or switched off" in note


# ---- a held card: the owner decides ----------------------------------------

class Host:
    def __init__(self, head):
        self.h, self.merged = head, []

    def head(self, live, pr):
        return self.h

    def merge(self, live, pr):
        self.merged.append(pr)
        return "a" * 40


def _card(home: Path, pr: int = 7, job=None) -> int:
    return approvals.Store(home).queue(ship.MERGE_TOOL, {
        "pr": pr, "url": f"local://{pr}", "head": "b" * 40, "title": "t", "tests": {},
        "review": "pending", "notes": "", "job": job}, said=f"Merge PR {pr}")


def _held(home: Path, rid: int, gate: str, review: str = "pending") -> None:
    """A card Gordon held before decision 0247, as the store still has it."""
    store_ = approvals.Store(home)
    with sqlite3.connect(store_.path) as conn:
        args = {**store_.get(rid)["args"], "review": review, "gate": gate}
        conn.execute("UPDATE requests SET args = ? WHERE id = ?", (json.dumps(args), rid))


@pytest.mark.parametrize("gate", ["look", "signoff", "block"])
@pytest.mark.parametrize("review", ["pending", "changes"])
def test_an_old_held_or_blocked_card_merges_on_the_owners_approve(tmp_path, monkeypatch, gate, review):
    """Decision 0247: a card on the owner's page is his to approve, no flag needed."""
    from estate.runtime import gate_card
    ruled = []
    monkeypatch.setattr(gate_card, "overrule", lambda home, pr, early=False: ruled.append((pr, early)))
    monkeypatch.setattr(ship, "git", lambda *a, **k: (False, ""))
    rid = _card(tmp_path)
    _held(tmp_path, rid, gate, review)
    assert ship.not_ready(tmp_path, rid, "approve") is None
    assert approvals.Store(tmp_path).claim(rid)
    host = Host("b" * 40)
    ship.merge(tmp_path, rid, live=tmp_path, host=host)
    assert host.merged == [7] and ruled == [(7, gate != "block")]


def test_a_later_approve_settles_a_held_card_but_never_a_block(tmp_path):
    rid = _card(tmp_path)
    _held(tmp_path, rid, "look")
    ship.review(tmp_path, rid, "approve", "looked")
    assert "gate" not in approvals.Store(tmp_path).get(rid)["args"]
    blocked = _card(tmp_path, pr=8)
    ship.review(tmp_path, blocked, "changes", "no", gate="block")
    ship.review(tmp_path, blocked, "approve", "yes")
    assert ship.blocked(tmp_path, blocked)


def test_a_failure_closing_cases_never_breaks_the_merge(tmp_path, monkeypatch):
    def boom(home, pr):
        raise RuntimeError("gordon.db locked")
    monkeypatch.setattr(review_gate, "close_pr_cases", boom)
    ship._close_cases(tmp_path, 7)     # logged, not raised


def test_a_merge_closes_the_prs_open_cases(tmp_path):
    store.record(tmp_path, "review", "PR 7", "fail", item="done 1", deterministic=True)
    store.record(tmp_path, "review", "PR 8", "fail", item="done 1", deterministic=True)
    rid = _card(tmp_path)
    assert approvals.Store(tmp_path).claim(rid)
    ship.merge(tmp_path, rid, live=tmp_path, host=Host("b" * 40))
    assert [c["subject"] for c in store.cases(tmp_path, store.OPEN)] == ["PR 8"]


# ---- closing cases ---------------------------------------------------------

def test_backfill_closes_cases_a_later_pass_or_a_done_pr_should_have_closed(tmp_path):
    store.record(tmp_path, "estate", "spend", "cannot_tell", item="fox", deterministic=True)
    store.record(tmp_path, "review", "PR 5", "fail", item="done 2", deterministic=True)
    store.record(tmp_path, "review", "PR 6", "fail", item="done 1", deterministic=True)
    # a pass written before cases closed themselves: in the store, but the case still open
    with sqlite3.connect(store.folder(tmp_path) / store.DB) as conn:
        conn.execute('INSERT INTO verdicts ("check", subject, item, verdict, deterministic, created_at) '
                     "VALUES ('estate', 'spend', 'fox', 'pass', 1, '2026-12-13T09:00:00+00:00')")
    assert len(store.cases(tmp_path, store.OPEN)) == 3
    assert review_gate.backfill(tmp_path, done_prs=[5]) == 2
    assert [c["subject"] for c in store.cases(tmp_path, store.OPEN)] == ["PR 6"]
    spend = next(c for c in store.cases(tmp_path, store.CLOSED) if c["subject"] == "spend")
    assert spend["closed_by"] and spend["closed_at"] == "2026-12-13T09:00:00+00:00"


def test_rereview_reviews_again_only_waiting_cards_on_the_listed_prs(tmp_path, monkeypatch):
    for pr, job in ((175, 1), (187, 2), (190, 3), (176, None)):
        _card(tmp_path, pr, job)
    done = _card(tmp_path, 180, 4)
    approvals.Store(tmp_path).claim(done)
    calls = []
    monkeypatch.setattr(review_gate, "review_card",
                        lambda home, job, repo, **kw: calls.append((job, kw["again"])) or {"gate": "pass"})
    out = review_gate.rereview(tmp_path, tmp_path)
    assert sorted(calls) == [(1, True), (2, True)] and len(out) == 2


# ---- the nightly sourcing check --------------------------------------------

def _run(word):
    report = Path("/tmp/gordon/reports/sourcing.md")
    return lambda home, now: {"checked": [{"item": 12, "word": word}], "report": report}


def test_sourcing_runs_nightly_and_nudges_only_on_a_contradiction(tmp_path):
    at = datetime(2026, 12, 13, 3, 0)
    found = scheduler.gordon_sourcing(tmp_path, at, run=_run("contradicts"))
    assert [f.key for f in found] == ["gordon-sourcing:2026-12-13"]
    assert "brief item 12" in found[0].text
    assert scheduler.gordon_sourcing(tmp_path, at, run=_run("supports")) == []
    assert scheduler.BUILTINS["gordon_sourcing"][0] == 24 * 60
