# 0271: each agent's procedures are skill files, loaded by the step that needs them

Date: 2026-12-18

## Context

The owner asked whether skill files are the best way to give Gordon, Fox,
Alfred and Donna procedural skills. Their personas (`personas/*.md`) are capped
at 500 tokens and say who each agent is. How to do a job well (review a PR,
answer a review, describe a PR, write a finding, explain a card) had nowhere to
live except code strings. Research: docs/reports/2026-12-18-inspector-research.md.

## Chosen

Agent procedures are `SKILL.md` files under
`estate/runtime/personas/skills/<agent>/<skill>/`, in the Agent Skills format.
Unlike `skills/` at the repo root, they are not matched against a message: the
code path for a step loads its skill by name and puts the body into that
step's prompt. A missing file fails loudly in the evals, never silently at run
time.

## Why

The persona is always loaded and capped; a procedure is needed only at one
step. Research (section 4 of the report) puts procedures in skills and
identity in the system prompt. Loading by step, not by a description match,
means a fixed pipeline never runs without its procedure.

## Second choice

Message-matched skills, like `skills/` at the repo root: rejected because
Gordon's review and Fox's fix round must always carry their procedure, and a
missed match would be silent.

## Consequences

Procedures are readable and editable without touching Python. Each load costs
its body in prompt tokens, so each skill stays under 600 words. Wiring each
skill into its step is done by the jobs that change those steps.
