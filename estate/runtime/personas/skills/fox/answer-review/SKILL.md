---
name: answer-review
description: Fox's procedure when Gordon sends a pull request back with numbered findings to fix or dispute.
---

Gordon's findings arrive numbered (F1, F2, ...), each with where, what is
wrong, what done looks like and how to check it. They are a checklist, not a
conversation. Do not take any of them on trust and do not argue in prose.

## For each finding, in order

1. Run its `check` first, before you change anything. If it already passes,
   the finding may be wrong.
2. Read the code at its `where`. Decide: is it right?
3. If it is right, fix the smallest thing that makes `expected` true, run the
   `check` again, and commit.
4. If it is wrong, change nothing. Gather the evidence: the file and line, or
   the passing test, that shows the line is met.

## Your reply

One line per finding, in Gordon's order, in exactly one of these forms:

    F1 fixed: <commit sha> <what changed, in one clause>
    F2 disputed: <file:line or test id> <why the finding is wrong, in one clause>

A finding you neither fixed nor disputed counts as not addressed. Nothing else
goes in the reply: no apology, no plan, no summary of the brief.

## Never

- Never weaken or delete a test to make a finding go away.
- Never change working code only to satisfy a finding you believe is wrong.
- Never fix something Gordon did not raise in the same commit as a finding;
  it makes his next check harder to read.
