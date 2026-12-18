# 0016: The model call and routing

Date: 2026-12-08. Component upgrades, turn 5 of 11.

## Chosen

Six changes to how a turn picks and calls its model, each with a deterministic
eval, none touching `estate/loop/agent.py` or `estate/loop/plan_route.py`
(both protected, read only):

1. **Retry and fall back** (`estate/runtime/model_retry.py`, wired in
   `estate/app.py`): on the API route, an overloaded or rate-limited answer is
   retried twice with backoff, then that one call goes to the next size down
   in the routing table. Each retry and the fallback are trace events and the
   receipt's new `retry` key. Never on a workshop turn, never on the plan route.
2. **Effort by size** (`model_router.EFFORT`): quick, standard and deep map to
   a thinking budget and an output budget, passed to Claude Code's subprocess
   on the plan route as `MAX_THINKING_TOKENS` and
   `CLAUDE_CODE_MAX_OUTPUT_TOKENS` through the query's options. Only when the
   pick answers the turn (routing on); shadow mode shows what it would use.
   The routing receipt carries `effort`.
3. **Sticky within a turn**: the router is asked once per turn and every step
   of the turn runs on that model. An eval pins both.
4. **Escalate on signal**: the next turn goes one size up when the last turn
   hit the loop guard, had two tool errors, hit its step limit, got a thumbs
   down, or the new message says the last answer was wrong. The ledger row
   keeps the signal. Shadow mode only records.
5. **Reasons and replay**: each ledger row also keeps the model the owner had
   set (`own`) and the sizer's size before escalation or stickiness
   (`alone`). `make route-replay N=20` lists the last N rows with the model
   that answered and the other choice. It reads a file and calls no model.
6. **Hard turn budget** (`estate/runtime/budget.py`): a non-workshop turn
   stops at a token or time budget and replies with what it has, what ran and
   what is left. The step budget is the existing `max_iterations`, whose
   limit reply already answers rather than fails.

Done means: each slice's eval fails on the old code and passes on the new,
the full `make eval` passes, and lint is clean.

## Why

- Retry wraps the client, not the loop: the loop is protected, and a wrapper
  innermost (inside the recorder, the training record and the stop guard)
  sees each logical call once and passes its arguments through unchanged.
- Effort goes in through the query's options, not `os.environ`: two gateways
  can run plan turns at once, and a process-wide variable would leak one
  turn's budget into the other.
- Escalation stays on the existing one-size-up, never-twice rule; only the
  signals widen. Escalate-on-signal costs nothing on a turn that goes well,
  where routing every message up front pays on every turn, and it moves
  between turns, never within one, so the prompt cache holds for the turn.
- The budget raises a BaseException from the observer, as the Stop button
  does, so it passes through the loop's own error handling without editing
  the loop.

## Second choice

- Retrying on the plan route as well. Rejected: the plan route's unit is a
  whole Claude Code turn, and running it again would run its tools, writes
  included, a second time. Claude Code retries its own API calls inside.
- Setting the effort variables in `os.environ` around the plan turn. Simpler,
  but not safe with two gateways' turns at once.
- A replay that re-runs each routed message through both models. Rejected:
  it costs two model calls per row and needs the messages, which the ledger
  deliberately does not keep. The listing reads what was recorded.

## Before and after

| Slice | Measure | Before | After |
|---|---|---|---|
| 1 retry | overloaded calls recovered in the eval's three cases (2 overloads then an answer; 3 on Opus; a whole turn) | 0 of 3: the first overload failed the turn | 3 of 3: 2 by retry, 1 by one call on Sonnet |
| 2 effort | sizes that change a plan turn's thinking or output budget | 0 of 3 | 3 of 3 (quick 0/4,096, standard 4,000/16,000, deep 16,000/32,000 tokens) |
| 3 sticky | router calls per turn; models per turn (3 loop calls) | 1; 1 (already true, unpinned) | 1; 1, pinned by `test_sticky_turn.py` |
| 4 signals | signals that escalate the next turn | 3 (retry words, step limit, 2 tool errors) | 5 (+ loop guard, + thumbs down), and 5 more "it is wrong" phrases |
| 5 replay | ledger fields that name the other choice; commands that list it | 0 of 2 (the pick only, in shadow); 0 | 2 of 2 (`own`, `alone`); `make route-replay` |
| 6 budget | budgets that end a turn with a reply; model calls after a 1,500-token budget is spent (eval turn) | 1 (steps); 1 more call, no limit on tokens or time | 3 (steps, 600,000 tokens, 600 seconds); 0 more calls, and the reply lists what ran |

## Gaps left

- The effort variables are not tried against a real Claude Code: this
  machine's tests stand the SDK in. If Claude Code ignores
  `MAX_THINKING_TOKENS` or `CLAUDE_CODE_MAX_OUTPUT_TOKENS`, the receipt still
  says applied.
- A fallback call's `llm` event names the turn's model, since the loop writes
  it; the `fallback` event beside it names the smaller one.
- On the API the budget is checked at events, so one model call or tool
  that hangs is not cut short; the plan route polls the time budget.
- So a fallback call's tokens are priced at the turn's model in the receipt
  and the usage ledger (an overestimate, never an underestimate).
- On the plan route the budget is polled every 0.25 s, so one more tool can
  run after a token trip before the query is cancelled. Writes still wait
  in the approval queue.
- The ledger's older `retries` field means "the message asked to try
  again"; the receipt's new `retry` key means overloaded calls retried.
- The effort `level` (low, medium, high) is a label in the receipt; what
  reaches Claude Code is the two token budgets.
- A quick turn's 4,096-token output cap could cut a long reply that the
  sizer misjudged as quick.

Review (the reviewer subagent) found no blocker. Fixed with evals: the token
budget added up a resent prompt on every step, so a 30-step turn with a
30,000-token prompt would have stopped at 600,000 for no reason; input now
counts once at its largest. The retry backoff now ends at once on Stop.

- `ALFRED_TURN_TOKENS` and `ALFRED_TURN_SECONDS` are read in
  `estate/runtime/budget.py`; `.env.example` is the owner's to update.
