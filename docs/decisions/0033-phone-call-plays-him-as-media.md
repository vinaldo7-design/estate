# 0033: On a phone call, Alfred is played as media, with the mic released

**Date:** 2026-12-08

## Why

On a call the phone app sets `navigator.audioSession.type = "play-and-record"`
and keeps the mic open (`getUserMedia` with echo cancellation). iOS then plays
Alfred through its voice-processing call path: narrow, processed and quieter
than ordinary media. A WebKit engineer has said that setting the type to
`"playback"` does not help while the mic is still being captured, so the type
alone cannot fix it. Since decision 0032 the call is half-duplex: while he
holds the floor the mic is not heard anyway. So it can be closed.

## Chosen

All in `estate/ops/static/phone/phone.js`, behind one constant,
`PH_RELEASE_MIC = true`. Set it to `false` and the call behaves as in 0032.

1. **Release when he starts a reply.** `phDrain` calls `phRelease()` once at
   its start, not per sentence. It clears the mic watchdog, disconnects
   `PHC.src` from the processing node, stops the mic tracks
   (`PHC.stream.getAudioTracks().forEach(t => t.stop())`) and sets the type to
   `"playback"` (in a `try`, for older Safari). The AudioContext and the
   processing node are kept; his voice still plays on that same context
   (decision 0030).
2. **The greeting keeps the mic.** (Replaced by decision 0040: the greeting
   is released too, because with the mic open it ignored the phone's volume.) "I'm listening, sir." plays right after the
   mic opened inside the tap. Releasing it there would mean a second
   `getUserMedia` a second later, outside the tap, for one short line. The
   first drain of a call (`PHC.greeting`) skips the release. Simpler, and the
   greeting is the one line where a quieter voice costs little.
3. **Reopen when the floor comes back.** At the end of a drain,
   `phFloorBack` reopens after the `PH_TAIL_MS` tail, unless another reply has
   started by then. A tap that interrupts him (`phInterrupt`) reopens at once,
   inside the tap. `phReopen` sets the type back to `"play-and-record"` first,
   then calls `getUserMedia` with the same constraints (`PH_MIC`), makes a new
   `MediaStreamSource` on the same context, connects it to the existing node,
   resets the heard, quiet, speech and pre-roll state, and restarts
   `phWatch`. `PHC.reopening` stops two reopens racing. If a reply started
   while the mic was reopening, it is released again.
4. **A failed reopen does not end the call.** If `getUserMedia` throws or the
   source cannot be made, `phReopen` calls `phWake`: the existing hint "Tap
   the circle to wake the microphone." shows, and the session type goes back
   to `"playback"`, since the mic is still closed. A tap on the core goes to
   `phResume`, which, for a released mic, resumes the context and retries
   `phReopen` inside the tap's gesture. While he is still speaking, that tap
   resumes the context instead, and the mic comes back when he finishes.
5. **Mute is unchanged.** It still only sets `PHC.muted`. Reopening does not
   touch it, so a muted call stays muted and its chunks are dropped.
6. **The watchdog skips a released mic.** `phWatch` does not raise the wake
   hint while the mic is released on purpose.
7. **Ending the call with the mic released** stops tracks that may already be
   stopped, in a `try`, and still sets the type back to `"auto"`.

## Second choice

Set only `navigator.audioSession.type = "playback"` while he speaks and keep
the mic open. Rejected: the WebKit note says iOS keeps the voice-processing
path while the mic is captured, so it would change nothing. Releasing the
greeting too was also weighed, and left out (point 2).

## Risks, and the fallback

- Switching the session type, and opening the mic again, may interrupt or
  suspend the AudioContext on iOS (decision 0029 saw the mic opening suspend
  a context). `phCtxState` already resumes it and, if the phone refuses,
  asks for a tap. `phReopen` also nudges `ctx.resume()`.
- `getUserMedia` outside a tap: Safari allows it once the page has the
  permission, but it may still prompt or refuse. That is case 4.
- If iOS misbehaves on a real phone, set `PH_RELEASE_MIC = false`.

Not tried on a real iPhone. The evals are static checks on `phone.js`
(`evals/deterministic/test_phone.py`).
