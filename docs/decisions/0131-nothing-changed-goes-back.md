# 0131: A worker that changed nothing goes straight back to Fox, with what it said

Date: 2026-12-11. Written by Claude Code, not Fox. Mr Nair asked on 2026-12-11 for fixes that make Fox faster and more token efficient.

## Frame

When a slice fails, the harness runs it again one tier up. Read from the `slices` table: four records say "the worker changed nothing" (jobs 8, 11 twice, 13), and every one had been stepped up first, so each cost two worker runs. The trace of job 11 shows both tiers stopping for the same reason, a file the slice cited that was not in the worktree. Fox was told only "the worker changed nothing": the worker's own report, which named the missing file, was thrown away.

## Chosen

- **No step-up after a worker that changed nothing.** The slice goes back to Fox at once.
- **Fox is told what the worker said.** The worker's last reply, cut to 400 characters, is the slice's reason: "the worker changed nothing. It said: ...". `tree.worker` now returns its steps and its reply.
- Every other failure (a failed test, a stray file, a refusal by the reviewer) steps up as before.

## Why

A worker that wrote nothing at all was stopped by something its brief lacked, four times in four. A bigger model reading the same brief in the same worktree lacks it too. And since decision 0128 a worker is told to stop and say so when a file its slice names is missing, so this path will be taken on purpose.

## Second choice

Step up once, then go back. It halves the waste on the long ladder but still spends a run on every case seen so far.

## Not done

- A weak worker that changes nothing because the slice was too hard for it is no longer retried a tier up. None of the four was that, and Fox can queue the slice again with a larger `size`.
- The reply is in Fox's report and in the slice's `reason` on the Builds page, cut to 400 characters.
