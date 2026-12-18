# 0146: The Estate in depth, step 2 of 5: the Precinct (Gordon)

Date: 2026-12-11

## Frame

Step 1 (decision 0145) gave each of the four rooms an in-depth page with seven
empty sections. Step 2 fills Gordon's page, the Precinct's charge sheet, and
only his. Every figure is read from what the Estate already keeps, opened
read-only: his verdict store (`<home>/gordon/gordon.db`), the names of the
files in his `reports/` and `scorecards/`, the merge cards the review gate
wrote on (`<home>/approvals.db`), the trace and the usage ledger. A thing
nothing records is null and the page says "not recorded"; no sample figure is
typed anywhere. The golden-set eval group in the first design does not exist
and is dropped. Done means: the page draws from fixture stores, draws "not
recorded" from an empty or missing home, creates no file, and Gordon's wall
tests and the design-system tests stay green.

Files: `estate/ops/indepth_precinct.py` (new), `estate/ops/indepth.py`,
`estate/ops/dashboard.py`, `estate/ops/static/views/indepth.js`,
`indepth.css`, `indepth-precinct.js` and `.css` (new),
`indepth-precinct-works.js` and `.css` (new), `design/room-tokens.css`,
`index.html`, the evals named below and the docs.

## Chosen

One read-only data module for the room, two view modules, and the step 1
shell as the only wiring.

**Data.** `estate/ops/indepth_precinct.py` exposes
`sections(home, now=None, pick="") -> {"sections": {key: value}, "picker": {...}, "gaps": [...]}`.
It never calls `store.connect`, `store.record` or `store.path(..., writing=True)`:
it opens `gordon.db` and `approvals.db` itself with SQLite's `mode=ro`, and a
missing or unreadable file is None. `indepth.payload(home, room, pick="")`
calls it for the precinct and lays its values into the step 1 frame; the other
three rooms are unchanged. With no store, every section value is None.

The values, all JSON, every time an ISO string in UTC, every count an int,
every unrecorded thing None:

- `vitals`: `{"from", "to", "tiles": [{"key", "label", "value", "unit", "avg"}]}`.
  `value` is the last 24 hours, `avg` the daily mean of the 7 days before.
  Tiles: verdicts, pass, fail, cannot_tell, cannot_tell_rate (percent),
  by_code (percent decided by code), reviews, blocks (gate blocks), claims,
  drills, citations, inspections, turns (trace), tokens (usage ledger).
- `did`: `{"from", "to", "lanes": [{"check", "label", "marks": [{"at", "verdict"}]}],
  "recent": [{"at", "check", "label", "subject", "item", "verdict", "reason", "by"}]}`.
  One lane per check in the store's order; `by` is "code" or "judge";
  `recent` is the newest 40, newest first.
- `works`: the picked review or inspection, opened up.
  A review: `{"kind": "review", "subject", "pr", "at", "overall", "reason",
  "steps": [{"key", "label", "detail", "count"}],
  "lines": [{"n", "verdict", "reason", "by", "evidence": [...]}],
  "flags": [{"name", "raised", "evidence": [...], "reason"}],
  "gate": {"gate", "review", "status", "at"} or None,
  "duties": [...]}`. All four flags are listed, raised or not. The steps are
  the pack (not recorded: the pack is not kept, so `count` None), the lines
  code decided by a bound test, the lines left to the judge, the flags and
  the overall verdict.
  An inspection: `{"kind": "estate", "subject", "at", "overall", "reason",
  "segments": [{"item", "verdict", "reason", "evidence": [...]}],
  "report": file name or None, "duties": [...]}`.
  `duties` is the other four mechanisms, one each for claim, citation, drill
  and ladder: `{"check", "label", "decision", "last_at", "days",
  "counts": {"pass", "fail", "cannot_tell"}, "rows": [{"at", "subject", "item",
  "verdict", "reason"}]}` with the newest 8 rows; a check with no row has
  `last_at` None and empty rows.
