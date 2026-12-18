# 0226: A verdict given while a turn runs is held, not refused

Date: 2026-12-13. Changes decisions 0005 (the refusal) and 0208 (when the
verdict joins Alfred's conversation). Keeps 0003 (the turn's origin is
restored when an approved call runs). Reapplied on trunk by decision 0253.

## Problem

Mr Nair pressed Approve or Decline on a card while Alfred was mid-turn and
got "A turn is running. Give the verdict when it has finished."
`approval_verdict` in `estate/ops/dashboard.py` took `agent_lock` without
blocking and refused when it was busy. The phone approve path, `mr` and the
call's yes all go through the same function, so all of them were refused.

The plan: record the verdict at once, and run the approved call once the turn
ends. Files touched: `estate/runtime/approvals.py` (a `held` status, `hold`,
`run_held`, `Store.held_ids`), `estate/ops/dashboard.py` (`approval_verdict`,
`_when_lane_frees`, `_run_held`, `resume_held`, the call's line for a held
yes, startup), `estate/ops/static/views/approvals.js` and
`estate/ops/static/phone/phone.js` (the held status reads "Approved, runs
when Alfred's turn ends"), decision 0005's consequence line, and the eval
`evals/deterministic/test_verdict_while_busy.py`. Done means those evals
pass and fail on the old code.

## Chosen

- Decline needs no lane. It is recorded straight away, with or without a
  turn running, and its note to Alfred's conversation (decision 0208) is
  added once the lane frees.
- A merge card (`merge_pr`) or a standing-brief card (Donna's
  `oracle_standing_brief`) runs straight away, without `agent_lock`.
  `ship.runner` sends both to `ship.merge` or `standing.apply`, which read
  and write approvals.db, the job board, the live checkout and Donna's
  store, never `agent.session` or memory. Its conversation note waits for
  the lane like a decline.
- Any other approve or edit: when the lane is free it runs as before. When a
  turn holds it, `approvals.hold` moves the row from `pending` to `held` in
  one conditional UPDATE, stores the run arguments and reason, and returns
  at once. The card reads "Approved, runs when Alfred's turn ends". A
  background thread waits for `agent_lock`, then `approvals.run_held` moves
  `held` to `running` (again one conditional UPDATE, so it runs once), runs
  the call through the same runner with the turn's origin restored, records
  `approved` or `edited`, labels the corpus and adds the note to Alfred's
  conversation.
- A second verdict is still refused: `held` is not `pending`, so `decide`
  and `hold` both say "already held".
- A held row survives a restart: it is in approvals.db. `resume_held` runs
  at dashboard startup, in its own thread, and runs every held row when the
  lane is free. A row cut short while running stays `running` and is never
  run again, as before.
- On a call, a held yes is answered "It goes as soon as I've finished, sir."
  instead of a "Sent" the send never said.

## Why

The refusal made Mr Nair wait and press again, which is the wrong way round:
the verdict is his, and only the run needs the lane. Holding the run, not the
verdict, keeps the one rule that matters (a call touching session or memory
never runs during a turn) and drops the one that did not (the page making
him come back). Merges and Donna's brief never touched the agent, so making
them wait as well protected nothing.

## Second choice

Block the HTTP request on `agent_lock` with a timeout. Simpler, but a long
turn hangs the page and the phone, and a timeout brings the refusal back.
Rejected.

## Consequences

- `held` is a new status the pages show. It is not counted as pending, so
  the badge drops when he gives the verdict.
- The held run happens in a daemon thread; if the dashboard stops before
  the lane frees, the startup resume runs it. The deferred run fetches the
  agent when it runs, not when the verdict was given, since a turn may
  rebuild it meanwhile.
- A held run is claimed (held to running) just before it runs. If the
  process dies mid-run the row stays running, exactly as a direct run
  always has; the pages show it as running, not hidden.
- A held card leaves the pending counts at once: he has given his verdict.
- `_when_lane_frees` keeps the lock it took without waiting and runs the
  work under it; it never lets go and takes it again, because a turn could
  slip into that gap and make the request wait for the whole turn (Gordon's
  check of PR 182; `test_a_free_lane_never_blocks_the_request`).
- A decline's corpus label is written at once, as before. When the card was
  queued by the turn still running, that turn's episode is not recorded yet
  and the label is skipped, as it already was for an unrecorded turn.
- Gordon checks first (decision 0247): a merge card still `checking` is
  refused by `ship.not_ready` before any of this runs, so only a card he
  has passed reaches the free lane.
