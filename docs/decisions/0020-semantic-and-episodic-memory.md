# 0020: Semantic and episodic memory: bi-temporal facts, write-time decisions, hybrid ranking

Status: accepted, 2026-12-08. Component upgrade 9 of 11.

## Spec

Facts become bi-temporal (`valid_from`, `valid_to`, `learnt_at`,
`superseded_by`): a fact that changes is closed and pointed at its successor,
never deleted, and retrieval reads only open facts. Before a fact is stored,
the same subject's open facts are compared with it and the write is an add, an
update (the old fact is closed) or a skip (a duplicate); consolidation records
which in the memory ledger. Fact search ranks by reciprocal rank fusion (k=60)
over BM25 (subject weighted 3 to 1 over the body), recency and times used;
`ALFRED_MEMORY_RANK=bm25` keeps the old order. Episodes store their channel,
the ids of the facts kept with them and an importance, and are ranked in SQL by
BM25 plus recency decay plus importance. A size report (rows, bytes, weekly
growth) goes on the Memory page and never deletes.

Files: `estate/db.py`, `estate/memory/semantic/store.py`,
`estate/memory/episodic/store.py`, `estate/memory/consolidation.py`,
`estate/memory/__init__.py`, `estate/tools/notes.py`, `estate/ops/dashboard.py`,
`estate/ops/static/js/views.js`, `estate/ops/static/views/memory-ledger.js`,
`Makefile`. Evals: `evals/memory_sets.py` (the labelled sets),
`test_memory_recall.py`, `test_memory_lme.py`, `test_bitemporal_facts.py`,
`test_episode_scoring.py`, `test_memory_sizes.py`.

Done means: every item below has a deterministic eval, recall@5 and the
LongMemEval-style scores are pinned, and the full `make eval` passes.

## Chosen

- **Write-time decision by rule, not by a model call.** Words of three or more
  letters, or with a digit, less a short stop list. The new fact's words inside
  an open fact's: skip. An open fact's words inside the new one's, or a Jaccard
  overlap of 0.5 or more on the same subject: update. Otherwise add.
- **RRF over three lists** of the BM25 candidates (at most 50): BM25 order,
  newest first, most used first (ties keep BM25 order, so an unused store
  leans on relevance). Question words ("what", "is", "my") are dropped from
  the query in this mode only, so a question about something never stored
  finds nothing instead of every fact containing "is".
- **Episode score in SQL:** `bm25/(1+bm25) + 0.3/(1+age_days/30) + 0.2*importance`.
  Importance is `0.3 + 0.1 per fact kept`, capped at 1.
- **No extra model call for the episode summary.** The consolidation call that
  already writes the episode is asked for at most three short lines; the
  channel and fact ids come from the chat rows and the write path.
- **Item 7 (time-scoped recall) was already built** in decision 0019:
  `retrieval_gate.date_window` narrows `SqliteEpisodeStore.search` before
  ranking. It is reused, not rebuilt.

## Why

A model call per fact (as Mem0 does) would cost a call per kept fact and make
the decision differ run to run; the rule is free, the same every time, and its
verdict is in the ledger where the owner can see it. RRF needs no score
calibration between BM25, dates and counts, which is why it is the usual way to
fuse ranked lists without a new dependency.

## Second choice

A model-decided ADD/UPDATE/NOOP, as Mem0 does. It catches changes the rule
cannot ("Alex left Acme and joined Monzo" does not close "Alex works at Acme").
Left for a later turn: the ledger now records each decision, so a model's
choices could be compared against the rule's.

## Before and after

Measured with `evals/memory_sets.py` on a temp store.

| Measure | Before | After |
|---|---|---|
| Recall@5, 26 questions | 25 of 26 | 25 of 26 (the miss, "Which airline does Vinay fly?", needs stemming: "fly" against "flies") |
| Changed facts whose old value is still in the top 5 | 3 of 4 | 0 of 4 |
| Rows stored for 40 facts with 4 changes and 2 repeats | 40, all open | 38: 34 open, 4 closed as history, 2 repeats skipped |
| LongMemEval-style, 25 questions | 16 of 25 (single 5, multi 5, temporal 5, update 1, abstain 0) | 25 of 25 |
| Episode columns beyond date and text | 0 | 3 (channel, fact ids, importance) |
| Size report on the Memory page | none | rows and bytes for 3 stores, file size, 4 weeks of growth |
| `make eval` | 2428 passed, 0 failed | 2456 passed, 0 failed |

What moved the LongMemEval-style score: closing changed facts took update
from 1 to 4, recency in the fusion took it to 5, and dropping question words
took abstain from 0 to 5 (facts and episodes alike).

Two designs were measured and dropped on the way. Fusing BM25 and recency
with equal votes, and breaking ties by position, cut recall@5 to 23 of 26:
fusion now gives equal values an equal place. An episode recency weight of
0.3 let yesterday's passing mention of Lisbon beat June's hotel booking for
"Lisbon hotel trip"; 0.15 does not, and keeps 25 of 25.

## Left open

- The rule closes a fact only when the words overlap; a change phrased in new
  words leaves both open (recency then ranks the newer first).
- Two true facts with the same shape ("likes sushi", "likes ramen") would close
  one another. The old one stays in history and the Memory page shows it.
- Hosted fact stores and the Notion episode store keep their own ranking.
- An update sends the new text to Shared Memory; the old copy there is not
  retracted, since Shared Memory has no call for that from here.
- An edit through `manage_memory` or the Memory page still changes a fact in
  place (it now counts as learnt at the edit), and does not run the write
  decision. (Since decision 0087 such an edit adds a new fact and closes the
  old one, which stays as history.)

## Review

The reviewer read the four feature commits. Fixed with evals before the last
commit:

- Closed facts still reached MEMORY.md, the `memory/<id>.md` files Shared
  Memory imports, and the terminal's memory summary. All three read open
  facts now, and a closed fact's file is removed.
- The newest-first key put a bare date (`2026-12-08`) above a later time the
  same day. A bare date now reads as midnight.
- The `facts_au` trigger rebuilt a fact's search index on every use count and
  close. It fires only when the subject or text changes; older databases get
  the new trigger on connect.
- An edit kept its old `learnt_at`; it is set to the edit's time now.
- `FactStore.add` in `semantic/base.py` said it returns nothing; it names the
  id the SQLite store returns.
