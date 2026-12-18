# 0242: PR 188 merged with trunk after PR 180, one test rule set

**Date:** 2026-12-13

PR 188 (job 57, decision 0233) could not merge: PR 180 (job 50, decision 0225)
merged first and changed the same Gordon files. PR 180 put per-file test rules
in `testrules.py` (`lost_tests`) and called them from `review.py`'s flags and
notes. PR 188 rewrote `testrules.py` as one whole-diff `check(diff)` returning
flags and notes, and dropped `lost_tests`, so trunk's `review.py` would break.

Files: `estate/runtime/gordon/testrules.py`, `estate/runtime/gordon/review.py`,
`estate/runtime/review_gate.py`, `estate/runtime/gordon/estate.py`,
`estate/runtime/scheduler.py`, `estate/runtime/ship.py`, the Gordon evals and
the docs PR 188 touched. Done means: both changes survive, the deterministic
suite passes, and a test proves the rule set is defined once.

## Chosen

PR 188's `testrules.check` is the one rule set. `review.py`'s `flags()` sets
its tests flag from `check(diff)[0]` and `notes()` returns `check(diff)[1]`;
the gate calls the same function. Everything else from both PRs is kept:
PR 180's evals and fixtures (PRs 174 and 176), and PR 188's four-way gate,
cases that close, comparable spend days and `gordon_sourcing`.

## Why

The brief asked for PR 188's whole-diff rules to take over where they overlap,
with never two copies. With one function, `review.py`'s stored verdict and the
gate's recomputed one now agree, which also closes PR 188's own known gap
("review.py still stores its verdicts with the old flags") for the tests flag.
The permissions flag is not unified: `review.py` keeps its wider new-tool
pattern, while the gate skips test files. That is left for a follow-up, as the
brief asked for conflicts only. One behaviour change from 0225: a same-file
swap of test names is a rename note only when the bodies are at least half
alike; otherwise it flags as a deletion.
`test_the_rule_set_is_defined_once` and
`test_review_flags_and_notes_come_from_testrules` hold it.

## Second choice

Keep PR 180's per-file `lost_tests` in `testrules.py` beside `check` for
`review.py`. Rejected: two rule sets that disagree on moves across files, the
very case PR 188 fixed.

The workshop can push only to its own branch, so this ships as a new PR that
supersedes PR 188 rather than an update to it.
