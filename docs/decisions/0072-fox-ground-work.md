# 0072: Fox's ground work, Phase 1

Date: 2026-12-10. Status: built, waiting for the owner's review. Phase 1 of
the Fox plan (`.workshop-input/fox-plan.txt`, "Ground work, Fox's first
jobs"), approved by the owner on 2026-12-10.

## The task

Fox becomes the only way to build. Remove `/workshop` and the experimental
`delegate_task`, keeping the workshop hook, lock, notes and subagents that
Fox uses. Take a baseline of recent workshop turns
(`docs/reports/fox-baseline.md`). Stamp `agent` on every trace event. Build
the restart supervisor as files only: it restarts the dashboard on a
restart-request file once no turn, job or call is running, and rolls back to
the last good commit when the smoke check fails. Check whether state.db is in
WAL mode. First, and small: "Lucius how are you" reaches Fox, the name alone
as a first word, while "Foxes eat grapes" stays with Alfred.

Files: `estate/runtime/agents.py`, `estate/ops/tracing.py`,
`estate/tools/experimental.py`, `estate/runtime/approvals.py`,
`estate/ops/interchange.py`, `estate/runtime/workshop_offer.py`,
`estate/ops/static/js/render.js`, `estate/runtime/proposals.py`,
`estate/runtime/busy.py` (new), `estate/ops/browser_agent.py`,
`estate/ops/dashboard.py`, `scripts/supervisor.py` (new),
`scripts/launchd/com.alfred.supervisor.plist` (new),
`scripts/install_supervisor.sh` (new), and their evals.

Done means: the routing table has the new cases; `delegate_task` is neither
defined nor registered; the code-work offer sends `/fox`; every day-file and
manifest line carries `agent`; the supervisor's evals show it waits while
busy, holds during a call and rolls back on a failed smoke check; nothing
installs it; `make eval` and `make lint` are green.

## Chosen

- **Address.** `agents.ADDRESS` takes `fox`, `lucius` or `/fox` as a whole
  first word, then an optional comma or colon, or a dash with a space before
  it. The name must be followed by one of those, a space or the end, which
  keeps "Foxes", "Foxglove", "Fox's" and "Fox-trot" with Alfred. "Lucius said hello" now goes to Fox: the owner asked that the
  bare name be enough.
- **delegate_task** is deleted with its pi helpers. `run_command` and the
  stubs stay. It leaves the approvals tables, the interchange's tool table
  and legs, and the docs. Tables that read old traces (corpus tags,
  observability's sub-agent set, the interchange's `subagent` event) keep the
  name, since turns from before this decision used it. The permission
  ladder's "delegate" class stays for now (see Left for later).
- **/workshop** loses everything that leads to it: the offer's Yes button
  now sends `/fox <message>`, and `make propose` tells the owner to give a
  task to Fox. The bare `/workshop` door in `dashboard.chat_stream` and the
  `workshop=True` branch of `Alfred.respond` stay, because section 5 of the
  protected `evals/deterministic/test_workshop.py` pins them and the
  workshop may not edit that file. An eval lists every place that can
  start a workshop turn and pins it at exactly that one door. A strict xfail,
  "no code path starts a workshop turn", turns red the day the door goes, so
  its mark is removed then.
- **agent on every event.** Day-file lines already had it (decision 0070).
  The manifest stream did not; it now carries the tracer's agent too.
- **Busy flags on disk.** The supervisor is another process, so the
  dashboard leaves files under `<home>/run/busy/`. `agent_lock` becomes a
  `FlaggedLock`: while it is held there is a `turn-<pid>-<n>` file, which
  covers Alfred's turns, Fox's and the scheduler's ask checks in one place.
  Each piece of call speech touches `call-<pid>`, which counts for
  `CALL_SECONDS` (300). A flag whose pid is dead is ignored.
- **The supervisor** (`scripts/supervisor.py`, standard library only, no
  `alfred` import) runs the dashboard as its child. On a request it waits
  while any flag is live ("holding" during a call, "waiting" otherwise,
  logged once per change), then restarts and smoke-checks the home page for a
  200 within 60 seconds. On a pass it records HEAD in `<home>/run/last-good`.
  On a fail it runs `git checkout --detach <last good>`, restarts, checks
  again, and logs why to `<home>/logs/supervisor.jsonl`. git refuses that
  checkout over uncommitted work, and the refusal is logged, not forced. The
  first start and a dashboard that exits by itself take the same path, so
  there is a last good commit from the start, a bad commit rolls back, and the
  smoke check's wait paces any retries. The child gets `ALFRED_HOME` set to
  the supervisor's home, so its flags land where the supervisor looks, and
  `--url` names the smoke page if the dashboard is not on 7777. The
  plist and `install_supervisor.sh` are templates: the script changes nothing
  without `--yes`, and nothing in the repo calls it.
- **WAL.** Checked in code only: `estate/db.py` `connect()` sets
  `busy_timeout` and never `journal_mode`, so a state.db made by this code
  uses SQLite's default rollback journal, not WAL. The live file's own mode
  could not be read from the workshop (see the baseline report). Nothing
  was changed.

## Why

- The address rule is the owner's own words ("Lucius how are you" went to
  Alfred) and stays a rule in code, not a guess.
- A dead tool that only ran pi should not stay registered beside a builder
  who has a hook, a lock and evals. Old traces still read correctly.
- Flags on disk are the smallest thing a separate process can read. Hanging
  them on `agent_lock` means no turn path can forget to raise one.
- A detached checkout moves the running code without moving a branch or
  losing work. A reset could do both.
- Rolling back on the home page's 200 is a thin check, but it is the one
  that says "the dashboard is up". Phase 4 adds the job's own checks.

## Second choice

- **The supervisor reads the trace** (a `turn_start` with no `turn_end`)
  instead of flags. No dashboard change, but a crashed turn would look busy
  for ever, and a call writes nothing until it ends.
- **An HTTP busy endpoint** on the dashboard. It is one request away, but a
  hung dashboard answers nothing, which is exactly when a restart is needed.
- **Remove the /workshop door now** and leave `make eval` red for the owner
  to fix the protected test. Rejected: a red commit is not a finished piece.

## Left for later

- The owner's part, which the workshop may not do:
  - Delete section 5 of `evals/deterministic/test_workshop.py` and its two
    `workshop=True` turn tests (section 4). Then remove the door in
    `dashboard.chat_stream` and the `workshop` branch of `Alfred.respond`,
    and drop the xfail mark in `test_fox.py`.
  - In `.env.example` (protected): the `delegate_task (LIVE)` lines and
    `ALFRED_DELEGATE_TIMEOUT`.
  - Delete the leftover journal file named with the owner's surname (0071).
- The permission ladder's "delegate" class names a tool that no longer
  exists. Removing a class touches stored rungs, so it is its own change.
- WAL: switching state.db to WAL is one PRAGMA plus an eval. Phase 2's two
  lanes want it; it belongs there.
- Nothing writes the restart-request file yet. Phase 4's ship path will. A
  "job" flag kind is ready for Phase 2's jobs table.
- The call flag guesses a call has ended after 300 seconds without speech.
  A long spoken reply with no piece of speech could outlast it.
- The request file is removed just before the restart. If the supervisor
  itself dies mid-restart, that request is lost and must be made again.
- The dashboard moves to 7778 when 7777 is taken; the supervisor's smoke
  check then needs `--url`, or it rolls back a healthy build.
