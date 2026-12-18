# Full agents build log: step 5, Gordon's page on the phone

Step 4 is the extra requests they answer by name (decision 0123), on its own branch.

## Goal

Build Gordon's phone page from the design Mr Nair locked: silver and white on gunmetal, the sight, failing now, builds, all checks, drills, the permission ladder and spend, all from his record.

## What changed, file by file

- `estate/runtime/gordon/page.py`, new: `data(home, now)`. Read only.
- `estate/runtime/gordon/estate.py`: `usage_by_agent` split out of `spend`, so the page and the spend check count tokens the same way.
- `estate/ops/static/phone/gordon.js`, new: `gorSight` and `gorPage` (pure), then the wiring.
- `estate/ops/static/phone/gordon.css`, new: his rules; no colour literal.
- `estate/ops/static/phone/peers.js`, new: `PH_PEERS` and the `phPeer*` functions, moved out of `selina.js`.
- `estate/ops/static/phone/selina.js`: registers itself in `PH_PEERS`; its own load, open and act are `selLoad`, `selOpen`, `selAct`.
- `estate/ops/static/phone/selina.css`: the rules the two pages share now name both; the bottom bar is `.ph-peerbar`.
- `estate/ops/static/phone/phone.css`: his nine tokens (`--ph-g-*`), his palette and ground.
- `estate/ops/static/phone/phone.js`: his face in `PH_FACES`; a press goes to `phPeerAct`; `peer-jump`.
- `estate/ops/static/phone/index.html`: his name in the switch, the jump button, the three new files.
- `estate/ops/phone.py`, `estate/ops/dashboard.py`: serve the files; `GET /phone/api/gordon` and `/phone/api/gordon/chat`.
- `evals/deterministic/test_phone_gordon.py`, new: 15 tests. Four older tests updated for the fourth name and the new routes.
- Docs: decision 0124, PORT_LOG, architecture, handover.

## Decisions and why

- **Seven segments are groups, not rows.** The inspection writes eight rows and three more per live build. See decision 0124.
- **Only the newest inspection is drawn.** Rows written within ten minutes of the newest row are one inspection. An inspection over 30 hours old is headed "Last inspection" with its day.
- **The shared plumbing moved to `peers.js`** rather than being copied, so a third page of this kind is one entry in `PH_PEERS`.
- **The jump button belongs to the bar, not to his page.** Selina's page hides it.

## Dead ends

- The first failing list said "Dead code: dead code". A row whose item is its segment's name now shows the name once.
- The talk button used the bracket-corner class, which drew stray corners beside the jump button. Both buttons use the cut-corner class.

## Verification

- `pytest evals/deterministic`: 3,941 passed, 229 skipped. `ruff check`: clean.
- In a browser at 375 by 812 against a seeded record: the sight drew seven segments with two crossed and one hatched, the centre read 2, the jump button read "3 failures" and scrolled to Failing now, a build opened to its lines, a reason holding `<b>` showed as text, the typed line showed his talk, and switching to Selina hid the jump button and showed her eye and her talk. No console errors.
- Not done: a real handset, and a live inspection on the plan.

## Handover to Fox

- A new page of this kind: write `<name>.js` that adds itself to `PH_PEERS`, add the face to `PH_FACES`, give it a `--ph-<letter>-*` palette, and serve its files from `phone.FILES` and `dashboard.PHONE_FILES`.
- `gordon/page.py` must stay read only. A test fails if it records a verdict or runs a command.
- The verdict marks use one colour on purpose. Do not add a red or a green.
