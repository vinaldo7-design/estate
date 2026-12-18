# 0128: A worker is told what the hook refuses

Date: 2026-12-11. Written by Claude Code, not Fox. Mr Nair asked on 2026-12-11 for fixes that make Fox faster and more token efficient.

## Frame

Fox's own prompt lists what Bash may run. A tree worker's prompt did not. Read from the traces of 10 and 11 December: 91 of 1,345 worker tool calls (6.8%) were refused by the hook, against 26 of 2,003 for Fox (1.3%). The three reasons: a piped or chained command (28), a command not on the list such as `git -C` or `.venv/bin/python` (27), and a path outside the worktree (36). Every refusal is one more model call that reads the worker's whole desk again.

## Chosen

`WORKSHOP_RULES`, appended to `WORKER_PROMPT` (about 150 tokens): the commands Bash runs, read from `workshop.BASH_ALLOWED` so the two cannot drift, one command at a time, no `git -C`, Read and Grep instead of cat and grep, and paths inside the worktree. It also says a file the slice names that is not there does not exist for the worker: report it and stop.

## Measured

One Opus worker on the same small slice, three runs each way, through `run_turn` with the worker's hook: 1, 1 and 2 refused calls on the old prompt, none on the new. Total tokens on a slice this small moved with the run (104,000 to 136,000 old, 135,000 to 175,000 new), so this is not a measured token saving on its own; it removes the refused calls. With a missing file named in the slice, the new worker stopped in 7 seconds and 41,000 tokens where the old one took 26 seconds and 129,000.

## Why

A rule a worker learns by being refused costs a model call each time. Saying it once costs 150 tokens.

## Second choice

Loosen the hook to allow pipes for read-only commands. That is a change to what a worker may do, which is Mr Nair's to decide, not a saving.

## Not done

- The parallel writers' prompt (`pool.WRITER_PROMPT`) and the reviewer's are unchanged.
