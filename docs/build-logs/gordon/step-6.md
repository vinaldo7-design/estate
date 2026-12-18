# Gordon build log, step 6: ladder score and the Oracle's sourcing

Built by a Claude Code build thread on 2026-12-11, for Fox to read later. Decision 0116. Branch `claude/project-thread-5agn1e-gordon6`, stacked on step 5.

## Goal

Score the permission ladder (a shadow report until 15 Dec 10:00 SGT, an audit after, a recommendation per class, never a change), and check the Oracle's sourcing through an isolated fetcher and comparison so that Gordon receives only supports, contradicts or not_found.

## What changed, file by file

- `estate/runtime/gordon/ladder_score.py` (new): `LADDER_ON`, `requests` (read-only, with each row's class), `streak`, `score`, `report_text`, `run`.
- `estate/runtime/gordon/sourcing.py` (new): `fetch` (one GET, text only, capped), `plan_compare` (no tools, page spotlighted), `word`, `isolated`, `items`, `ledger_due`, `thumbs`, `run`.
- `estate/runtime/scheduler.py`: a `gordon_ladder` built-in, daily.
- `evals/deterministic/test_gordon_profile.py`: wall 5 lets his package read the ladder module and bans `ladder.set_rung`, `ladder._save`, `ladder.streaks`.
- `evals/deterministic/test_gordon_ladder_sourcing.py` (new): 16 tests.
- `docs/decisions/0116-gordon-ladder-and-sourcing.md`, `docs/architecture.md` (step 6 paragraph), `docs/PORT_LOG.md`.

## Decisions and why

- The ladder has rungs per class, not one rung, so the recommendation is per class, with the rung named beside it.
- Shadow mode groups every request by its class's current rung in ladder.json, because that is what the ladder would have done had it been on.
- Demote when a class above ask has any decline or edit; promote only by the ladder's own bar (20 clean approvals over 14 days, not capped); hold otherwise. A demote is a fail row.
- The clean run is recounted over rows read read-only, because `ladder.streaks` opens the in-tray through `approvals.Store`, which creates the file.
- `isolated` returns only the first word if it is one of the three, so a chatty or poisoned comparison answer cannot carry page text or instructions to Gordon.
- An unreachable page and a missing link are not_found, which is cannot_tell, never a fail.
- Ledger predictions past their date are recorded as cannot_tell: scoring them needs judgement this step does not have.
- Sourcing is not scheduled, because it needs a model and the network.

## What was tried and dropped

- Reusing `ladder.streaks`: dropped for the reason above.
- The first report order sorted by `WORDS.index * -1`, which put not_found first; replaced with an explicit order, failures first.

## Tests before and after

- Before: 3621 passed, 225 skipped.
- After: 3637 passed, 225 skipped. New file `evals/deterministic/test_gordon_ladder_sourcing.py`, 16 tests, including: `test_before_the_cutover_it_is_a_shadow_report_grouped_by_rung`, `test_after_the_cutover_it_is_an_audit_of_what_ran_unasked`, `test_a_long_clean_run_on_ask_is_recommended_for_promotion_but_capped_classes_never`, `test_it_never_changes_a_rung_or_the_in_tray`, `test_a_fixture_item_whose_source_contradicts_it_is_marked_contradicts`, `test_wall_2_the_page_text_never_reaches_gordon`, `test_wall_2_only_one_of_the_three_words_comes_back`, `test_the_comparison_step_has_no_tools_and_sees_the_page_spotlighted`, `test_the_fetcher_is_one_get_text_only_and_capped`. Ruff clean.

## Review verdict

Self-checked, awaiting Vinay's ship.

## Minutes and tokens

About 35 minutes and about 90,000 tokens (estimate).

## Open questions

- `source_type` (paper or post about the paper) is not checked: it would need the comparison step to answer a second question, and wall 2 allows only the one word back.
- The fetcher sends a generic User-Agent and follows urllib's redirects; it has not been run against a live page.
- "Reversed" actions in the audit: the in-tray has no record of an undo, so the audit counts declines and edits only.
- Whether a demote recommendation should be a fail row (chosen) or a pass with advice.
