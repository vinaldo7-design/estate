# 0075: Two lanes, so Alfred and Fox work at the same time

Date: 2026-12-10. Written by Claude Code, not Fox. This is Phase 2 of the Fox plan; Mr Nair asked for speed, and allowed direct builds where the Fox route is slow. Fox built Phase 3 at the same time in the workshop copy.

## The task

Until now one agent_lock serialised every turn. While Fox built, for 10 to 20 minutes, Alfred could not answer, and a message to Fox waited behind Alfred. Done means:
- Alfred finishes a chat turn while a Fox job runs.
- Fox answers "how's it going?" mid-build from the job's status.
- Stopping one never stops the other.
- A restart mid-job resumes it.
- Two agents writing the trace lose no lines.

## Chosen

- **A lock per agent.** Alfred keeps `agent_lock`. Fox gets `fox_lock` (`estate/ops/browser_agent.py`). Both raise a busy flag, so the restart supervisor waits for either. `rebuild` takes both, Alfred's first.
- **Fox's own line, tracer, stop and connection.** His turns queue on their own door line (`<session>:fox`). They trace through his own Tracer (`fox_tracer()`, agent "fox" on every line), stop on his own request (`stop.request("fox")`), and write the chat log through their own SQLite connection (`memory.log_chat_row`). The Stop button sends the agent of the turn it shows.
- **A job board** (`estate/runtime/jobs.py`, table `jobs` in state.db). Every Fox build is a row. Its status moves along a fixed route and an illegal move is refused. The statuses are drafted, confirmed, queued, building, in_review, awaiting_mr, merging, restarting and live, plus needs_you, interrupted, failed and cancelled. At startup a job still marked building becomes interrupted, is queued again, and resumes in the background.
- **The talk lane.** While Fox's build lane is busy, a status question is answered from the board with no model call ("On job 3, building, 7 min in, step 41, on Opus"). Any other message becomes the next queued job, which starts on its own when the lane is free.
- **A model per job,** as Mr Nair asked: Fable 5.2 for design, planning and hard multi-file work, Sonnet 5.5 for short mechanical edits, and Opus 5.5 otherwise (`jobs.pick_model`). A failed build is tried once more, one tier up.
- **Shared files.** Every trace, manifest and usage append goes through one lock (`tracing.WRITE_LOCK`), and state.db is in WAL mode.

## Why

- The plan's section 2 separates what must be exclusive (each agent's own turns) from what only looks shared (the trace, the database, the chat log). Each shared thing gets its own guard.
- The talk lane answers from the board, not a model, so it is instant and cannot invent progress.
- The route on the board is the contract Phase 4 builds on: nothing can claim "merged" without passing through review.

## Second choice

- **A second process for Fox.** It lost, as in the plan's section 4: two dashboards and two sets of logs.
- **A model-backed talk lane** that reads the job's trace and replies in Fox's voice. It lost for now because it would draw on the plan allowance while he builds. Phase 3's own page and history can add it.
