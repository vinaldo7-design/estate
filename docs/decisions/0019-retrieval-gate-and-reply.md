# 0019: the retrieval gate and the reply

**Status:** accepted, built on `alfred/scoreboard` (2026-12-08).

## Spec

Two components get the upgrades the research points at (Adaptive-RAG: gate by
how much a message needs; Self-RAG and agentic search: let the model look when
the gate did not; Chain-of-Verification: check claims against evidence; Pipecat:
commit only what was delivered).

Retrieval gate (`estate/memory/retrieval_gate.py`, `estate/memory/__init__.py`):

1. Rules first. Greetings, slash commands, thanks and short follow-ups skip the
   gate's model call. The `gate` event says `by: "rule"`; the Gate audit counts it.
2. Cache. The same normalised message within an hour reuses the last decision
   (`by: "cache"`). A fail-open decision is never cached.
3. Accuracy set. `retrieval_gate.LABELLED`, 40 or more messages labelled retrieve
   or skip. A deterministic eval holds the rule path to it (the rule never skips
   a retrieve message); a judge eval measures the model path on the rest and
   saves its number to `<home>/self/gate_accuracy.json`. The Gate audit page shows
   both.
4. `search_memory`, a read tool over facts and episodes, so a wrong skip can be
   recovered by the model.
5. Time words ("yesterday", "last week", "in November") become a date window
   on the episode search, in the gate's retrieval and in `search_memory`.

Reply (`estate/app.py`, `estate/runtime/style.py`, `estate/runtime/approvals.py`):

6. A reply that says it sent, booked, saved or deleted something, with no
   matching write that ran (or one that was only queued), gets a plain
   correction line.
7. Voice and phone replies are shaped short and plain; history and the
   dashboard keep the full Markdown. (Since 0237, only a spoken reply is cut;
   a typed phone reply is plain and whole.)
8. A sources line under a dashboard reply names the memory facts the prompt held.
9. A stopped, streamed turn keeps in history what was delivered, not what was
   generated.

Done means: each item has a deterministic eval, the full `make eval` passes,
and every number below has a before and an after.

## Chosen

- Rules only ever skip; they never say retrieve. A rule mistake can only cost a
  memory the model can still fetch with `search_memory`, and the eval forbids
  the rule from touching any labelled retrieve message.
- The cache lives on the `Memory` object, not in a module global, so it lasts
  as long as the running Alfred and one test's decisions never leak into another.
- The date window applies to episodes only. Facts carry no event date.
- The claim check is a word match against the turn's tool calls, not a second
  model call (Chain-of-Verification proper). It is free, deterministic and
  explainable; a judge check can come later on top.

## Why

Adaptive-RAG's point is that the cheapest correct decision wins: half the
labelled set is courtesy that never needed a model to judge it. The cache
removes the repeat cost without changing any answer. `search_memory` turns the
gate's one irreversible failure (a wrong skip) into one the model can fix. The
reply checks follow the same rule as the em-dash pass: the prompt asks, the
harness makes sure.

## Second choice

A cheaper gate model or embedding classifier instead of rules: still one call
or one embedding per message, and harder to explain on the audit page.

## Before and after

Measured with a throwaway probe on the code before and after each change.

| Item | Before | After |
|---|---|---|
| 1. Rules | 50 of 50 labelled messages cost a gate model call | 29 of 50; the rule decides 21, all 21 right, and skips none of the 22 retrieve messages |
| 2. Cache | the same question twice: 2 gate calls | 1 call; the second is `by: "cache"` |
| 3. Accuracy set | 12 judge cases, no rule path, no accuracy on the page | 50 labelled (22 retrieve, 28 skip); rule accuracy 21/21 live on the Gate audit page; model path saved by the judge eval |
| 4. Recovery | manage_memory searched facts only; no read tool over episodes | `search_memory` reads facts and episodes, with time words; a read, never queued |
| 5. Time words | "what did I do last week": 1 result, from 2026-09-14, and the one in-window episode missed | 1 result, the 2026-12-02 episode, none outside the window |
| 6. Claims | 0 of 6 unbacked claims in the fixture flagged | 6 of 6, and 0 of 8 backed or negated replies flagged |
| 7. Channels | a 2,521-character Markdown reply went to voice and phone whole | voice 589, phone 1,189 characters, plain, ending with a pointer to the dashboard |
| 8. Sources | no line naming the facts the prompt held | `meta.sources` and a "From memory" line under the reply |
| 9. Delivered | a stopped plan-route turn stored the longer generated text | it stores what the person saw, then the stop note |
| Suite | 2,366 passed | 2,428 passed, 0 failing |

## Review

The reviewer found, and the last commit fixes, each with an eval case:
passive claims about someone else's doing ("was sent to you by Sarah") drew a
false correction; "I saved you some time" did too; a tool output quoting the
word "failed" read as a failure; "since March" gave a one-month window instead
of March to today; and a message with a non-ASCII name or emoji could pass the
courtesy rule.

Why this over the alternative, in one line each: rules beat a cheaper
classifier because they cost nothing and the audit can name them; a per-Memory
cache beats a global one because tests and sessions cannot leak into each
other; a word-match claim check beats a verification model call because it is
free and its line says exactly which tool was missing.

## Left open

- The rule vocabulary is English only.
- The date window filters episodes in the local store only; Notion episodes
  and facts are not filtered.
- Channel shaping covers `voice` and `phone`. Discord and WhatsApp keep the
  full reply.

## Changed by 0237 (2026-12-13)

Phone text is no longer shortened. The owner found his typed replies cut at
1,200 characters even after he told Alfred never to shorten one: the cut ran
after the model, so no rule could stop it. A typed phone reply is now plain and
whole; only a spoken reply (voice, or a call on the phone) is cut, at 600.
Message cards show the whole body. See decision 0237.
- The claim check reads the reply's words; a claim phrased another way
  ("Done, it's in your diary") passes unchecked.
