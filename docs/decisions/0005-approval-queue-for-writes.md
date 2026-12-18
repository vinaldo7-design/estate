# 0005: Every write waits in an approval queue for the owner's verdict

**Date:** 2026-12-08

## Chosen

Alfred reads freely, and every tool call that writes is held for the owner.
`estate/runtime/approvals.py` owns the queue.

**What counts as a write.** A closed table, `approvals.WRITES`, of the tools
that change something outside the turn:

| Tool | Writes |
|---|---|
| `send_message` | a draft in the outbox |
| `create_event` | an event on the local calendar, and Apple or Google when synced |
| `save_note` | a fact in personal memory |
| `update_soul` | a standing rule in the persona |
| `create_skill` | a SKILL.md file |
| `manage_memory` | only with `action` `update` or `delete`; `search` is a read |
| `create_reminder`, `create_note` | Apple Reminders and Notes |
| `delegate_task`, `run_command` | files in a workspace, a command in a container |
| `schedule_task` | a recurring run (a stub today, listed so it is held when built) |
| Shared Memory's `memory.remember` | a memory in the hosted store, when connected |

Everything else runs as before: search, the calendar and mail readers,
`list_events`, `github_read`, the Shared Memory reads, other MCP tools.
`switch_route` and `choose_model` stay free: they change Alfred's own settings,
only when the owner asks, and `switch_route` already asks for a yes before it
costs money. A new tool is a read until someone adds it to the table, the
opposite of `corpus.OWN`; the evals pin the table so that change is visible.

**A write is not run.** The call is saved as a pending request in
`<home>/approvals.db` (tool, arguments, turn id, call id when known, a one-line
summary, created_at), and the model reads "Queued for the owner's approval as
request N". The reply the owner reads ends with one plain line per request the
model did not already name.

**Where it sits.** `approvals.Gate` wraps the registry the way
`charter_guard.GuardedTools` does, and the charter guard wraps the gate, so a
call the charter refuses is refused, never queued. On the plan route
`app.py` composes two PreToolUse hooks, the charter's first and the queue's
second; the first deny wins. `charter_guard.py` is protected and is not
changed. `ALFRED_APPROVALS=0` (also `false`, `no`, `off`) gives the loop the
registry itself, exactly as before. It is on by default, and listed in the
integrations registry so `.env.example` carries it.

**Verdicts.** `approvals.decide` takes `approve`, `decline` or `edit`:

- approve runs the saved call once, on the registry with no gate, and stores
  its result. The turn's `memory.origin` is stored with the request and
  restored while the call runs, so a fact approved from a turn that read
  someone else's mail stays third party (decision 0003);
- decline stores a reason and never runs it;
- edit takes new arguments for the same tool, runs those and stores both.
  An edit that changes nothing is recorded as approved.

A request moves from `pending` to `running` in one conditional UPDATE before
anything runs, so a second verdict on the same request is refused, even if two
arrive at once. Each verdict is written to the turn's corpus episode as a label
(`approved`, `declined`, `edited` with before and after), aimed at the queued
tool call when it can be found and at the reply otherwise. A turn that was not
recorded gets no label; the request still holds the verdict.

**Dashboard.** `GET /api/approvals` lists requests, newest first, with the
pending count. `POST /api/approvals/<id>/approve`, `/decline` and `/edit` give a
verdict. The Approvals page (`views/approvals.js`, `#approvals`) shows each
request with Approve (the accent button), Decline and Edit, and the rail link
carries a count of pending requests.

## Why

The owner's goal is read-all, approve-writes: Alfred should never send, book
or remember on his own say-so. A guard that wraps the registry is the pattern
the charter guard already proved, it does not touch the loop, and it works the
same on both routes. Keeping the call whole in a queue, rather than asking the
model to ask, means the owner approves exactly what would have run.

## Second choice

**Ask in the chat and wait for "yes".** The model would hold the call and ask
first. Rejected: it depends on the model obeying, cannot be enforced on the
plan route without the same hook, and a turn would stay open waiting.

**A pending flag inside each write tool.** Each tool would save itself instead
of acting. Rejected: nine tools to change and keep in step, and a new tool
would write until someone remembered.

## Known gaps

- Only the dashboard can give a verdict. A write queued from Discord, WhatsApp
  or the CLI waits until the owner opens the Approvals page.
- MCP tools other than Shared Memory's remember are treated as reads, because
  their names say nothing reliable about what they do. That includes an MCP
  filesystem server's write tools and Shared Memory's other writes.
- A research report reaches Shared Memory through `reports.save` after the
  turn, outside the registry, so the queue does not hold it.
- A verdict given while a turn is running is recorded at once and its run
  is held until the turn ends (decision 0226, which replaced the refusal).
- A request whose run was cut short by a crash stays `running`, is shown so,
  and is never run again. Identical calls in one turn are each queued.
- The URL path id needs a second whitelisted position in
  `test_dashboard_routes.py` (`self._approval_verdict(self.path, ...)`, beside
  `_serve_static`), reached only after the `/api/approvals/` prefix matched.
