# 0024: The Sonar redesign, and the Self panel on the overview

**Date:** 2026-12-08 · **Status:** accepted

## Spec

Redraw the dashboard in the "Sonar" look without changing the fonts (the font
swap waits for the owner's licence yes). Five slices, one commit each:

1. **Tokens** (`design/tokens.css` only): a black ground under a 24px grid at
   4.5% of `#7CCBFF`, ink `#DCEBF5`, accent `#7CCBFF`, accent text `#C9ECFF`,
   rules at 22% and 55% of the accent, ok `#6FE3D0`, warn `#E9EE8A`, bad
   `#FF4438`, and a new `--approve` (`#C29A5B`) used only by Approve and a
   lesson's Confirm. Block and route hues go colder and calmer and still pass
   `test_block_palette.py`.
2. **Frames** (`style.css`, a new `design/motion.css`): thin edges, corner
   brackets only on panels you can act on (a card with an action, an approval
   request), no grid on dense pages, capitals only for a panel's name, the
   chat receipt as one quiet mono line. Motion: one 6s sweep on live things
   while a turn is in progress (only under `body.working`, set from the
   server's own flag, decision 0027; idle, nothing loops), brackets drawing
   in on a page change, a flash on a number that changed, all off under
   `prefers-reduced-motion`.
3. **Overview A1** (`style.css` only): square hairline boxes, a dotted harness
   edge, mono numbers, the live path glowing with a moving dash.
4. **Overview A2** (`js/diagram.js`, approved by the owner): small live
   numbers on the wires (turns through the gateway, the gate's retrieve rate,
   tool calls, chats saved, facts today) and a Self panel: Scoreboard,
   Journal, Lessons, Self card. Eval runs feed the scoreboard, merged
   workshop sessions feed the journal, the journal proposes lessons, the
   owner confirms them, and the self card reaches the loop only on /workshop
   turns. No wire joins Self to the personal memory pillars. Every existing
   `data-node` and `data-edge` id stays; each Self box opens `#alfred`.
5. **Docs**: PORT_LOG, status, this record, the journal.

Polish after the owner restarted on the redesign (2026-12-08), one commit
each: the overview's "today" tile writes tokens compactly (570.4M) with the
full figure in its title; the Consolidation box names the trigger that runs
(importance by default, decision 0021; every N under
`ALFRED_CONSOLIDATE_TRIGGER=count`); the "reply" wire label sits above the
Reply box so it reads in full. The archSVG hash pin moves with the last two.
Two follow-ups in one commit: the Memory page's "How it works" names the same
trigger from `consolidate_trigger`, and `uiStatBand` escapes its `title`.
Then the Memory page's threshold tile: `consolidate_every*2` messages under
the count trigger, otherwise `importance_threshold`, served from
`consolidation.IMPORTANCE_THRESHOLD`, the constant `due()` compares against.
Font swap, after the owner's licence yes (2026-12-08), one commit per step:
Barlow Condensed (static 500 to 800) for display, IBM Plex Sans (variable
100 to 700) for prose, IBM Plex Mono (static 400, 500, 700) for numbers, all
local OFL files; each static face's outer weights take a range so a weight it
lacks maps to the nearest it has; the old faces go; an eval checks every
`@font-face` src is on disk with a licence beside it; text the narrower face
leaves overflowing is fixed after `make e2e`.

Done means: `make eval` passes, `test_design_system.py` and
`test_block_palette.py` among it, and a new eval pins each slice.

## Chosen

- **Brackets as a pseudo-element, drawn from one token.** `--frame-brackets`
  in tokens.css is eight thin gradients, one per bracket arm. `::after` on an
  actionable panel paints it, so the bracket never moves the layout and a
  panel without an action never gets one. A `:has(.card-action)` selector
  finds the cards with an action without touching `uiCard`.
- **Dense pages are named, not guessed.** `main.js` sets `data-view` on the
  body; style.css lists the dense views that drop the grid.
- **The light theme keeps its block hues.** The brief names dark values;
  the light theme only moves its accent to the same blue family and gains
  `--approve`, so its palette eval stays as it was.
- **Wire numbers from data already served.** `/api/data` already sends
  `stats.turns`, `stats.tool_calls`, the gate counts, `chat_log` and `facts`
  with `created_at`, so the numbers need no new endpoint. The Self boxes
  carry fixed words, not numbers: their data is on `/api/self`, which the
  overview does not fetch, and a second poll for four labels is not worth it.

## Why

The owner asked for the Sonar look and approved the overview's second stage
(A2). Brackets on actionable panels only keep them meaningful: a bracket says
"you can do something here". The Self panel shows that Alfred's memory of
himself is a separate loop from his memory of the owner, which is why no wire
joins it to the three pillars.

## Second choice

- **Rewriting `archSVG`.** Only additions: the numbers, the panel and its
  wires. The hash pin in `test_observability.py` moves once, with a note.
- **Brackets on every card.** Rejected: a bracket that marks everything marks
  nothing.
- **A new stylesheet per slice.** Only motion gets its own file, as asked.
