# 0015: Tool upgrades (error lint, paging, schema cost, policy rules, taint, per-tool evals)

**Date:** 2026-12-08. **Status:** built on `alfred/scoreboard`, awaiting the owner's review.

## Spec

Six changes to the tools and the gate in front of them, after Anthropic's
"Writing effective tools for agents" (token-efficient results, pagination,
errors that say what to do, tool evals) and the lethal trifecta / Rule of Two
(untrusted input plus a way to send data out needs a human).

1. **Error lint.** `estate/tools/errors.py` holds one test of an error or
   refusal string: does it tell the model what to do next. A deterministic
   eval calls every tool into its error paths and checks each answer, plus the
   guards' refusal constants. The strings that fail are rewritten.
2. **Paging.** `list_events`, `search_web`, `list_mail` and `manage_memory`
   search take `offset` (and a limit), say when there are more and the offset
   to ask for, and keep a default answer under 2,000 characters
   (`estate/tools/paging.py`).
3. **Schema cost.** The Tools page shows each tool's schema size in tokens and
   its description length. An eval caps a description at
   `registry.DESCRIPTION_MAX` characters.
4. **Policy rules.** (tool glob, argument pattern) -> allow, ask or deny, in a
   `rules` table in `<home>/approvals.db`, edited on the Approvals page. The
   gate consults them before asking. Deny beats ask beats allow.
5. **Taint.** Once a turn has run a tool that reads untrusted content (mail,
   web, GitHub), every tool that sends data out is queued, whatever an allow
   rule or the Earned rung says. The receipt names the sources that tainted it.
6. **Per-tool evals.** Five tasks each for five tools, with a scripted model
   and a check of the end state.

Files: `estate/tools/{errors,paging,registry,calendar,search,gmail,memory_admin,results}.py`,
`estate/runtime/approvals.py`, `estate/app.py`, `estate/ops/receipt.py`,
`estate/ops/dashboard.py`, `estate/ops/static/views/approvals.js`,
`estate/ops/static/js/views.js`, new evals under `evals/deterministic/`.
Done means each feature has its eval, `make eval` passes, docs say what is true.

## Chosen

The rules and the taint live in `approvals.Gate`, the one place every tool
call already passes on both routes, with the rules as rows in the existing
`approvals.db`. Paging is one helper (`paging.page`) the four list tools share.

## Why

The gate already decides run, queue or refuse, and the plan route calls the
same `check` through its PreToolUse hook, so a rule or a taint cannot be
skipped by either route. Globs over named arguments are readable on the
Approvals page and cannot hang the gate the way a bad regex can.

## Second choice

A separate policy module in front of the gate, with its own file and its own
hook. It would have been a second place to ask "may this run", and the two
could disagree about order; the ladder's Off and Read rungs and a deny rule
must be checked together.

## Order in the gate

1. A deny rule, or the Off or Read rung: refused. (Stricter outcomes always win.)
2. A tainted turn's outbound tool: queued, or a draft on the Draft rung. An
   allow rule or the Earned rung does not run it.
3. An ask rule: queued, even for a read.
4. An allow rule: runs, and is recorded on the Approvals page as `allowed`.
5. Otherwise the ladder and the queue, as decisions 0005 and 0006.

## Before and after

Each "before" is the red run of the feature's own eval, taken before the code changed.

| Feature | Before | After | Why this design, and what it gains |
|---|---|---|---|
| 1. Error lint | 17 of 20 tool error paths and 1 of 9 guard refusals named no next step; `create_skill` saved a skill with an empty description | 20 of 20 and 10 of 10 (the new rule refusal included); the empty description is refused | A fixed list of next-step phrasings (`errors.NEXT_STEP`) over a model judge: deterministic, and a failure names the string to reword |
| 2. Paging | default answer: `list_events` 2,565 characters (40 events), `search_web` 2,268 (5 results), `list_mail` 7,870 (20 messages); memory search hid 22 of 30 matches without a word | each under 2,000 (asserted), each says there is more and the offset to ask for; `list_mail` defaults to 10 | Search cuts snippets to fit rather than dropping results, because a second search page re-queries a paid backend; the others keep whole items and page on |
| 3. Schema cost | 2 descriptions over 400 characters (`choose_model` 532, `switch_route` 424); no cost on the Tools page | 0 over the 400 cap; each card shows schema tokens and description length, the page the total | A cap in an eval, not a runtime refusal, so an MCP server's long description still loads |
| 4. Policy rules | no rules: every write asked, or ran on Earned | 7 rule cases pass: deny, allow, ask on a read, deny beats allow and ask, a refusing rung beats allow, bad rules refused, rules on the page | Rows in the existing `approvals.db`, globs not regexes, so a rule is readable on the page and cannot hang the gate |
| 5. Taint | no taint: an allow rule or Earned ran `send_message` after a web search | 6 cases pass, one a whole turn: the message waits, the request and receipt name `web` | Taint lives in the gate every call already passes, on both routes; stricter outcomes (deny, Off, Read, Draft) still win, so taint only removes allow and Earned |
| 6. Per-tool evals | 0 whole-turn task evals per tool | 25 (5 tools x 5 tasks), graded on calendar rows, facts, outbox files and what the model read | A scripted model through the full harness checks the wiring a unit test skips |

The five tools were chosen by judgment, not measured: a workshop turn cannot read
`~/.alfred/traces`. They are the flagship task's four and the search it pairs with.

## Review

The reviewer subagent read the six commits. Fixed in the last commit, each with an eval:

- The taint covered fewer sources than `interchange.TOOL_LEGS` already calls
  untrusted. It now includes `read_result`, `read_apple_calendar`, every MCP
  tool, and `list_events` once Google is connected. Every MCP tool but Shared
  Memory's reads is outbound, checked before the "a read runs" step, because
  the queue treats MCP tools as reads.
- Writes later turns read (`update_soul`, `create_skill`, `manage_memory`
  updates and deletes) also ask after taint: an injected rule in the persona
  would outlive the turn.
- On the plan route an allowed or earned call was recorded twice: by the hook,
  and again by `Gate.execute`, which the MCP handler calls through the same
  chain. The hook no longer records. This was true of Earned since decision 0006.
- `search_web` asked a backend for up to 40 results; it now stops at 20.
- `list_events` gave each calendar its own next offset, so one offset could
  skip events; the footer now names one offset that skips nothing.
- A rule on a list argument (attendees) now matches any item; an unreadable
  rules file means no rule applies (writes still ask); the dashboard's rule
  endpoint refuses a non-number id; the phone's listing no longer carries rules.

## Gaps

- With `ALFRED_APPROVALS=0` there is no gate, so no rules and no taint.
- A rule whose field the call leaves out does not match, so a deny on `to=...`
  does not catch a call without `to`.
- The taint lasts one turn. Mail read last turn can sit in this turn's history
  without tainting it.
- Every later search page is a new, billed search.
