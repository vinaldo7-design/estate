# 0022: Tools for the owner and the workshop

**Date:** 2026-12-08. Component upgrades, turn 11 of 11.

## Spec

Four small tools, none of which calls a model:

1. `alfred doctor` prints one line per check: the provider and whether its key
   is set, which secret names hold a value (never the values), each SQLite
   file's `PRAGMA integrity_check`, free disk, the dashboard port, and the
   workshop worktree's branch and cleanliness. A line that fails says what to
   do. Exit 1 when any line fails.
2. `alfred backup` writes `~/.alfred` into
   `~/.alfred-backups/alfred-YYYYMMDD-HHMMSS.tar.gz`. Databases are copied
   with SQLite's backup API from a read-only connection, so rows still in a
   WAL file are kept and nothing in `~/.alfred` changes. Credentials, `.env`
   and token files are left out unless `--with-secrets`.
3. A Workshop stats page (`#workshop`, `views/workshop-stats.js`): the
   `make workshop-stats` table, plus steps per minute per turn as a trend line.
4. A plan usage meter: today's input, output and cached tokens, from the
   training record with turn receipts filling in for turns it lacks, against
   `ALFRED_DAILY_TOKENS` when set. A readout in the overview's stat band and a
   scheduled nudge (`tokens_over`) once a day passes it.

Files: `estate/ops/upkeep.py` (new, holds doctor and backup), `estate/__main__.py`,
`estate/ops/workshop_stats.py`, `estate/ops/pricing.py`,
`estate/runtime/scheduler.py`, `estate/ops/dashboard.py`,
`estate/ops/static/views/workshop-stats.js` (new), `js/views.js`, `index.html`,
`views/ledger.css`, docs. Done means each has a deterministic eval and the full
suite is green.

## Before and after

| Item | Before | After |
|---|---|---|
| doctor | 0 of the 6 checks in one command (`alfred connections` covers integrations only) | 6 kinds of check, one line per SQLite file; every failing line carries a fix |
| backup | No command. A raw copy (as `scripts/demo_seed.py` does) kept 0 of 50 rows still in the WAL, and 6 of 6 secret files | 50 of 50 rows, 0 of 6 secret files (all 6 with `--with-secrets`), archive created mode 600; `state.db` and its WAL byte-identical afterwards |
| workshop stats page | Terminal only, 0 dashboard views | 1 page (`#workshop`): the table with steps per minute, and the trend line |
| usage meter | No daily figure anywhere; `usage.jsonl` is all-time and API-priced | Today's in, out and cached tokens on the overview, against `ALFRED_DAILY_TOKENS`; one nudge a day past it |

`make eval`: 2,522 passed before, 2,544 after, 0 failing either time.

The one file a backup does change is the database's `-shm`, SQLite's
shared-memory lock index, which any reader updates (the dashboard included).
It holds no rows; `test_backup.py` compares every other file.

## Chosen

Doctor and backup in one new module, `estate/ops/upkeep.py`; the stats page
as a view over `workshop_stats.payload`, which reuses `summarize` and `read`;
the usage meter as `pricing.daily_tokens` beside `usage_summary`, with a
scheduler built-in for the nudge.

## Why

Each reuses the reading code that already exists (the trace reader, the
training record, the scheduler's Finding), so no figure is computed two ways.

## Second choice

A separate module per command, and for backup a plain copy of the folder
(`shutil.copytree`, as `scripts/demo_seed.py` does). Rejected: two modules
would duplicate the secret-file list, and the copy loses WAL rows
(`test_backup.py` shows it) and takes every secret along.

## Review

The reviewer found, and each was fixed with an eval before the last commit:
cache reads counted twice on the plan route (its "in" already holds them);
the nudge reading the UTC day from the scheduler's clock; `mcp.json` (which
can hold MCP keys) copied by a default backup; the archive readable for a
moment before its chmod; a non-numeric `PORT` crashing the doctor; and an
unguarded meter able to take down the dashboard payload.

## Notes

- **One new module, `upkeep.py`, for doctor and backup**, rather than two.
  Both are owner commands over the home folder and share the list of secret
  files; no existing module is about the home folder as a whole.
- **Backup API over a file copy.** A raw copy of a database in WAL mode misses
  the rows still in the `-wal` file; `Connection.backup` reads them. Opening
  read-only means a backup can never checkpoint or delete a WAL.
- **Tokens from the training record, receipts as the fallback.** The record
  keeps each call's provider usage, cached tokens included; a receipt keeps
  only in and out, so it fills in turns recorded while `/record off`.
- `ALFRED_DAILY_TOKENS` is read directly and is not in the integrations
  registry, so `.env.example` is untouched.
