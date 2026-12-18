# 0192: Fable is off Fox's step-up ladder (stopgap)

Date: 2026-12-11. Written by Claude Code, not Fox, at Mr Nair's word: "are you serious we need a stop gap for that immediatwly".

## Chosen

- **Opus is the top rung.** `jobs.TIERS` is Sonnet then Opus, and the build tree's `LADDER` is Haiku, Sonnet, Opus. A job or a slice that fails on Opus is not rerun on Fable: the job fails, or the slice goes back to Fox, and it waits for Mr Nair.

## Why

Job 29 (the Library page) failed on Opus and `jobs.step_up` reran the whole job on Fable. Nothing capped the rerun. Between 16:41 and 18:30 SGT it made 87 Fable calls: 3.81M input tokens (2.77M of them cached), 81k output, about USD 14 to 16 at list prices on the plan route, all of it against the Fable weekly cap. The job ended at 180 steps when a restart caught it.

## Second choice

- **Keep Fable for one failed slice only, with hard step and token caps.** That is the proper fix and comes next, as its own change. Until it lands, no build can reach Fable at all.

## Not done

- No step cap yet on an Opus step-up.
