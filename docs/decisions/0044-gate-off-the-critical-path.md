# 0044: The retrieval gate, off the critical path where it safely can be

**Date:** 2026-12-09

## Why

The 2026-12-08 audit scored speed 7/10. It found that the retrieval gate
(`estate/memory/retrieval_gate.py`) adds a small-model call before the main
step of most turns. Decision 0019 already skips the gate's call by rule for
courtesy messages, and by cache for a repeated message, and it warns that
widening the skip rules risks skipping memory a question needs. So this
record does not skip more. It asks where the gate's call waits on nothing it
needs, and starts it there.

Task, as one paragraph of spec: measure where the gate sits on a turn's
critical path. Wherever other work runs before the prompt is built and does
not depend on the gate, start the gate's call when that work starts, so the
two overlap. The prompt still waits for the gate's decision, so memory the
turn needs still reaches the model. The gate's decision, its query, its
events and their order must stay exactly as before. Files:
`estate/memory/__init__.py` (start the call early, collect it later) and
`estate/app.py` (start it before the research read-first). Done means a
deterministic eval with a fake slow gate shows the read-first no longer waits
for the gate, and the prompt still waits for it, and `make eval` passes.

## Measured: what runs before the gate

From the code path (`Alfred.respond`, `_run_full_turn`, `Session.build_system`)
and the one turn fixture with real timings
(`evals/fixtures/turns/2026-10-02-leadsforge-free-preview.jsonl`):

| Turn | Work before the gate | Can it overlap the gate? |
|---|---|---|
| Everyday turn (graph off, not research) | model routing (rules and one ledger read), the soul file, skill matching: all local, a few milliseconds | No. Nothing to overlap with. |
| Triage graph on (`ALFRED_GRAPH_WORKFLOWS=1`) | the triage call: 595 ms in the fixture, then the gate's call: 650 ms | Not safely. A quick turn would then pay for a gate call it never uses, and `test_triage_workflow` pins that quick turns never touch memory retrieval. |
| Research turn with Shared Memory | two `memory.search` calls to Shared Memory, over the network | Yes. The gate needs only the message. |

Other turn fixtures carry hand-written timestamps, spaced 1.5 s apart, so they
were not used as measurements.

## Chosen

- `Memory.start_gate(message)` runs the gate's decision on a thread. The
  model call is kept, not reported. `gated_retrieve` collects it: it waits for
  the thread, then reports the call (the `llm` event and the manifest's side
  call) on the turn's own thread, in the same place it always appeared, then
  goes on exactly as before. A different message, or no early start, means the
  gate decides inline as before.
- `_run_full_turn` starts the gate early only on a research turn with Shared
  Memory connected, just before the read-first searches. If the searches
  raise, `Memory.finish_gate` collects the gate there, so its call is counted
  on its own turn and nothing is left for the next turn to report.
- A gate that raises on its thread raises again on the turn's thread, once,
  as it would inline. It is never decided a second time.
- Every other turn is unchanged.

## Why

The read-first searches and the gate's call do not depend on each other, so
running them together cannot change either result. The prompt still waits
for the gate, so a turn that needs memory still gets it. Reporting the call
after it finishes, on the turn's thread, keeps the trace, the receipt and the
manifest in the order they had, and no observer is called from two threads.

The two other ideas the task named are not safe:

- Reusing a recent gate decision for a follow-up in the same conversation.
  The labelled set already holds follow-ups that need new memory ("ok, and
  Priya?", "Thanks, and what was Alex's new address?"). Reusing a skip would
  miss that memory, and reusing a retrieve would search for the last
  subject. That is the risk decision 0019 warns about.
- Starting the main model call without memory and restarting it if the gate
  says retrieve. That needs `estate/loop/agent.py` or
  `estate/loop/plan_route.py`, which are protected. A streamed reply would
  also show text before the memory decision was made, and every retrieve turn
  would pay for two main calls.

On an everyday turn, then, the gate's call stays on the critical path. No
safe overlap exists there without changing the loop.

## Second choice

Start the gate at the top of every turn, before the triage graph. It saves
the triage call's time (595 ms in the fixture) on graph turns. But it adds a
gate call to every quick turn, breaks the rule that quick turns never touch
retrieval, and makes the order of the scripted model's answers in the evals
depend on thread timing.

## Before and after

Measured by `test_gate_early.py::test_a_slow_gate_and_slow_searches_now_overlap`,
with a fake gate that takes 0.5 s and two fake Shared Memory searches that
take 0.3 s each, on the same research turn, without and with the early start
(2026-12-09, this Mac).

| Turn | Before | After |
|---|---|---|
| Research turn, gate 0.5 s, searches 2 x 0.3 s | 1.15 s | 0.62 s: the gate's 0.5 s hides behind the searches |
| Research turn, memory the gate retrieves | in the prompt | still in the prompt |
| Everyday turn | gate call inline, on the critical path | unchanged |
| Gate events on a research turn | tool, tool, llm (gate), gate | the same, in the same order |
| Suite | 2,887 passed | 2,896 passed, 0 failing |

## Review

The reviewer subagent found no thread-safety problem: the gate thread touches
only the client and the gate cache, and the turn's thread joins it before it
reads the cache. It did find three problems, all fixed with an eval case. An
early gate a failed turn never collected would have been reported on the
next turn. A gate that raised on its thread would have been called a second
time inline. The timing margin was tight. It is now 0.2 s, against an
expected gap of 0.5 s.

## Left open

- On an everyday turn the gate still costs its full call. Taking it off that
  path needs a change to the loop, which is protected.
- The timing test compares two runs on one machine. On a heavily loaded one
  it could still fail. The overlap itself is proven without timing, by
  `test_the_research_searches_run_while_the_gate_decides`.
