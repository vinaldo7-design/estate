# 0081: A cached prompt prefix for Alfred, and a release gate on Fox's build speed

Date: 2026-12-10. Written by Claude Code, not Fox. This is Phase 8 of the Fox plan. The numbers are in [docs/reports/phase8-measurements.md](../reports/phase8-measurements.md).

## Chosen

- **Alfred's plan turns send a stable system prompt.**
  - `Session.build_system` marks where the parts that never change turn to turn end (`stable_chars`). Those parts are SOUL.md, YOU.md, the model line, the rules, the spoken-reply rules and the unavailable tools.
  - `plan_route.split_prompt` sends only that prefix as the system prompt. The rest goes in the prompt under "This turn's context", after the chat window and before "The message": the skills, the memory hits, the brain's block, the writing style and the clock.
  - Measured on Opus 5.5: cache reads went from 0 to 3,753 tokens a turn, and the first word came 2.14 s → 1.77 s.
  - Workshop and Fox turns keep their layout. The API route is unchanged, because it already caches the system and the messages separately.
- **A release gate on Fox's builds.** `make gate` now closes when the median of Fox's last 10 finished builds breaks any of these bars:
  - it is 8 minutes or more;
  - it is 80 steps or more;
  - it runs more than one full eval.

  The gate reads only builds started from 2026-12-11, because the plan's own phases were multi-feature work. It does not read until there are 3 builds. Each gate record keeps the verdict. "No golden task regresses" is the gate's existing rule: a case that passed at the last open gate and fails now closes it.

## Why

A call is judged by how soon Alfred starts speaking. The clock in the system prompt changed every minute, so the cache never read a token of it. Every turn paid to write the whole prompt again. Fox's speed needs a bar that a release cannot quietly slip past.

## Second choice

- **Put the clock to the minute only, and keep one system block.** It lost because the memory hits change on every turn anyway, so the block would still miss.
- **Tune Fox's effort level, explorer timing and slice size now.** This waits until there are comparable single-feature builds to measure. One change at a time, against the gate's numbers.

## Not done

- Re-measure the first word on the dashboard's call path after the merge.
- Fox's experiments 2 to 4.
