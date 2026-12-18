# 0006: A permission ladder on top of the approval queue, off by default

**Date:** 2026-12-08

## Chosen

Each class of write sits on one rung. `estate/runtime/ladder.py` owns the
rungs, kept in `<home>/ladder.json`; the approval queue (decision 0005) is
the Ask rung and stays the default.

| Rung | What a write in the class does |
|---|---|
| Off | Refused. The class's known reads are refused too (`list_events` for the calendar, `manage_memory` search for memory). |
| Read | The write is refused; the class's reads run. |
| Draft | Saved on the Approvals page as a draft (status `draft`) for the owner to send or do himself. It never runs, and approve is refused. |
| Ask | Queued for Approve, Decline or Edit, exactly as decision 0005. |
| Earned | Runs at once, and is recorded on the Approvals page (status `earned`) with its result. |

**Classes.** One per kind of write, from `approvals.WRITES` and `MIXED`:
messages (`send_message`), calendar (`create_event`), notes (`save_note`),
memory (`manage_memory` update), forget (`manage_memory` delete), persona
(`update_soul`), skills (`create_skill`), apple (`create_reminder`,
`create_note`), delegate (`delegate_task`), commands (`run_command`),
schedule (`schedule_task`), and other (any write not listed, Shared Memory's
remember included). An eval fails if a tool in `WRITES` has no class.

**Capped classes never reach Earned**, whatever `ladder.json` says: messages
(sends outside the Mac), forget (deletes), delegate and schedule (spend money
on model calls), commands (a container can reach the network) and other
(unknown, so assumed to send). Setting Earned on one is refused, and a capped
class that reads `earned` from a hand-edited file is treated as Ask.

**Promotion is proposed, never automatic.** The count is read from
`approvals.db`, not kept beside it: the class's approvals since its last
decline, edit or demotion. At 20 or more, spanning at least 14 days from the
first to the last, a class on Ask that is not capped shows "Let Alfred do
this without asking?" on the Approvals page. Only that click moves it to
Earned, and the server refuses Earned for a class that has not got there.
Any other rung can be set at any time; a demotion starts the count again.

**Off by default.** `ALFRED_LADDER` (on with `1`, `true`, `yes`, `on`) is in
the integrations registry. Off, the gate never reads `ladder.json`: every
class behaves as Ask, so nothing changes until the owner turns it on. With
`ALFRED_APPROVALS=0` there is no gate, so the ladder has nothing to act on.

**Where it sits.** Inside `approvals.Gate`, so both routes share it: on the
API route `Gate.execute`, on the plan route the PreToolUse hook (an Earned
call is allowed and recorded without its result, which Claude Code holds).

**The dashboard's POSTs.** Before the ladder can promote anything, a web page
open in the owner's browser must not be able to approve for him. Every POST
whose `Origin` header is present and is not `http://127.0.0.1:<port>`,
`http://localhost:<port>`, `http://[::1]:<port>` or an allowed embed origin
is refused with 403, and
every POST to `/api/` whose Content-Type is not `application/json` is refused
too (which forces a cross-site page into a CORS preflight the server never
answers). A request with no Origin, such as curl, still works. The mic button
now sends its audio as base64 inside JSON, and the Stop button sends `{}`.

## Why

The queue makes every write wait, which is safe and tiring. A ladder lets
trust be earned one kind of write at a time, on evidence the owner can see,
and lets him turn a kind off altogether. Reading the count from the queue's
own rows means there is no second counter to drift.

## Second choice

**A per-tool allow list in the env.** Simpler, but it promotes on a guess
rather than a record, has no Draft or Off, and cannot show its evidence.
Rejected.

**Count kept in `ladder.json`.** Rejected: a second copy of the queue's
history that can disagree with it.

## Known gaps

- Only the reads named above belong to a class; other readers run on every
  rung.
- Calendar and Apple Reminders/Notes are not capped, though Google and iCloud
  sync can carry them off the Mac. The owner may want them capped.
- The own-origin check uses the server's port and loopback names only. A
  dashboard opened by LAN address or hostname (`ALFRED_DASHBOARD_HOST`), behind
  a port mapping that changes the port, or proxied under a hosted gateway's
  own origin, has its browser POSTs refused.
- With `ALFRED_APPROVALS=0` there is no gate, so the panel shows the ladder as
  off and refuses moves.
- An Earned call on the plan route is recorded without its result.
