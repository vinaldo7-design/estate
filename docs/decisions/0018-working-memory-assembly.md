# 0018: Working memory, the prompt assembly

Status: accepted, built on alfred/scoreboard, 2026-12-08.

## Spec

Component upgrades, turn 7 of 11. The system prompt is put together in
`Session.build_system` (estate/runtime/session.py) and, for research turns,
extended in `Alfred._run_full_turn` (estate/app.py) with the company brain's
block. Four changes, one commit each:

1. **Cache-stable order.** The request goes tools, then the stable system
   prompt (SOUL.md, the model line, the lookup and style rules, the
   unavailable tools), then the matched skills, then memory hits, then the
   brain block, then the clock, then the history and the message. Today the
   clock comes second, so the cached prefix ends inside it every minute.
   Done means: an eval runs two turns a minute apart with different
   messages and finds the tools and the stable part byte-identical.
2. **Per-block budgets.** `session.BUDGETS` gives SOUL.md, memory, skills
   and the brain a token cap (4 characters a token, the manifest's own
   estimate). A block over its cap is cut, and a marker says what was cut
   and by how much. Each part records its cap, its use and what was cut;
   the manifest carries them as `budgets` per loop call, `ledger.cost_blocks`
   sums them, and the Cost by block page shows cap against use.
3. **Always-loaded lint.** A deterministic eval caps the always-loaded text
   (the default SOUL.md, the harness lines, and the caps on SOUL.md and
   memory) at `session.ALWAYS_LOADED_TOKENS`. Growing it means editing that
   number, so growth is a decision.
4. **Spotlighting.** Results from Gmail, the web search and GitHub are
   wrapped in begin and end markers that name the source and say the text
   is data, not instructions. A marker inside the text is defused so the
   data cannot close its own box.

Files: estate/runtime/session.py, estate/app.py, estate/ops/manifest.py,
estate/ops/ledger.py, estate/ops/static/views/cost-blocks.js,
estate/tools/registry.py, estate/tools/gmail.py, estate/tools/search.py,
estate/tools/github.py, evals.

## Chosen

Reorder the parts inside one system string, the clock last; caps in one
`session.BUDGETS` dict, cut from the middle with a marker; one ceiling
constant held by an eval; spotlight markers added by each third-party tool.

## Second choice

Two system blocks with a `cache_control` breakpoint after the stable part.
It would turn caching on as well, but it needs the loop (protected) to send
a list for `system`, and the manifest's rebuild to handle it. Left for a
turn that changes the loop with the owner's yes.

## Before and after

| What | Before | After |
|---|---|---|
| Shared system prefix, two turns a minute apart (memory_turn fixture, default SOUL.md) | 1,608 of 2,159 characters (74.5%) | 2,141 of 2,159 (99.2%) |
| Part of that prefix that is stable by design (no clock, no match) | 1,566 characters (SOUL.md only, 72.5%) | 1,945 characters (90.1%) |
| Largest block a prompt can carry | unbounded (no cap) | soul 2,000, skills 3,000, brain 2,000, memory 1,000 tokens |
| Always-loaded prompt, default SOUL.md, no memory | 502 tokens, no ceiling | 502 tokens, ceiling 3,300 |
| Always-loaded prompt, 120,000-character SOUL.md and 40,000 characters of memory | about 40,000 tokens | 3,146 tokens |
| Third-party tool results with begin and end markers | 0 of 3 sources (Gmail had a head line only) | 3 of 3 |

Tools: the tool schemas were already byte-identical across turns (7,295
characters in the fixture) before and after; the eval now pins it.

## Why

- Order, not cache_control. Alfred does not turn prompt caching on, and the
  loop is protected. Moving the clock to the end costs nothing, and the
  prefix is ready the day caching is switched on. The alternative, two
  system blocks with a cache breakpoint, needs the loop changed.
- The brain block now goes into `build_system` as a part, so it sits before
  the clock, and the manifest names it from the part list like any other.
  The read-first search therefore runs before the gate; its tool calls are
  shown first.
- Caps cut the middle and say so, rather than dropping a block: the head
  keeps three quarters of the room and the tail a quarter, because SOUL.md's
  newest preferences and the brain block's instructions are at the end (the
  reviewer's finding; the first version cut the tail). The marker tells the
  model the rest exists. Caps sit in one dict, not in settings: no new env var, so
  .env.example is untouched.
- Spotlight markers are added in each tool, not in the registry, so only
  the three tools that carry someone else's words change, and errors the
  harness writes stay outside the box. A paged list passes `source` to
  `paging.page`, which counts the markers against the 2,000-character page
  and puts its footer after the end marker: the footer is the harness
  speaking, so it is not inside the data.
- Not covered here: MCP and treg results (also third-party) are left as
  they are; the approval queue already treats them as untrusted (0015).
