# Oracle build log, step 3: readers and the editor

Built by Claude Code on 11 Dec 2026, 02:45 to 03:15 SGT, stacked on step 2. Decision 0103.

## Goal

The quarantine (wall 3): readers see pages and return findings; the editor sees findings and never a page. One desk, or one research request, run on demand end to end.

## What changed, file by file

- `estate/runtime/oracle/turns.py` (new): `Turn` (reply, tokens, tools called) and `plan`, the real runner: `plan_route.run_turn` with no MCP tools, her own tracer and her Stop request. Tiers: `CHEAP` Sonnet 5.5 for readers, `STRONG` Fable 5.2 for the editor, from Fox's routing table in `jobs.py`.
- `estate/runtime/oracle/findings.py` (new): the finding record and `parse`, which keeps five fields and drops the rest; `key` for the ledger.
- `estate/runtime/oracle/reader.py` (new): `Task`, `guard` (the hook), `system` (her prompt plus the reader's JSON instructions), `read`.
- `estate/runtime/oracle/editor.py` (new): `fresh` (ledger), `editor_input` (built from fields), `items` (scores by code), `edit`.
- `estate/runtime/oracle/desk.py` (new): `run_desk`, `file`, `markdown`, `report`, `run_request`.
- Docs: decision 0103, PORT_LOG, architecture.

## Decisions and why

- **Claude Code's WebSearch and WebFetch, not Alfred's search tools.** They need no key tonight. The cost is that their output cannot be rewritten by a hook, which is why the reader's reply is parsed into fields rather than trusted.
- **Scores are arithmetic.** The editor gives three marks; code adds them (relevance x3, novelty x2, source quality x1), so the order can be checked by hand.
- **The request report is written by code**, not a model, so a page cannot add a sentence to what Fox or Alfred reads.
- **The editor gets no hook and no tools**, rather than a hook that refuses tools: there is nothing to refuse.

## Tried and dropped

- Letting the editor write its own source list. Dropped: it could add a link no reader found.

## Tests

- Before: 3,552 passed.
- After: new `evals/deterministic/test_oracle_pipeline.py`, 11 tests: fields-only parsing; the reader runs cheap with exactly two web tools; the hook allows only web tools, private-checked and budgeted; wall 3 (editor has no page text and no tools, input in a data block); a page carrying an instruction changes nothing filed and writes nothing outside her store (the fake editor obeys any instruction it can see, so this test fails if page text ever reaches it); the editor cannot add a link or score an unknown finding; ledger duplicates dropped unless changed; seven findings brief five and shelve two; an empty desk is logged; Fox's request is answered to his inbox as data; a request that finds nothing says so.

## Review verdict

Self-checked. Awaiting Mr Nair's "ship".

## Minutes and tokens

About 30 minutes. Tokens not metered.

## Open questions

- The fakes prove the plumbing. The first real night run (after step 4) is the first time a real reader's JSON meets `findings.parse`.
