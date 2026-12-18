# Full agents build log: step 12, claims and sources on Gordon's page

## Goal

Put Gordon's claims check and his check of Selina's sources on his phone page.

## What changed, file by file

- `estate/runtime/gordon/page.py`: `_week`; `claims` and `sources` in the data; their fails in `failing`.
- `estate/ops/static/phone/gordon.js`: the two tallies; the Failing now header counts claims and sources.
- `evals/deterministic/test_phone_gordon.py`: 3 more tests.
- Docs: decision 0141, PORT_LOG, architecture, handover.

## Decisions and why

- **One helper for both checks.** They differ only in how a failing row is named.
- **The explanation sits under the counts,** not in the header, where it wrapped at phone width.

## Dead ends

None.

## Verification

- `pytest evals/deterministic`: 4,104 passed, 229 skipped. `ruff check`: clean.
- In a browser at phone size against a seeded record: both tallies drew, the bottom bar read "4 failures" and the header "2 checks, 1 build, 1 claim". No console errors.
- Not done: a real handset.

## Handover to Fox

- When the eval check records rows, it gets a tally by adding one line beside `claims` and `sources` in `page.data` and one entry in the list in `gorPage`.
