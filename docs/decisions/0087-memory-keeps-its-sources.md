# 0087: Memory keeps its sources, replaces instead of overwriting, and sorts against the logbook

Date: 2026-12-11

Frame: the owner's memory brief of 2026-12-10 asks for three things on the
stores that exist, with no graph database and no new machinery. (1) Every fact
and every lesson keeps the exact sentence it came from, when it was said,
where, and whether the owner said it or it was inferred. (2) A superseded fact
is retired with a pointer to its replacement and the date, stays readable, and
a fact with a known end carries it. (3) Sorting re-reads the source turns
before it keeps a note, corrects or drops a note the logbook contradicts, and
keeps no generalisation without a source turn; every lesson and recipe points
to its job. The "Memory health" numbers come from one function. Files:
`estate/db.py`, `estate/memory/semantic/store.py`,
`estate/memory/consolidation.py`, `estate/runtime/selfmem.py`,
`estate/runtime/retro.py`, `estate/runtime/reflector.py`,
`estate/tools/notes.py`, `estate/tools/memory_admin.py`,
`estate/ops/memory_health.py`, `estate/ops/static/js/views.js`. Done means a
deterministic eval for each of the three and for the health numbers, every
existing row kept by the migrations, and `make eval` and `make lint` green.

## What the code did before

- Facts (decision 0020, 0021): a fact had `source` (user, consolidation,
  owner-confirmed, owner-corrected, claude-import), `origin` (mail and the
  like), `learnt_at`, the episodes it came from and `confirmed`. It did not
  keep the sentence it came from, when that was said, the channel, or whether
  the owner said it. A consolidated fact pointed at its batch's episode, which
  is a three-line summary, not at a chat row.
- Replacing: `write` already closed the old fact with `valid_to` and
  `superseded_by`, and `history` read the chain. Two paths still overwrote:
  `update` (the manage_memory tool) edited the text in place, and `delete`
  removed the row. No fact could carry a known end.
- Sorting: nothing in the code runs nightly. The sorting is consolidation,
  which runs when a batch is due (importance, idle or the backstop), and its
  set-aside pile is `pending_facts`. It kept what the summariser proposed
  after the filters, and never looked back at the chat rows to see whether a
  row says it. A later batch that restates a fact closes the old one; one
  that would replace a confirmed fact waits.
- Lessons and recipes: a lesson has `evidence`, `source` (a closed set) and
  `created_at`. A retrospective's evidence line starts "Job N", and a recipe's
  does too, but only as text: no field named the jobs.
- Health: `facts.used` counts uses with no date, so "not used in 30 days"
  could not be answered. No function gathered the numbers.

## Chosen

- Facts gain columns, all added by `ALTER TABLE` with defaults, no row
  rewritten: `quote` (the exact sentence), `said_at`, `said_where` (chat,
  mail, call, told, or the third-party source), `said_by` (owner or
  inferred), `source_rows` (the chat rows it came from), `ends_at` and
  `last_used`. `pending_facts` gains the same provenance, so a fact that
  waits keeps it. A row from before reads as unknown, and is never guessed.
- `save_note` and the Memory page's correction are "told" by the owner. A
  skip fills provenance an open fact lacks; it never replaces what is there.
- `update` replaces: a new row, and the old one closed and pointing at it.
  `delete` stays, for the owner's own "remove this".
- Consolidation grounds each proposed fact in the batch's chat rows before it
  keeps it (`ground`). The summariser is asked for the sentence; the code
  checks the sentence is in a row, and looks for one itself when it is not.
  A fact no row supports is dropped as `ungrounded`. A fact whose quoted
  sentence is in a row but which names a number, address or link no row
  holds is corrected to the quoted sentence. A known end comes back as a
  date and is kept in `ends_at`.
- Lessons and recipes gain a `jobs` column, filled from "Job N" evidence
  lines, backfilled for old rows, and passed by the retrospective. A lesson's
  sentence is its evidence line, its date `created_at`, its place `source`,
  and it is the owner's when `source` is `owner_words`. The owner's message
  text still never enters self.db (decision 0078): a lesson cites, it does
  not quote him.
- `estate/ops/memory_health.py::memory_health(home)` returns the five
  numbers, reading both databases read-only.
- The Memory page shows the new fields on the selected fact.

## Why

A source on the record is what lets a reader, or the sorting itself, tell a
temporary statement from a lasting one and a coding task from a fact about
him. Checking the sentence in code, rather than trusting the model that wrote
it, is the point of the grounding. Everything is a column on a table that
exists and a step in the consolidation that exists.

## Second choice

A nightly sweep on the scheduler that re-reads every open fact. Not built:
the scheduler's checks only read today, a fact grounded when kept gives a
sweep nothing new to find, and facts from before this change have no source
rows to re-read. It becomes worth building once facts are old enough that
later turns may contradict them without restating them.
