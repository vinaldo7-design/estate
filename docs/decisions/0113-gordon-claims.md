# 0113: Gordon, step 3: claims against receipts

Date: 2026-12-11. Built by Claude Code from the Gordon build spec v1, duty 3.

## Frame

An agent's reply can say "I've sent it" when the send only queued, or failed. Decision 0019 already corrects such a line inside the turn, by word match. Gordon's nightly check is the inspector's version: over the last day's turns, every claim of a finished act is matched to the receipt that would prove it, and the ones with no receipt are reported with their turn id.

## Chosen

- **A verb table** (`claims.RECEIPTS`): `sent` needs an in-tray request for a sending tool (`send_*` or `draft_*` in `approvals.OUTBOUND`) in that turn, approved, edited, or run on an earned or allowed rung; `saved` a memory write that ran in that turn, or an approved request for a memory tool; `merged` a job with a merge commit or status merging, restarting or live (the named PR's, when the claim names one); `scheduled` a scheduling tool (`schedule_task`, `create_event`, `create_reminder`) that ran or was approved; `nudged` a nudges.db row written during the turn, with five minutes' slack.
- **Extraction is injectable; matching is code.** `regex_extract` needs no model and is the night run's default. `model_extract` asks the plan's cheap tier with no tools; it sees only the reply, spotlighted, and an answer that does not parse falls back to the regex, so a bad model reply never hides a claim.
- **One verdict row per claim** (check `claim`, subject the turn id, item the verb, deterministic true because code matched it), and a report at `<home>/gordon/reports/claims-<day>.md`: unbacked first, then cannot tell, or one line when every claim held.
- **cannot_tell when the receipt's store does not exist yet** (no approvals.db, state.db or nudges.db), never pass and never fail.
- **A scheduler built-in, `gordon_claims`**, once a day, on the regex extractor, so it needs no model. It holds `gordon_lock` and nudges once a day when a claim is unbacked. The model extractor is not scheduled: that waits for the night window and token budget of a later step.
- Gordon's own turns are not checked.

## Why

The spec says extraction is the model's step and matching is code. Keeping the model out of the default night run means the check runs, costs nothing and gives the same answer every time; the model extractor can be switched in once the night budget exists. A missing store is not evidence either way, so it is cannot tell.

## Second choice

Reusing decision 0019's `approvals._claimed` word match. Rejected: its verb families (booked, deleted) differ from the spec's table (merged, nudged), and it is private to the approval gate.

## Done means

`evals/deterministic/test_gordon_claims.py` passes: fixture turns with a backed and an unbacked "sent", and only the unbacked one is reported with its turn id; each verb's receipt; the extractors; the built-in. The full deterministic suite and ruff pass.

## Out of scope

A model extractor on a schedule, the night budget, the morning report through Alfred and the Gordon page (step 7).
