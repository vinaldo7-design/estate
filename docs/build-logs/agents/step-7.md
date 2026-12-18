# Full agents build log: step 7, Gordon's trend and the counts in the switch

Step 6 is the second set of answers by code (decision 0134), on its own branch.

## Goal

Show on Gordon's page whether the Estate is getting cleaner, and show on the switch when Gordon has failures or Selina waits on an answer.

## What changed, file by file

- `estate/runtime/gordon/page.py`: `_batches` and `_segments` split out of `_inspection`; `trend` on the inspection; `TREND`, `BATCH`.
- `estate/ops/static/phone/gordon.js`: `gorTrend`; `badge` on his entry in `PH_PEERS`; `gorDraw` draws only when his page is up.
- `estate/ops/static/phone/gordon.css`: the trend's rules.
- `estate/ops/static/phone/selina.js`: `badge` on her entry; `selDraw` draws only when her page is up.
- `estate/ops/static/phone/selina.css`: `.ph-seg-n`, the count's mark.
- `estate/ops/static/phone/peers.js`: `phPeerBadges`, `phPeerBadge`.
- `estate/ops/static/phone/phone.js`: `phStart` and the home poll call `phPeerBadges`.
- `evals/deterministic/test_phone_gordon.py`: 5 more tests.
- Docs: decision 0135, PORT_LOG, architecture, handover.

## Decisions and why

- **The count sits in the corner of the name.** Beside the name it wrapped onto a second line at phone width.
- **A page's load is reused for its count** rather than a second route, so the count and the page cannot disagree.

## Dead ends

- The first trend drew its columns in a flex column, where a percentage height had nothing to measure against, so 3 and 2 came out the same height. The bar now sits in its own grid row.

## Verification

- `pytest evals/deterministic`: 4,012 passed, 229 skipped. `ruff check`: clean.
- In a browser at phone size against a seeded record with five inspections: the columns measured 35, 23, 11, 0 and 23 pixels for 3, 2, 1, 0 and 2; the switch read "Selina 1" and "Gordon 3" from Alfred's page before either page was opened, and neither page drew over the other. No console errors.
- Not done: a real handset.

## Handover to Fox

- A page gets a count by adding `badge` and `badgeSays` to its entry in `PH_PEERS`. Its draw must return early when its page is not up.
