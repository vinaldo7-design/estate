"""DETERMINISTIC EVAL: Gordon's verdict is one record, read by every card (decision 0272).

The gate decides once, after the second look, and keeps that decision with
numbered findings. Each card reads it: a pass is never "Blocked", a reason
never ends in "..", Fox gets ids with where, done and check, and answers by
id. Offline: the runs and the judge are fakes.
"""
from __future__ import annotations

import json
import subprocess

from estate.ops import phone
from estate.runtime import agent_skills, build_notes, gate_card, verdict
from estate.runtime import review_gate as gate
from estate.runtime.gordon import review
from evals.deterministic.test_gordon_first import (  # noqa: F401  (card is a fixture)
    BRIEF,
    Judge,
    Runs,
    card,
)
from evals.deterministic.test_indepth_wing_works import NODE, needs_node

BUILDS = phone.APP / "builds.js"
BROKEN = {"passed": 9, "failed": 1, "skipped": 0, "failures": ["t.py::test_x"], "seconds": 1}
SETTINGS_DIFF = ("diff --git a/.claude/settings.json b/.claude/settings.json\n"
                 "--- a/.claude/settings.json\n+++ b/.claude/settings.json\n"
                 "@@ -1 +1,2 @@\n {}\n+{\"allow\": []}\n")


def _call(expression: str):
    script = (f"const m = require({json.dumps(str(BUILDS))});"
              f"process.stdout.write(JSON.stringify({expression}));")
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# ---- one decision ------------------------------------------------------------------

def test_an_unconfirmed_fail_is_a_pass_on_every_card(card):  # noqa: F811
    job, _ = card.make()
    card.check(job, Judge("fail", "pass"), Runs())   # the second look does not confirm it
    found = review.for_pr(card.home, 7)
    assert found["decision"]["decision"] == verdict.PASS
    assert build_notes.word(found) != build_notes.BLOCKED
    assert all(x["word"] != "Failed" for x in gate_card.lines(card.home, 7))
    assert not gate_card.reason(card.home, 7).endswith("..")


def test_a_permissions_diff_and_an_unconfirmed_fail_pass_on_every_card(card, monkeypatch):  # noqa: F811
    real = gate.ship.git

    def git(repo, *args, **k):
        ok, out = real(repo, *args, **k)
        return ok, out + "\n" + SETTINGS_DIFF if args and args[0] == "diff" else out

    monkeypatch.setattr(gate.ship, "git", git)
    job, _ = card.make()
    card.check(job, Judge("fail", "pass"), Runs())
    found = review.for_pr(card.home, 7)
    made = found["decision"]
    assert made["decision"] == verdict.PASS and made["headline"].startswith("Ready for you")
    assert any(f["where"].startswith(".claude/settings.json") and not f["blocking"] for f in made["findings"])
    assert build_notes.word(found) != build_notes.BLOCKED
    assert all(x["word"] != "Failed" for x in gate_card.lines(card.home, 7))
    assert not gate_card.reason(card.home, 7).endswith("..")


def test_the_decision_words_are_pass_block_and_stuck():
    assert (verdict.PASS, verdict.SENT_BACK, verdict.STUCK) == ("pass", "block", "stuck")


def test_a_pass_card_shows_ready_for_you_and_your_call(card):  # noqa: F811
    job, _ = card.make()
    card.check(job, Judge("pass"), Runs())
    shown = gate_card.view(review.for_pr(card.home, 7))
    assert shown["headline"].startswith("Ready for you")
    assert [s["label"] for s in shown["pipeline"] if s["state"] == "now"] == ["Your call"]
    row = {"tool": "merge_pr", "status": "pending", "args": {"pr": 7, "gate": "pass", "review": "pass"}}
    gate_card.annotate(card.home, [row])
    assert row["gordon"]["headline"].startswith("Ready for you")


def test_a_permissions_flag_alone_is_a_note_not_a_block():
    found = gate.findings({"lines": {1: {"verdict": "pass"}}}, SETTINGS_DIFF, BRIEF.done_means,
                          {"suite": {**BROKEN, "failures": []}, "ci": []})
    assert found and not any(f["blocking"] for f in found)
    assert any(f["where"].startswith(".claude/settings.json") for f in found)


