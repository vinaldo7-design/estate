# Full agents build log: step 8, stop a request from Selina's page

## Goal

Let Mr Nair stop a watch, or any waiting request of his, from her page with one tap.

## What changed, file by file

- `estate/runtime/oracle/page.py`: `cancel`; each request row gains `stop` and `watch`; `STOPPABLE`.
- `estate/ops/static/phone/selina.js`: the button in `selRequest`; `selStop`; the act `sel-stop`.
- `estate/ops/dashboard.py`: `POST /phone/api/selina/cancel`.
- `evals/deterministic/test_phone_selina.py`: 3 more tests. `test_dashboard_routes.py` pins the route.
- Docs: decision 0136, PORT_LOG, architecture, handover.

## Decisions and why

- **The Mac says which rows can be stopped.** The page draws the button only where `stop` is true, so the rule lives in one place.
- **Running is refused, not queued for later.** See decision 0136.

## Dead ends

None.

## Verification

- `pytest evals/deterministic`: 4,015 passed, 229 skipped. `ruff check`: clean.
- In a browser at phone size: his watch showed "Stop watching" and his one-off request "Cancel this"; Fox's requests showed neither; a tap removed the watch from the list. No console errors.
- Not done: a real handset.

## Handover to Fox

- `page.cancel` and `peers._unwatch` hold the same rule in two places. If one changes, change the other.
