# Gordon build log: step 10, context creep

## Goal

Give the daily inspection a check that catches model calls growing heavier, from the usage ledger alone.

## What changed, file by file

- `estate/runtime/gordon/estate.py`: `call_sizes`, `context`, four constants; `run` records the row `("estate", "context")`.
- `estate/runtime/gordon/page.py`: the Spend segment reads `spend` and `context`.
- `evals/deterministic/test_gordon_estate.py`: 5 tests. `test_phone_gordon.py`: 1 test.
- Docs: decision 0138, PORT_LOG, architecture, handover.

## Decisions and why

- **Loop and subagent calls only.** Gate and consolidation calls are small by design and would pull the median down.
- **The thresholds are constants at the top of the check,** so Mr Nair or Fox can tighten them once a few weeks of rows exist.

## Dead ends

None.

## Verification

- `pytest evals/deterministic`: 4,092 passed, 229 skipped. `ruff check`: clean.
- Read against this Mac's real ledger, read only: Alfred's usual call carried 98,385 tokens in today against 138,562 last week, a pass. Fox and Selina had no week to compare and were left out.
- Not done: a live inspection run.

## Handover to Fox

- The check reads `kind` from the ledger. A new kind of call that carries an agent's context must be added to `CONTEXT_KINDS`, or it is not counted.
