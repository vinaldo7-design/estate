# 0049: The phone call hears as he talks, and the trace keeps each end-of-turn score

**Date:** 2026-12-09

The phone call (`estate/ops/static/phone/phone.js`) is brought up to the
dashboard call of decision 0048. Before this, it gathered a whole sentence,
waited for `PH_END_MS` (700 ms) of quiet and sent the sentence to
`/phone/api/voice` in one go.

Now:

1. **Pieces while he talks.** Once the level check hears him, the page sends a
   piece of audio every 320 ms (`PH_PIECE_MS`), and one at once when the quiet
   first reaches 200 ms (`PH_ASK_MS`) or 2 s (`PH_CAP_MS`): `phSendNow`, the
   same rule as `hearing.send_now` and `call.js`'s `callSendNow`. Pieces go to
   a new route, `POST /phone/api/voice/stream`, behind the phone's key, which
   is the dashboard's own `voice_stream`: one `Hearing` per utterance, the
   running Parakeet transcript (`ParakeetStream`, which re-reads the utterance
   on each piece, about 24 ms a piece on the owner's Mac), and Smart Turn.
   The first piece carries the chunks kept from before the level check fired,
   so the first syllable reaches Parakeet.
2. **Smart Turn ends the turn.** The server answers each piece with "listen",
   "hold" or "end". `PH_END_MS` is gone. If the server never answers "end",
   the page ends the turn itself at 3 s of quiet (`PH_LOST_MS`, as
   `CALL_LOST_MS`) and sends the whole sentence to `/phone/api/voice`, as
   before.
3. **Barge-in starts a new utterance (Handset, decision 0047).** While Alfred
   holds the floor no chunk is gathered for Parakeet; chunks only go to
   `phBargeChunk`. A barge-in bumps the utterance number, so it gets a fresh
   `Hearing` on the server, and gathers only the chunks that were over the
   barge-in bar in a row: a chunk at or under the bar is his echo, and is
   dropped. Before this change the one chunk before the run was kept too.
   Only a barge-in (`PHC.barged`) passes his floor: half a sentence that was
   still running when he began to speak is dropped, as Speaker drops it,
   so his echo can never continue it. (Before, any `PHC.heard` passed, which
   the reviewer found would feed his reply to Parakeet after a turn ended
   while the owner was still talking.)
   Any reset of the listening state (Speaker's held floor, mute, a mode
   switch, a reopened mic, hang-up) also starts a new utterance, so a late
   answer for the old one is ignored. The utterance number is never reset
   to 0 between calls, for the same reason.
   Parakeet and Smart Turn are warmed when the call fetches its greeting
   (`/phone/api/call/greeting` calls `warm_hearing`), so the first piece does
   not wait for a model load.
4. **Each end-of-turn decision goes in the trace.** Every piece on which
   Smart Turn was asked, and every end, writes one `end_of_turn` line to
   `<home>/traces/<day>.jsonl`: the door (`dashboard` or `phone`), the
   decision, the score, the silence in ms, what decided it (`model`, `cap`
   or `fixed wait`), the threshold, the word count, and on an end the ms from
   the first quiet to the final words. Holds are kept as well as ends: a
   hold scored just under 0.5 is the case the threshold is tuned on.

Files: `estate/gateway/hearing.py` (`turn_record`), `estate/ops/tracing.py`
(`append`), `estate/ops/dashboard.py` (the route and the trace line),
`estate/ops/phone.py` (`voice_stream`), `phone.js`, evals, docs.
`estate/loop/agent.py` is untouched.

Done means: deterministic evals pin the route, the trace record and the
page's code; the browser e2e tests run the page's own `phSendNow`,
`phChunk`, `phPiece` and barge-in against a stubbed server; `make eval` is
green.

## Chosen

- **The dashboard's `voice_stream`, reused whole, behind the phone key.** One
  new wrapper, `phone.voice_stream`, which passes `door="phone"` so the trace
  says which call it came from. No second copy of the Hearing bookkeeping.
- **Utterance ids, as `call.js` does:** `<call>-<n>`, `n` bumped at every turn
  over, barge-in and reset. The server keeps at most `HEARINGS_MAX` open, so an
  abandoned one is dropped, oldest first.
- **A trace line written straight to the day file** (`tracing.append`), not
  through an agent's `Tracer`: the pieces arrive before any turn exists, and
  building an agent for a trace line would cost more than the line.
- **The threshold stays at 0.5.** On the workshop's test, Smart Turn scored a
  synthetic half sentence (a tone cut mid-phrase, not speech) **0.80**, which
  is "finished". That says nothing reliable about real speech, but it is a
  warning that 0.5 may end turns early. Rather than guess a new number, each
  real decision is now recorded with its score and silence, so the owner can
  read the trace after a few calls and move `FINISHED_AT` with evidence.

## Why

The phone call was the slow one: 700 ms of fixed quiet, then a whole-clip
decode, on every sentence, against 200 ms and a 24 ms piece on the dashboard.
And the phone is where most calls happen. Barge-in has to stay clean, because
a Hearing fed Alfred's own echo would transcribe his words as the owner's
and could end the owner's turn on Alfred's voice.

## Second choice

- **A separate phone hearing module.** Rejected: two copies of the utterance
  bookkeeping would drift, as `call.js` and `phone.js` once did on the speech
  cut (decision 0046).
- **Recording only "end" decisions.** Simpler, but a threshold cannot be
  tuned from ends alone: the holds just under the bar are where a lower
  threshold would have ended sooner, and the ends just over it are where a
  higher one would have waited.
- **Keeping the chunk before a barge-in run.** It may hold the start of his
  first syllable, but it was under the bar, so it is mostly Alfred's echo.
  The 270 ms over the bar is enough for Parakeet to start on.

## Not checked

- No real phone, no real model: the page was run in headless Chromium with a
  stubbed `phApi`; the server with fake recognisers. `node` is missing in the
  workshop, so the node tests in `test_phone_handset.py` were updated but
  skipped; the same behaviour is checked in `evals/e2e/test_dashboard.py`.
- Whether a 320 ms POST over the tailnet keeps up on a mobile network. The
  pieces are chained, so a slow network delays the end decision but never
  reorders pieces; the 3 s fallback still ends the turn.
- A small race, the same as `call.js`'s: if the Mac says "end" while he is
  talking again and no chunk has been gathered since the last piece, the
  new sentence restarts on the next loud chunk and loses under 90 ms.
- `call.js` does not send the chunks kept from before its level check fired
  (`callPre`) to Parakeet, so the dashboard call may lose the first syllable.
  Noted, not changed here.
