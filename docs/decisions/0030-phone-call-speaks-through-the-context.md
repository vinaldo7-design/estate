# 0030: The phone call speaks through the call's own audio context

**Date:** 2026-12-08

## Chosen

On the owner's iPhone a call never spoke. At 06:50Z the trace shows the whole
call working up to the reply: Whisper transcribed the question, the turn ran
and wrote a reply, and the MLX voice server answered `/v1/audio/speech` with
200. Nothing was heard. `phPlay` played the WAV through an
`HTMLAudioElement` after many awaits; on iOS Safari with the mic open that
element is either refused (`play()` rejects, and `phPlay` swallowed it) or
routed to the quiet earpiece. The `speechSynthesis` fallback has the same
problem.

1. **Play through the running context.** `phSay` fetches the WAV as an
   `ArrayBuffer`; `phPlay` decodes it with `ctx.decodeAudioData`, plays it
   through a `BufferSource` connected to `ctx.destination`, and resolves on
   `onended`. The context was made after the mic opened (decision 0029) and
   is already running, so no fresh gesture is needed. `phStopVoice` stops the
   source. The `HTMLAudioElement` (`phPlayElement`) is used only when there
   is no context.
2. **Keep the loudspeaker.** Before `getUserMedia`, when
   `navigator.audioSession` exists (Safari 16.4 and later), `phCallOpen` sets
   its `type` to `"play-and-record"`. The call's end sets it back to `"auto"`.
3. **Never fail silently.** `phPlay`, `phPlayElement` and `phLocalSay` say
   whether the line was heard. A rejected `play()`, a decode error, or a
   context that will not run (asked to resume, still not running after
   `PH_RESUME_MS`, or stalled mid-line) counts as not heard. Then the line
   and its WAV are kept, the reply text stays as the caption, and a hint line
   under it (`#ph-tap`) says "Tap the circle to hear Alfred." A tap on the
   core resumes the context inside the gesture and replays the kept WAV
   without a second trip to the Mac.
4. **The opening line goes the same way.** The greeting (decision 0040) is spoken by
   the same path, so the start of a call proves the speaker works, or shows
   the tap hint at once.

The mic's wake hint (decision 0029) moves to the same hint line, so a
stalled mic no longer wipes the reply caption.

Files: `estate/ops/static/phone/phone.js`, `index.html`, `phone.css`,
`evals/deterministic/test_phone.py`, this record, and the line in decision
0028 it makes false. `call.js`, `call.py`, `dashboard.py` and `estate/tools`
are not touched (other threads are editing them).

Done means: evals pin that `phPlay` decodes with `decodeAudioData` and plays
a `BufferSource` on `ctx.destination`, that `phCallOpen` sets the audio
session type before `getUserMedia`, and that a failed play shows the
tap-to-hear hint and the tap replays the line; `make eval-changed` passes.

## Why

The context is the one piece of audio iOS has already let run during the
call: it is what hears the mic. Sending his voice through it uses the same
permission and the same route as the mic, instead of asking iOS a second time
through an element it treats as media playback.

## Second choice

**Keep the element and retry `play()` on the next tap.** Smaller, but the
element still goes to the earpiece when it does play, which is the half of
the bug a retry cannot fix.

## Known limits

- Not run on a real iPhone in this session: the machine has no browser or
  `node`, so the JavaScript was not executed. The owner should try a call.
- `navigator.audioSession` is Safari 16.4 and later; on older iOS the
  context path alone has to keep the loudspeaker.
- Only the latest unheard line is kept for the tap; earlier ones stay as text
  in the log.
- The browser's own voice (when the cloned voice is off) cannot go through
  the context; it can only be retried on the tap.