def test_the_decision_is_kept_before_the_card_shows(card, monkeypatch):  # noqa: F811
    seen, real = [], gate.ship.release

    def release(home, *a, **k):
        seen.append((review.for_pr(home, 7) or {}).get("decision"))
        return real(home, *a, **k)

    monkeypatch.setattr(gate.ship, "release", release)
    job, _ = card.make()
    card.check(job, Judge("pass"), Runs())
    assert seen and seen[0] and seen[0]["decision"] == verdict.PASS


def test_a_failing_test_blocks_and_comes_first(card):  # noqa: F811
    job, _ = card.make()
    card.check(job, Judge("pass"), Runs(suite=BROKEN))
    found = review.for_pr(card.home, 7)
    made = found["decision"]
    assert made["decision"] != verdict.PASS and build_notes.word(found) == build_notes.BLOCKED
    first = made["findings"][0]
    assert first["id"] == "F1" and first["blocking"]
    assert first["where"] == "t.py::test_x" and first["expected"] == "this test passes"
    assert first["check"] == "pytest t.py::test_x"
    assert gate_card.lines(card.home, 7)[0]["verdict"] == "fail"
    said = gate_card.reason(card.home, 7)
    assert said.endswith(".") and not said.endswith("..")
    assert len(made["headline"].split()) <= 12


def test_the_card_payload_has_headline_why_findings_and_pipeline(card):  # noqa: F811
    job, _ = card.make()
    card.check(job, Judge("pass"), Runs(suite=BROKEN))
    shown = gate_card.view(review.for_pr(card.home, 7))
    assert shown["headline"].startswith("Sent back to Fox")
    assert 1 <= len(shown["why"]) <= 3
    assert shown["findings"][0]["check"] == "pytest t.py::test_x"
    assert shown["pipeline"][0]["label"] == "Fox built"
    assert gate_card.view(None) == {}


def test_no_reason_ends_in_two_stops():
    assert gate_card._end("He said so..") == "He said so."
    assert gate_card._end("He said so...") == "He said so..."
    assert gate.gate_of({"lines": {1: {"verdict": "fail", "reason": "missing."}}}, "",
                        BRIEF.done_means, {"suite": None, "ci": None})[1].count("..") == 0


# ---- findings ------------------------------------------------------------------------

def test_parse_lines_keeps_the_fields_and_defaults_them_to_empty():
    text = json.dumps({"lines": [{"n": 1, "verdict": "fail", "reason": "r", "for_owner": "No goodbye yet.",
                                  "where": "app.py:2"}]})
    got = review.parse_lines(text, 2)
    verdict_, why = got[1]
    assert (verdict_, why) == ("fail", "r")
    assert got[1].fields["for_owner"] == "No goodbye yet." and got[1].fields["where"] == "app.py:2"
    assert got[1].fields["expected"] == "" and got[1].fields["check"] == ""
    assert got[2][0] == "cannot_tell" and all(v == "" for v in got[2].fields.values())
    assert review.parse_fields(text, 2)[1] == got[1].fields


def test_for_owner_is_short_and_plain():
    said = verdict.owner("The file app.py and estate/x.py " + "word " * 40, "fallback words here")
    assert len(said.split()) <= verdict.OWNER_WORDS and "app.py" not in said and "/" not in said
    short = verdict.owner("app.py", "see estate/x.py and app.py now")
    assert "/" not in short and "app.py" not in short
    coded = verdict.owner("Run t.py::test_x and call do_it() in `x` now", "")
    assert "::" not in coded and "do_it" not in coded and "`" not in coded


