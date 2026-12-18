# 0228: the Command page hologram keeps its size; the waiting list scrolls

Date: 2026-12-13

## Context

On the desktop Command page, "The Estate, live" panel was squashed as approval
cards piled up in "Waiting for you" below it (reported with 7 cards waiting).
In `estate/ops/static/views/command.css`, `.cm-estate` had `flex-shrink:1;
min-height:0` inside the flex column `.cm-col`, while every other `.cm-mod`
had `flex-shrink:0`. The column took the space from the hologram. The canvas
sets its own height from its width (`CMD_HOLO_TALL` in `command-holo.js`), so
the shrunk panel cropped it.

Spec: the hologram panel keeps its natural height and never shrinks. The
waiting panel takes the height left in the column (`flex:1 1 auto;
min-height` of about two cards) and its list scrolls inside it. The newest
card is on top; the header count is the total. If the column is too short for
both, the waiting panel stops at its minimum and the column scrolls, never the
hologram. Files: `estate/ops/static/views/command.css`,
`estate/ops/static/views/command.js` (newest first),
`evals/deterministic/test_command_holo_keeps_size.py`.

The phone's Estate page (`/phone`) was checked: its hologram fills the layer
absolutely (`.ph-est-holo{position:absolute;inset:0}`) and has no waiting list
in it; approvals live on their own cards. It does not have the problem, so it
is not changed.

## Chosen

`.cm-estate` gets `flex:0 0 auto`. The waiting panel, when shown, is a flex
column with `flex:1 1 auto` and a minimum height of about two cards; its
`.cm-list` drops the fixed `max-height` and takes `flex:1 1 auto;
min-height:0; overflow-y:auto`. `cmdWaiting` draws the list newest first.

## Why

It moves the give in the column from the panel that cannot shrink (a canvas
sized from its width) to the one that can (a scrolling list). It is CSS only
plus one reverse, and keeps the column's own scroll as the last resort.

## Second choice

Give the hologram a fixed height in CSS. Rejected: the canvas height is set
from its width in JavaScript, and a second source of truth would drift.
