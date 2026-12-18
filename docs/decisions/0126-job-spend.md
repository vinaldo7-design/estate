# 0126: What each of Fox's builds cost, on its report

Date: 2026-12-11. Written by Claude Code, not Fox. Mr Nair asked on 2026-12-11 for Fox to gain useful features and for the Estate to be token efficient.

## Chosen

- **A build's tokens, worked out from what is already recorded** (`estate/runtime/job_spend.py`). Fox's own calls and his subagents' come from the ledger rows of the job's turns. Tree workers' come from the trace lines that carry the job. Summaries (decision 0121) are counted too. Nothing new is written.
- **One line under Fox's report when Alfred forwards it**: the total, then who spent it. It is the harness's line and not part of what Fox filed.
- A call written once per content block before 2026-12-11 is counted once. Workers run side by side and their lines interleave, so each worker's calls are followed on their own.
- **`/spend` in chat** (`job_spend.reply`): today's tokens by agent, then what each of the newest builds cost and how much of it its tree workers spent. No model is asked.

## Why

A report said steps and minutes. The real cost of a build was only visible by adding up the ledger by hand. Read on the live board on 2026-12-11, jobs 9 to 14 cost 11.7 to 25.8 million tokens each, and tree workers were the largest part of five of the six (4.1 to 18.2 million).

## Second choice

A `tokens` column on the job, kept up as the build runs. It would be quicker to read, but it is a second record of the same thing and a change to the job board another thread is building on tonight.

## Not done

- The Builds page does not show it yet. `job_spend.of` returns the parts for it.
- Jobs before the trace carried a `job` on each turn (2026-12-10) show nothing.
- The build-speed gate does not read it. A token bar per build could join the gate once there is a week of numbers.
