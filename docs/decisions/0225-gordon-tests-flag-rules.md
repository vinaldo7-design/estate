# 0225: Gordon's tests flag reads test files only, and knows a rename

Status: accepted, 2026-12-13 (job 50)

## Context

Gordon's blind review (`estate/runtime/gordon/review.py`, `flags()`) blocked
almost every PR with "flags raised: tests". The evidence in his verdicts:
PR 174 renamed a test and it counted as a deletion; PR 176 added the
anti-cheat scan, and the words "pytest skip ... @unittest.skip" in its source
docstring counted as an added skip; six earlier PRs were blocked on the node
`skipif` before that case was carved out.

Done means:

1. The skip check and the deleted-test check read only test files: a `.py`
   file under `evals/` or `tests/`, or named `test_*.py` or `*_test.py`.
   Source code that mentions skips never flags.
2. A skip is a skip in code, not in a string or a comment: the line is read
   with its string literals and its comment taken out first.
3. A test is deleted only on a net loss in its file. Where one `test_` name
   goes and another arrives in the same file, it is reported as
   "renamed X to Y" (a note, stored as a passing "note tests" row) and does
   not flag. A net loss still flags each test beyond the renames.
   (Superseded by 0233 and 0242: rules now read the whole diff, and a rename
   needs body similarity of at least 0.5.)
4. A skip whose reason is on the allow-list does not flag. The list lives in
   one place, `ALLOWED_SKIPS` in `estate/runtime/gordon/testrules.py`, and
   holds one entry today: a skip only when node is missing (CI installs
   node). Every other skip still flags.
5. One rule set: `testrules.py` holds the test-file test, the test and skip
   patterns, the allow-list and the rename rule. `review.py` uses it, and job
   46's `integrity.py` must import it rather than keep its own copy. An eval
   pins that the skip pattern is written in one module of the package only.

Files: `estate/runtime/gordon/testrules.py` (new), `estate/runtime/gordon/review.py`,
`evals/deterministic/test_gordon_testrules.py` (new),
`evals/deterministic/test_gordon_review.py` (one fixture diff that no longer
means a deletion), `evals/deterministic/gordon_diffs/pr174.diff` and
`pr176.diff` (the blocked diffs, saved).

## Chosen

A small shared module of rules, `testrules.py`, with `review.flags()` reading
it, and a separate `review.notes()` for renames so `flags()` stays the list of
what blocks.

## Why

The bug was two blunt rules, both easy to state exactly: which files are
tests, and what counts as losing a test. Putting them in one module gives job
46's scan the same answers without a second copy, and the guard eval makes a
second copy fail `make eval` rather than drift.

## Second choice

Fold the review's tests flag into job 46's `integrity.scan`. Rejected for now:
that module is not on trunk yet, and its rename rule is the same blunt one
(any name gone counts), so it would carry the bug with it. When it lands, its
`_TEST_DEF`, `_SKIP` and `_is_test_file` become imports from `testrules`, and
its removed-test kind should use `testrules.lost_tests`.

## Left for others

- `evals/deterministic/test_owner_profile_v3.py` lives on job 45's branch, not
  here, with the module it tests. Its
  `test_no_repo_file_holds_the_real_profiles_address_lines` reads the live
  home and calls `pytest.skip`. The fix belongs on that branch: write a made-up
  v3 profile into `tmp_path`, point the check at it, and drop the skip.
- Re-running Gordon's review on PRs 174 and 176 needs the running house, after
  this merges.
