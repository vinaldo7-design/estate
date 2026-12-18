# 0116: Gordon, step 6: the ladder score and the Oracle's sourcing

Date: 2026-12-11. Built by Claude Code from the Gordon build spec v1, duties 5 and 6.

## Frame

Two inspections of other agents' standing. The permission ladder turns on at 10:00 SGT on 15 December; until then nobody knows what it would have done, and afterwards someone has to check what ran unasked. The Oracle's brief is only as good as its sources, and Gordon must judge them without ever reading the open web himself (wall 2).

## Chosen

- **Ladder score** (`ladder_score.py`): it reads approvals.db (read-only) and the ladder's rungs (`ladder.load` and `ladder.rung`, read-only). Before `LADDER_ON` it writes a shadow report: every request grouped by its class's rung now, what that rung would have done (run unasked, drafted, refused), and which of those Mr Nair declined or edited. After `LADDER_ON` it writes an audit: what ran unasked (status earned or allowed) and the disagreements. Each class gets a recommendation with its counts: demote (above ask, with a decline or edit), promote (on ask, not capped, meets the ladder's own 20 approvals over 14 days), else hold. Demote is a fail row; hold and promote are pass rows. A daily scheduler built-in, `gordon_ladder`, needs no model and nudges on a demotion.
- **Gordon never moves a rung.** His code may read the ladder; the wall 5 eval now bans `ladder.set_rung`, `ladder._save` and `ladder.streaks` (which would create the in-tray) in his package, and a test checks approvals.db and ladder.json are byte for byte unchanged.
- **Sourcing** (`sourcing.py`), in three parts. `fetch` is one GET of one http(s) URL, text only, tags stripped, capped at 50,000 characters. `compare` (injectable; by default one plan call on the strong tier, no tools, page spotlighted) sees only the claim and the page. `isolated` runs both and returns only `supports`, `contradicts` or `not_found`; anything else the comparison says is dropped. supports is a pass, contradicts a fail, not_found or an unreachable page cannot_tell. Brief items and their findings are read from oracle.db read-only, the newest three by default.
- **Ledger and thumbs**: predictions past their check-by date are listed and recorded as cannot_tell (not scored yet); the thumbs hit rate per desk is in the report.
- **Not scheduled**: the sourcing check needs a model and the network, so it waits for the night window and budget.

## Why

The spec's wall 2 is a data path, so it is pinned as one: a canary in the fixture page appears nowhere in what Gordon gets back, his verdict rows, his report or his store. The ladder score is all counting, so code does it, and reading through the ladder's own functions keeps one definition of a class and a rung.

## Second choice

Calling `ladder.streaks` for the clean run. Rejected: it opens the in-tray through `approvals.Store`, which creates approvals.db when it is missing, and Gordon must not write outside his store. The count is repeated over rows read read-only.

## Done means

`evals/deterministic/test_gordon_ladder_sourcing.py` passes: shadow before the cutover, audit after, recommendations, no rung changed; wall 2; a fixture item whose source contradicts it is marked contradicts. The full deterministic suite and ruff pass.

## Out of scope

Checking `source_type` (paper or post about the paper), scoring ledger predictions, a night window and budget for the sourcing check, and showing either report on a page (step 7).
