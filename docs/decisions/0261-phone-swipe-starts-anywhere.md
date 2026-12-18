# 0261: a phone swipe starts anywhere on the card

Date: 2026-12-15

## Context

On 15 Dec 2026 the owner could not swipe a waiting card on the phone. The
card's buttons (Read it all, Decline, Approve) cover more than half of it, and
`phSwipeStart` ignored any drag that began on a button. The axis lock of
decision 0236 (twice as wide as tall within 10 px) also read most thumb swipes
as a scroll, and the card showed nothing until 96 px.

Spec: in `estate/ops/static/phone/phone.js`, a swipe may start on any part of a
`.ph-swipe` card, buttons included. A drag locks to sideways when it is at
least 1.2 times wider than tall after 12 px of travel; otherwise it is a scroll
and never approves (0236 still holds). Once locked sideways, the click that
would land on the button underneath is swallowed; a tap is still a tap. The
card follows the finger from the first sideways pixels and shows the approve or
decline colour past half of `PH_SWIPE`. The home card, the Files rows and the
call screen's card all carry `.ph-swipe`, so the one handler covers them.
Files: phone.js, phone.css, evals/deterministic/test_phone_swipe_anywhere.py,
evals/deterministic/test_phone_home_never_traps.py.
Done means: the new evals pass (swipe from a button, slightly diagonal swipe,
vertical scroll never approves, tap on Approve still works) and the full suite
is no worse.

## Chosen

Start on buttons, swallow the click in the capture phase after a sideways
lock, a 1.2 ratio over 12 px, a pre-lock follow and a `data-lean` attribute for
the half-way colour.

## Why

Swallowing one click after a sideways drag is the smallest change that keeps
every button's tap path as it is. A 1.2 ratio still leaves any drag steeper
than about 40 degrees to the page.

## Second choice

Make only the card's head and text draggable. Rejected: on a tall card the
buttons are where the thumb lands, which is the bug.
