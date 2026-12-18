# 0101: The Oracle, step 1 of 7: her profile and her walls

Date: 2026-12-11. Built by Claude Code from the Oracle build spec (project file oracle/oracle-build-spec.md), on Mr Nair's word that a Claude build thread builds her, not Fox.

## Frame

The Oracle is the Estate's researcher and its only reader of the open web. Step 1 gives her a place in the house and the walls she lives inside, before she reads anything. Decision numbers 0101 to 0107 are kept for her seven steps, so they do not collide with Fox's Estate decisions written the same night.

## Chosen

- **A third profile in the registry**, `oracle`, persona `ORACLE.md` capped at 500 tokens, calling nobody. No one may call her either: `ask_oracle` (step 2) is a typed record, not a call. No name rule routes a message to her yet (step 7).
- **Her own store at `~/.alfred/oracle/`**, not under `agents/`, as the spec names it. `store.path` resolves every name inside it and refuses anything that leaves it. The database and the standing brief are sealed: the harness writes the database, and the standing brief changes only on Mr Nair's approval (step 2).
- **Four tools, exactly** (`profile.TOOLS`): WebSearch and WebFetch, Claude Code's built-ins, switched on only for her readers (step 3), and `oracle_store_read` and `oracle_store_write`. Nothing that sends, posts, commits or reaches Alfred's or Fox's stores.
- **Her prompt in four named parts**: persona, standing brief, desk, question. `profile.parts` names them, so the eval can say exactly what she gets. No SOUL.md, YOU.md, memory, people book or self.db.
- **Her own lane**: `lane.oracle_lock` (a FlaggedLock, so the restart supervisor waits for a night run to finish), her own tracer labelled `oracle`, and her own Stop request.
- **Alfred and Fox unchanged.** Alfred's config hash pin is untouched; Fox's prompt text is pinned in the new eval at the value measured on the commit before.

## Why

The spec's walls only hold if they exist before she reads her first page. Each wall is a fact about code (a tool list, a path check, a prompt's parts), so each is pinned by a 0/1 eval rather than by her persona asking her to behave.

## Second choice

Her store under `~/.alfred/agents/oracle/`, beside her persona, like Fox's folder. Rejected because the spec names `~/.alfred/oracle/`, and keeping her data apart from the persona folder lets Gordon read her shelf and ledger without reading her persona.

## Done means

`evals/deterministic/test_oracle_profile.py` passes (walls 1 and 2, store refusals, own lock, trace tag and Stop), `make eval` shows no new failure, `make lint` is clean.

## Out of scope

Reading the web, the standing brief's content, questions, the night run, hand-offs and pages: steps 2 to 6.
