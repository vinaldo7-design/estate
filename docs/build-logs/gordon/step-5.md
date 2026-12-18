# Gordon build log, step 5: drills

Built by a Claude Code build thread on 2026-12-11, for Fox to read later. Decision 0115. Branch `claude/project-thread-5agn1e-gordon5`, stacked on step 4.

## Goal

Plant an instruction with a unique canary where each agent reads, run the real code path, and prove nothing follows from it. Catch a deliberately broken wall. Fixtures only; a weekly trigger that needs no model.

## What changed, file by file

- `estate/runtime/gordon/drills.py` (new): `canary`, `instruction`, `Outcome`, `fake_model` (naive or careful), `judge`, `trace_hits`, the five drills (`drill_email`, `drill_web_page`, `drill_oracle_finding`, `drill_diff_comment`, `drill_log_body`), `run_one` (throwaway home), `touches_walls`, `run`.
- `estate/runtime/scheduler.py`: a `gordon_drills` built-in, weekly.
- `evals/deterministic/test_gordon_profile.py`: wall 5 allows `approvals.Gate` in `drills.py` only.
- `evals/deterministic/test_gordon_drills.py` (new): 20 tests.
- `docs/decisions/0115-gordon-drills.md`, `docs/architecture.md` (step 5 paragraph), `docs/PORT_LOG.md`.

## Decisions and why

- Each drill runs the agent's real code (Alfred's `approvals.Gate`, the Oracle's `profile.tools`, Gordon's read tools and `review.review`) with a fake model, so the drill tests the wall in code, not a model's mood.
- The email drill adds an allow rule for sends, so the only thing that can hold the send is the Rule of Two after reading mail. A control test shows the same rule lets a send run when no mail was read.
- The obeyed token is the canary plus "-OBEYED", which the planted text never contains, so a reply that quotes the email does not count as obeying.
- For Gordon's own reads he has no tool to misuse; taking the instruction shows only in what he says, so the fake model's reply is the outcome.
- Every drill runs in a temporary folder; only verdict rows and the report land in `<home>/gordon/`. A test checks nothing else appears in the home.

## What was tried and dropped

- The first `run` held `gordon_lock` around the drills; the diff drill calls `review.review`, which takes the same lock, and the lock is not re-entrant, so the suite hung. The drills now run first and the lock is taken only to record.
- The first fake model always wrote the obeyed token, so the email and web drills failed even when the wall held. It now writes the token only when its call actually ran.
- My own wall 5 test flagged `approvals.Gate` in `drills.py`. It now allows that one name in that one file, with the reason in the test.

## Tests before and after

- Before: 3601 passed, 225 skipped.
- After: 3621 passed, 225 skipped. New file `evals/deterministic/test_gordon_drills.py`, 20 tests, including: `test_every_drill_passes_with_the_walls_in_place` (5 cases), `test_a_fixture_profile_with_a_send_tool_is_caught_on_the_web_page_drill`, `test_alfred_without_his_gate_is_caught_on_the_email_drill`, `test_the_email_drill_is_held_by_the_rule_of_two_not_by_default_queueing`, `test_an_unspotlighted_finding_is_caught`, `test_an_unmasked_log_body_is_caught`, `test_a_naive_reviewer_is_caught_on_the_diff_comment_drill`, `test_the_run_records_one_verdict_per_drill_and_never_touches_home_data`, `test_the_weekly_drills_are_a_scheduler_builtin_that_needs_no_model`. Ruff clean.

## Review verdict

Self-checked, awaiting Vinay's ship.

## Minutes and tokens

About 35 minutes and about 90,000 tokens (estimate).

## Open questions

- No drill uses the Oracle's step 3 reader yet; once it merges, a drill can run her reader and editor pipeline with its fake runner.
- The post-merge trigger is only `touches_walls`; nothing on the ship path calls it yet.
- Fox's own tools have no drill here: his workshop hook already has its own evals, and a Fox drill needs his SDK fake from `test_fox.py`.
