# 0224: A queued Fox job logs to its own session

## Context

A job started from Fox's queue (`_fox_next` in `estate/ops/dashboard.py`)
ran `fox.respond(..., session_id=dash_session())`, so its brief and report
were written into the dashboard thread Mr Nair was typing in to Alfred. The
thread took the brief as its title, and `session_history` reloaded build
briefs into Alfred's working memory as if Mr Nair had said them.

Spec: a job started from the queue, with no one typing, logs its chat rows
to `fox-job-<id>` (`fox.job_session`), never to `dash_session()`. A message
Mr Nair types to Fox, and a "Fox, go", keep the dashboard session. The
consolidation batch (`consolidation.pending_rows`) leaves out every row of a
`fox-job-` session, whatever its `consolidated` flag says, so a job brief
can never become a fact about him. Files: `estate/ops/dashboard.py`,
`estate/runtime/fox.py`, `estate/memory/consolidation.py`,
`evals/deterministic/test_fox_job_session.py`.

Done means: a queued job writes no row to the dashboard session, the
thread's title stays his first message, consolidation ignores queued-job
rows, and a typed message to Fox still logs to the dashboard session.

## Chosen

Pass the session down: `_fox_turn(..., session_id="")`; `_fox_next` passes
`fox.job_session(job_id)`, and an empty value still means `dash_session()`.
Consolidation filters on the session prefix in SQL.

## Why

The caller knows whether anyone is typing; `_fox_next` is the only path
where no one is. The session prefix needs no schema or meta change, and old
rows can be refiled with one `UPDATE` of `session_id`. Fox rows are already
written with `consolidated = 1`; the prefix filter is a second wall that
also holds for a row refiled by hand. The pending counts on the dashboard
(ledger, command, rooms, memorybook, cli) still count by the flag alone, so
the flag is what keeps job rows out of those figures. The chat-history
picker (`session_list`) leaves `fox-job-` sessions out, so a job is not
listed as one of Mr Nair's conversations.

`session_id` is a nullable column. In SQL, `NULL NOT LIKE ?` is NULL, not
true, so a bare prefix filter would drop a row with no session from the
batch and the picker. Both filters read `session_id IS NULL OR session_id
NOT LIKE ?` (Gordon's gap, decision 0256).

## Second choice

Mark queued-job rows in `meta` and filter on it. Rejected: meta is JSON,
so the filter cannot be a plain indexed `WHERE`, and the thread title and
`session_history` would still need the session to be right.

## The rows already misfiled

The workshop shell cannot open `~/.estate/state.db`, so the move is code
that runs once when the dashboard starts: `fox.refile_misfiled`, called
from `fox_resume`. It changes `session_id` with an `UPDATE` and deletes
nothing.

- Rows 785 and 786 go to `fox-job-43`, rows 797 and 798 to `fox-job-44`
  (`fox.MISFILED`), on the owner's own evidence: each moves when it is a
  `source = 'fox'` row in a `dashboard-` session, whatever its text.
- Any other job that ran from the queue (`fox.ran_from_queue`) and whose
  brief starts a `source = 'fox'` user row in a `dashboard-` session,
  written while the job was building (`started_at` to `ended_at`), has
  that row, and Fox's reply to it (the next Fox assistant row in that
  session), moved to `fox-job-<id>`. Contract or not: a job with an empty
  contract is matched on its brief and times alone.
- The record keeps no flag for "started by the queue", so it is read from
  the times. A job joins the queue when made (`created_at`) or, for a
  brief Alfred passed, when the go confirmed it (the contract's
  `confirmed_at`). A typed message or a go starts its job at once; a job
  that started more than `QUEUE_GRACE` (10) seconds later waited for a
  lane, and `_fox_next` started it with no one typing. Those started at
  once stay in his thread: he typed them.
- Known gap: a job filed on a call that `_fox_next` started at once, with
  a lane free, looks typed and stays. It was his own words to Fox, so his
  thread is a fair home for it.
- Known gap, the other way (reviewer, decision 0256): a typed job that
  waited more than 10 seconds for a lane looks queued, and a re-queued job
  keeps its first `started_at`, widening its window. Either needs a row
  that starts with the brief to move, and nothing is deleted, so a wrong
  move is one `UPDATE` back.
- One Estate log row, origin `fox:refile-0224`, is the marker: a second
  start moves nothing, so a later go turn stays in his thread. The marker
  is written even when nothing moved, so a fresh home spends the refile on
  its first start, which is right: it has no old rows.

## Where the ids moved are recorded

The ids actually moved cannot be known until the move runs on the live
database, at the first dashboard start after merge, so no journal or
commit lists them. Every moved id is written to the `fox:refile-0224`
Estate log row's links, as `{"moved": {"<job id>": [row ids]}}`. The
summary is cut at 300 characters, so the links are the record.
`test_the_estate_log_row_lists_every_moved_id` pins that the links hold
every id moved, with enough jobs to overflow the summary.

A first version moved only jobs with a contract. Gordon failed it on PR
178: a job typed while the lane was busy has no contract and still ran from
the queue into his thread. The times rule covers both.
