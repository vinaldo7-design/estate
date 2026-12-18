# 0104: The Oracle, step 4 of 7: desks, clocks and the budget

Date: 2026-12-11. Built by Claude Code from the Oracle build spec.

## Frame

Steps 1 to 3 can run one desk on demand. Step 4 makes it a night: five desks on their clocks, the research requests, one editor, five items, inside a window and a token budget.

## Chosen

- **Five desks in code** (`desks.DESKS`), each with a line of its own and its section of the standing brief, so what she looks for is what Mr Nair approved. The Estate desk also carries Fox's open requests.
- **Career is off until approved and runs on Sunday night only.** It needs an approved brief with a Career section (`standing.career_on`); the seed alone never turns it on.
- **Sport is a feed, read by code.** BBC Sport's Manchester United RSS. Its items become findings with no model; the ledger drops what was briefed already, so a quiet night costs no model call, and a dead feed is an empty desk.
- **Requests before desks.** `requests.due` gives the order: Mr Nair's, then deadlines, then age. Each other asker has a share of the night budget; a request past its asker's share is marked `out_of_budget`, not run.
- **One editor across all desks**, so the five items are the night's best five, not each desk's best.
- **The budget is checked before every stage**: `ORACLE_NIGHT_TOKENS`, default ten percent of `ALFRED_DAILY_TOKENS` (2,000,000 when no limit is set), and the daily meter. A capped run files a partial brief, marked capped, and keeps what it read on the shelf.
- **The clock is a scheduler built-in**, `oracle_night`, every 15 minutes: inside 01:00 to 05:30 on the Mac's clock, once a night, it starts the run in its own thread under `oracle_lock` and returns, so the scheduler's other checks keep time. When the run has filed, it nudges once.

## Why

A check that blocked the scheduler for an hour would delay every other nudge. A thread under her own FlaggedLock keeps the scheduler on time and still makes the restart supervisor wait for her.

## Second choice

A launchd job of its own for the night run. Rejected: it would be a second process to install and supervise, where the scheduler already runs inside the dashboard with Alfred's clock.

## Done means

`evals/deterministic/test_oracle_night.py` passes: six or more good findings yield five; an empty desk is logged, not padded; the run stops at the cap and files a partial brief; the daily meter stops it too; the sport feed is read with no model and a quiet night costs no call; career is off until approved; requests are served first within shares; the window and one-run-a-night clock. `make eval` shows no new failure and `make lint` is clean.

## Out of scope

Proposals to Fox, `oracle_brief` for Alfred and the morning readout (step 5); pages (step 6); the Sunday digest and prediction scoring (step 7).