def test_code_made_findings_name_a_place_a_done_and_a_check():
    removed, skipped = gate._flag_findings({"tests": ["evals/t.py: test_y deleted",
                                                      "evals/u.py: adds @pytest.mark.skip"]})
    assert removed["where"] == "evals/t.py::test_y" and removed["expected"] == "this test passes"
    assert removed["check"] == "pytest evals/t.py::test_y"
    assert skipped["where"] == "evals/u.py" and skipped["expected"] == "this test passes"
    assert skipped["check"] == "pytest evals/u.py"
    lint, evals = gate._ci_findings({"ci": [{"name": "lint", "bucket": "fail"},
                                            {"name": "skills-and-evals", "bucket": "fail"}]}, 230)
    assert lint["blocking"] and lint["where"] == "GitHub CI: lint"
    assert lint["expected"] == "the lint check passes" and lint["check"] == "gh pr checks 230"
    assert evals["blocking"] and evals["where"] == "GitHub CI: skills-and-evals"
    assert evals["expected"] == "the skills-and-evals check passes"
    assert evals["check"] == "gh pr checks 230"
    # findings() passes the result's PR number through
    found = gate.findings({"pr": 231, "lines": {}}, "", runs={"ci": [{"name": "lint", "bucket": "fail"}]})
    assert any(f.get("check") == "gh pr checks 231" for f in found)


def test_both_rubrics_carry_the_review_skill():
    body = agent_skills.load("gordon", "review-pr")
    assert body and body in review.RUBRIC and body in gate.VERIFY_RUBRIC


# ---- the handoff ---------------------------------------------------------------------

def test_the_fix_brief_lists_ids_and_the_reply_form():
    found = gate.findings({"lines": {}}, "", (), {"suite": BROKEN, "trunk": set(), "ci": []})
    text = gate.fix_brief(found, 7)
    assert "F1. " in text and "Where: t.py::test_x" in text and "Check: pytest t.py::test_x" in text
    assert "F1 fixed: <commit sha>" in text and "F1 disputed:" in text
    assert "not addressed" in text and "and nothing else" in text
    assert "which point is wrong" not in text   # the old free-text ask is gone


def test_a_disputed_code_finding_reaches_the_gate_with_its_own_block(tmp_path):
    fix = ("F1. This test fails on the PR: t.py::test_x\n   Where: t.py::test_x\n"
           "F2. Done means line 1: says goodbye\n   Where: app.py:2\n")
    job = {"reply": "F1 disputed: t.py::test_x it is flaky on trunk too\nF2 fixed: abc done\n", "fix": fix}
    got = gate._answers(job, lambda *a: None)
    assert set(got) == {"F1"}
    assert got["F1"]["said"].startswith("t.py::test_x it is flaky")
    assert "Where: t.py::test_x" in got["F1"]["block"] and "goodbye" not in got["F1"]["block"]
    ev = type("Ev", (), {"pr": 7, "done_means": ()})()
    assert gate.verify(tmp_path, ev, {"lines": {}}, judge=None, answer=got) == []
    rows = [r for r in gate.store.verdicts(tmp_path) if r["item"] == "dispute F1"]
    assert rows and "flaky" in rows[0]["reason"]


def test_fox_answers_by_id_and_a_missing_id_is_not_addressed():
    reply = "Done.\nF1 fixed: abc123 added the line\n- F2 disputed: t.py::test_x it passes on trunk\n"
    got = verdict.parse_answers(reply, ["F1", "F2", "F3"])
    assert {k: v[0] for k, v in got.items()} == {"F1": "fixed", "F2": "disputed", "F3": "not addressed"}


def test_a_reply_with_no_ids_still_reaches_the_second_look():
    job = {"reply": "I put the goodbye line back.", "fix": "F1. Done means line 1: says goodbye\n"}
    assert gate._answers(job, lambda *a: None) == "I put the goodbye line back."


# ---- the card --------------------------------------------------------------------------

@needs_node
def test_the_card_draws_the_headline_why_details_and_pipeline():
    v = {"headline": "Sent back to Fox: a test now fails", "decision": "block",
         "why": ["A test that passes on the main code now fails with this change."],
         "findings": [{"id": "F1", "blocking": True, "for_owner": "A test now fails.",
                       "where": "t.py::test_x", "expected": "this test passes", "check": "pytest t.py::test_x"}],
         "pipeline": verdict.pipeline(verdict.SENT_BACK, 1)}
    html = _call(f"m.bdVerdict({json.dumps(v)})")
    assert "Sent back to Fox: a test now fails" in html and 'class="ph-bd-why"' in html
    assert '<p class="ph-bd-label">Why</p>' in html
    assert "Details for Fox" in html and "pytest t.py::test_x" in html
    assert 'class="ph-bd-pipe"' in html and "Fox built" in html
