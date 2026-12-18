# 0150: Fox's builds start on the cheapest model that might do the work

Date: 2026-12-11. Built by Claude Code on Mr Nair's "go on the model fix, do this first so we stop burning through tokens on the build".

## Frame

Mr Nair's plan usage was draining fast. Fox's job store and ledger for jobs 15 to 17 showed why: a slice went to Sonnet only when it touched at most two files and its done line and brief were under 600 characters, so real page slices went straight to Opus (job 17: three Opus slices, 4.8M input tokens, 117 calls). Every job with "design", "plan" or "slices" in its brief, or over 3,000 characters, planned on Fable. All seven Sonnet slices in jobs 15 and 16 passed first time, with no step-up. Worker ledger rows dropped their cache reads, so their real cost could not be read.

## Chosen

- **A model cascade.** Every slice starts on Sonnet; Haiku when Fox marks it tiny; Opus only when he marks it large and says why in `why_large` (a large slice without a reason is refused). The existing ladder steps a failed slice up one tier.
- **Fox plans on Opus.** `jobs.pick_model` no longer starts any build on Fable; Fable is reached only when a failed build steps up. `build_slices` accepts a job on Opus or Fable.
- **True cost.** A worker's ledger row keeps `cached`, as Fox's own rows do.

## Why

Start cheap, step up on a failed check: the step-up already existed, the size rule skipped its first rung.

## Second choice

Keep the size rule and raise its limits. It still guesses difficulty from file counts, which is what sent page slices to Opus.
