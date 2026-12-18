# Full agents build log: step 11, what changed and the heaviest turns

## Goal

On Gordon's page, say what moved since the inspection before, and list the day's heaviest turns.

## What changed, file by file

- `estate/runtime/gordon/estate.py`: `heavy_turns`.
- `estate/runtime/gordon/page.py`: `_changed`; `changed` on the inspection; `heaviest` in the data.
- `estate/ops/static/phone/gordon.js`: `gorChanged`; the "Heaviest turns" list.
- `estate/ops/static/phone/gordon.css`: one rule.
- `evals/deterministic/test_phone_gordon.py`: 5 more tests.
- Docs: decision 0140, PORT_LOG, architecture, handover.

## Decisions and why

- **Segments are compared, not rows,** so the line uses the same names as the sight.
- **A turn's time is when its first call was logged.**

## Dead ends

- A "heavy turn" check with a verdict. See the second choice in decision 0140.

## Verification

- `pytest evals/deterministic`: 4,101 passed, 229 skipped. `ruff check`: clean.
- In a browser at phone size against a seeded record: the line read "Since the last inspection. 2 new failures: Dead code, Alfred." and three turns were listed largest first. No console errors.
- Not done: a real handset.

## Handover to Fox

- `heavy_turns` reads `turn_id` from the ledger. A call logged without one is not counted.
