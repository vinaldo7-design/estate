# Gordon build log, step 1: profile, walls and verdict record

Built by a Claude Code build thread on 2026-12-11, for Fox to read later. Decision 0111. Branch `claude/project-thread-5agn1e-gordon1`, stacked on the Oracle's step 1 branch.

## Goal

Give Gordon a place in the house before he inspects anything: a registry entry, a persona, his own store with the verdict record, his own lock, tracer and Stop request, a read-only tool list with one write to his own store, and a prompt in named parts. Pin walls 1, 3 and 5 with 0/1 evals.

## What changed, file by file

- `estate/runtime/agents.py`: `GORDON = "gordon"`; a `gordon` profile, persona `GORDON.md`, capped at 500 tokens, calls nobody. Docstring now says four profiles.
- `estate/runtime/stop.py`: `stop.GORDON` and his own stop event.
- `estate/runtime/personas/GORDON.md`: the spec's GORDON.md, verbatim.
- `estate/runtime/gordon/__init__.py`: the package map and the six walls.
- `estate/runtime/gordon/store.py`: `<home>/gordon/`, `gordon.db` with table `verdicts`, folders `scorecards/` and `reports/`; `record` (refuses an unknown check or verdict), `verdicts`, `path` (refuses escape and the sealed database).
- `estate/runtime/gordon/lane.py`: `gordon_lock` (a FlaggedLock) and a tracer labelled `gordon`.
- `estate/runtime/gordon/profile.py`: seven tools (six reads, one store write), `masked` for trace events, `read_only` SQLite connections, `pr_command` (gh pr view or diff only), and `parts` and `system_prompt` (persona, rubric, evidence spotlighted).
- `evals/deterministic/test_gordon_profile.py`: 30 tests.
- `docs/decisions/0111-gordon-profile.md`, `docs/architecture.md` (a "Gordon, the inspector" section), `docs/PORT_LOG.md` (a step 1 section).

## Decisions and why

- Mirrored the Oracle's step 1 layout (one package, store, lane, profile) so a reader who knows one knows the other.
- Added an `item` column to the verdict record ("overall", "done 2", a flag), so the per-line verdicts of a review share one subject.
- `store.record` refuses a verdict outside pass, fail, cannot_tell instead of coercing it, so cannot_tell can never become a pass by accident.
- Verdict rows are written by the code that decided them, not by a Gordon tool, because the spec prefers code over judgement. His one tool write is a text file in his store; the database is sealed.
- Trace bodies are always masked in v1 (no unmask switch), because the spec puts unmasked bodies out of scope.
- The jobs read leaves out `report` and `reply`, so the builder's report cannot reach a blind review through his tools.
- Every database not his is opened with `mode=ro` and never created.
- Wall 5 is checked on the code by parsing it (AST): no import of the ship path, ladder, workshop or supervisor; no call to `approvals.decide`, `jobs.move`, `jobs.update`. A text grep was tried first and dropped (see below).

## What was tried and dropped

- A plain text grep for words like "restart" and "merge" in his package: it failed on his own docstrings, which describe what he may not do. Replaced by the AST check on imports and dotted calls.
- A short persona written by the build thread: replaced by the spec's GORDON.md, verbatim, when the spec gained its Persona section.

## Tests before and after

- Before: 3531 passed, 225 skipped.
- After: 3561 passed, 225 skipped. New file `evals/deterministic/test_gordon_profile.py`, 30 tests, including: `test_gordon_is_a_profile_who_calls_nobody_and_whom_nobody_calls`, `test_cannot_tell_is_stored_as_is_and_never_rounded_to_pass`, `test_any_other_verdict_is_refused_not_coerced`, `test_wall_1_his_tools_are_the_read_list_and_one_store_write`, `test_wall_1_no_tool_of_his_is_a_write_anywhere_in_the_house`, `test_his_store_tools_cannot_leave_his_store`, `test_the_jobs_read_never_shows_the_builders_report_or_reply`, `test_trace_bodies_are_masked`, `test_wall_5_his_code_calls_nothing_that_merges_restarts_or_changes_a_rule`, `test_wall_3_his_prompt_holds_persona_rubric_evidence_and_nothing_private`, `test_fox_and_alfred_prompt_text_pin_is_unchanged`.
- Alfred's config hash pin and the Fox text pin are unchanged. Ruff clean.

## Review verdict

Self-checked, awaiting Vinay's ship.

## Minutes and tokens

About 40 minutes and about 150,000 tokens (estimate).

## Open questions

- Whether Gordon should ever record a verdict through a tool of his own (a model-judged check), or always through the code that ran the check.
- `agents.py` and `stop.py` are also changed by the Oracle's later steps; the stacked branches will need a small merge there.
