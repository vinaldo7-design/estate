# 0010: Loop safety and context, five small guards

**Date:** 2026-12-08

## Chosen

Five small changes, one commit each. Each stands in front of the tools or in
front of the history, never inside `estate/loop/agent.py`.

**1. Loop guard** (`estate/runtime/loop_guard.py`). Each tool call is hashed
(the tool's name and its arguments, keys sorted) into a window of the turn's
last 20 calls. The 3rd identical call runs and its result carries a note that
the model is repeating itself; the 5th and later are refused with one
sentence and do not run. `POLLING` names read-only tools that may be asked
the same thing again on purpose (`list_mail`, `list_events`, `github_read`);
they are never counted. On the API route the guard wraps `execute`. On the
plan route it is also a PreToolUse hook, composed in `app.py`: the hook does
the counting and the refusing, and `execute` only adds the note the hook left
for that call, so a call is never counted twice. The loop guard's hook runs
the approval queue's hook itself, after counting, and leaves a note only for
a call the queue lets run; otherwise a queued call's note would land on a
later call. The hook counts only Alfred's own tools, so a workshop turn's
builtin `Bash` running the same test five times is never refused.

**2. Big results go to a file** (`estate/tools/results.py`). A tool result
over 6000 characters is saved whole to `<home>/results/<turn>-<n>.txt`. The
model reads its first 1500 characters, its size and its id, and a new tool,
`read_result(id, offset, limit)`, pages through the rest (at most 6000
characters a call). The wrapper sits next to the registry, inside the
approval queue, so both routes get it. A JSON object stays JSON when cut: its
short top-level values (a treg call's `cost_usd`, `endpoint_id`, `status`)
and a `saved_result` entry with the head, the size and how to read on, so the
receipt still reads the cost. Shared Memory's results are never cut, since
`reports.py` reads them back.

**3. Old tool results cleared from history** (`estate/memory/tool_note.py`).
When history is assembled for a new turn, the `[tools used: ...]` note of
every assistant turn older than the last 3 has each call's output replaced by
`tool X returned N characters, cleared`. The call's name and arguments stay,
so the model still sees that it acted (the triple-booked-meeting bug). The
current turn's results are in the loop's own messages and are never touched.

**4. Sticky routing** (`estate/runtime/model_router.py`). With routing on,
within one chat session and for 30 minutes after the last turn, the next turn
keeps the last turn's size unless the sizer (or an escalation) asks for a
bigger one. Moving between models drops the prompt cache, so a quick "thanks"
after a deep turn stays on the deep model. The ledger row carries `session`
and `sticky`. In shadow mode nothing is held: shadow only records what the
sizer would pick, and its rows stay as they were.

**5. Secrets guard** (`estate/runtime/secrets_guard.py`). A call whose
arguments hold something shaped like a key (`sk-ant-`, `sk-`, `AKIA` and
`ASIA`, `ghp_` and the other GitHub prefixes, `xox`, a PEM private key
block, plus Stripe `sk_live_` and Google `AIza`) is refused before it runs
and before the approval queue. The refusal and its `secret_block` event name
the tool and the kind of key, never the value, and the history note keeps
no arguments that hold a key. It is the outermost wrapper on the API route
and the first hook on the plan route.

The order, outermost first: secrets guard, loop guard, charter, approval
queue, big-result spill, registry. On the plan route the hooks run secrets,
charter, then the loop guard, which runs the approval queue's hook.

## Why

Each closes a hole that costs money or trust: a model stuck calling the same
tool, one 40,000-character result re-sent on every step, history that grows
with outputs nobody will read again, a model change that throws away the
prompt cache, and a key pasted into a message going into a tool, a queue row
and an outbox. All five are plain code with no model call, so each has a
deterministic eval.

## Second choice

- **Loop guard inside the loop.** Simpler counting, but `agent.py` is
  protected, and a wrapper is the pattern the charter and the queue already use.
- **Spill big results in `trim.py`.** Trim only cuts results the model has
  already read once; the first read would still be whole.
- **Sticky by model id rather than size.** The size is what the table maps,
  and in on-mode the size and the model are the same thing.
- **Secrets as an approval-queue rule.** The queue would keep the key in
  `approvals.db`. Refusing before the queue keeps it out.

## Known gaps

- The secrets guard refuses the call, but the loop's own `tool` event still
  carries the arguments to the trace and to the training record's episode,
  because that event is sent from `agent.py`, which is protected. On the
  plan route the live `step` event carries them too. Only the history note
  is cleaned.
- `~/.alfred/results/` is never pruned, and holds whole tool output as plain text.
- The secrets guard covers Alfred's tools only. A workshop turn's builtin
  tools are left alone, since tests there must write fake key shapes.
- Clearing old outputs saves little today: the history note already keeps
  only 300 characters of each output. The large saving is item 2.
- Sticky routing reads the last ledger row, so two sessions talking at once
  hold each other only when they share the last row; then sticky does not apply.
