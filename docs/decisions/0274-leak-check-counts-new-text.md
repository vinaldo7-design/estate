# 0274: the leak check counts only a branch's new text

Status: accepted, 2026-12-18.

## Context

`brief.leak` read the whole `git log -p` of Fox's branch and refused a push when
any 8-word run in it was in `quotes.sources`. Removed and context lines in a
diff are the trunk's text already, so a branch that only edits near quoted
text (the fix brief template in review_gate.py, an earlier pushed decision
record) could never push. Jobs 95 and 96 were blocked this way.

Files: `estate/runtime/brief.py` (`split_log`, `leak`),
`evals/deterministic/test_brief_leak_new_text.py`.

Done means: a quoted run on a removed or context line passes; one on an added
line or in a commit message is refused; one both added and removed passes; a
PR's title and summary are still checked whole.

## Chosen

`brief.split_log(log) -> (new, old)`: new is the commit messages and the added
lines (without "+"), old is the removed and context lines (without their first
character). `leak` refuses only when a run is in new, not in old, and in
`quotes.sources`.

## Why

A line the diff removes or keeps was on the trunk before this branch, so
repeating it leaks nothing new. Subtracting old runs also lets a moved or
re-indented quoted line through, which is equally the trunk's text.

## Second choice

Diff only against the trunk's tree (`git diff trunk...HEAD`) and check the
added lines. Rejected: it drops the commit messages, which must stay checked,
and needs a second git call where one already serves.

## Known gap

Old runs are taken over the whole range, not per commit. A branch whose first
commit adds a quoted run and whose second removes it passes, though the first
commit still carries the run when pushed. Squashing to one commit before a
push closes it; checking per commit is the follow-up.

Inside a hunk every line starting with "-" is removed text, including one
that shows as "---" (a removed "-- comment"); file headers come before "@@".
Header lines (commit, Author, Date, diff, index, ---, +++ before "@@") and
"\ No newline at end of file" go into neither part: outside a hunk only the
four-space-indented message lines are new. The brief's draft put headers in
new; the blind review held that to the brief's definition, and they are left
out so new is exactly what the brief names.

Out of scope: `quotes.sources`, the RUN length, the self.db write gate.
