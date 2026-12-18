# 0069: Calls listen to the end, and the interview asks only what is missing

Date: 2026-12-10. Status: built, not yet tried on a real call.

## The task

On the owner's call of 2026-12-10 at 10:07 UTC five things went wrong. He was
cut off mid-thought, and the four words he said next were lost. The first
interview asked how to address him, which SOUL.md already settles. One answer
gave three approval prompts, one of them the appended "Waiting for your
approval" line read aloud. He could not stop Alfred by voice in Speaker mode and
was never told so. The cloned voice drifted between sentences.

Done means: a call ends a turn only on a late or very sure score; speech that
arrives after an end is never dropped; the interview reads what it knows and
asks only about gaps; a call makes exactly one ask per write, and an interview
holds them for one yes at the end; the call screen says that only a tap stops
him in Speaker; and a script measures the voice's steadiness.

### Evidence I could and could not read

The workshop copy cannot read outside itself: the hooks refused
`~/.alfred/traces/2026-12-10.jsonl`, the chat log and the MLX-Audio source in
`~/.local/share/alfred-tts/.venv`. So the numbers below rest on the incident as
the brief describes it (a 0.847 score after 256 ms of quiet ended the turn, and
a "hold" one second later) and on the code, not on a sweep of his real
end-of-turn lines. `scripts/turn_scores.py` prints that sweep; run it and
retune if it disagrees.

## Chosen

**1. Hearing (estate/gateway/hearing.py, phone.js, call.js).**
(a) A turn ends on Smart Turn's score in two bands. Before `CONFIRM_MS` = 700 ms
of quiet, only a score of `SURE_AT` = 0.95 or more ends it. From 700 ms on, the
old `FINISHED_AT` = 0.5 does. The 2 s cap is unchanged. The page sends a piece
the moment the quiet reaches 700 ms, so Smart Turn is asked again on time, and
the trace records the bar that applied.
(b) Speech in progress when Alfred takes the floor is no longer dropped. At the
start of each reply, `phKeepUnfinished` sends what he has said so far (if it is
longer than a cough) for transcription, and it becomes the next turn, queued
behind the reply. It was recorded before Alfred spoke, so it holds no echo,
which is the reason decision 0049 dropped speech during his reply.

**2. Interview (skills/first-interview/SKILL.md).** Before the first question
the skill reads SOUL.md and YOU.md (both already in its prompt) and one
`search_memory`, says in one line which topics it is skipping, and never asks
how to address him while SOUL.md sets it. Triggers are unchanged.

