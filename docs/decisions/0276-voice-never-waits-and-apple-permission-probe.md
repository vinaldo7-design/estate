# 0276: a slow line never silences the call, and a hidden permission prompt is named at once

Date: 2026-12-18. From the owner's phone call at 16:37 London (request 185).

The owner asked for a reminder on a call, and approved the card. `create_reminder` hung for 25 s and failed with "timed out ... waiting on a macOS permission dialog". A Reminders prompt was waiting on the Mac's screen, and nobody was there to answer it. While this happened, the phone showed "Voice is off. The reply is shown as text." and showed "Shall I go ahead, sir?" as text only, although the voice server answered 200 throughout.

Spec: one slow line must never switch the voice off for the call. While a verdict runs, the call says a short holding line. Before the first real write to Reminders or Notes each day, and when the dashboard starts, a cheap probe with a short timeout looks for a waiting prompt. If it finds one, the owner is told in plain words, on the card, on the call and in the tool's result: "The Mac is showing a permission prompt for Reminders. Allow it at the Mac, or over Screen Sharing." Files: `estate/ops/static/phone/phone.js`, `estate/tools/apple.py`, `estate/gateway/call.py`, `estate/runtime/approvals.py`, `estate/ops/dashboard.py`. Done means `evals/deterministic/test_call_voice_and_apple_prompt.py` passes.

## Chosen

1. **The voice is "off" only when the Mac says so.**
   - A 409 from the speak route still means the voice is off for the call.
   - A slow or failed line sets `PHC.voiceOff = "down"`, as before. The next line is asked for as before, but the hint now says "That line is shown as text. The voice is tried again on the next one." (`PH_VOICE_SLOW`). It no longer claims the voice is off, and it stays true when the server is down for good.
   - The next line that plays clears the hint.
2. **Speech never waits on a tool run.** `phHeardText` awaits the verdict, and the verdict runs the tool on the Mac. If the verdict has not come back after `PH_VERDICT_HOLD_MS` (2.5 s), the call says "One moment, sir." through the same speech queue, then keeps waiting.
3. **A permission probe per app, per day.**
   - `apple.permission_probe(app)` runs one cheap read: `count lists` for Reminders, `count folders` for Notes. It has a 15 s budget, and launching the app counts against it. A timeout is taken as a waiting prompt, and the result is kept for the day.
   - The dashboard runs `watch_prompts()` in a thread, if Apple tools are on. It probes each app at start, again whenever the date changes, and again each minute while a prompt is known to wait. So the call's first ask of the day already knows, and an allowed prompt clears within a minute. Gordon's review found that the first version probed only inside the first write, after approval, and only printed to stdout.
   - `prompt_waiting(app)` still probes before a write when no probe ran today, for a dashboard started without the thread.
   - One 25 s budget covers the whole write: the launch, that probe, and the write itself. The write gets what the probe left.
   - `create_reminder` and `create_note` return "Reminder failed: <plain line>" at once when a prompt is waiting. A real call that times out records the prompt and says the same plain line.
   - `known_prompt(app)` reads the day's result without probing. The top bar's `GET /api/estate` carries today's lines as `notices`, and `views/estate.js` draws each one there.
4. **The owner is told where he is looking.**
   - `approvals.summary` puts the known prompt line before a Reminders or Notes card (`apple.card`). It shows on the phone and on the dashboard.
   - `call.ask_line` says it before "Shall I go ahead, sir?", so the call says it at once.
   - `call.done_line` no longer says "Done, sir." for a result that starts "Reminder failed" or "Note failed". It names the prompt when that was the cause.

## Why

- The code did not show a lock shared by speech and the tool run. `phone.speak` takes no lock, and `SPEECH_LOCK` guards only the TTS call. What the code did show was this: any line slower than 20 s, or a single 503, set the hint to "Voice is off" until a later line played. If the call then sat on a verdict for 25 s with nothing to say, the hint stayed on screen for the whole wait. The holding line and the honest hint close both gaps. `call timing` (0250) will show the server side if it happens again.
- The probe answers the question that matters: will a write hang? It does not read any of the owner's data, only counts.
- Checking once a day keeps the 15 s cost off every write. Checking again while a prompt is waiting means allowing it is noticed at once.
- A probe slower than 15 s is reported as a prompt. Reminders has measured 7.8 s for `count lists` on this Mac, and 22.8 s for `name of list 1`. A slow day could give a false prompt line. The real call is then not made, so the line never claims a reminder was created when it was not. A false line lasts one minute, because the watch probes again while a line stands. Raising the budget would push the write past 25 s.

## Second choice

Create reminders through EventKit, with pyobjc behind an `apple` extra, or through a Shortcut. Either needs the permission only once and never goes through Reminders.app's AppleScript bridge, which is the slow part. This adds a dependency, so AGENTS.md rule 3 says to ask first. It waits for the owner's word, and nothing here depends on it.
