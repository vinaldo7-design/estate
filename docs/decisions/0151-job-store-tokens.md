# 0151: Fox's job store keeps tokens per job and per slice

Date: 2026-12-11. Built by Fox with the build tree, on the owner's approval.

## Frame

Every build is to be measured afterwards from the database. `state.db` `jobs` and `slices` hold model, steps, minutes, attempts and step-ups, and no tokens: tokens are only in `usage.jsonl` and the trace. A slice has minutes from a monotonic clock and no start or end, so its wall time cannot be placed on the day.

Files: `estate/runtime/jobs.py` (columns and migration), `estate/runtime/job_spend.py` (the readers), `estate/runtime/pool.py` (the worker's ledger row), `estate/runtime/tree.py` (a slice's times and tokens when it ends), `estate/ops/dashboard.py` (a job's tokens when its turn ends), `estate/ops/buildboard.py` and `estate/ops/static/views/buildboard.js` and `.css` (the Builds page).

Done means: a slice row and a job row each carry tokens in, out and cached once they end; a slice row carries `started_at` and `ended_at`; the Builds page shows them in the Build tree panel and the job's own in the Cost panel; a figure that was never recorded is NULL in the store and reads "not recorded" on the page.

## Chosen

- **Five new columns on `slices`, three on `jobs`, no new store.** `tokens_in`, `tokens_out`, `tokens_cached` on both, and `started_at`, `ended_at` on `slices`. All are nullable with no default: NULL means not recorded, never zero. `jobs.ensure` adds them to an older table, as it already does for the brief's columns.
- **`tokens_in` is the whole input, `tokens_cached` the part of it read back from the prompt cache.** The work a build cost is in minus cached plus out, the sum Gordon's Estate inspection already uses. The store keeps the three parts and the readers do the sum, so a later change of formula needs no migration.
- **Filled from the ledger, at the end.** A slice's figures are the `usage.jsonl` rows its worker and its reviewer wrote (`subagent` `writer:<slice>` and `writer:<slice>-review`) between its start and its end. A job's figures are `job_spend.of`: Fox's own turns by turn id, his subagents, his summaries and the tree workers by the job on their trace lines. A worker row has no turn id and a turn row has no worker, so no call is counted twice.
- **The worker's ledger row now carries `cached`** when the plan route reports it, as the tracer's row does. Before this, a worker's cached tokens were dropped.
- **Cached is "not recorded" when no row carried it.** The ledger writes `cached` only when it is above zero, so a build with no such row may have had none or may predate the field. The store says NULL and the page says "not recorded" rather than guess zero.
- **Filling never fails a build.** A ledger that cannot be read leaves the columns NULL.

## Why

The ledger is the ground truth and stays so; the columns are a copy taken once, when the work ends, so a build can be measured with one SQL query and no file walk. Nullable columns keep the page honest about rows from before today.

## Second choice

Compute the figures on every page load from `usage.jsonl` and store nothing. It needs no migration, and it makes every measurement a walk of a file that only grows, and a slice from last month unanswerable once its rows are hard to tell from a later slice of the same name.

## Not recorded

- Tokens of jobs and slices that ended before this change.
- Cached tokens of tree workers before this change, and of any call whose provider reported none.
- `started_at` and `ended_at` of slices recorded before this change.
