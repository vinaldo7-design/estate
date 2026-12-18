# 0031: The phone call speaks on the loop's end_turn, not on "done"

**Date:** 2026-12-08

## Chosen

On a phone call the owner heard nothing for about a minute and hung up. Turn
`t_d42c8d8292dbd348` (07:21Z, channel phone): `get_weather` ran, and the loop's
last `llm` event (iteration 2, `stop_reason` `end_turn`) arrived at 07:21:40.991.
The stream's `done` came at 07:22:38, after a 57-second memory consolidation
call. `phCallSend` spoke the reply only on `done`.

1. **Speak on end_turn.** In `phCallSend`, an event with kind `llm`,
   `stop_reason` `end_turn` and an `iteration` field (the main loop; the gate
   and consolidation calls carry none) makes the text gathered since the last
   tool the reply. It is spoken at once, `PHC.replied` is set, the rail stops
   running, and `phCoreState` leaves Thinking for Listening while the stream
   stays open in the background.
2. **No second reply on done.** If the reply was spoken, `done` speaks only an
   error. With no end_turn text, `done` speaks the reply as before.
3. **A sentence at a time, without markdown.** `phSpeakReply` runs the text
   through `phPlain` (links, headings, list markers, bold and code marks go; a
   line with no closing mark gets a full stop) and `phSentences` (as
   `callSentences` in `call.js`, but a full stop inside a number does not end
   a sentence), then queues each sentence, so the first plays sooner.
4. **Queueing is unchanged.** `PH.busy` stays true until `done`, so a new
   utterance while consolidation runs is queued with "Noted. I'll come to that
   next." and sent after `done`.

Files: `estate/ops/static/phone/phone.js`, `evals/deterministic/test_phone.py`,
this record. The loop, `dashboard.py`, `call.js` and `estate/tools` are not
touched.

Done means: evals pin the end_turn branch, that `done` does not speak twice,
and (by running `phPlain`'s replace chain in Python) that markdown is stripped;
`make eval-changed` passes.

## Why

The answer exists a minute before the turn ends. Consolidation is bookkeeping
the owner should never wait on; the call only needs the words.

## Second choice

**Emit `done` before consolidation on the server.** Cleaner for every channel,
but it means changing `dashboard.py` and the loop's ordering, which other
threads are editing, and it was out of scope.

## Known limits

- Not run on a real iPhone: the machine has no browser or `node`, so the
  JavaScript was not executed. The replace chains were run in Python only.
- A follow-up utterance still waits for `done` (the consolidation minute)
  before it is sent; only the first reply is faster.
- A reply whose final call ends without `end_turn` (for example `max_tokens`)
  is still spoken on `done`. So is one whose text deltas arrive after the
  end_turn event: the branch sees no text and leaves the reply to `done`.
- An error on `done` (the stream dropping during consolidation) is still
  spoken after a good reply, as asked; it may sound worse than it is.
- `phPlain` does not clean code fences or tables; they are rare in a spoken
  reply.
