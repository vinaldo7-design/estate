# 0267: the phone swipe on iOS touch, and a trace of what the phone sends

Date: 2026-12-15

## Context

Decision 0261 went live on 14 Dec 2026 and the desktop evals pass, but on
15 Dec the owner said a swipe right on a waiting card still does not approve on
his iPhone (the app saved to the home screen, iOS Safari). phone.js is served
with no-cache, so the phone has the new code. The swipe listened only to
pointer events. On iOS a drag that is not yet clearly sideways can be taken by
the page as a scroll; Safari then sends `pointercancel`, `phSwipeCancel` reset
the card, and nothing was posted. Two scroll containers could also take a
sideways drag: `#ph-card` on home (`overflow-y:auto` computes `overflow-x` to
auto too) and the Files list `.ph-log` (`overflow:auto`), whose content grows
sideways as a row is translated.

Spec: in `estate/ops/static/phone/phone.js`, swipe cards also listen to
`touchstart`, `touchmove`, `touchend` and `touchcancel` with
`{passive:false}`, driving the same `phSwipeStart`, `phSwipeMove` and
`phSwipeEnd`, which are idempotent so a pointer and a touch event for the same
finger never post twice. `touchmove` calls `preventDefault` once the lock is
"x", and also before the lock when the drag is clearly sideways (at least 4 px
across and twice as wide as tall), so iOS never starts a scroll that would
cancel it; a small wobble and a drag that is as tall as it is wide are never
prevented, so scrolling is untouched.
While touch events drive a gesture, a touch `pointercancel` is left to them. A
cancel (pointer or touch) during an x-lock past `PH_SWIPE` is an end and posts
the verdict; short of it the card goes back. `#ph-card` on home and `.ph-log`
get `overflow-x:hidden`. A second finger never moves or ends the first
finger's swipe: touch events follow the starting touch's identifier. A swipe
trace, on by default for one day as asked and opt-in after that, records, for each event on a
swipe card, its type, pointer type, x, y, lock, whether it was prevented and
whether a cancel came, with no text, id or user agent, and posts it to
`POST /phone/api/swipe-trace`, which keeps only those fields, writes them to
`<home>/phone-swipe-trace.jsonl` and the dashboard log, and refuses after
`SWIPE_TRACE_UNTIL` (17 Dec 2026, 00:00 UTC). `localStorage["ph-swipe-trace"]
= "1"` turns it on after that.

Left-edge back gesture: the app is a standalone home-screen app and never calls
`history.pushState`, so iOS has no page to go back to and no edge swipe takes
the gesture. The card also sits inside the app's padding, off the edge.

Files: phone.js, phone.css, phone.py, dashboard.py,
evals/deterministic/test_phone_swipe_ios.py, test_dashboard_routes.py.
Done means: the new evals pass (a touch swipe from a button, a diagonal touch
swipe, a pointercancel mid-swipe past the threshold, a vertical scroll that
never approves and is never prevented) and the full suite is no worse.

## Chosen

Touch handlers beside the pointer ones, sharing one idempotent state, with
`preventDefault` on `touchmove` once the drag is sideways, a cancel past the
line treated as an end, and a time-boxed field trace.

## Why

iOS decides to scroll from the first touchmoves, before any pointer handler can
object; only a non-passive `touchmove` listener can stop it. Sharing state
keeps one code path and lets the existing desktop evals still hold. The trace
answers what the phone really sends if this is not the whole story.

## Second choice

Set `touch-action:none` on swipe cards. Rejected: the card would no longer
scroll the page with a vertical drag, which decision 0236 keeps.
