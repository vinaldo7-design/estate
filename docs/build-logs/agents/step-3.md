# Full agents build log: step 3, Selina's page on the phone

## Goal

Build Selina's phone page from the design Mr Nair locked: the ruby palette, the cat's eye, the brief with thumbs, the requests and the run, all from real data.

## What changed, file by file

- `estate/runtime/oracle/page.py`, new: `data`, `thumb`, `answer`, `report`, `report_at`.
- `estate/runtime/oracle/feedback.py`: `clear`.
- `estate/ops/static/phone/selina.js`, new: `selEye` and `selPage` (pure), then the wiring.
- `estate/ops/static/phone/selina.css`, new: her page's rules; no colour literal.
- `estate/ops/static/phone/phone.css`: her tokens, her palette and ground, the switch as one row, the `peer` state.
- `estate/ops/static/phone/phone.js`: `PH_FACES`; `phFace`, `phShow` and `phSend` take any face; presses whose act starts `sel-` go to `phSelinaAct`.
- `estate/ops/static/phone/index.html`: her name in the switch, the `ph-peer` layer, her log, the report sheet.
- `estate/ops/phone.py`: serves her two files; `peer_history`; `history` leaves out her talk and Gordon's.
- `estate/ops/dashboard.py`: the five routes and `_selina_report`.
- `evals/deterministic/test_phone_selina.py`, new: 19 tests. Three older tests updated for the third name and the new routes.
- Docs: decision 0132, PORT_LOG, architecture, handover.

## Decisions and why

- **Her page is a state of the one skeleton (`data-s="peer"`), not a second app,** so the key, the lock, the typed line and the toast are shared.
- **Her files are her own.** `phone.js` is 1,900 lines; her page adds about twenty to it.
- **The drawing is a pure function of the data,** so it can be tested without a phone.
- **Colours stay in the one token block.** The SVG takes its colours from classes, so `selina.js` holds none.

## Tried and dropped

- Running the pure drawing functions in node from the evals. This Mac has no node, and the existing node tests skip here. The evals pin the source instead; the browser check below is what exercised the drawing.
- A parsed route id in the handler (`self.path.rsplit`). The route guard allows only literal comparisons, so the id is read in `_selina_report`.

## Checked

- 3,914 deterministic evals pass; ruff is clean.
- In a browser at phone size against a stand-in Mac that runs the real `page.py` over a seeded temporary store: the eye, chips, an empty desk, thumbs on, swapped and cleared, a report opened and closed, an answer sent, the typed line and its history, and switching back to Alfred and Fox. A headline holding a script tag was shown as text. No console errors.

## Not done

- Not seen on his iPhone. VoiceOver not run. Reduced motion needs nothing: the page has no animation.
- "Talk to Selina" opens the typed line, not a call, until she has a voice.
- The stand-in Mac is a scratch script, not in the repo.
