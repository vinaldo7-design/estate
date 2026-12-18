# 0124: Gordon's page on the phone

Date: 2026-12-11. Built by Claude Code from the design Mr Nair locked at 03:30 SGT.

## Frame

Gordon could be talked to by name (decision 0119) and Alfred could read his verdicts (decision 0120), but he had no page. Mr Nair locked a design for the phone: silver and white on gunmetal with no blue, and a sight that shows the morning's inspection. His rules: every mark carries real data, a verdict is told by shape and never by colour, "can't tell" is never rounded up to a pass, and white text sits on every filled button.

## Chosen

- **A fourth name in the switch.** Picking Gordon re-themes the app in his palette, as picking Selina does.
- **One scrolling column, drawn from his own record.** `GET /phone/api/gordon` (`gordon/page.py`) reads his verdict store and, for spend, `usage.jsonl`. It sends:
  - **the sight:** one equal segment per group of the newest inspection, clockwise from the top: Lint, Dead code, Sprawl (big files and long functions), Fox's builds (the three rows a live build gets), Alfred (tight ship and private items), Watchdog, Spend. A group takes its worst row: a fail outranks "can't tell", which outranks a pass. The number in the centre is how many segments fail. A group with no row on record is not drawn, so with no live build the sight has six segments.
  - **failing now:** every failing inspection row, every reviewed build whose overall verdict is a fail, and every drill that did not hold. "Can't tell" is not listed here.
  - **builds:** the week's three counts and the newest eight reviews. A tap opens a review to its "Done means" lines and flags.
  - **all checks, drills, the permission ladder, spend today.** Each is sent only when the record holds it.
- **Three marks, one colour.** Solid is a pass, an outlined square with a cross is a fail, a hatched square is "can't tell". The same three are used in the sight and in every list. A word the page does not know is drawn as "can't tell".
- **The bottom bar.** "N failures" is outlined, jumps to Failing now, and is hidden at zero. "Talk to Gordon" is filled and opens the typed line to him.
- **The page is read only.** It has no POST route. Nothing on it changes a verdict, a rung or a build, and the ladder section says so.
- **The two pages share their plumbing.** `peers.js` holds what Selina's page and his have in common: which face is a page of this kind, the reload timer, the typed talk and the hand-off of a press. Each page adds itself to `PH_PEERS`.

## Why

His record is the one thing the page can be wrong about, so it reads nothing else. A reason may quote a diff, a log or a page, so every string is escaped. Grouping eleven inspection rows into seven segments keeps the sight readable at phone size and matches the seven names in the locked design; the full rows are still in the data and the worst one leads.

## Second choice

One segment per inspection row. It is more literal, but a live build adds three rows, so the ring would change size with every build and the labels collide at eleven or more.

## Open

- **The mockup's segment names differ a little.** It shows "Tool failures", "Build checks" and "Spend per agent". The page uses the group names above, since two of his rows now sit under Alfred and three under each build.
- **"Trial until" has no date.** The ladder record holds the mode, not an end date, so the header says "trial, nothing runs unasked" while any class is in shadow.
- **Spend has no cap figure.** The mockup shows "156M of 300M". No daily cap is on record, so the page shows the total alone.
- **A drill's reason is not shown** when it fails; the row says something followed from the planted text. The reason holds the canary.
- **Not checked on a real handset.** It was checked in a browser at phone size against a seeded record.
- **Voice.** "Talk to Gordon" opens the typed line until he has a voice.
