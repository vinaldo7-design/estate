# 0249: Leave no connection behind on a swap, and drive the last hot paths

A follow-up to decision 0246, from Gordon's review of PR 199. Two gaps were
left: `browser_agent.rebuild()` never closed the database connection of the agent it replaced after a
swap, and `test_fd_leak.py` did not drive the call/voice path,
the SSE chat stream (including a client that drops mid-stream) or Fox's job
lanes.

Done means: a successful rebuild opens no extra connection, never closes a
connection a turn holds, waits for a running turn (Alfred's or a Fox job's),
and the growth test covers the three paths, offline with fakes.

Files: `estate/ops/browser_agent.py` (rebuild, `_reusable_conn`) and
`evals/deterministic/test_fd_leak.py`. PR 199 had not merged, so the parts of
it outside `estate/ops/dashboard.py` and `estate/runtime/ship.py` are carried
here identically (`estate/ops/fds.py`, the `services.is_up` close, the studio
`fds` read, the gotcha line). Another job holds `dashboard.py`, so PR 199's
changes to it, and its collect and chat-read tests that need them, are left to
PR 199. Decision 0246 itself arrives with PR 199; this record supersedes its
note that a successful swap leaves the old connection open.

## Chosen

The new agent takes over the old agent's connection. A swap changes the
provider or the model, never the home, so the connection is the same file
either way. `rebuild` checks the old connection is open and on the same home,
hands it to the new `Alfred`, and so opens nothing and closes nothing. The
leak is gone because no second connection is ever made.

This also closes the window Gordon found: `approval_verdict` in
`estate/ops/dashboard.py` calls `get_agent()` one line before
`agent_lock.acquire(blocking=False)`. A swap that lands between those lines
leaves the verdict holding the old agent, whose connection is the live one and
still open. `test_a_verdict_that_took_the_agent_before_a_swap_still_reads`
shows it. No change to `dashboard.py` is needed.

A move of the home (an `ESTATE_HOME` change no settings switch makes) opens a
fresh connection and leaves the old one open, since a borrower may hold it.
That is one connection per manual move, not one per swap.

`rebuild` still takes `agent_lock` and every Fox lane, so it waits for a
running turn of either kind; the test holds each in turn.

## Why

The brief's hard line is never to close a connection a running turn holds. A
connection that is never closed under anyone meets it by construction, with
no lock ordering argument and no change to the callers. Fewer files are
opened, not more.

## Second choice

Close the old connection inside `with agent_lock, fox_lock:` once the new
agent is live (the first cut of this PR). Rejected: `approval_verdict` takes
the agent before the lock, so a swap in that gap closed the connection the
verdict then used, a `sqlite3.ProgrammingError` answered as a 500. Fixing it
there needs `dashboard.py`. A lease count on each agent was also weighed and
rejected: it needs every borrower to take and return a lease, which again
means changing callers.

## Gordon's second check (PR 201)

He failed done-means line 1 because no path in `rebuild` closes the old
connection, and the moved-home case leaves it open. That is a fair reading
of the line. The safe close is the second choice above plus one line in
`approval_verdict`: take `get_agent()` after `agent_lock.acquire`. On this
round `estate/ops/dashboard.py` was refused again (job 45 holds it), and a
close without that line brings back the 500, so the close is left to a
follow-up once the file is free. Two of his smaller notes are fixed here:
`_close_conn` moved out of production code into the test, and
`test_the_real_alfred_close_leaves_the_handed_on_connection_open` shows the
real `Alfred.close()` stops MCP servers and leaves the shared connection
open. His second point,
`test_two_lanes.py::test_a_failed_opus_build_fails_and_waits_never_stepping_to_fable`,
passed at commit 421cd78 in a full `make eval` (5255 passed). Nothing here
touches the two-lane code, so the failure he saw was a timing flake, not
this change.

## Gordon's third check (PR 201)

He failed line 1 again: the moved-home swap left the old connection open.
He is right, and it is fixed without `dashboard.py`. On a moved home the
old connection is retired to a list, and `_sweep_retired()` closes each one
that nothing but that list holds. It runs at the end of `rebuild()` and at
the start of every `get_agent()`. "Nothing else holds it" is
`sys.getrefcount`, measured against an object only a list holds, after a
`gc.collect()` so an agent kept alive only by its own cycles lets go. A
borrower (approval_verdict's agent taken before the lock, a call's memory)
holds a reference, so the connection is never closed under it. It is closed
at the first sweep after the borrower lets go. A turn in a lane is waited
for, because the swap takes both locks. A same-home swap still hands the one
connection on: there is no second connection to close.

`evals/deterministic/test_fd_leak.py` was refused this round (job 74 holds
it), so the tests are in `evals/deterministic/test_swap_close.py`. The old
`test_a_rebuild_on_a_moved_home_leaves_the_old_connection_open` still passes,
because it holds `first` (a borrower) while it checks. Its name should become
"waits for its borrower" once the file is free.

## Reapplied on trunk (job 79, decision 0255)

PR 199 merged first, so PR 201 was reapplied on current trunk. Trunk's
`fds.py`, `services.py`, `command.py` and PR 199's collect and chat-read tests
are kept as merged; only the retire and sweep in `browser_agent.py`, the
tests in `test_swap_close.py` and the call, stream and lane tests in
`test_fd_leak.py` are added on top. Trunk's `_close_conn` in
`browser_agent.py` goes, as above. `test_fd_leak.py` is free now, so the
moved-home test is renamed `test_a_rebuild_on_a_moved_home_waits_for_its_borrower`,
and its `_isolated_home` resets the retired list between tests.
