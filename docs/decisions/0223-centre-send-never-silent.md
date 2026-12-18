# 0223: Send on a room's page is never silent

Date: 2026-12-13

## What happened

On the Manor page (#centre/manor) in Safari, Enter or Send in the "Message
Alfred" box sometimes did nothing, with a long dictated multi-line draft in
the box. The text stayed and nothing said why. Three silent paths:

1. Send was a real `disabled` button, refreshed only on "input". Safari
   dictation, autofill and some pastes fill the box without that event, so
   the button stayed disabled over text and swallowed the click.
2. During a running turn the refusal "Not sent: a reply is still coming" was
   written under the composer, where a tall box can clip it out of view, and
   the text was never sent.
3. Enter pressed to commit a composition (IME, dictation) was taken as send.

The dock composer (`wireComposer` in js/render.js) had 2 (Enter while a turn
runs is dropped) and 3; its Send is never disabled for an empty box.

Spec, in one paragraph: in views/centre.js the Send button is never given the
`disabled` attribute; `ctrReady` sets `aria-disabled="true"` only while the
box is empty (the look stays, through centre.css), and is wired to input,
keyup, change, compositionend, focus and paste; every press re-reads the box.
A press while a turn runs queues the text: the note "Waiting: a reply is still
coming. This sends when it ends." shows above the Send row and in the box's
and button's title, the button reads "Queued", and a turn watcher sends the
box's text when the turn ends, however it ended, Stop included. Emptying the
box drops the queue. A room's send never writes over another draft in the
dock's box: it stays queued, and says so, until that draft is sent or cleared. Enter with
`e.isComposing` or keyCode 229 does nothing, in both composers. In the dock,
Enter while a turn runs queues the box the same way and a turn watcher in
render.js sends it at turn end. Files: estate/ops/static/views/centre.js,
estate/ops/static/views/centre.css, estate/ops/static/js/render.js,
evals/deterministic/test_centre_send.py. Done means test_centre_send.py
fails on the old code and passes now for (a) Send enabled whenever the box
holds text, (b) a visible note and a send at turn end, (c) no send while
composing, for both composers.

## Chosen

Never disable the button; mark it `aria-disabled` while empty, and queue a
press made during a running turn, sending it from a `turnWatchers` entry.

## Why

A disabled button over text is the bug itself, so the fix removes the state
that can go stale rather than refreshing it on more events. `ctrSend` already
returns on an empty box, so an enabled button over an empty box is harmless.
`turnWatchers` already tells every listener when a turn ends, so the queue
needs no new timer; the one-second `ctrWatch` also flushes, as a fallback.

## Slice log

1. Failing tests first: evals/deterministic/test_centre_send.py. The workshop
   has no node, so its stub-DOM tests skip here; the source and CSS checks
   failed on the old code and pass now. Run them where node is installed.
2. Fix in centre.js, centre.css and render.js; the reviewer found a queued
   room send could write over a dock draft, a queue that could stick, and a
   dock queue that outlived an emptied box. All three fixed, with tests.
3. Manual Safari check, a long multi-line dictated message on #centre/manor,
   pressed during a running turn and after: still to be done by the owner;
   the workshop has no browser.

## Second choice

Keep `disabled` and recompute it on every event Safari might send. Rejected:
it still fails on any filling path nobody listed, silently, as before.
