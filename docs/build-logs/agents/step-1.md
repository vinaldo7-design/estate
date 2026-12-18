# Full agents build log: step 1, talking to Selina and Gordon

## Goal

Mr Nair asked for Selina and Gordon to be full agents, as Alfred and Fox are. This step gives each a name he can address, a talk turn in their own voice, a memory of the conversation, and gives Selina thumbs she learns from.

## What changed, file by file

- `estate/runtime/agents.py`: `PEER_ADDRESS`, `PEER_NAMES`, `PEERS`, `DISPLAY`; `address` and `route` send named and picked messages to them.
- `estate/runtime/peers.py`, new: `act` (the three requests code decides), each agent's desk, `talk_prompt`, `history`, `respond`.
- `estate/runtime/oracle/feedback.py`, new: the `feedback` table, `numbered`, `thumb`, `taste_note`, `caps`.
- `estate/runtime/oracle/editor.py`, `night.py`: the editor is shown his thumbs; `pick` takes per-desk places.
- `estate/ops/dashboard.py`: `chat_stream` routes to `_peer_turn`, on its own place in the line.
- `estate/memory/__init__.py`, `estate/runtime/session.py`, `estate/runtime/ship.py`: their talk is never consolidated and never joins Alfred's window.
- `evals/deterministic/test_peers.py`, new: 38 tests. `test_gordon_profile.py`: one test renamed.
- Docs: decision 0119, PORT_LOG, architecture.

## Decisions and why

- **No tools in a talk.** Selina's walls say she reaches the web only through a reader. A talk that cannot search cannot leak his words.
- **The desk is in the prompt, as data.** Her brief and reports come from the web, so they sit inside data markers.
- **The talk runs on Alfred's lane and tracer, labelled as the agent's,** as Fox's talk does. It never waits on her night run or his checks.
- **A thumb is by number,** the number the brief shows. A second thumb on an item replaces the first.

## Tried and dropped

- Each agent's own tracer for the talk. In the dashboard the talk holds Alfred's lock, so it uses his tracer with the agent's label, the way Fox's talk does.

## Not done, for Fox or the next step

- No page or phone tab picks them yet, so today they are reached by name. The pages go on top of the Estate pages.
- No spoken handover ("put me through to Selina") and no voice. Mr Nair is adding voices.
- The talk has not been run against the live plan from this build. The tests use the fake SDK.
- 3,891 tests pass; ruff is clean.
