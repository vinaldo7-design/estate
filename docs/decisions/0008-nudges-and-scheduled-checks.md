# 0008: Nudges and scheduled checks, on the Mac only

**Date:** 2026-12-08

## Chosen

**Checks.** `estate/runtime/scheduler.py` runs checks the owner lists in
`<home>/checks.json`. Each check has a `name`, either `every` (minutes) or
`at` (a daily `HH:MM`, local time), and what to run: `run` names a built-in
check, or `ask` holds a message for one agent turn. With no file, the four
built-ins run on their own default intervals:

| Built-in | Every | Fires when |
|---|---|---|
| `events_soon` | 5 min | an event in the local calendar (`state.db`) starts in the next 30 minutes |
| `approvals_waiting` | 15 min | a write in `approvals.db` has waited more than an hour |
| `mail_needs_reply` | 15 min | `inbox.db` holds a message sorted into "needs a reply" |
| `scoreboard_red` | 30 min | the latest whole `make eval` run in `self/self.db` has a failure |

Later decisions add `facts_waiting` (0021), `tokens_over` (0022),
`promises_due` (0054) and `replies_owed` (0061, an iMessage or WhatsApp chat
waiting on the owner's reply; it reads chat.db and ChatStorage.sqlite
read-only, and git's `user.name` for whether a group named him).

A built-in is plain code: it reads a local SQLite file and makes no model or
network call. Only an `ask` check calls a model, and only because the owner
wrote it.

**Nudges.** A finding becomes one row in `<home>/nudges.db`: text, source,
created, seen, and a `key` naming the item (`event:12:2026-12-08T09:00`,
`approval:7`, `mail:<id>`, `eval-red:<first red run>`). `(source, key)` is
unique, so the same item never nudges twice. A red scoreboard nudges once per
red streak, not once per red run. An `ask` check's key is its name and the
slot it ran for, so a daily ask nudges once a day.

**Where nudges go.** Nowhere off the Mac. The dashboard shows a quiet count on
the rail and a Nudges page (`views/nudges.js`), and `/nudges` in the chat lists
the unseen ones and marks them seen. With `ALFRED_NOTIFY=on` each new nudge is
also a macOS notification through `osascript`. That is off by default.

**When it runs.** One daemon thread inside the dashboard process, started only
when `ALFRED_SCHEDULER=on` (off by default). It wakes once a minute and runs
whichever checks are due. An `ask` check takes `agent_lock` without waiting:
if a turn holds it, the check is skipped and tried again on the next tick, so
the scheduler never runs a turn while another is running. The ask turn runs in
its own `scheduler` chat thread and its writes go through the approval queue
like any other turn. With `ALFRED_LADDER=1`, a class of write the owner has
moved to Earned runs without asking here too, unattended.

A check that raises leaves one "check failed" nudge a day, so a broken check is
seen and not repeated. With notifications on, one tick shows at most three, and
one more line counts the rest, so switching on over a full inbox is not a flood.
Marking seen names the ids the owner was shown, so a nudge that arrives
meanwhile stays unseen. `alfred checks` (and `make checks`) runs every check once
and prints what it found, with no thread.

**Clock.** Every check takes `now` as an argument, so the evals drive a fake
clock and nothing waits for real time.

## Why

The owner wants Alfred to speak first when something needs him, without a
cloud service or a message leaving the machine. Rules over local files are
free, fast and checkable; a model call every few minutes would cost money for
"nothing new". Keeping the thread inside the dashboard means one process to
start and one lock to respect, and the off-by-default switches mean nothing
changes for anyone who does not ask for it.

## Second choice

**launchd or cron running `alfred checks`.** It would run with the dashboard
closed, but it is a second process that does not see `agent_lock`, so an ask
check could run a turn on top of a live one. Left possible: `alfred checks`
works from cron today for the code checks.

**Sending nudges to Discord or WhatsApp.** Rejected: the brief is "on the Mac
only", and a gateway message is a write that leaves the machine.

**`schedule_task` as a model tool.** The stub in `estate/tools/experimental.py`
stays a stub: the owner edits `checks.json`, the model does not schedule its
own runs.

## Known gaps

- `events_soon` reads only the local calendar Alfred writes, not Google or
  Apple Calendar, because those are network or AppleScript calls.
- `mail_needs_reply` reads the sorted copy, so it sees new mail only after
  `/inbox` has sorted it. It does not fetch mail itself.
- While an ask turn runs, the shared agent's session is `scheduler`, so a page
  that asks for the current thread in that window is told `scheduler`. The
  `scheduler` thread also shows in the conversation list, which is how the owner
  reads what an ask turn did.
- No page or notification has been seen on a real screen: the workshop has no
  browser, and `osascript` is never called by the evals.
- The two settings are in the integrations registry, but `.env.example` is
  protected, so the owner must run `scripts/generate_env_example.py` before CI
  passes.
