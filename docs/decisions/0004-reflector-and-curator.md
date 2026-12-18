# 0004: The reflector proposes lessons from the trace, and the curator tends them

**Date:** 2026-12-08

## Chosen

Two modules close the loop of decision 0001: lessons that come from what a
workshop turn did, and a store of lessons that does not only grow.

**The reflector** (`estate/runtime/reflector.py`) runs after every workshop
turn, from the workshop branch of `Alfred.respond` in `estate/app.py`. It reads
the turn back from the trace with `workshop_stats.summarize`, takes the
`eval_runs` rows recorded between the turn's start and end, and applies four
plain rules. No model is called.

| Rule | Fires when | Source |
|---|---|---|
| Many full evals | the turn ran the whole suite 3 times or more | `test_result` |
| Red then green | an eval run in the turn failed and a later one passed | `test_result` |
| Step cap | the turn stopped at its step limit | `commit` |
| No commit | the turn edited files and made no commit | `commit` |

Each proposal goes through `SelfMemory.add_lesson`, so `find_private`, the
closed set of sources and the candidate status all still apply. A lesson the
rules have proposed before is the same row: the new evidence is added to it on
its own line by `SelfMemory.add_evidence`, which passes the same check. A
reflector that fails is logged, and the turn still returns its reply.

**The curator** (`estate/runtime/curator.py`, `make curate`) does three things,
in this order, and prints what it did:

1. **Fade.** A candidate that nothing has touched for 30 days (no new evidence,
   no move) is retired, with the reason stored in the new `reason` column.
2. **Fold.** Lessons whose words are the same after lower-casing and dropping
   punctuation are folded into one: the older keeps the evidence of both, and
   the newer is retired with the reason "folded into lesson N". A confirmed
   lesson is never folded into a candidate, because only the owner confirms;
   the keeper is the oldest among the most advanced status.
3. **Propose.** A confirmed lesson with 3 pieces of evidence or more, or 60
   days old, is listed in `docs/journal/promotions.md` for the owner to read.
   The curator never edits `AGENTS.md` or any other doc, and never moves a
   lesson to `promoted`: the owner does that on the Alfred page.

## Why

- Rules, not a model, because a lesson's evidence must be a test result or a
  commit (0001). A count read from the trace is that; a model's summary of the
  turn is not, and it could repeat words from the chat.
- Reusing `workshop_stats.summarize` keeps one reading of the trace. A second
  copy would drift the first time a tool is renamed.
- Evidence that accumulates gives "3 pieces of evidence" a meaning. `add_lesson`
  keeps its old behaviour (a repeat returns the first row unchanged), so the
  journal import and its evals are untouched.
- A candidate fades from its last touch, not its birth, so a rule that keeps
  firing is not retired while it is still being proved.
- Folding needs no fuzzy matching. Two lessons that differ in a word may say
  different things, and only the owner can tell.

## Second choice

A model call that reads the whole turn and writes lessons came second. It would
find lessons the four rules cannot, but its text would come from the turn's
conversation, which can hold personal details no check recognises, and its
evidence would be its own say-so.

Counting evidence in a separate table came third. It would allow a date per
piece, but it means a second write path through the privacy check and a join
on every read, for a number the curator reads once.

An "Ask the curator" button on the Alfred page was left out: it needs a new
`POST` route, and the dashboard's routes are pinned by an eval. `make curate`
is enough until the owner asks for the button. `/curate` in chat was left out
too, because `estate/ops/commands.py` discovers graph workflows only.
