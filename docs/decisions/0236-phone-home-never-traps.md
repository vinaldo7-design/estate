# 0236: The phone's home screen never traps him

Date: 2026-12-13. Job 61, a bug the owner reported at 22:28 SGT.

With 17 writes waiting and PR 184's merge card on the Alfred home screen,
the owner could not scroll, call or type. `.ph-app` is a fixed-height column
with `overflow:hidden`; the home layer (the card, the menu with Type, the
call bar) is a column inside it, and neither the layer nor the card could
shrink below its content. A tall card (the title, Gordon's whole reason, two
rows of buttons) pushed the menu and the call bar off the screen, and
nothing scrolled.

Files: estate/ops/static/phone/phone.css, estate/ops/static/phone/phone.js,
evals/deterministic/test_phone_home_never_traps.py. Done means: the home
layer and the card may shrink and the card scrolls inside itself while the
core dial, the menu and the call bar keep their size; Gordon's reason on the
card is cut to two lines unless the card is opened with "Read it all"; a
swipe claims only a mostly horizontal drag, so a vertical drag scrolls and
never approves or declines, and a horizontal drag still does.

## Chosen

- CSS: on the home screen `.ph-l-home` and `#ph-card` get `min-height:0`, the
  card `overflow-y:auto` and `flex:0 1 auto`, and the card's children, the
  menu and the call bar `flex-shrink:0`. The card gives way first; the dial
  keeps its own `--ph-core-min`. Tokens only.
- Gordon's reason is clamped to two lines on the card (`.ph-gordon-why`
  without `.ph-whole`); "Read it all" marks it whole. His full verdict stays
  behind "See Gordon's full verdict".
- The swipe's direction test is one pure function, `phSwipeAxis(dx, dy)`:
  nothing under 10px of travel, "x" only when the drag is at least twice as
  wide as it is tall, otherwise "y". A "y" lock never moves the card and the
  end of the drag never posts a verdict.

## Why

The card is the only part of the home screen whose height depends on data,
so it is the part that scrolls. Letting the whole layer scroll would still
push Call and Type off the screen. A stricter direction test keeps a slightly
slanted scroll from being read as a swipe.

## Second choice

Let `.ph-app` scroll on the home screen. Simpler, but Call and Type would sit
below the fold whenever the card is long, which is the bug.

## Not done

Job 56's stored plain paragraphs (PR 187) are not on this branch; the card
still shows `gordon.reason`, now clamped. No browser runs in the workshop,
so the 390x844 and 375x667 screenshots are left for the owner.
