# 0244: Texting in character, reapplied on trunk

Date: 2026-12-14. Lands 0243 (job 67, PR 194) after PR 195 merged.

## Context

PR 194 was built on a hand-made copy of job 65's texting changes, so once
PR 195 merged the same files conflicted: `estate/tools/imessage.py`,
`evals/deterministic/test_alfred_unchanged_by_fox.py`, `evals/rosa_fixture.py`
and `skills/texting/SKILL.md`. The code in that copy matched trunk exactly;
only the docs differed.

Spec: on a branch from current trunk, reapply job 67's change on top of 195:
the personality step (step 9, later steps renumbered), the sister examples
from requests 52 and 55 beside a flat report, the fixtures `WITTY_52` and
`WITTY_55`, the comment that the report check lets wit through, the new
deterministic and judge evals, and the PINNED hash 652c1f7b7d58. 195's rules
stay word for word. Done means the full deterministic suite passes as before.

## Chosen

Reapply job 67's diff by hand onto trunk, one texting module, one SKILL.md and
one Rosa fixture, and open a fresh PR.

## Why

Trunk already holds 195 exactly as job 67's base had it, so the diff applies
line for line; a fresh branch keeps the history clean and the change small.

## Second choice

Merge trunk into the job 67 branch and resolve the conflicts there. Rejected:
the workshop cannot merge, and the duplicate base commit would stay in the
history.
