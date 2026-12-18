# 0011: A coding playbook for workshop turns, and a checker that reads it back

**Date:** 2026-12-08

## Chosen

The owner asked for a way of working on Alfred's own code that spends fewer
tokens and follows sound practice. It is modelled on the ideas in Matt
Pocock's published Claude Code skills (a domain model first, a short spec,
vertical slices, a red-green-refactor loop, guardrails), written fresh here.

**Spec.** Three features, one commit each.

1. **The playbook** (`docs/workshop-playbook.md`). Six steps: frame, slice,
   red-green-refactor, lean context, small diffs, review. Its `## On every
   turn` section is a short checklist, and `self_card.note` adds it after the
   card and before the journal rule on every `/workshop` turn. The checklist
   has its own cap (`PLAYBOOK_MAX_CHARS`, 1200), separate from the card's
   2400, so a long status table never pushes the playbook out. `workshop.py`
   is protected and is not touched: the playbook reaches the prompt through
   `self_card.py`, which `app.py` already calls.
   Touches: `docs/workshop-playbook.md`, `estate/runtime/self_card.py`,
   `evals/deterministic/test_self_card.py`. Done when this repo's own note
   carries all six steps and a missing playbook costs only the checklist.
2. **The checker** (`estate/runtime/workshop_check.py`). It reads one
   workshop turn's tool calls from the trace and flags four breaks of the
   playbook:
   - `code before test`: an Edit or Write to a code file (`.py`, `.js`,
     `.css`, `.html` outside `evals/` and `docs/`) before any file under
     `evals/` changed in that turn. Docs are left out on purpose, because the
     playbook says to write the decision record first.
   - `read twice`: the same file read twice with the same range (path, offset
     and limit). Reading two different ranges of one big file is what the
     playbook asks for, so it is not flagged.
   - `many full evals`: more than one full `make eval` (or pytest on the
     whole suite).
   - `commit without a test`: a `git commit` when the files edited since the
     last commit include a code file and no test file. A docs-only commit is
     not flagged.
   The reflector calls it after every workshop turn and turns each flag into
   a candidate lesson, with the turn and the file as its evidence and
   `test_result` or `commit` as its source. A flag is never a failure: the
   turn has ended, and only the owner confirms a lesson. A checker that
   raises is logged and costs only its own lessons.
   Touches: `estate/runtime/workshop_check.py`, `estate/runtime/reflector.py`,
   `evals/deterministic/test_workshop_check.py`. Done when each rule fires on
   a fake trace, a clean trace gives no flag, and the reflector stores the
   flags as candidates.
3. **Two self-skills**, `frame-and-slice` and `tdd-slice`, proposed in this
   session's journal file so `SelfMemory._import_journal` records them in
   the `skills` table and the Alfred page shows them. Their evidence is this
   session's commits.
   Touches: `docs/journal/2026-12-08-workshop-playbook.json`,
   `evals/deterministic/test_workshop_playbook_skills.py`. Done when a store
   opened on `docs/journal/` holds both, with steps and evidence.

## Why

- **A checklist on the card, the full text in a file.** Putting the whole
  playbook in every workshop prompt would cost about 4,000 characters a
  turn. The card carries the short form; the long form is one Read away when
  a step is unclear.
- **The checker proposes, it does not block.** A hook that refused an Edit
  before a test would stop legitimate work (a typo fix, a doc), and the
  protected `workshop.py` owns the workshop hook. Reading the trace after the
  turn costs nothing during it and feeds the lessons loop the owner already
  reviews.
- **Skills through the journal.** The journal import is the one path that
  already writes self-skills with the privacy check; adding a seed function
  would be a second.

## Second choice

Adding the playbook to `workshop.PROMPT`. It is the natural place, but the
file is protected, and the self card is already the part of the prompt that
is built from files in the repo, so a playbook edit needs no code change.

## Measured

| What | Before | After |
|---|---|---|
| Workshop note from `self_card.note` (this repo, no lessons), characters | 1,464 | 2,221 |
| Playbook rules the reflector checks after a workshop turn | 0 | 4 |
| Reflector rules in all | 4 | 8 |
| Deterministic evals passed | 2,123 | 2,142 |

The note grows by 757 characters a turn; carrying the whole playbook would
have cost 4,680, so the checklist-plus-file design saves about 3,900
characters on every workshop turn for the same six steps. What it gains in
steps per task is not measured yet: the checker's lessons over the next few
workshop turns are the measure.

## Review

The reviewer found three real faults in the checker, each fixed with a test
before the last commit: a checkout inside a folder named `alfred` read every
test as code, a cut-off Read lost its range and looked like a repeat, and a
`git commit` chained after `git add` was missed. The read-twice lesson's text
no longer promises a check (re-reading a file just edited) it does not make.
