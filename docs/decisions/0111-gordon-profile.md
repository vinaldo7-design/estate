# 0111: Gordon, step 1: his profile, his walls and the verdict record

Date: 2026-12-11. Built by Claude Code from the Gordon build spec v1 (project files), on Mr Nair's word that a Claude build thread builds him and the Oracle, not Fox.

## Frame

Gordon is the Estate's inspector. He certifies work he did not do (builds, claims, walls, permissions, the Oracle's sourcing), builds nothing and fixes nothing. Step 1 gives him a place in the house, the walls he lives inside and the record every later check writes, before he inspects anything. Decision numbers 0111 to 0117 are kept for his seven steps, so they do not collide with the Oracle's (0101 to 0107) or Fox's.

## Chosen

- **A fourth profile in the registry**, `gordon`, persona `GORDON.md` capped at 500 tokens, shipped verbatim from the spec's "Persona" section: Commissioner Gordon, the Estate's inspector, verdict first, no softeners, never suggests the fix, the character taken from the films in spirit only, with no film line quoted and no actor imitated (Mr Nair, 2026-12-11). He calls the others Mr Nair, Alfred, Fox and Oracle. The profile calls nobody, and nobody calls it. No name rule routes a message to him yet (step 7).
- **His own store at `~/.alfred/gordon/`** (`store.py`): `gordon.db` with one table, `verdicts`, holding the spec's record (check, subject, verdict, evidence, reason, deterministic, created_at) plus `item`, which part of the subject a row is about ("overall", "done 2", a flag). `scorecards/` and `reports/` beside it. `store.record` refuses a check or verdict outside the spec's lists rather than coercing it, so `cannot_tell` is stored as given and never becomes a pass. `store.path` refuses any name that leaves the store, and his tools may not write the database: verdict rows are written by the code that decided them.
- **Seven tools, six of them reads** (`profile.TOOLS`): the trace with every body masked to its size, a PR's metadata or diff through `gh pr view` and `gh pr diff` only, the job board and typed briefs without the builder's report or reply, the in-tray's history without arguments or results, the Oracle's findings, brief items and ledger, and his own store. Every database not his is opened with SQLite's `mode=ro` and never created. The one write is `gordon_store_write`, a text file in his store. Third-party text comes back spotlighted.
- **His prompt in three named parts**: persona, rubric, evidence. The evidence is spotlighted, so a planted line in a diff reads as data.
- **His own lane**: `lane.gordon_lock`, his own tracer labelled `gordon`, and his own Stop request.
- **Wall 5 is a test on his code**, not a promise in his persona: no tool name offers an action, and his package neither imports the ship path, ladder, workshop or supervisor nor calls `approvals.decide`, `jobs.move` or `jobs.update`.

## Why

The spec's walls only hold if they exist before his first inspection. Each is a fact about code (a tool list, a read-only connection, a masked field, a prompt's parts, an import), so each is pinned by a 0/1 eval. Keeping the builder's report out of the jobs read now means blind review (step 4) cannot leak it through his tools later.

## Second choice

Letting Gordon write verdict rows himself through a `gordon_verdict` tool. Rejected for now: the spec prefers code over judgement, and the checks of steps 3 and 4 decide in code and then record. A model-recorded verdict can be added when a check needs one, through `store.record` and its refusals.

## Done means

`evals/deterministic/test_gordon_profile.py` passes (walls 1, 3 and 5, the verdict record, store refusals, own lock, trace tag and Stop), the Alfred config hash pin and the Fox text pin are unchanged, `make eval` shows no new failure, `make lint` is clean.

## Out of scope

Running any check: claims (step 3), blind review (step 4), the evals keeper and protected path (step 2), drills, the ladder score, citations and surfaces (steps 5 to 7).
