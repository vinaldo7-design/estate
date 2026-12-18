# 0040: A phone call opens with a varied greeting, played at the phone's volume

**Date:** 2026-12-08

## Why

Vinay asked for two things about the start of a call from his phone. Every
call opened with the same "I'm listening, sir.", and that one line was much
louder than the rest of the call and did not follow the volume buttons.

The loudness had one cause. Decision 0033 releases the mic before each reply,
so iOS plays Alfred as media at the phone's own volume. The greeting was the
one exception (0033, point 2): it played with the mic still open, through the
voice-processing call path, which ignores the media volume.

## Chosen

1. **The greeting is released like any reply.** `phDrain` calls `phRelease()`
   for every drain, the first one included; `PHC.greeting` is gone. The mic
   reopens after the line through `phFloorBack`, the same way it does after
   every reply, so the cost is one more `getUserMedia` per call, outside the
   tap, which replies already rely on.
2. **The words are picked on the Mac.** `estate/gateway/call.py` holds
   `GREETINGS`, four lines for each part of the day (morning, afternoon,
   evening, night) and three any-time ones. `greeting(hour, last)` picks one
   for the phone's own hour, never the line the phone heard last.
3. **The phone asks for it.** `phGreeting()` posts `{hour, last}` to
   `/phone/api/call/greeting`, behind the phone's key like the other call
   routes (decision 0028), keeps the answer in `localStorage` as the next
   `last`, and falls back to "At your service, sir." if the Mac does not
   answer within `PH_GREETING_MS` (1.5 s).

No line says "I'm listening": the core's state already shows it.

## Second choice

- **A model-written greeting.** One more model call at the start of every
  call costs 2 to 5 s on the plan route before he says a word.
- **Lowering the greeting's gain.** It would still ignore the volume buttons.

## Evals

`evals/deterministic/test_call_mode.py` pins the part of day, no repeats, a
line for a missing hour, and the lines' length and wording.
`evals/deterministic/test_phone.py` pins the route, the fallback and the
release of the mic for the greeting.