**3. One ask (phone.js, dashboard.call_verdict, call.py).** The phone never
speaks the appended approval lines: `phBeforeNote` cuts a reply at "Waiting for
your approval:" or "Drafted for you to send yourself:". During an interview the
phone holds its per-write asks. When the interview ends (he says stop, or
Alfred's last line says "That's the interview done") it asks once, "N answers
are waiting for your one yes. Shall I keep them all?", and a yes approves every
held request through `call_verdict {ids}`. The skill no longer mentions
approvals after each answer on a call. The Approvals page still shows each fact
(decision 0067).

**4. Stop and short replies.** On a call the skill keeps each interview reply
to two sentences. On the phone, "stop", "that's done", "enough" or "end the
interview" during an interview ends it at once, without a model turn, and says
how many answers wait for his one yes. While Alfred speaks in Speaker mode the
call screen's hint line says "Only a tap stops me on Speaker. Handset lets you
cut in by voice."

**5. The voice.** `scripts/voice_steadiness.py` generates one five-sentence
reply sentence by sentence, as the phone does, for each variant: the current
request (A), a lower temperature, and two sentences per request. It reports
pitch and loudness per sentence, their spread, and the time to the first audio
byte, and writes the blind A/B pair to `~/.alfred/voice-ab/` with the key in a
separate file. I could not run it (no voice server and no Python runs from the
workshop), nor read the library to say whether `extract_speaker_embedding` or a
cached reference prompt is exposed through `server.py`. So no default changed
in the first commit. The numbers and the fix built from them are under
"Measurements" and "The voice fix" below.

### Limits, found in review

- The interview hold, the one-yes ask, the voice stop and the kept speech are
  on the phone only. The dashboard's call mode got the unspoken approval note
  and the 700 ms mark, and still asks once per write.
- A stop is handled on the phone and never told to the model. If a turn is in
  flight it is hushed, but writes it queues after the stop come out as single
  asks, and if he carries on talking the model may think the interview is
  still running.
- An interview is recognised by its words ("start my first interview",
  "continue my first interview"); another phrasing is not held, and then each
  write gets its own ask.
- Kept speech that arrives while a reply is being made gets the usual "Noted.
  I'll come to that next." spoken over the reply.
- A batch ask ends when he answers anything but yes or no, or settles any of
  its requests on the Approvals tab; the rest stay there.
- None of the phone's JavaScript ran in a test: node is not on this Mac, so 21
  behaviour checks skip. The source checks and a Python run of the stop and
  start patterns do run.

## Why

- A single early score is the failure. 0.847 at 256 ms is a confident score at
  a moment when a breath and a thought are still common. Waiting for 700 ms (the
  fixed wait the calls used before Smart Turn, decision 0048) before trusting a
  middling score costs about half a second only on the turns that are not
  clearly over; a score of 0.95 still ends at 200 ms. 0.95 sits above the one
  wrong end we know of with some margin; the sweep script will say whether it is
  too strict.
- Keeping the unfinished speech as the next turn is simpler and safer than
  cancelling a reply already playing: no half-spoken reply, no second model call
  racing the first, and nothing he said is lost.
- Asking once at the end of an interview matches how he answers: twenty facts
  are one decision, not twenty. Each fact stays visible on the Approvals page.
- Doing the stop on the phone itself makes it immediate and certain; a model
  turn could drift into another question.
- A voice change I cannot hear or measure would be a guess. The script makes
  the measurement one command.

## Second choice

- For 1a, two scores in a row over 0.5. It lost because Hearing keeps no score
  history today, and it still ends at about 520 ms on two middling scores.
- For 1b, cancelling the reply and running the whole utterance again. Better
  when the extra words change the question, but it needs the turn cancelled on
  the Mac mid-stream; worth doing once the queued version has been heard.
- For 3, one ask per answer but spoken shorter. Still twenty interruptions.

## Measurements

Run by Claude Code on 2026-12-10 against the live voice server,
`scripts/voice_steadiness.py`, five sentences, two passes each (byte-identical).

| Variant | Pitch spread (Hz, sd of sentence medians) | Loudness spread (dB) | First audio (s) |
|---|---|---|---|
| old: per sentence, temperature 0.3, seed 42 (113.5, 97.6, 137.9, 90.9, 94.1 Hz) | 17.38 | 2.42 | 0.41 |
| temperature 0.15 | 16.44 | 1.41 | 0.40 |
| two sentences per request | 10.45 | 3.56 | 0.41 |
| new: first alone, then pairs, 0.15, normalised | not yet run | not yet run | not yet run |

The library, read by Claude Code in the alfred-tts venv's `mlx_audio`:
- `server.py` `run_serial` (lines 709 to 760) passes the temperature and the
  seed into generate and wraps the call in `_request_rng(seed)` (line 757). The
  seed is honoured: two passes of each variant were byte-identical.
- The speaker embedding comes from a deterministic encoder
  (`qwen3_tts.py` `extract_speaker_embedding`, line 318). Re-deriving it from
  the same clip gives the same voice, so caching it would only save compute
  and would not steady the voice. That option is dropped.
- Nothing in the server carries context from one request to the next. So the
  drift is the model's prosody choice per request, and the only levers are
  how much text a request carries, the temperature, and the level afterwards.

## The voice fix (after the measurements)

**Chosen.** (a) The first sentence of a reply is spoken alone, so the first word
is not delayed; each later request takes two lines when two are already queued
(phone.js `phPair`, run before `phAhead` so the pair is what is fetched ahead;
call.js `callTake`). Pairs halved the pitch spread. (b) Every chunk
`cloned_speech` returns is brought to one loudness (`voice.normalise`): the RMS
of its voiced 20 ms frames to -18 dBFS, the gain capped so no sample passes
-1 dBFS and never above +24 dB, so faint noise is not lifted to speech level. That removes the loudness spread pairs made worse (3.56 dB), whatever
the text. -18 rather than -16: speech peaks sit 15 to 20 dB over its RMS, so at
-16 the cap would bind on most lines and the level would vary again. (c) The
temperature goes to 0.15: same first audio, loudness spread 1.41 dB against 2.42.

**Why.** Each lever was measured on its own; together they target the pitch
(pairs) and the level (normalising, cooler) without moving first audio, since
the first request is still one sentence.

**Second choice.** Whole replies in one request: steadiest in principle, but
the first word would wait for the whole reply. Caching the speaker embedding:
dropped, see above.

**Limits.** A line is paired only if the next one is already queued when it is
fetched; while a reply is still streaming, many lines go alone. The level is
set per chunk, not across a reply, so a pair is level with the next pair but a
quiet word inside one is not lifted. The new path's numbers are not measured
yet: the workshop cannot run Python against the voice server, so Claude Code
is to run `scripts/voice_steadiness.py` (variant `new`, A/B old against new).

## Review fixes (Claude Code's review of 461e86a)

1. Only memory writes ride the one yes. `phHeldIds` keeps only `save_note`,
   `manage_memory` and `update_soul` (approvals.MEMORY_TOOLS; the review named
   update_fact and forget_fact, which are manage_memory's actions here). During
   an interview `phNextAsk` still runs and asks any other write at once; only
   the interview's memory writes are held. On the Mac `call_verdict {ids}`
   settles only ids that are pending memory writes, skips the rest, lists them
   under `skipped`, and says it will ask about them on their own.
2. Two node tests in test_faster_calls.py failed because `phCallSend` and
   `callWatcher` now call `phBeforeNote` and `callBeforeNote`, which the tests
   did not load. They now load the real functions. (The review named
   phStopsInterview and others; those are called from phHeardText and
   phAfterTurn, which the tests stub, not from phCallSend.) Node is still not
   on this Mac, so these were not run here.

Bug 1a: run `uv run python scripts/turn_scores.py` to list every end-of-turn
line with its score and quiet, and check how many ends fall under 700 ms with a
score below 0.95 (the ones this change delays).

Untested on a real iPhone.

**Update, 2026-12-10.** After Mr Nair found both agents cutting in before he had finished, `CONFIRM_MS` went from 700 to 1000 ms and the hard cap from 2 s to 2.5 s. Everything else here stands.
