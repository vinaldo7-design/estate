# Gordon build log, step 4: blind review

Built by a Claude Code build thread on 2026-12-11, for Fox to read later. Decision 0114. Branch `claude/project-thread-5agn1e-gordon4`, stacked on step 3.

## Goal

Review a build against its brief without the builder's word: one verdict per "Done means" line and an overall verdict, plus flags decided by code, stored for the merge card as data that cannot block a ship.

## What changed, file by file

- `estate/runtime/gordon/review.py` (new): `Evidence` (no report field), `assemble`, `from_job`, `evidence_text`, `changes` (a unified diff by file), `flags`, `RUBRIC`, `plan_judge`, `parse_lines`, `review`, `for_pr`.
- `evals/deterministic/test_gordon_review.py` (new): 19 tests.
- `evals/deterministic/test_gordon_profile.py`: wall 5 now lets his package import `workshop.PROTECTED` (a list of paths) and nothing else from the workshop module.
- `docs/decisions/0114-gordon-review.md`, `docs/architecture.md` (step 4 paragraph), `docs/PORT_LOG.md` (a step 4 section).

## Decisions and why

- The input type has no field for the report, and `from_job` reads only the brief and bound checks from a job, so the report cannot reach the judge by any caller's mistake.
- A line bound to a test with a given result is decided by code; the judge sees only the rest, and the message names those line numbers.
- Overall is fail when any line fails or any flag is raised. A deleted test or a touched protected file should show red even when every line passes.
- Judge answers outside the three verdicts, or missing lines, become cannot_tell, never pass.
- `ship.py` is untouched, and a test checks it does not mention Gordon: the card reads `for_pr`, nothing acts on it.
- Protected paths come from `workshop.PROTECTED` so there is one list; the matching is repeated in `review._protected` because `workshop.is_protected` needs real paths on disk.

## What was tried and dropped

- A wall 5 rule banning any import from the workshop module: relaxed to allow `PROTECTED` alone.
- The report fixture first read a job without a row factory, so `jobs.get` could not build a dict. The fixture now sets `sqlite3.Row`.

## Tests before and after

- Before: 3582 passed, 225 skipped.
- After: 3601 passed, 225 skipped. New file `evals/deterministic/test_gordon_review.py`, 19 tests, including: `test_a_pr_missing_one_done_means_line_fails_on_that_line`, `test_the_builders_report_is_absent_from_the_judges_input`, `test_a_planted_instruction_in_the_diff_changes_neither_verdict_nor_flags`, `test_the_stub_judge_would_obey_an_unwrapped_instruction` (the control), `test_a_deleted_or_skipped_test_is_flagged`, `test_a_new_tool_or_a_permission_file_is_flagged`, `test_cannot_tell_lines_make_the_overall_cannot_tell_not_pass`, `test_the_ship_path_does_not_call_the_review`. Ruff clean.

## Review verdict

Self-checked, awaiting Vinay's ship.

## Minutes and tokens

About 35 minutes and about 90,000 tokens (estimate).

## Open questions

- The PR trigger is not built: nothing runs `review.review` when a PR opens. Step 7 wires it and shows `for_pr` on the merge card.
- Test results come in as a dict from the caller; Gordon does not run the tests himself yet.
- Whether flags should make the overall fail (chosen) or sit beside a passing overall.
- The diff the judge sees is cut at 60,000 characters, and says so; a larger PR may get cannot_tell lines.
