# 0041: A reworded lesson is the same lesson

**Date:** 2026-12-08

## Why

By the night of 2026-12-08 Alfred had 42 candidate lessons from his workshop
turns. One rule, "a decision record needs the headings Chosen, Why and
Second choice", was stored four times in four wordings (lessons 14, 25, 36
and 40), each with one piece of evidence. `add_lesson` and the curator's fold
only matched the same words, so a repeated mistake never piled up evidence on
one lesson, and the curator's promotion rule (three pieces of evidence) could
not see it.

## Chosen

`selfmem.same_lesson(text, rows)` treats two lessons as one when the shorter
one shares at least `LESSON_SAME` (0.7) of its content words with the other,
after dropping common small words.

1. `SelfMemory.add_lesson` returns the id of a stored lesson that says the
   same thing, reworded or not, instead of adding a new row. The reflector
   then adds the new evidence to it, as it already did for an exact repeat.
2. `curator.fold` groups lessons the same way, so `make curate` folds the
   rewordings already stored. On a copy of the 2026-12-08 store it folds
   lessons 25, 36 and 40 into 14 and touches nothing else.

On those 42 lessons the four rewordings overlap 0.70 to 0.80; the closest two
different lessons overlap 0.58.

## Second choice

Asking a model whether two lessons match. It would judge rewordings better,
but the reflector calls no model (decision 0004) and this one rule covers the
cases seen so far.

## Evals

`evals/deterministic/test_self_lessons.py` pins the four real rewordings as
one lesson, two close but different lessons as two, and the reflector adding a
rewording as evidence. `evals/deterministic/test_curator.py` pins the fold of
rewordings stored before this change.
