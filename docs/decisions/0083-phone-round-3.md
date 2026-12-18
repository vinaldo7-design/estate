# 0083: the phone app, round 3: one skeleton, every mark a fact

Date: 2026-12-10. Written by Fox, from the owner's approved mockup and build spec ("okay this is good go ahead and build this").

## Frame

The phone app at `/phone/` becomes one skeleton shared by Alfred and Fox, with three states (home, call, typed chat). Alfred is phosphor green with a 24-hour dial, a token arc and a particle orb. Fox is the blueprint with a radar of his job board. A header box replaces the corner readouts, one bracketed card holds Alfred's approvals and Fox's jobs, and typed chat is a log where both speakers are 17 px. Every mark is wired to real data, and a mark with no source is hidden.

Files: `estate/ops/static/phone/` (`index.html`, `phone.css`, `phone.js`, new `core.js`), `estate/ops/phone.py`, `estate/ops/dashboard.py` (routes only), the phone evals, `docs/`.

Done means: the evals named in the brief pass offline, `make eval` shows no new failure, `make lint` is clean, and the docs that describe the phone are true again.

## Chosen

- **One page, two palettes, three states.** `body[data-agent]` picks the palette and `body[data-s]` picks home, call or chat. The Alfred/Fox switch is a segmented control at the top right; switching plays a 0.55 s wipe and swaps data, card and chat with no reload. The red Alfred tab, the round-2 Fox tab and the bottom tab bar go.
- **A token block in `phone.css`.** Every colour literal and raw size lives in the one `:root` block. The rest of the CSS, the HTML and the JavaScript hold none; the canvas reads its colours from the tokens at run time.
- **`core.js`, the two cores.** Geometry and drawing as plain functions with no DOM and no network: the dial angle, the quiet band, the token share, the radar placement, the sweep rule, the header rows, and the audio levels. Node runs them in the evals against a recording canvas.
- **One data route, `GET /phone/api/home`.** It reads, and changes nothing in the house's data: the diary for the next 24 hours, today's tokens against `ALFRED_DAILY_TOKENS`, the job board, the builders busy and the latest suite count.
- **Sources, and what is hidden without one.**
  - Events: the local calendar, plus Google when it is signed in, as `list_events` reads them. Google's reader gives no end time, so those draw as a short mark at their start. The Google read is the one part of the route that leaves the Mac. It uses the owner's own sign-in, may refresh its token file, and is kept for five minutes. The owner has not ruled on a poll that calls Google; it is listed in the report for him.
  - Quiet hours: 23:00 to 07:00. The house has no setting for them yet.
  - Token arc and share: only when `ALFRED_DAILY_TOKENS` is set. The spec's 300M default is not assumed.
  - Phone link: whether the last poll reached the Mac.
  - First-word time: measured on the phone, from sending a turn to its first text (typed) or first sound (call), and kept on the phone. Hidden until one turn has run.
  - Builders: worktrees in the pool beside `ALFRED_WORKSHOP_DIR`, out of `pool.WORKERS`. Hidden when the workshop is not set.
  - Radar quarters: building (building, in review, merging, restarting), needs you (needs_you, awaiting_mr), queued (drafted, confirmed, queued), shipped (live). Failed, cancelled and interrupted jobs are not drawn.
  - Radar distance: needs you is now, a build in hand is today, the head of the queue is today and the rest this week, shipped is later.
- **The orb moves with the real audio.** His playing voice passes a Web Audio `AnalyserNode` (fftSize 512), the mic a second one. Loudness and the low band swell the middle, the high band brightens the poles, a rise in loudness or a word lighting sends a ripple, and silence leaves the slow breath. The mic level draws the white edge ring while the owner speaks.
- **No new write path.** The card's Approve and Decline post to the existing `/phone/api/approvals/<id>/<verb>`. A merge card is an approval row, so its Approve is the owner's mr through the same route. Swipe to approve stays.
- **The new faces.** `@font-face` names Michroma, Chakra Petch and Share Tech Mono under `/phone/fonts/`, with the bundled Barlow Condensed and IBM Plex faces as fallbacks. Fox's commit declared them; Claude Code added the files and their SIL OFL 1.1 licences, downloaded from Google Fonts on Mr Nair's yes, and moved them into `phone.FONTS`.
- **What moved.** Files and Log were bottom tabs; they are now links in a row above the call bar, each opening a full-screen sheet. Typed chat opens from the same row or from a call's Type button. Forget key sits in that row.

## Why

The owner's rule for this round is that every mark carries a fact, so the drawing code takes data in and has no sample values of its own. Keeping it in plain functions makes each rule testable offline: an event at six hours must land at three o'clock, and a radar with no build must not sweep. One skeleton means the two agents cannot drift apart again.

## Second choice

Keep the SVG core and restyle it per agent. It lost because the dial, the orb and the radar are data drawings that change every frame on a call, and an SVG of 300 points driven by audio costs more than a canvas on a phone.

A second design for the fonts was to leave `@font-face` out until the files land. It lost because the brief asks for the faces to be declared now, and a declared face with a bundled fallback needs no second change to the CSS later.
