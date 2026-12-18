# 0089: The Estate, step 3 of 7: Traces

Date: 2026-12-11. Written by Fox, from the owner's approved mockup and build spec, and his request on 2026-12-11 to build steps 2 to 7 overnight.

## Frame

Traces is the third tab of the Estate, inside the step 1 shell (decision 0086). Three columns, 420, flexible and 340 at 1440 x 900. Left: the logbook of today's turns (time, agent, title, duration, tokens) and the tools used most. Centre, for the selected turn: every loop of the turn (one numbered row per model call, its tool calls indented under it, a timing bar, tokens in and out, and time; the front door, Briefing room, Strongroom and speaking as unnumbered rows), every piece of context the agent was given (what it is, where it came from, whether it was cached, tokens, with a stacked bar on top), and what he said back. Right: today in numbers, slowest steps, paths worth keeping, front door by channel, turns by hour. A build-tree worker's steps show under the turn of their job. Every figure is read from the trace, the context manifests or the usage ledger, or its element is hidden.

Files: `estate/ops/logbook.py` (new, the data), `estate/ops/static/views/logbook.js` and `logbook.css` (new, the page), `estate/ops/dashboard.py` (one route), `estate/ops/static/index.html`, `estate/ops/static/views/kit.js`, the evals `test_logbook_data.py`, `test_logbook_page.py`, `test_logbook_wiring.py` (new) and the route and shell pins, and the docs. `estate/loop/agent.py` is not touched.

Done means: the three new eval files pass, `make eval` shows no new failure, `make lint` is clean, the Traces tab opens `#logbook`, and every old page under the Traces tab is still reachable from the rail.

Slices (built with the build tree, decision 0085): `logbook-data` and `logbook-page`. The wiring (route, `index.html`, pins) and the docs are done by Fox after the slices merge, because they join the two.

## Chosen

- **The page is called `logbook` in the code.** `#traces` and `VIEWS.traces` already belong to Trace search, so the new page is `#logbook`, its route `GET /api/logbook`, its module `estate/ops/logbook.py`, its script names `lbk` or `LBK` and its classes `lk-`. The tab still reads Traces, and the mockup's corridor box for this page is the Logbook.
- **One read, one route, as Command has.** `GET /api/logbook` answers with today's panels and the newest turn; `GET /api/logbook?turn=<id>` answers with the same panels and that turn. A panel is `null` when its source cannot be read and the page hides it; a field that is not known is `null` and its element is hidden.
- **Loops are read from the trace, not written anew.** Each `llm` line of a loop call is one numbered row with its own tokens in and out. A row's time is the gap since the line before it (a line is written when its step ends); a tool line's own `duration_ms` wins. The room of each row is `command.room_of`, so both pages agree.
- **Context is the manifest of the turn's last loop call.** A piece is the blocks of one type from one source: the source is worked out from the block's type (file, store, logbook, tool registry, front door, harness) and, for a block the loop itself appended, the first loop call that was sent it ("added in loop N"). Cached is the manifest's `in_cached_prefix`. Tokens are the manifest's scaled counts, which sum to the provider's input total.
- **Worker steps are joined by job.** A trace line with a `worker` and a `job` is taken out of the ordinary grouping and shown under the newest turn whose `turn_start` carries that job and started before it, one group per worker.
- **Old pages.** Turns, Trace search, Loop, Tools, Observability, Gate audit, Search, Skill trace and Cost by block stay on the rail under the Traces tab, below a new Traces link. None is dropped in this step.

### The answer's shape

```
{"now": iso,
 "logbook": null | [{"id", "at": iso, "agent": "alfred"|"fox", "title", "ms": int|null,
                     "tokens": int|null, "open": bool, "job": int|null}],      newest first, today only
 "tools":   null | [{"tool", "calls": int, "failed": int}],                    most used first, at most 8
 "turn":    null | {"id", "agent", "title", "at", "ms": int|null, "open": bool, "model": str|null,
                    "channel": str|null, "job": int|null, "span_ms": int|null,
                    "rows": [ROW], "workers": [{"worker", "model": str|null, "tokens_in": int|null,
                    "tokens_out": int|null, "rows": [ROW]}],
                    "context": null | {"loop": int, "total": int, "cached": int,
                                       "pieces": [{"what", "type", "source", "cached": bool, "tokens": int}]},
                    "reply": str|null},
 "numbers": null | {"turns": int, "tool_calls": int, "failed_steps": int, "tokens": int,
                    "api_usd": float|null, "typical_ms": int|null},
 "slowest": null | [{"label", "turn", "agent", "ms": int}],                    at most 5
 "paths":   null | [{"tools": [str], "turns": int}],                           at most 4
 "doors":   null | [{"channel", "turns": int}],
 "hours":   null | [{"hour": 0..23, "alfred": int, "fox": int}]}               24 entries

ROW = {"n": int|null, "kind": "place"|"loop"|"side"|"tool"|"speaking", "indent": bool, "label": str,
       "room": str, "at_ms": int|null, "ms": int|null, "tokens_in": int|null, "tokens_out": int|null,
       "ok": bool|null}
```

## Why

Reading on demand keeps the protected loop untouched and gives every past turn its loops at once: the per-loop tokens, the per-block context with its cached flag and the room of each step are all already on disk, so nothing new has to be stored. One route with `null` panels makes "real or hidden" a property of the data that the evals can check.

## Second choice

Rebuild the existing Turns page (`#turns`, `#turn/<id>`) in the Estate's look. It lost because that page is the context ledger's working tool (diffs between calls, ablation, replay) and the owner's design is a different, calmer page; keeping Turns on the rail loses nothing.

For the name, giving the new page `#traces` and moving Trace search to another address was weighed. It lost for this step: it changes a shipped address and its pins for no gain on screen.

## What is hidden for want of a source

- Every piece of context, for a turn on the plan route (all of Fox's, and Alfred's when he runs on the plan): no context manifest is recorded for those calls. The panel is not drawn for such a turn.
- Worker steps, until the branch that writes them (commit 53f27d6, "every worker's steps go to the trace under the job") is merged: this page reads that line shape and draws the group only when such lines exist.
- "Selecting a turn replays it on the 3D Estate" is the spec's "wanted next" and is not built here.
