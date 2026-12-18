# 0054: The promises ledger

**Date:** 2026-12-09

## What was asked

Rank 8 of the owner's "second you" list (2026-12-09). When a conversation
holds a promise ("I'll send Sam the deck on Friday", or someone promising the
owner something), Alfred keeps it: who owes whom, what, by when, and the
episode it came from. On the due day a nudge says so, once. `/promises` in the
dashboard chat lists the open ones, and `/promises done N`, `/promises drop N`
and `/promises keep N` close or confirm one.

Files: `estate/db.py` (one table), `estate/memory/promises.py` (record, list,
close), `estate/memory/consolidation.py` (one more key in the summariser's
JSON), `estate/runtime/scheduler.py` (the `promises_due` built-in),
`estate/ops/dashboard.py` (the `/promises` command), the docs that list chat
commands and built-in checks, and `evals/deterministic/test_promises.py`.

Done means: a fake summariser's promise lands in `promises` with its episode;
one only mail or the web said waits for the owner, marked with its source; a
dry run writes none; the built-in nudges once on the due day and never on
another; `/promises` lists, closes, drops and confirms.

## Chosen

Promises are found by the consolidation pass that already reads every
exchange. Its JSON gets one more key, `promises`, a list of
`{owes, to, what, due}`. The prompt gives today's date so "Friday" becomes a
date, and asks for `user` for the owner. A due that is not `YYYY-MM-DD` is
kept as no due date.

They live in one new table in `state.db`, `promises`: owes, owed_to, what,
due, episode_id, origin, status (`open`, `waiting`, `done`, `dropped`),
created_at and decided_at. Nothing is deleted. A repeat of an open promise
(same people, words and due date) is not added twice.

Third party, as for facts (decision 0021): when the batch read mail,
messages, the web or GitHub and the owner's own messages do not hold the
promise's words (`owner_said`), the promise is kept with `origin` set to that
source and status `waiting`. It is listed apart, never nudged, and
`/promises keep N` opens it.

The `promises_due` built-in reads `state.db` read-only, like `facts_waiting`,
every 60 minutes, and finds each open promise whose due date is today in
local time ("Due today: ..."). The nudge key is `promise:<id>:<due>`, so it
fires once per due date, and again only if the date changes. The reviewer
pointed out that a Mac asleep or a scheduler off all day would miss the day
for good, so a promise whose date has passed is also found ("Was due ...")
under the same key: it still nudges once, on the due day or the first tick
after it. `/promises` marks a passed date "overdue".

`/promises` is a dashboard chat command beside `/nudges`. Its writes change
only Alfred's own `state.db`, so they need no approval. Nothing is sent off
the Mac.

## Why

The consolidation pass already reads the exchanges, knows the episode and
knows whether the batch read someone else's text, so a second model call
would only repeat that reading. One table keeps promises out of facts, where a
due date and a done state have no column and the retrieval gate would read
"Sam owes the deck" back into every prompt about Sam. This is rung 1 of the
footprint ladder: no new tool goes into every prompt.

## Second choice

A separate small pass over each batch with its own prompt. It would keep the
summariser's prompt unchanged and could be switched off alone, but it costs a
second model call per batch and has to recompute the episode and the third
party source. If promise extraction proves noisy, that pass is where it moves.

## What it does not do

- A promise is found only when its batch consolidates (decision 0021's
  importance trigger), so one made in the last exchanges of the day waits for
  the next batch.
- There is no reminder before the due day, and only the one nudge: an
  overdue open promise is listed by `/promises` but not nudged again.
- A dry run lists the promises it found without the repeat check, so it may
  show one a real run would skip as already open.
- No dashboard page yet; the Nudges page shows the due-day nudge.
- The summariser has never been asked for promises on real conversations, so
  its recall is unknown. The evals use a fake summariser.
