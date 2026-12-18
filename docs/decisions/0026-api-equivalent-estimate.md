# 0026: What a plan turn would have cost on the API

Status: accepted, 2026-12-08. The owner asked for it.

## Chosen

A turn on the Claude plan costs $0 of API spend, and that stays the real
figure: `price_for()` still returns $0 for the plan route, and the all-time
"spent" tile still counts real money only. Beside it, each plan turn now shows
an estimate, labelled "API-equivalent, est.": what the same tokens would have
cost at Anthropic's list prices.

- `pricing.api_equivalent(model, tokens)` prices four parts separately:
  uncached input, output, cache reads and cache writes. `LIST_PRICES` holds
  the owner's list prices ($ per million tokens, 2026-12-08); cache writes are
  1.25 times input, and a model with no cache-read price reads at a tenth of
  input. A model not in the table falls back to `price_for()`'s API rates and
  is marked `listed: false`.
- The receipt gains `api_equivalent` (None on the API route). On the plan
  route the loop's "in" already holds cache reads and writes (`plan_route._usage`
  sums them in), so the receipt subtracts them from "in" before pricing: no
  token is counted twice. The split comes from the training record's episode
  (`Episode.cache_tokens()`), which keeps each SDK message's raw usage;
  `plan_route.py` is protected and unchanged.
- The chat receipt's detail and the turn page show the four parts, tokens and
  dollars. The overview gets an "API-eq. today" tile, and `daily_tokens` an
  `api_usd` total and one row per plan turn. The Workshop stats table and page
  get an API-eq. column and today's total, read from each turn's `receipt`
  trace event.

Done means: a priced example per part, the no-double-count case, and plan
spend still $0, each as a deterministic eval.

## Why

The plan's $0 says nothing about how heavy a turn was. A dollar figure at
list price is a number the owner can feel and compare across turns, and
keeping it apart from spend means the all-time total stays real money.

## Second choice

Carry the cache split on the plan route's `llm` event, so the receipt reads
it straight from the events. That means changing `estate/loop/plan_route.py`,
which is protected, so the split is read from the episode instead. Putting
the list prices into `MODEL_PRICING` was also ruled out: `price_for()` would
then change the API route's real spend for these models.

## Files

`estate/ops/pricing.py`, `estate/ops/receipt.py`, `estate/ops/corpus.py`,
`estate/app.py`, `estate/ops/observability.py`, `estate/ops/workshop_stats.py`,
`estate/ops/static/js/{render,observe,views}.js`,
`estate/ops/static/views/workshop-stats.js`, `evals/deterministic/test_api_equivalent.py`.

## Limits

- Side calls on the plan route (gate, consolidation) come back from
  `plan_route` with only "in" and "out", so their cached input is priced as
  fresh input: the estimate errs high there.
- A turn with no cache split (an episode that could not be read) has all its
  input priced as fresh, again erring high.
- List prices change; the table is dated and is the one place to fix them.
