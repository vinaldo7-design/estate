# 0047: Handset mode on the phone call

**Status:** accepted, built on `claude/project-thread-yhmc9f` (2026-12-09).
**Untested on a real iPhone.** Everything below was checked with fakes, in
Python and in headless Chromium. Nobody has yet held a phone to an ear with
it. Speaker stays the default until the owner has tried Handset on his iPhone.

## Spec

The phone app's call (`estate/ops/static/phone/`) is half-duplex: while Alfred
speaks, the mic is closed (decision 0033) or ignored (decision 0032), so his
own voice from the loudspeaker cannot cut him off. A tap on the circle is the
only way to stop him.

Handset mode lets the owner hold the phone to his ear like a normal call and
talk over Alfred:

- A **Speaker / Handset** toggle on the call screen, remembered on the phone in
  `localStorage` (`alfred-phone-route`). Speaker is the default and keeps
  today's behaviour exactly.
- In Handset, `navigator.audioSession.type` is `"play-and-record"` the whole
  time the mic is open, which in Handset is the whole call. It goes back to
  `"auto"` when the call ends. Every use is feature-detected, as before.
- The mic stays open while Alfred speaks, with `echoCancellation`,
  `noiseSuppression` and `autoGainControl` on (`PH_MIC`, unchanged).
- **Barge-in:** while Alfred holds the floor, each level check (about 90 ms)
  goes through `phBargeStep`, a pure function of the levels. It learns the echo
  level for the first `PH_BARGE_LEARN_MS` of each reply, then calls barge-in
  when the mic stays above `max(PH_BARGE_MIN, PH_BARGE_RATIO x echo)` for
  `PH_BARGE_MS` in a row. Barge-in stops his playback at once (the same path
  as a tap, `phInterrupt`) and keeps the chunks that triggered it as the start
  of the owner's sentence, so his first words reach the speech model. Since
  decision 0049 only the chunks over the bar are kept (never Alfred's echo),
  and a barge-in starts a new streamed utterance.
- Switching mid-call works: to Handset reopens a released mic inside the tap;
  to Speaker releases it if Alfred is speaking.

Files: `phone.js`, `index.html`, `phone.css`, `evals/deterministic/test_phone_handset.py`,
`evals/e2e/test_dashboard.py`, `docs/status.md`.

Done means: the toggle, the stored choice, the session type set and restored,
and the barge-in decision are pinned by deterministic and browser evals, and
Speaker mode's code path is unchanged.

## Chosen

The constants, at the top of `phone.js`, with a comment there:

| Constant | Value | What it does |
|---|---|---|
| `PH_BARGE_LEARN_MS` | 300 ms | each reply's first 300 ms set the echo level (its loudest chunk); no barge-in meanwhile |
| `PH_BARGE_RATIO` | 3 | his voice must be three times the echo level |
| `PH_BARGE_MIN` | 0.02 | and never below this RMS, so a near-silent echo does not make a cough count |
| `PH_BARGE_MS` | 250 ms | held this long in a row (three level checks) |

Learning starts when a line actually starts playing (`phBargeLine`, called by
`phPlay`, `phPlayElement` and `phLocalSay`), not when he takes the floor: the
WAV can take a second to arrive from the Mac, and learning on that silence
would let his own echo cut him off. Before the first line plays there is no
barge-in. After learning, the echo level only rises, following chunks below
the bar, so a pause inside a line never lowers the bar. Each new line learns
afresh. Switching mode mid-call clears the echo state and any half-heard
sentence, and a failed mic reopen in Handset leaves the session at
play-and-record.

In Handset, `phRelease` does nothing: the mic is never closed, so iOS keeps the
play-and-record session and its echo cancellation.

## Why

- **The earpiece is the echo cancellation.** At the ear, Alfred plays quietly
  from the earpiece, a long way from the mic at the bottom, and iOS's voice
  processing (on while the mic is captured with `echoCancellation`) removes
  most of what is left. That is why a phone call can be full-duplex where the
  loudspeaker could not (decision 0032).
- **A ratio over a learned echo level, not a fixed bar:** the echo left after
  cancellation varies with the phone, the volume and the room. A fixed bar
  either cuts him off on a loud phone or never fires on a quiet one.
- **Learning from the loudest chunk, and only rising:** both err towards not
  barging in. A missed barge-in costs a tap, which still works. A false one
  cuts Alfred off mid-sentence, which is worse.
- **Speaker as default:** the conflicting reports matter. Decision 0030 noted
  iOS sending sound to the quiet earpiece with the mic open, and chose
  play-and-record against it; MDN and developer reports say play-and-record is
  what routes to the earpiece. Until the owner has heard which it is on his
  iPhone, the mode he knows works stays the default.

## Second choice

**A fixed RMS threshold with no echo learning.** Simpler, and one constant
fewer. Turned down because the echo level after cancellation is unknown until
it is measured on the real phone, so any fixed number is a guess that fails in
one direction or the other.

**Barge-in in Speaker mode too.** Turned down: decisions 0032 and 0033 exist
because the loudspeaker's echo cut him off, and echo cancellation did not
remove enough of it.

## Evals

- `evals/deterministic/test_phone_handset.py`: the toggle, the constants and
  their comment, Speaker's dropped chunk, Handset's unreleased mic, and in
  node: `phBargeStep` over level sequences, `phBargeChunk` keeping the first
  words, the stored choice and a switch mid-call. The node tests skip where
  node is missing, as it is in the workshop.
- `evals/e2e/test_dashboard.py` (headless Chromium, fake audio session and fake
  mic): Speaker by default, with the session going to `"playback"` for the
  greeting; Handset remembered across a reload, the session left at
  `"play-and-record"` for the whole call; `"auto"` after End in both; and
  `phBargeStep` run in the page, so the barge-in decision is checked even
  without node.

## Not checked

- Whether iOS routes to the earpiece with `"play-and-record"` (see Why).
- The constants' values on a real phone. They are a first guess from the
  dashboard's speech bar (`0.012`, three times the room floor). The trace of
  the first handset call should settle them.
- A barge-in during the first 300 ms of a reply is not heard: the owner's voice
  would set the echo level. A tap still stops him.
