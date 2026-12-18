# 0153: Fox takes build and fix jobs on a call

Date: 2026-12-11. Built by Fox with the build tree, on the owner's report of 14:24 SGT.

## Frame

On a call with Fox (the Wing) every spoken message went to his talk lane: `chat_stream` in `estate/ops/dashboard.py` set `talk = (spoken or ...)`, and a talk turn has no tools, so a build or fix request said aloud was answered and never filed. Typed, the same words became a job.

Now, on a call, a message to Fox that `fox.is_build_request` accepts is filed as a job on the board, exactly as typed chat files one, and a spoken "go" (`brief.GO`) confirms the newest drafted brief, as typed. Neither runs a model on the call: the reply is one short line from code, in Fox's voice, naming the job and when it starts ("now", or after the job on the bench and how many are ahead). Filing never waits on a build: the queue is started by the normal path, `_fox_next`, which runs the job on its own thread when his lane is free. Anything else on a call stays a talk turn. A spoken go on a job whose Done was refused is not sent back from the call: that needs the refusal reason read, so the line says to send it from the chat.

Files: `estate/ops/dashboard.py` (the route and `fox_call`), `evals/deterministic/test_fox_call_jobs.py` (new), `docs/status.md`, `docs/architecture.md`.

Done means: a spoken fix request files a queued job and starts the queue with no build turn on the call; a spoken question stays a talk turn and files nothing; a spoken go confirms a drafted brief and queues it.

## Chosen

- **Decide by code on the call, file and answer at once.** A new `fox_call(text)` in the dashboard files the job (or confirms the brief) and returns the spoken line; `chat_stream` emits it as the `done` reply with `agent: fox` and the job number, then calls `_fox_next()`.
- **The same test as typed.** `fox.is_build_request` and `brief.GO`, unchanged, so a call and the chat agree on what is a job.

## Why

A call must stay fast and must not hold the line for a build that takes minutes. Filing is a row in the job board and a thread start, so the reply is immediate, and the build runs and ships through the path every queued job already takes.

## Second choice

Run the build turn on the call itself (`_fox_turn`, as typed chat does). It would hold the call for the whole build and stream tool events a voice page cannot speak.

## Unsure

`is_build_request` counts any message of 40 words or more as a build; spoken messages run long, so a long musing to Fox on a call will be filed as a job. It is kept the same as typed on purpose.
