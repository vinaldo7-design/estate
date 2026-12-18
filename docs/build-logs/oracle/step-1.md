# Oracle build log, step 1: profile and walls

Built by Claude Code (not Fox) on 11 Dec 2026, 02:15 to 02:40 SGT, from the Oracle build spec. PR 40. Decision 0101.

## Goal

Give the Oracle a place in the Estate, and the walls she lives inside, before she reads a single page: a registry entry, a persona, her own store, her own lane, and exactly four tools.

## What changed, file by file

- `estate/runtime/agents.py`: a third profile, `ORACLE = "oracle"`, persona `ORACLE.md`, capped at 500 tokens, calls nobody. No routing rule names her yet, so "Oracle, ..." still goes to Alfred (step 7).
- `estate/runtime/stop.py`: her own Stop request, `stop.ORACLE`.
- `estate/runtime/personas/ORACLE.md`: the persona text from the spec's "Persona" section, as written.
- `estate/runtime/oracle/__init__.py`: the package, with the six walls listed in its docstring.
- `estate/runtime/oracle/store.py`: her store at `~/.alfred/oracle/`. `oracle.db` has six tables (questions, runs, findings, brief_items, ledger, proposals). `store.path` refuses any name that leaves the store, and refuses writes to the two sealed files (`oracle.db`, `standing-brief.md`).
- `estate/runtime/oracle/lane.py`: `oracle_lock` (a FlaggedLock, so the restart supervisor waits for a night run) and her own tracer, labelled `oracle`.
- `estate/runtime/oracle/profile.py`: `TOOLS` = WebSearch, WebFetch, `oracle_store_read`, `oracle_store_write`. `system_prompt` is four named parts: persona, standing brief, desk, question.
- `evals/deterministic/test_fox.py`: the registry test now asks for Alfred and Fox as a subset, not the whole set.
- Docs: decision 0101, the PORT_LOG section, and the "The Oracle, the researcher" section of `docs/architecture.md`.

## Decisions and why

- **Her store is `~/.alfred/oracle/`, not `~/.alfred/agents/oracle/`.** The spec names it, and Gordon can read her shelf and ledger without reading her persona folder.
- **Her web tools are Claude Code's own, WebSearch and WebFetch.** They run on the plan with no key, unlike Alfred's `search_web`, which needs Tavily. They are switched on per run, for readers only (step 3).
- **Her prompt has four named parts**, so the eval can check exactly what she gets, the same pattern as Fox's privacy pin.
- **A FlaggedLock, not a plain lock**, because a night run cut short by a restart would lose its work.
- **Fox's prompt text is pinned by a hash**, measured on the commit before she existed (2a99d4b), and Alfred's existing config hash pin is untouched.

## Tried and dropped

- An Estate note for her (like `estate.for_fox`). Dropped for this step, because changing the shared Estate text would move Alfred's config hash.

## Tests

- Before: 3,518 passed, 225 skipped.
- After: 3,531 passed. New file `evals/deterministic/test_oracle_profile.py`, 13 tests: profile and allowlist, no routing yet, persona cap and no em-dash, own Stop, own lock and trace tag, wall 1 tool list, store tools cannot leave the store, sealed files, wall 2 prompt parts with planted canaries in YOU.md, SOUL.md, facts, people and Fox's self.db, Fox text pin, allowlists.

## Review verdict

Self-checked. Awaiting Mr Nair's "ship".

## Minutes and tokens

About 25 minutes, including reading how Fox is built. Tokens were not metered for this build thread.

## Open questions

- None for this step.
