# 0270: A refused line costs little, and is not "voice off"

Date: 2026-12-17. Reapplied on 2026-12-18 on top of decision 0276.

On the owner's call of 17 December, voice_guard (decision 0152) rightly
refused two lines, but each refusal took about 12 s, because Qwen3-TTS
babbled on to its default max_new_tokens before the guard could look. Two
attempts ran past PH_SPEAK_WAIT_MS (20 s), the line was shown as text and
the phone said "Voice is off", which it was not.

Spec: `mlx_speech_request` sends `max_tokens`, so a babbling line stops where
the guard would refuse it anyway; `speak_reply`'s 503 for a refusal carries
`refused: true`; the "call timing" lines reach the dashboard's stderr, which
the Studio keeps in `~/.estate/logs/supervisor.err.log`.

Files: `estate/gateway/voice_guard.py`, `estate/gateway/voice.py`,
`estate/ops/dashboard.py`, `estate/ops/phone.py`,
`evals/deterministic/test_voice_refusal_cost.py`.

Done means: max_tokens follows the text length and matches the guard's
limit; the refusal's 503 carries the flag and a server that is down does
not; a timing line is written at INFO to a stderr handler.

## How it fits with 0276

PR 228 first carried a phone half: a `PHC.refused` flag and its own hint,
`PH_REFUSED`. Decision 0276 (PR 235) merged first and already does that job
for every slow or failed line: `voiceOff` is "off" only on a 409, any other
failure is "down", the hint is `PH_VOICE_SLOW` ("That line is shown as text.
The voice is tried again on the next one."), the next line is asked for, and
`PH_VERDICT_HOLD_MS` covers a slow verdict. A refused line is one such
failure, so the phone half is dropped and phone.js is unchanged here. What
0270 adds is server side: the refusal now comes back in about a second rather
than twelve, so it falls inside PH_SPEAK_WAIT_MS, and the `refused` flag is
there for any caller that wants to tell a bad line from a dead server. The
phone does not read it today; one hint for both is enough.

## Chosen

- `voice_guard.limit_seconds(text)` is the one formula; `too_long` and the
  new `voice_guard.max_tokens(text)` both read it. max_tokens is
  `ceil(TOKENS_PER_SECOND * limit) + TOKEN_MARGIN`, with 12 tokens a second
  (Qwen3-TTS-12Hz) and a margin of 12 tokens, so a capped line still runs
  just past the limit and is refused as too_long, not played cut short.
- The phone's handling is 0276's, unchanged.
- The timing lines go to a child logger, `estate.ops.phone.timing`, with its
  own stderr handler at INFO. Nothing in the Estate configures logging, so
  Python's last-resort handler drops everything under WARNING.

## Why

The cap and the guard share their constants, so they cannot drift. A flag on
the existing 503 keeps the status the other callers already handle. A child
logger makes only the timing lines louder; the rest of the phone's INFO
lines stay as they were. Two hints for a failed line would say the same
thing twice.

## Second choice

Log the timing lines at WARNING. One word to change, but a timing line is
not a warning, and anyone grepping the log for trouble would trip on every
spoken line.
