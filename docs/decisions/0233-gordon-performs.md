# 0233: Gordon performs: fewer wrong blocks, the same real catches

Status: accepted, 2026-12-13 (job 57). Supersedes job 50's unmerged PR 180,
whose decision 0225 and journal are carried here verbatim.

## Context

Gordon's blind review blocked 21 of the last 22 of Fox's pull requests: about
12 rightly and 9 wrongly. The wrong ones fell into a few shapes: a test moved
to another file counted as deleted (PR 184), a judge eval's skip on a missing
key counted as a switched-off test (PR 185), a judge line Gordon could not
decide counted as a fault, and a permission change blocked where it wanted a
sign-off. The right ones must stay caught: helpers nobody calls (PR 176), an
eval never run in CI (PR 177), and the allow-list bypass PR 180 itself had.

Done means, each with a deterministic eval that fails on the old code:

1. A test removed from one file and added under the same name in another in
   the same diff is a move: a note. Where names differ, a net gain of new
   tests elsewhere in the diff covers the losses one for one (PR 184 lost 3
   tests in `test_command_groupchat_page.py` and added 16 in the new
   `test_talk_picker.py`). A net loss across the whole diff still flags.
2. `ALLOWED_SKIPS` entries carry a path prefix. A skipif on `not HAS_KEY`
   passes only under `evals/judge/`; under `evals/deterministic/` it flags.
3. An allowed skipif passes only when its whole first argument is the allowed
   condition, and it is the line's only skip. A skip statement is read across
   lines until its parentheses balance.
4. A rename within a file needs body similarity of at least
   `RENAME_SIMILARITY = 0.5`: common stripped body lines over the longer body
   (1.0 when both are empty). An unrelated delete and add flags.
5. A review whose only problems are cannot_tell lines has gate "look": the card
   says "Gordon could not tell; needs your look" and what evidence each line
   needs, the GitHub status is success with "owner look needed", and ship
   treats it as pending, never auto-blocked. The gate lives in
   `review_gate.py`; `review.py` stays verdict-only.
6. A permissions flag alone has gate "signoff": "permission change, needs your
   sign-off: <items>". Test files never raise it; `_NEW_TOOL` matches only a
   registry's `register(`, not `atexit.register`. Protected files still block.
7. The spend alarm's baseline leaves out usage rows with no "cached" key, and
   with fewer than 3 comparable days says cannot_tell.
8. `sourcing.py` runs nightly as the scheduler built-in `gordon_sourcing`; a
   "contradicts" word nudges once a day.
9. A case closes on a later pass of the same check, subject and item, or when
   its PR merges or closes; `review_gate.backfill` closes the open cases where
   that holds.
10. `review_gate.rereview(home, prs, repo)` re-runs the review for open PRs;
    running it on PRs 174 to 187 needs the running house.

Files: `estate/runtime/gordon/testrules.py`, `estate.py`,
`estate/runtime/review_gate.py`, `estate/runtime/ship.py`,
`estate/runtime/scheduler.py`, their evals, and the fixtures under
`evals/deterministic/gordon_diffs/`. `review.py` and `store.py` were locked
by job 58 throughout, so the gate recomputes the tests and permissions flags
from the diff in `review_gate.flags_of`, and case closing (`close_pr_cases`,
`backfill`) lives in `review_gate` on `store.connect`. When this work was
merged with trunk after PR 180 (decision 0242), `review.py`'s tests flag and
notes moved onto `testrules.check` too, so the two read one rule set.

## Chosen

One rule module, `testrules.check(diff)`, that reads the whole diff at once
(so a move or a net gain across files is visible), and a four-way gate
(pass, block, look, signoff) computed in `review_gate.gate_of` from the
verdict-only result `review.review` already returns.

## Why

Every wrong block came from reading one file or one line at a time, or from
treating "I cannot tell" and "this needs a human" as "this is wrong". Reading
the diff whole fixes the first; a gate with two owner-facing states fixes the
second without weakening what blocks: a fail line, a protected file, a net
test loss or an unexplained skip still block. Keeping the gate out of
`review.py` leaves Gordon's verdicts as evidence, and the policy on them in
one place in the house.

## Second choice

Per-file rules with a list of approved file pairs for moves. Rejected: PR 184's
moved tests changed names, so only a diff-wide count catches it, and a pair
list would need editing for every refactor. Also considered: making look and
signoff passes. Rejected: the owner must still see and decide them, so ship
treats them as pending.
