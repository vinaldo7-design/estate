# 0161: The phone's first page is the Estate, as a hologram

2026-12-12. The owner, 01:16 SGT, approved design B (the hologram) and asked for
it as the first page of the phone app. The mockup and its spec are in
`.workshop-input/estate-b/` (build-spec.md, holo.js, Main.dc.html).

The task: a fifth tab, Estate, first and selected on launch (Estate, Alfred,
Fox, Donna, Gordon). Under the header the hologram fills the screen; a drag
turns it, it turns by itself at 0.14 rad/s unless reduced motion is asked
for, and it stops when the page is hidden. Labels never overlap: agent tags
first, then the four buildings, then grounds and near rooms, at most seven
non-agent labels. Each ground reads live data where the Mac has a source and
draws its resting state with no number where it has none. The agents roam
(near home only, labelled "idle", since decision 0227),
and real work (the Command page's agent status) puts an agent in the room the
work belongs to; an unknown state means roam. A chat sits over the bottom of
the page: one or two last lines collapsed, the whole group chat on "Open the
chat", whose button then reads "Show the Estate". It is the group chat of
decision 0158, not a second one. Approvals are plain "Waiting for you" cards
on the existing approve and decline routes. Call, with one agent picked, is
the hands-free call the phone already has; the four-way call is not built.
The desktop estate stays a mockup.

Files: new `estate/ops/phone_estate.py` (the page's data), new
`estate/ops/static/phone/estate.js` (geometry, labels, mapping, drawing), new
`estate/ops/static/phone/estate_chat.js` (the chat sheet), and `index.html`,
`phone.css`, `phone.js`, `estate/ops/phone.py` (allow-list),
`estate/ops/dashboard.py` (route and allow-list), `static/README.md`.
Done means deterministic evals for the label placement, the data to ground
mapping (with the resting state when there is no source), the work to room
mapping and the tab order.

## Chosen

- One read-only route, `GET /phone/api/estate`, matched inline in
  `_phone_get`. It returns the group chat lines from `command.channel`, the
  approvals waiting from `command.waiting_list`, the agents' status from
  `command._estate`, and a `grounds` dict whose value is `null` where the Mac
  keeps no source. The phone key cannot reach `/api/command`, so this is the
  phone's window on the same data, not a copy of the logic.
- Sending reuses `/phone/api/chat` with `agent`, as the Donna and Gordon pages
  do. Approvals reuse `/phone/api/approvals/<id>/approve|decline` through
  `phVerdict`. Call reuses `phCallStart(agent)`.
- The hologram draws on the one `#ph-canvas` from `phPaint` when the face is
  `estate`, so there is still one canvas and one animation loop, which already
  stops when the page is hidden and repaints once under reduced motion.
- The pure parts (label placement, ground state, work to room, routes) live in
  `estate.js` as plain functions, tested under node like `core.js`.
- Colours are `--ph-*` tokens in `phone.css`, read through `getComputedStyle`.
  The mockup's sample numbers and token table do not ship.

## Why

- The owner asked for one group chat (decision 0158); a phone route over the
  same functions keeps the routing, models and side lines identical.
- A second canvas or loop would break the phone's one-loop rule and its
  battery budget.

## Second choice

- Let the phone key reach `/api/command`. Rejected: that payload carries the
  whole Command page, and decision 0009 keeps the phone to `/phone/api/`.
- Draw the Estate in its own page outside the tab bar. Rejected: the owner
  asked for it as the first tab.

## After Gordon's review (12 Dec, Claude Code)

- Done means 4: a failed approvals read now rests the fountain and the header says nothing, instead of "in-tray clear".
- Done means 5: the phone has no live feed of every agent's status, so the 15 s read of `/phone/api/estate` stays; a send now puts its answering agent to work at once from the turn's own `turn_start`, and the page reads the Mac again when the turn ends.
- Gordon's second review: the at-work state now lives in `PH.estAnswering`, apart from `PH.estate`, so a poll that lands mid-turn no longer wipes it. The chat is 0158's group chat (PR 147): lines come from `command.channel`, which merges `groupchat.py`, and sends go to `/phone/api/chat` with the same agent pick as the Command page.
- Gordon's third review: the calendar ground counts the Mac's own day, not UTC's, and the collapsed chat hides its chips, composer and call so its 96 px show the last lines. Line 5 stays as written above: the phone has no live status feed to drive the agents from.

## Rebuilt from the mockup's holo.js (12 Dec, Claude Code)

The first build did not look like the approved design B: plain boxes, no walls, roofs, dome, gate towers, fountain, pool or gardens, raw keys in the labels ("next events_soon 19:18"), report text in the collapsed chat and a cropped disc. Fox reimplemented the renderer instead of reusing the `holo.js` the spec supplied, so the look drifted. The lesson: when a spec supplies code, lift it verbatim and adapt only what must change.

What changed:
- `estate/ops/static/phone/holo.js` is the mockup's drawing, call for call (walled estate, Manor with clock tower, Wing with saw-tooth roofs and garage, domed Library and greenhouse, Precinct with gate towers, gate, watchtower and beam, fountain, pool, calendar beds, orchard, walkers with icon heads, the `free()` label rule). Adaptations: plain functions in place of component methods; every colour from the `--ph-est-*` tokens (new ones for the lawns, water, glass and label plates); split into named steps under 80 lines; the mockup's sample words and numbers replaced by the live grounds; the walk stays estate.js's `phEstTick`; the camera is fitted to the canvas so the whole base disc and its ring fit (the mockup's 1.5 zoom cropped it). `estate.js` keeps the rooms, grounds and walk, and its own box drawing and label placer are gone.
- Labels are plain English: the scheduler's "name HH:MM" reads "Next event at HH:MM", and `phEstPlain` strips any underscore.
- The collapsed chat shows only the owner's lines and agents' replies to him, markup stripped; a line that names a file path and every agent-to-agent aside is left for the open chat.
- From the owner's screenshot: the hologram fills the page and the chat is a sheet over it with a solid `--ph-est-ground` background; the model is a muted chip; name and time sit on a line above the text; the status line no longer leaves a gap; "All four" hides the Call button and says "Pick one agent to call them."; the tab badge is inline with a title and aria-label ("5 failing"); no phone text sends him to the dashboard's Approvals page (approvals are cards in the chat).
- "All four" sends `{message, to: "all"}`; each agent in the turn gets its own reply line, and a `done` with `more: true` does not end the send.
- A model chip per agent (Auto, Haiku 5.5, Sonnet 5.5, Opus 5.5; never Fable), kept in localStorage per agent and sent as `model`. `phone.chat` keeps it as the desktop switcher does (`talk_models.save`, decision 0158), only for the build ladder's models or "" for Auto.
- Pinned by `evals/deterministic/test_phone_estate_rebuild.py`. Not pinned: the look itself (checked by screenshot), and the node-gated checks run only in CI.
