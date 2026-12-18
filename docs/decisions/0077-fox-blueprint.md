# 0077: Fox's page is a blueprint

Date: 2026-12-10. Written by Claude Code, from Mr Nair's direction: "make his page like the page we made for alfred but with blue and white and black instead of the red, it should look like a blueprint page since he is a builder".

## Chosen

- **The same page on Fox's face.** The phone's Fox tab shows Alfred's page itself (the header, voice core, call button, quick line and cards) with `body[data-agent="fox"]`. Only the palette changes, plus a few drafting marks. A call with Fox, or "put me through to Fox", switches to the same face.
- **Blueprint blue, white and black,** from tokens mixed from the palette's accent blue: `--fox-paper`, `--fox-blue`, `--fox-grid`, `--fox-grid-major` and `--fox-line` in `design/tokens.css`. `--fox-plate` turns from 0074's red to blue.
- **Drafting marks:**
  - a grid of minor and major lines;
  - a drawing title block (drawing, number, revision, what is on the bench);
  - centre lines and a radius callout on the voice core;
  - a dimension line under it.
- **His bench in place of "Waiting for you":** the newest jobs on the board, with their status, model, steps and PR (`fox_data` now carries `jobs`). The Fox tab opens at the top, on his core, and the conversation follows below.
- **The dashboard's Fox page** puts the same grid on its plates.

## Why

Mr Nair asked for Alfred's page in Fox's colours, so the layout is shared and only the palette moves. One page drawn two ways cannot drift apart.

## Second choice

A separate page with its own layout, as 0074 built it. It lost because Mr Nair asked for the page he already knows.
