# 0046: Faster calls: Sonnet by default, speech as the reply streams, a shorter end-of-speech wait

**Date:** 2026-12-09

## Why

The owner compares a call with Alfred to Claude's voice mode. From the traces of
real call turns since the 2026-12-08 restart: the memory gate takes about 2.1 s,
then the main model 1.5 to 3.5 s more before the reply is done, so a short
spoken answer lands 4 to 8 s after he stops talking, with speech-to-text before
and text-to-speech after. Every call turn ran on Opus, because routing is in
shadow mode by default and so never answers a turn.

Spec: three changes, each pinned by a deterministic eval, with no provider moved
to the API and `estate/loop/agent.py` untouched.

1. A call turn (`spoken=True`: the dashboard call, the phone call and
   `make voice`, all on channel `voice`) is answered by the call model,
   `ALFRED_CALL_MODEL`, default `claude-sonnet-5-5` (the router's standard
   tier). The router's own rules still step it up: a message the sizer calls
   deep, or one size up after a retry or a hard signal, is answered by Opus.
   This applies in shadow mode too, since that is the default. A model chosen
   by hand still wins, and `ALFRED_ROUTING=off` still turns routing off.
2. The first sentence of the reply goes to text-to-speech as soon as it has
   streamed, on both the dashboard call (`call.js`) and the phone call
   (`phone.js`).
3. Each delay on the call path is listed below, and the ones that can be
   shortened safely are.

Files: `estate/runtime/model_router.py`, `estate/app.py`,
`estate/ops/dashboard.py`, `estate/ops/static/js/call.js`,
`estate/ops/static/phone/phone.js`, `.env.example`, `docs/status.md`.
Done means the new evals pass and `make eval` is green.

## The delays on the call path

| Where | Delay | Value before | Value after |
|---|---|---|---|
| `call.js` `CALL_END_MS` | quiet that ends your sentence (dashboard) | 700 ms | 700 ms |
| `phone.js` `PH_END_MS` | quiet that ends your sentence (phone) | 900 ms | 700 ms |
| `CALL_MIN_MS`, `PH_MIN_MS` | shortest sound that counts as speech | 350 ms | 350 ms (a filter, not a wait) |
| `CALL_CHUNK`, `PH_CHUNK` | level-check step, so the end is seen up to one step late | 4096 samples, about 90 ms | unchanged |
| Whisper model | `ALFRED_WHISPER_MODEL` | `base`, int8 | unchanged |
| Whisper decoding | `whisper_hints` | one beam, English, name prompt | plus `without_timestamps` (fewer tokens to decode; not timed) |
| Whisper cold load | first utterance after a restart loads the model | load time on that utterance | loaded in the background when a phone call fetches its greeting |
| Memory gate | one small-model call | about 2.1 s | unchanged here (decision 0044 covers what was safe) |
| Main model | Opus, thinking budget of its size | 1.5 to 3.5 s | Sonnet with no thinking for a call turn that is not deep |
| `call.js` speech out | spoke the reply on `turn_end`, after the stream closed (after consolidation) | whole reply, then the wait for `done` | each sentence as it streams; the last on the loop's `end_turn` |
| `phone.js` speech out | spoke the reply on the loop's `end_turn` | whole reply | each sentence as it streams |
| `PH_TAIL_MS` | the mic stays closed after his last line, for the echo | 700 ms | unchanged: it comes after he speaks, not before he answers |
| `PH_GREETING_MS` | the longest the phone waits for its greeting | 1500 ms | unchanged: once per call, not per turn |
| `make voice` (terminal) | speaks `result.reply` after the whole turn | whole reply | unchanged, see below |

## Chosen

- **The call tier in the router.** `decide(..., call=True)` sizes the message
  with the same rules and the same escalation. A deep size picks
  `TABLE["deep"]`; any other size picks `call_model()`, which is
  `ALFRED_CALL_MODEL` or `TABLE["standard"]`. `applies()` is true for a call
  decision in shadow or on mode, unless a model was chosen by hand. A call
  is never sticky: holding a bigger model for the prompt cache would undo the
  point. The ledger row and the receipt carry `call: true`.
- **No thinking on a quick spoken answer.** A call turn that is not deep gets
  the quick size's effort (no thinking budget, 4096 output tokens). A deep
  call keeps the deep budget.
- **Speech as it streams.** Both pages cut the streamed text at each finished
  sentence (`.`, `!` or `?` then a space, or a line break; `29.6` is not a
  cut) with one small function, `callSpeechCut` and `phSpeechCut`, the same
  body in each file because the phone page does not load the dashboard's
  scripts. Each finished piece is queued for speech at once; the rest waits
  for more text, a tool step or the loop's `end_turn`. Speech already
  fetches the next sentence while one plays. Talking over him (dashboard) or
  a tap (phone) stops the rest of that turn's stream being spoken.
- **700 ms on the phone**, the same as the dashboard has used.
- **Whisper warmed when a phone call starts**, so the first utterance does
  not pay the model's load. The dashboard call has no such request yet, so
  its first utterance after a restart still pays it; adding one is a new
  fetch call site, left for a later change.
- **A talk-over or a tap hushes the rest of the turn**, on the end-of-turn
  paths too, except that an error is still said on the dashboard.

## Why

The router already knows when a task is big, so a call reuses its sizes and
escalation instead of growing a new switch. Sonnet is the tier the router
already picks for an everyday ask. Speaking as the text streams moves the
first word from the end of the reply to its first sentence, which on a
multi-sentence answer is most of the main model's 1.5 to 3.5 s.

## Second choice

- **Haiku for quick call turns.** Faster again, but the brief names Sonnet,
  and a call question is often an everyday ask, not a greeting.
  `ALFRED_CALL_MODEL=claude-haiku-5-5` is one line if he wants to try it.
- **500 ms end-of-speech.** Closer to voice mode, but a normal pause mid
  thought would then split one question into two turns, and the second would
  be answered with "Noted. I'll come to that next."
- **Streaming speech in `make voice`.** `Mouth.speak` blocks, so speaking while
  the turn streams needs a speaking thread. It is the terminal gateway, not
  the dashboard or phone call, so it is left for a separate change.
- **A smaller level-check step (2048 samples).** It would see the end of
  speech about 45 ms sooner on average, for twice the audio callbacks. Not
  worth it next to the 700 ms wait.

## Not measured

The before numbers are from the owner's real traces. The after numbers are not
timed: the workshop cannot place a real call. The evals show which model a
call turn picks and that the first sentence is queued for speech before the
reply has finished streaming; the seconds saved on a real call are the next
thing to read from the traces.
