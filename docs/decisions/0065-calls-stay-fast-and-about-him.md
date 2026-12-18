# 0065: Calls stay fast and about him

**Date:** 2026-12-09

The owner's calls on 2026-12-09 were slow (5 to 15 seconds before a word),
stuttered between sentences, and answered "what do you know about me" from
coding notes. The traces showed three causes. Each has a fix here.

## Causes and fixes

1. **Workshop turns filled the chat window.** The dashboard has one session,
   so a workshop turn (a coding brief and its report, often 10,000
   characters) joined the same window as his calls. Every call turn after it
   sent 33,000 to 45,000 tokens, against about 8,000 without them, and the
   model talked about his code. Now `Session.add_exchange` logs a workshop
   turn to `chat_log` but never puts it in the window, and
   `Memory.session_history(skip=...)` leaves those rows out when a session is
   reloaded. `WINDOW_SKIPS` in `estate/runtime/session.py` names the doors.
   He can still ask what was built: `own_work` reads it.
2. **The memory gate's model call cost about 2 seconds.** On the plan route
   each gate decision starts a Claude Code process. On a call turn there is
   now no gate: `Memory.quick_retrieve` runs the local fact search on his own
   words and puts its few hits in (`retrieval_top_k`). Typed turns keep the
   gate. An early gate a call started (decision 0048) is left to finish; the
   next turn's gate reports its call.
3. **Gaps between spoken sentences.** The phone asked the Mac for a
   sentence's voice only after the one before had finished playing, and the
   clone takes 0.4 to 1.5 seconds a sentence. `phAhead` now asks for the next
   line while the current one plays.

## Not in the code

The memory itself: 96 of the 103 facts were imported coding tasks
(decision 0045's importer took task details for facts). They were closed with
`forget` (history kept, nothing deleted), his work and study were added, and
an "About him" section now leads `~/.alfred/SOUL.md`, which is in every
prompt. That is runtime data, so it is recorded here and not in a commit.

## Chosen

Keep workshop turns out of the chat window, drop the gate on call turns only,
and fetch the next spoken line ahead. Three small changes, each pinned by an
eval, and none in `estate/loop/agent.py`.

## Why

Each answers a cause the traces measured, without changing typed turns: the
gate still guards a typed turn, where two seconds matter less and a skipped
retrieval keeps the prompt clean.

## Second choice

A separate session for the workshop. Cleaner, but the dashboard, the phone and
the approvals all assume one session; it is a bigger change for the same
result on calls.

## Evals

`evals/deterministic/test_call_memory.py`.
