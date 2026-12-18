# 0231: The Estate hologram fits the part of the page you can see

Date: 2026-12-13

## What happened

On the phone's Estate tab the hologram sat low, with a wide empty band between
the tabs and the ring. The owner sent an iPhone screenshot: tabs end about 16%
down, the ring runs from about 34% to 66%, and the chat sheet starts at 68%.

The holo box (`.ph-est-holo`) was `inset:0`, so it ran under the chat sheet and
its peek (`--ph-est-peek` plus `--ph-est-sheet`). holo.js put the ring's centre
at 46% of that full height, so the part you can see held the ring low.

Spec, in one paragraph: the holo box runs from under the status line
(`--ph-est-head`, a new token) down to the top of the closed chat sheet
(`--ph-est-peek` + `--ph-est-sheet`), so phone.js, which sizes the drawing from
that box, draws only where it can be seen. holo.js centres the ring in its
canvas (`OY = H / 2`, was `H * 0.46`); the scale is unchanged, so the hologram
keeps its size. Opening the sheet does not move the box, so the estate stays
put behind it. Labels already stay inside the canvas through `free()`.
Files: estate/ops/static/phone/phone.css, estate/ops/static/phone/holo.js,
evals/deterministic/test_phone_estate_fit.py,
evals/deterministic/test_phone_estate_rebuild.py. Done means a node eval
that, for 390x844 and 430x932 viewports with the sheet closed, finds the ring's
projected centre within 5% of the visible box's centre, the ring filling at
least 85% of the box's tighter side, and every label plate inside the canvas.

## Chosen

Size the box in CSS and centre the drawing in holo.js.

## Why

phone.js is held by another job, and it already sizes the drawing from the
box's rectangle, so a CSS change reaches it with no script change. Centring in
holo.js also centres the desktop Command panel, which shares the renderer and
sat slightly high for the same reason; its scale, and so its size, is
unchanged.

## Second choice

Pass the visible box to phDrawEstate as an inset and keep the canvas full
height. It needs a phone.js change to measure the sheet, and drag would still
start on the hidden part under the sheet.