- `over_time`: `{"days": 14, "duties": [{"check", "label", "runs", "verdicts",
  "pass", "fail", "cannot_tell", "cannot_tell_rate", "by_code"}], "total": {...same...},
  "nights": [{"day", "pass", "fail", "cannot_tell"}],
  "reasons": [{"reason", "count"}],
  "model": {"calls", "models": [{"model", "calls"}], "tokens_in", "tokens_out",
  "cached", "cache_hit", "p50_ms", "p95_ms", "cost_usd"} or None}`.
  `reasons` is the most common reasons given with cannot_tell. `model` comes
  from the trace's events tagged agent gordon and the usage ledger; a field
  the trace does not hold is None.
- `learned`: `{"changed": [{"check", "subject", "item", "was", "now", "at"}],
  "reports": [{"name", "day"}], "scorecards": [{"name"}]}`. `changed` is each
  (check, subject, item) whose newest verdict differs from the one before.
- `handoffs`: `{"days": 14, "flows": [{"key", "label", "to", "count"}]}`:
  verdicts on Fox's merge cards (pass and block, from approvals.db), words to
  Selina's score (citation verdicts), reports filed (files in `reports/`),
  and through Alfred to Mr Nair (None: nothing counts it).
- `rules`: `{"rules": [{"label", "value"}]}`, read from the code that enforces
  them: `profile.READS`, `profile.WRITES`, `store.VERDICTS`, `store.CHECKS`,
  `review.FLAGS`, his registry entry (calls nobody, persona cap) and the
  judge's model. Read-only here.
- `picker`: `{"unit": "review", "options": [{"id", "label"}], "picked": id or None}`.
  Options are his reviews (one per overall row of check review) and his
  inspections (estate rows batched by a ten minute gap), newest first, at
  most 30. An id is `review-<overall row id>` or `estate-<last row id>`. With
  no `pick`, or one that matches nothing, the newest is picked.
- `gaps`: one line for each thing the first design showed that nothing
  records, plus "Gordon's store is not there yet" when it is missing.

**Route.** `GET /api/indepth/precinct?pick=<id>` joins the literal paths in
`dashboard.Handler._indepth_get`; the query is split off before the literal
match, so the route eval still pins every path.

**View.** `indepth.js` keeps the one fetch, the one "not recorded" and the
picker, and gains `indDraw(room, key, fn)`: a room's module registers one
function per section, which takes the section's value and returns HTML. A null
value never reaches it. `indepth-precinct.js` registers vitals, did,
over_time, learned, handoffs and rules (names and classes start `idp`);
`indepth-precinct-works.js` registers works (names and classes start `idw`).
Each has its own stylesheet. A null field inside a value is drawn by
`indNone()`, so "not recorded" is still typed once.

**Colour.** Gunmetal and silver only. The drawings need two greys the room
did not have, so `room-tokens.css` gains `--room-precinct-line-strong` and
`--room-precinct-well`, and `indepth.css` hands them on as `--id-line-strong`
and `--id-well`. Verdicts are told apart by shape, as in the mockup: a solid
square passes, a crossed box fails, a hatched box cannot tell.

**Build.** Three slices with no file in common, built in parallel by the build
tree: the data module and its eval; the sheet (six sections) with its styles
and eval; the centrepiece with its styles and eval. Fox does the wiring, the
tokens, the shell's evals and the docs, and is the only committer.

## Why

- A module of its own keeps `indepth.py` free of any store, so its eval that
  bans `sqlite3` and `open(` there still holds, and steps 3 to 5 add a module
  each in the same shape.
- Opening the databases with `mode=ro` here, not through `store.verdicts`,
  matters: `store.connect` creates the folder and the file, and a page that
  only looks must not make a store.
- A registry of draw functions lets three workers build at once without
  sharing a file, and leaves the shell the only place that fetches.
- Reading the rules from the constants that enforce them means the page
  cannot say something the code does not do.

## Second choice

Reuse `estate/runtime/gordon/page.py`, the phone page's read side. It already
batches inspections and groups reviews, but it reads through `store.verdicts`,
which creates the store, it lives inside Gordon's package where his wall tests
count every import, and its shape is the phone's, not the seven sections.
Borrowing its batching rule and leaving it alone is smaller and safer.
