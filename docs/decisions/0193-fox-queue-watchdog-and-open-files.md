# 0193: A watchdog restarts a stalled Fox queue, and the supervisor lifts the open-file limit

Date: 2026-12-11. Written by Claude Code, not Fox.

## What happened

After the 18:30 SGT restart the thread starting job 30 died on `OSError: [Errno 24] Too many open files`. The job never left the queue and nothing tried again, so Fox sat idle for 50 minutes with eight jobs waiting. macOS gives a launched app 256 open files, and the dashboard's startup briefly needed more.

## Chosen

- **The supervisor lifts its open-file limit to 4096** (`raise_open_files`), and the dashboard it starts inherits it. The launchd template sets the same limit for a fresh install.
- **A watchdog thread in the dashboard** looks at Fox's queue every 60 s. If jobs are queued, his lane is free, no restart is pending and nothing is building for 300 s, it logs a warning and starts the queue again with `_fox_next`.

## Why

The limit removes the cause seen on 2026-12-11; the watchdog covers any other way a start thread can die, so a stall costs five minutes, not an afternoon.

## Second choice

- **Retry inside `_fox_next` when its thread dies.** That covers only this one failure; the watchdog also covers a start that never happened.

## Not done

- The supervisor reads the new limit only when it starts again (the launcher or a fresh `install_supervisor.sh`), not on a dashboard restart.
