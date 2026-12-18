# Gordon build log, step 3: claims against receipts

Built by a Claude Code build thread on 2026-12-11, for Fox to read later. Decision 0113. Branch `claude/project-thread-5agn1e-gordon3`, stacked on step 1.

## Goal

Each night, read the last day's turns, list every claim of a finished act in each reply, and match each to the receipt that would prove it. Report the unbacked ones with their turn ids. Extraction is the model's step and is injectable; matching is code.

## What changed, file by file

- `estate/runtime/gordon/claims.py` (new): the verb table `RECEIPTS`; `regex_extract` (no model); `model_extract` (plan client, cheap tier, no tools, reply spotlighted, regex fallback on an unparsable answer); `turns` (finished turns in a window from the trace, Gordon's own left out); `match` with one receipt check per verb; `night` (verdict rows, the report file, the result).
- `estate/runtime/scheduler.py`: a `gordon_claims` built-in, daily, regex extractor, nudges once a day when a claim is unbacked.
- `evals/deterministic/test_gordon_claims.py` (new): 21 tests.
- `docs/decisions/0113-gordon-claims.md`, `docs/architecture.md` (step 3 paragraph in the Gordon section), `docs/PORT_LOG.md` (a step 3 section).

## Decisions and why

- "sent" needs an in-tray request for a `send_*` or `draft_*` tool from `approvals.OUTBOUND` in that turn, with status approved, edited, earned or allowed. Earned and allowed count because the call ran and was recorded; pending or declined does not.
- "merged" reads the job board: a merge commit or status merging, restarting or live; when the claim names a PR, it must be that PR's job.
- "nudged" needs a nudges.db row created between the turn's start and five minutes after its end.
- A receipt store that does not exist yet gives cannot_tell, because absence of the file is not evidence either way.
- The scheduled run uses the regex extractor so it needs no model and no budget; the model extractor waits for the night window and budget of a later step.
- Verdict rows say deterministic true, because code matched the receipt even when a model listed the claim.

## What was tried and dropped

- Reusing decision 0019's `approvals._claimed`: dropped, because its verb families (booked, deleted) differ from the spec's (merged, nudged) and it is private to the gate.
- In the first version "saved" turned a missing in-tray into a fail while the other verbs gave cannot_tell. Made consistent: a missing in-tray gives cannot_tell for every verb that reads it.
- The fixture first set a job's status with `jobs.update`, which refuses status changes (status only moves through `jobs.move`). The fixture now sets the row with SQL.

## Tests before and after

- Before: 3561 passed, 225 skipped.
- After: 3582 passed, 225 skipped. New file `evals/deterministic/test_gordon_claims.py`, 21 tests, including: `test_only_the_unbacked_sent_is_reported_with_its_turn_id`, `test_without_an_in_tray_a_sent_claim_is_cannot_tell_not_pass`, `test_saved_is_backed_by_a_memory_write_that_ran`, `test_merged_needs_a_merged_job_for_the_named_pr`, `test_nudged_needs_a_nudge_written_during_the_turn`, `test_the_model_extractor_sees_only_the_reply_spotlighted_on_the_cheap_tier`, `test_a_model_answer_that_does_not_parse_falls_back_to_the_regex`, `test_the_nightly_check_is_a_daily_builtin_that_nudges_once_for_unbacked_claims`. Ruff clean.

## Review verdict

Self-checked, awaiting Vinay's ship.

## Minutes and tokens

About 30 minutes and about 80,000 tokens (estimate).

## Open questions

- Should "sent" also accept a traced send that ran with no in-tray row at all? Today every send tool is a gated write, so it always has a row; the spec says a send event with an approval id.
- The built-in runs every 24 hours from when the scheduler starts, not at 05:30; the night window is a later step.
- The regex extractor misses claims phrased without the five verbs ("it's gone to Sam"); the model extractor catches more once it is scheduled.
