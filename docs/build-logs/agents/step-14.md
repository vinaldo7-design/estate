# Full agents build log: step 14, act replies re-enter the talk as data

## Goal

Close the gap decision 0134 left open: a reply code composed from the records could carry web or diff text into a later talk prompt outside any data marker.

## What changed, file by file

- `estate/runtime/peers.py`: `history` reads each row's meta; `_was_act`; `_said` puts an act's reply inside data markers in `talk_prompt`.
- `evals/deterministic/test_peers.py`: 3 more tests.
- Docs: decision 0142, PORT_LOG, architecture, handover.

## Decisions and why

- **The existing `act: true` flag is the test,** so nothing about how rows are stored changed.
- **Only the agent's act replies are boxed.** His words and the agent's talk replies read as a conversation.

## Dead ends

None.

## Verification

- A test plants an instruction in a verdict's reason, asks "what failed?" (answered by code, quoting it), then talks. The planted line is inside the markers in the next prompt.
- `pytest evals/deterministic`: 4,124 passed, 229 skipped. `ruff check`: clean.
- Not done: a live talk on the plan.

## Handover to Fox

- A new act needs nothing: `respond` logs every act with the flag.
