# Workshop playbook

How Alfred works on his own code in a `/workshop` turn. The aim is two
things at once: sound engineering, and as few tokens and steps as the job
allows. The ideas come from Matt Pocock's published Claude Code skills (a
domain model first, a short spec, vertical slices, a red-green-refactor
loop, guardrails), rewritten here for this repo. Decision 0011 says why it is
built this way.

The `## On every turn` section below is what every workshop turn's prompt
carries, through `estate/runtime/self_card.py`. Keep it short: it has a cap
of 1200 characters. The rest of this file is the long form, one Read away.
After each workshop turn, `estate/runtime/workshop_check.py` reads the turn
back from the trace and proposes a candidate lesson for each step it broke.

## On every turn

1. Frame: restate the task as one paragraph of spec in the decision record, with the files it touches and what done means.
2. Slice: split it into vertical slices, each one test plus the code that passes it.
3. Red, green, refactor, per slice, with make eval-changed. Never write code before its failing test.
4. Lean context: find files through the code map, read line ranges not whole files, batch independent tool calls in one step, write a new file whole, never re-read a file you just edited.
5. Small diffs: one commit per slice or feature, each with its test. No drive-by refactors.
6. Review: ask the reviewer subagent before the last commit, and run the full make eval once.
7. Shell: Bash runs one allowed command at a time, with no pipes, `&&` or redirects. Run tests and lint only through make eval-changed, make eval and make lint; a bare python, pytest, uv or ruff is not on the PATH.

## 1. Frame

Before any code, write the task down as a spec of one paragraph per feature,
in the decision record for the turn (`docs/decisions/NNNN-*.md`):

- the words the domain uses, and the one or two terms a newcomer would trip
  on, defined;
- the files the change touches, by path, found through the code map;
- what done means: the test that will pass, the doc that will say so.

If the spec cannot be written, the task is not understood yet. Ask one
question, or hand the explorer subagent the open part, before building.

Measure first. Record a baseline number for what the change should improve
(characters per result, steps per task, eval counts) before the first edit,
and the same number after, in the decision record and the journal.

## 2. Slice

Cut the work into vertical slices. A slice goes end to end through the layers
it needs (a store, a function, a route, a doc line) and is proven by one
test. Horizontal cuts ("all the storage first, then all the routes") leave
nothing working until the end, and a step cap then leaves nothing at all.

A good slice is small enough to finish in a few steps and to commit on its
own. List the slices in the decision record in the order you will build
them.

## 3. Red, green, refactor

For each slice:

1. **Red.** Write the failing test first, and run `make eval-changed` to see
   it fail for the reason you expect. A test that passes before the code
   exists tests nothing.
2. **Green.** Write the least code that passes it. Run `make eval-changed`.
3. **Refactor.** Tidy what you just wrote, with the tests green, and only
   what you just wrote.

The workshop checker flags an Edit to a code file (outside `evals/` and
`docs/`) before any test file changed in the turn.

## 4. Lean context

Every step is a full model call, and every file read stays in the context for
the rest of the turn.

- Find files through the code map and the self card. For anything they do
  not answer, ask the explorer subagent and keep its conclusion, not the
  file dumps.
- Read a line range (`offset`, `limit`) when you know where the code is.
  Grep with `-n` to find the range.
- Put tool calls that do not depend on each other in one step: three reads
  together, edits to several files together, then one test run.
- Write a whole new file in one Write, not edit by edit.
- Never re-read a file you just edited: the edit would have failed if it had
  not applied. The checker flags the same file read twice with the same
  range.

## 5. Small diffs

- One commit per slice or per feature, and each commit carries its test. The
  checker flags a commit whose edited code files came with no test file.
- No drive-by refactors. A tidy-up the task did not ask for goes in the
  backlog, not the diff.
- Fix the doc your change makes false in the same commit (AGENTS.md rule 9).

## 6. Review

- Before the last commit, ask the reviewer subagent to read the diff. Give it
  the change, not your conclusion.
- Run the full `make eval` once, before that commit. While iterating, only
  `make eval-changed`. The checker flags more than one full run in a turn.
- End with what changed, the before and after numbers, and what you could
  not check.
