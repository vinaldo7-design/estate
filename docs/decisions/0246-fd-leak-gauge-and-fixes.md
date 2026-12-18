# 0246: The dashboard's open file gauge, and the leaks it found

On 2026-12-14 the dashboard ran out of file descriptors (Errno 24) after about
eleven hours up, and calls went silent while the voice server still answered.

Spec: count the dashboard's open fds cheaply (`/dev/fd`, no psutil), show the
count in the Studio's live reads, and log a warning past 70% of the soft
`RLIMIT_NOFILE`. Close the connections the hot paths leave open. Raise the soft
limit to `min(hard, 4096)` when the dashboard starts. A deterministic eval runs
the hot paths many times and asserts the fd count stays within a small constant.

Files: `estate/ops/fds.py` (new), `estate/ops/command.py` (studio reads),
`estate/ops/dashboard.py` (collect, tools_info, run_query, chat_state,
session_action, memory_action, main), `estate/ops/browser_agent.py` (rebuild),
`estate/services.py` (is_up), `estate/runtime/ship.py`,
`evals/deterministic/test_fd_leak.py`.

## Chosen

Explicit `close()` in `try/finally`, or `contextlib.closing`, at each site
that opened a sqlite3 connection without closing it. `with sqlite3.connect()`
commits but never closes, so those sites become `closing(...)`. A caught
`HTTPError` is closed in `services.is_up`, which the Studio polls. A failed
`browser_agent.rebuild` closes the connection it opened. On a successful swap
the old agent's connection is left open: a call gate reads its memory outside
the agent locks, and a switch is rare, not polled. The evals hold every
connection a path opens, so refcounting cannot hide a missing close. A small
`fds` module counts, warns and raises the limit.

## Why

Each WAL connection holds three fds (the db, `-wal` and `-shm`). CPython frees
them only when the last reference goes, and closures over the connection (as in
`collect`) delay that, so a page that polls every few seconds piles them up.
Closing at the site keeps the upstream logic and is easy to read.

## Second choice

Raise the limit far higher and restart the dashboard nightly. Rejected: it
hides the leak instead of fixing it, and the limit would only buy time.
