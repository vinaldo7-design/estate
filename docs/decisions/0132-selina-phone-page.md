# 0132: Selina's page on the phone

Date: 2026-12-11. Built by Claude Code from the design Mr Nair locked at 03:30 SGT.

## Frame

Selina could be talked to by name (decision 0119) but had no page. Mr Nair locked a design for the phone: a deep ruby page with a cat's eye that shows her night. His rules: every mark carries real data, one colour family, white text on every filled button, plain words.

## Chosen

- **A third name in the switch.** The switch is now one row under the wordmark, a column a name, so a fourth fits when Gordon's page lands. Picking Selina re-themes the app in her palette, as picking Fox does.
- **One scrolling column, drawn from her store.** `GET /phone/api/selina` (`oracle/page.py`) sends the last night run, each desk's sources read and items kept, the brief with his thumbs, and the requests filed with her. The page (`selina.js`, `selina.css`) draws:
  - **the eye:** one fibre per source read, grouped by desk clockwise from the top. A desk that put an item in the brief is bright with a white arc. The pupil is 4px wide with none of the night budget spent and 24px with all of it.
  - **the brief:** the best five, a chip per desk with its count of kept items, and one tap to show them all. An empty desk says how many sources were read there.
  - **asked of her:** who asked, the question, the status and one line. A filed request opens its report. His own request that waits on an answer takes the answer.
  - **the run:** sources read, items kept, finish time and window, tokens of the budget.
- **Thumbs on the page are the thumbs of decision 0119.** One of the two can be on, and a second tap clears it.
- **"Talk to Selina" opens the typed line to her.** Her talk with him is kept and shown there, and left out of Alfred's log.
- **A value the store does not hold draws nothing.** With no budget figure there is no pupil reading and no bar. Before her first night the page says so.

## Why

The page reads only her store, so it can be wrong only where the store is. Everything from the store is escaped or set as text, because a headline is something she read on the web. The page writes two things, a thumb and an answer, both to her own store through the functions that already guard them.

## Second choice

Put her brief on Alfred's page as a card. It would have been a day quicker, but it hides her night, her requests and her thumbs behind Alfred, and Mr Nair asked for her to be a peer with a page of her own.

## Open

- **"Talk to Selina" does not start a call.** She has no voice yet. When her voice lands the bar should start a call, as the design says.
- **A fibre is a source she filed, not a page she opened.** Her store counts findings, one per source. The key under the eye says "source".
- **The design shows five kept items; her brief now holds up to twenty** (decision 0109). The page opens with five and shows the rest on a tap.
- **Checked in a desktop browser at phone size, not on his iPhone.** VoiceOver has not been run; the drawing has a spoken summary built from its data.
