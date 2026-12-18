# 0229: One talk-model picker in every chat composer

Status: accepted, 2026-12-13 (reapplied on trunk by decision 0253)

## Context

The owner could not easily pick the model an agent talks on, or see that the
pick took, before sending. The room pages (`#centre/manor`, `wing`, `library`,
`precinct`) showed the model of the last reply where a picker belongs, and the
Command chat had a bare select whose save gave no sign.

Done means: every chat composer (four rooms and Command) renders one shared
picker beside Send. It shows the saved talk model, or "default (<name>)" with
no pick, never the last reply's model. A pick shows "Saving..." at once, then
the new name with a note under the composer ("Next message goes to Sonnet
5.5"), plus the agent's own routing in plain words where it can override the
pick. A failed save reverts the chip and says why. Send is held off while a
save is in flight. The model that actually answered stays on each reply's
receipt line. The dock's `#modelchip` is labelled as the house default.

Files: `estate/ops/static/views/talkpick.js` and `talkpick.css` (new),
`centre.js`, `command.js`, `command.css`, `index.html`, `embed.html`,
`views/README.md`, `estate/runtime/talk_models.py` (a default and a route note
per agent), `estate/ops/centre.py` (the room payload carries `talk`), and the
evals `test_talk_picker.py`, `test_command_groupchat_page.py`,
`test_dashboard_background_header.py`.

## Chosen

A shared module, `talkpick.js` (prefix `tpk`), that owns the chip, its menu,
the save, the "Saving..." state and the note. `centre.js` and `command.js`
call `tpkHtml`, `tpkPaint` and `tpkSaving`; neither posts the save itself. The
server adds `default` and `route` to each agent in `talk_models.payload`, so
the words come from one place in Python. In the room composer the chip is the
last thing before Send, after the Call button. Alfred's `default` names the
same model as every other agent's (his turn starts from it, and the model
router may pick another per step), and his route note says that the
router can override a pick.

The room's Send is never truly `disabled` (decision 0223), so there it is
`aria-disabled` while a save runs and `ctrSend` refuses with a note.

## Why

Two composers with two copies of the save would drift again, as they had. One
module gives one behaviour and one set of evals. The route note belongs beside
the routing code, not in JavaScript.

## Second choice

Keep Command's select and copy its logic into `centre.js`. Fewer files, but
two save paths and two notes to keep in step, and a select cannot show
"Saving..." or a "default (Opus 5.5)" label without the same work twice.
