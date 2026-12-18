# Oracle build log, step 4: desks, clocks and the budget

Built by Claude Code on 11 Dec 2026, 03:15 to 03:45 SGT, stacked on step 3. Decision 0104.

## Goal

Turn the one-desk pipeline into the night run: five desks on their clocks, research requests first, one editor, five items, a window and a token cap.

## What changed, file by file

- `estate/runtime/oracle/desks.py` (new): `DESKS`, `section` (one desk's part of the standing brief), `active` (which desks run tonight), `task`, and the sport feed (`fetch`, `feed_findings`).
- `estate/runtime/oracle/night.py` (new): `budget`, `in_window`, `run` (requests, desks, editor, file), `write_brief`, `start_if_due` (the scheduler's entry), `filed` (the nudge).
- `estate/runtime/scheduler.py`: the `oracle_night` built-in, every 15 minutes. The one shared file this step touches.
- `estate/runtime/oracle/reader.py`: a page address's digits are taken out before the privacy check.
- Docs: decision 0104, PORT_LOG, architecture.

## Decisions and why

- **One editor for the whole night**, so the five are the night's best, not the best of each desk.
- **Sport by RSS, with no model.** The spec says "from a feed, no model call unless there is news to summarise". The ledger makes a repeat headline vanish before the editor, so a quiet night calls no model.
- **The run starts in a thread**, so a long run never stalls the scheduler's other checks.
- **Budget default.** Ten percent of `ALFRED_DAILY_TOKENS`. On this Mac that is 30,000,000 tokens a night.

## Tried and dropped

- Checking a page address whole. A live smoke run against the plan (one AI research reader, scratch home: 8 findings, 127,165 tokens, 42 seconds) showed the privacy check refusing arXiv pages, because an id like 2612.12320 reads as a phone number. Digits are now taken out of the address before the check; names, emails and home paths in it are still refused.

## Tests

- Before: 3,563 passed.
- After: new `evals/deterministic/test_oracle_night.py`, 18 tests (listed in decision 0104's "Done means"). One existing test changed: the reader hook test now allows an arXiv address.

## Review verdict

Self-checked. Awaiting Mr Nair's "ship".

## Minutes and tokens

About 30 minutes, plus one live reader (127,165 tokens).

## After Mr Nair's desk answers (11 Dec)

He named his sports and asked for the day's major world news. The sport desk now reads five BBC and ESPN feeds, each only in its season, so the NBA appears from late March and tennis only during the four Grand Slams. A new `world` desk reads the BBC world feed, also with no model. One story found by two desks reaches the editor once. Four new tests; 3,584 passed.

## Open questions

- The window is on the Mac's clock, which is Singapore time until 16 Dec. When Mr Nair is back in London the Mac's clock should follow, or the window will fall in his afternoon.
