# 0125: On the Claude plan the retrieval gate asks no model

Date: 2026-12-11. Written by Claude Code, not Fox. Cut 6 of the context audit; Mr Nair asked on 2026-12-11 for more fixes that make the Estate faster and leaner.

## Frame

Before a typed turn starts, a small model decides whether the message needs memory. On the plan every model call starts a Claude Code subprocess, so that decision takes 2.0 to 2.3 seconds (5 seconds cold), measured four times on 2026-12-11, and reads 820 tokens. Calls dropped it on 2026-12-09 (decision 0065). Typed turns still paid it. A phone call also started a gate call while he spoke and then never used it: the traces hold 191 gate calls for 116 decisions.

## Chosen

- **On the plan no model is asked** (`Memory.local_gate`). A rule still skips a greeting, thanks or a slash command. Any other message is searched on his own words: the fact search and the episode search, with the date window a time phrase gives. Only what matches goes in.
- **Nothing is started early.** `start_gate` does nothing in this mode, so the unused calls stop.
- **`ALFRED_GATE=model` brings the model's decision back** on the plan, and `ALFRED_GATE=local` uses the local one on the API route. With neither set, the API route keeps the model gate: there it is one fast call.
- The trace's `gate` event says `by: local`, so the Gate audit page still shows every decision.

## Measured

Replayed on the 116 messages the model gate decided between 8 and 11 December, against a copy of his memory:

| The model said | Messages | The local search found something |
|---|---|---|
| retrieve | 72 | 70 |
| skip | 44 | 43, a median of 1,044 characters (about 260 tokens) |

So nothing he needed is lost in 70 of 72, and on the 44 the model would have skipped about 260 tokens of loosely related memory now go in. Against that, every typed turn starts two seconds sooner and saves the 820-token call.

## Why

The gate was built to save a search and to keep unrelated memory out. On the plan the search takes milliseconds and the gate takes two seconds, and the gate reads more tokens than the memory it keeps out.

## Second choice

Facts always, episodes only when he names a time. It puts less in on the skip turns (about 80 tokens) but finds nothing on 12 of the 72 messages that needed memory. Losing memory he asked about is worse than 260 spare tokens.

## Not done

- The model's rewritten query is gone ("Mum mother family schedule" for "when am I seeing Mum"). The two misses in 72 are that. `search_memory` is one of the five tools that stay loaded, so he can still look.
- Unrelated memory on about a third of turns may colour an answer. The Gate audit page shows what went in; if it does harm, `ALFRED_GATE=model` is the way back.
- The judge evals for retrieval were not run.
