# 0056: Your file, on the Memory page

**Date:** 2026-12-09

Rank 7 of the owner's second-you list (2026-12-09): one place to see
everything Alfred knows about him, grouped by topic, each fact with where it
came from, and buttons to confirm, correct and forget.

## What it does

The Memory page's Semantic tab was most of the way there: it listed every open
fact with edit and delete buttons, the facts waiting for the owner, and the
history of closed facts. It is extended, not duplicated, and renamed "Your
file" (`#memory/semantic`, the same address).

- **Grouped by topic.** A topic is the fact's subject. Topics are listed by
  their most recently learnt fact, newest first; facts inside a topic too.
- **Where each fact came from.** Who said it (you told Alfred, from a
  conversation, you corrected it), the origin when someone else's text said it
  (mail, web), whether the owner confirmed it, and each episode it came from
  with its date and channel. Built by `SqliteFactStore.file()`, which only reads.
- **Confirm** sets `confirmed = 1` (decision 0021), so a later consolidated
  fact that contradicts it waits for the owner instead of replacing it.
- **Correct** writes a new fact, confirmed, `source = 'owner-corrected'`, no
  origin, keeping the old fact's episodes, and closes the old fact with
  `valid_to` and `superseded_by` pointing at the new one (decision 0020).
- **Forget** closes the fact: `valid_to` is set and `superseded_by` stays
  empty, which is how the History list tells a forgotten fact from a corrected
  one. No row is deleted. Retrieval already reads only open facts.
- The page's old `update_fact` (an edit in place) and `delete_fact` (a hard
  delete) actions are replaced by `correct_fact` and `forget_fact`; nothing else
  called them. A new `confirm_fact` action joins them.

Every write is to Alfred's own `state.db`, so none needs approval. A corrected
fact is stored with `synced = 1`: it is not sent to Shared Memory.

Files: `estate/memory/semantic/store.py`, `estate/ops/dashboard.py`,
`estate/ops/static/js/views.js`, `estate/ops/static/js/memory.js`, evals in
`evals/deterministic/test_your_file.py`. Done means each action and the
grouping are pinned by a deterministic eval, and `make eval` is green.

## Chosen

Extend the Semantic tab of the Memory page, with three store methods
(`confirm`, `correct`, `forget`) and one read (`file`), and no new table.

## Why

- Leanness: the audit scored it 5 of 10. A second page would show the same
  facts twice and need its own route, rail link and pins.
- The bi-temporal columns (0020) and the confirmed flag (0021) already hold
  everything the three buttons need, so no schema change.
- A hard delete lost the fact for good and left no trace that the owner had
  asked Alfred to forget it; a closed row is kept as history like any other.

## Second choice

A separate "Your file" page under `static/views/` with its own `/api/file`
route. Cleaner as a module, but it repeats the Semantic tab almost line for
line, and the tab would then have to go or drift. Rejected on leanness.

## Gaps

- The `manage_memory` tool (the agent's own edits) still updates in place and
  deletes outright; only the page's buttons follow this record. (Since
  decision 0087 its update replaces the fact and keeps the old text; its
  delete still deletes.)
- Forget does not reach Shared Memory: a fact already sent there stays there.
- A topic is the raw subject, so "sam" and "sam patel" are two topics; the
  People page merges names, this page does not.
