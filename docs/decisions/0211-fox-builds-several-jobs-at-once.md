# 0211: Fox builds several jobs at once, each in its own worktree

Date: 2026-12-12. Written by Claude Code, not Fox.

## What happened

Fox built one job at a time. His lane was one lock, every job shared one workshop copy, and the queue started the next job only when the last ended. On 2026-12-11 eleven jobs ran end to end for about five hours. Mr Nair approved several jobs at once that afternoon; branches per job landed in 0144, but nothing ran side by side.

## Chosen

`estate/runtime/yard.py` holds it all; the dashboard calls it.

- **Lanes.** `fox_lock` is now `yard.Lanes(3)`. A job takes a lane or waits; `locked()` still means "Fox is building", and `with fox_lock:` (a rebuild) waits for every job and lets none start. Each lane raises its own busy flag, so the restart supervisor waits for all of them, and a pending restart still holds the queue.
- **A worktree per job.** Each job builds in `<workshop copy>-jobs/job-N` on its own branch, cut from the trunk as fetched when it starts (no longer from wherever the shared copy happened to be). A restart finds the worktree as it was left. The watchdog removes the worktrees of closed jobs that left nothing uncommitted. If a worktree cannot be made, the job builds in the shared copy as before, but only while no other job runs.
- **No two jobs on one file.** The files a brief names are stored when it is queued. A queued job that shares a file with a building job (or one paused on a question) waits, with the reason on the Builds page ("waiting: job 41 is changing estate/ops/dashboard.py"); a later job that clashes with nothing may start first. While a job runs, every write is recorded as its own, and a write to a file another running job holds is refused with that reason. Shared docs (PORT_LOG, architecture, status, backlog, the views README) and new journal and decision files never hold a job back. Each job is given its own decision number, so two records never share one.
- **Budgets.** Each job stops at 3,000,000 fresh tokens (input not read from cache, plus output) or 60 minutes, and is failed with the reason, not stepped up. Steps stay at 150. No new job starts once the day's jobs have spent 25,000,000 fresh tokens.
- **Workers.** A job alone may run up to 6 parallel workers (it was 3); with two jobs, 5 each; with three, 3 each.
- **Stop.** The Stop button still stops all of Fox's jobs. `POST /api/chat/stop` with `{"agent": "fox", "job": N}` stops one.
- **Which job am I on.** Fox's tools are built for his job (`ship.tools`, `brief.tools`, `tree.tools` take `job`), each job has its own Tracer, and Gordon's gate, the Done checks and the recipe path read the job's own worktree. Before, they all asked for "the newest building job", which is wrong once two build.
- **Fable stays off.** Opus is still the top rung (0192); an eval holds it.

## Why

Each number, measured on the Studio on 2026-12-12 (M5 Max, 18 cores, 64 GB, 93% of memory free):

- **3 jobs.** In the last 60 merges, 32 touched `dashboard.py`, so two random jobs often share a file and queue anyway; a fourth lane would mostly wait. Three also keeps the plan's weekly allowance (Ultra; 25% used with six days left) spent at most three times as fast as one job spent it.
- **12 writers in all.** Every writer runs the deterministic suite: 64 s on one core, 1.2 GB at its peak, beside a Claude Code process of about 350 MB. Twelve of the 18 cores leaves six for the dashboard, voice and local models, and 12 x 1.6 GB is under 20 GB.
- **3,000,000 tokens and 60 minutes a job.** Opus builds on 2026-12-11 spent 0.4 to 1.6 million fresh tokens in 14 to 31 minutes. Job 29, the runaway on Fable, spent 4.3 million in 111 minutes.
- **25,000,000 a day.** 2026-12-11, his busiest day, spent 11.4 million.

## Second choice

- **Ask a model which files a job will touch.** One more call per job, and a guess either way; the brief's paths plus the live write rule catch the same clashes for nothing.
- **Hold files until a job ships.** Safer against merge conflicts, but a job waiting hours in review for Mr Nair's ship would stall every job near it.

## Not done

- A job in review does not hold its files, so a new job on the same file can still conflict at merge; the new job's note names the other jobs at work, not the ones in review.
- The day's ceiling counts a job's tokens only once it ends, so jobs already running can carry the day past it.
- The phone still shows one Fox job.
- None of this has run on a real build yet, only in the evals with stub turns.
