# 0256: Reapply PR 178 on current trunk

Date: 2026-12-14. Carries decision 0224 (PR 178, job 48: queued Fox jobs
log to their own session) onto trunk, with the owner's change to line 3.

## Problem

PR 178 (commits 99cef079, 34274892 and b21179b4 on
`claude/project-thread-yhmc9f-job-48`) now conflicts with trunk: trunk's
`_fox_next` starts a job with `review_gate.turn_message(job)` (decision
0247). Gordon passed lines 1 and 2. On line 3 the owner changed the
requirement: the ids moved cannot be known until the move runs on the live
database at the first start after merge, so the journal does not list them.

Spec: start from trunk and reapply PR 178's change by hand, keeping trunk's
`turn_message` and adding the job's session as the fifth thread argument.
`fox.refile_misfiled` records every moved id in its Estate log row (origin
`fox:refile-0224`, links `{"moved": {job: [ids]}}`), and a deterministic
test shows the row lists each one. Cover Gordon's gaps: a queued job with
no contract is refiled when its rows match its brief and times, and a chat
row with a NULL `session_id` is never dropped from the consolidation batch.
Nothing is deleted. Files: `estate/ops/dashboard.py`,
`estate/runtime/fox.py`, `estate/memory/consolidation.py`,
`evals/deterministic/test_fox_job_session.py`, decision 0224 and this record.

Done means `test_fox_job_session.py` passes on trunk, with the rest of the
deterministic suite no worse than the scoreboard.

## Chosen

One commit on this job's branch with PR 178's final state laid on trunk,
the two gap fixes and their tests, and a new PR that says it replaces 178.
The NULL fix is `(session_id IS NULL OR session_id NOT LIKE ?)` in both
`consolidation.pending_rows` and `dashboard.session_list`: in SQL,
`NULL NOT LIKE ?` is NULL, so the bare filter dropped such rows silently.

## Why

It is how jobs 65, 68 and 76 reapplied passed work. The links column, not
the summary, is the record of ids, because `estate_log._insert` cuts the
summary at 300 characters; the test uses enough jobs to cut it.

## Second choice

Three commits mirroring the old ones. Rejected: the second and third
rewrote the first's refile, so replaying them adds history and no review
value; the old branch keeps them.
