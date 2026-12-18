# Full agents build log: step 10, Selina's page shows his steer

## Goal

Show on Selina's page what his thumbs have done: the count by desk, and the places each desk gained or lost.

## What changed, file by file

- `estate/runtime/oracle/feedback.py`: `steer(rows)`, `since`, `_places`; `caps` is now built from `steer`; `recent` uses `since`.
- `estate/runtime/oracle/page.py`: `steer` in the page's data; `_thumb_rows`.
- `estate/ops/static/phone/selina.js`: `selSteer`, drawn under the brief.
- `evals/deterministic/test_phone_selina.py`: 4 more tests.
- Docs: decision 0139, PORT_LOG, architecture, handover.

## Decisions and why

- **`steer` takes rows, not a home.** `feedback.recent` creates the thumbs table on first use. The page must not write on a read, so it reads the rows itself and hands them over.
- **`caps` was rebuilt on `steer`** rather than left beside it. Its tests from step 1 still pass unchanged.

## Dead ends

- The first version called `feedback.recent` from the page. A test that the page creates no table caught it.

## Verification

- `pytest evals/deterministic`: 4,096 passed, 229 skipped. `ruff check`: clean.
- In a browser at phone size: the section was absent, then after one thumb up and one down read "Estate: 1 up, 0 down, no change yet" and "Sport: 0 up, 1 down, no change yet". No console errors.
- Not done: a real handset.

## Handover to Fox

- Change `LEAN` or `STEP` in `feedback.py` and the page's wording follows: both figures are sent in the data.
