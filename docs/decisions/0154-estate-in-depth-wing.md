# 0154: The Estate in depth, step 3 of 5: the Wing (Fox)

## Frame

Fox's in-depth page, the Wing's drawing set, built inside the step 1 frame
(`estate/ops/indepth.py`, `views/indepth.js`) the way decision 0146 built the
Precinct. Its mockup is Fox-4 (`.workshop-input/depth/`). The page has seven
sections and is filled from what the Estate keeps, all opened read-only:

    state.db         jobs and slices (agent 'fox'), with the token columns of 0151
    usage.jsonl      tokens by model, for the model split
    traces/*.jsonl   Fox's turns, for the stages' calls and failures
    approvals.db     the merge cards (ship.MERGE_TOOL)
    gordon/gordon.db Gordon's review verdicts on Fox's PRs
    self/self.db     the recipes (skills rows with a ladder status)
    agents/fox/audits/  the overnight audit reports, by name

The centrepiece ("How it works") opens one job as its build tree: the latest by
default, another through the picker (`?pick=<job id>`). Done means: the route
`/api/indepth/wing` answers with seven sections, `?pick=` opens another job, an
empty home answers every section None and writes nothing, and the page draws
each section from a fixture with every null field reading "not recorded".

Files: new `estate/ops/indepth_wing.py`, `views/indepth-wing.{js,css}`,
`views/indepth-wing-works.{js,css}` and their three evals; changed
`indepth.py`, `dashboard.py`, `index.html`, `room-tokens.css`, `indepth.css`,
`test_indepth_wiring.py`, docs.

## Chosen

The decision 0146 pattern, unchanged: one data module (`indepth_wing.py`) with
`sections(home, now, pick)` returning `{"sections", "picker", "gaps"}`, one
sheet script for six sections (prefix `idf`) and one centrepiece script for
"works" (prefix `idx`), each with its own sheet. The shell's `_filled` gains a
Wing branch and the route gains a literal `/api/indepth/wing?` branch.

The data contract the scripts draw from (every count an int, every time an
ISO string in UTC, anything unrecorded None):

- `vitals`: `{"tiles": [{"key","label","value","unit"}]}`, fourteen tiles in the
  mockup's order: jobs moved 24 h, went live 24 h, waiting on you, slices built
  24 h, first-time pass, step-ups 24 h, auto roll backs, build time 24 h, tokens
  24 h, API-equivalent dollars 24 h, cache hit 24 h, builders now, tests added
  24 h, recipes proven.
- `did`: `{"from","to","lanes": [{"job","label","status","start","end","by"}],
  "moves": [{"at","job","move","why"}], "statuses": [{"status","share",
  "entered","total_min","median_min"}]}`.
- `works`: `{"job": {...}, "slices": [{"name","files","done","test","model",
  "rungs","steps","minutes","step_ups","verdict","reason","tokens","started_at",
  "ended_at"}], "recipe", "review": {"verdict","reason","at"} | None,
  "card": {"status","at","pr"} | None, "ship": [{"step","state","at"}],
  "spend": [{"stage","model","tokens","dollars"}]}`.
- `over_time`: `{"days", "stages": [...], "models": [{"model","tokens",
  "cached","dollars"}], "rungs": [{"model","slices","merged","back"}]}`.
- `learned`: `{"recipes": [{"name","status","stale"}], "audits": [{"name","day"}]}`.
- `handoffs`: `{"days","flows": [{"key","label","from","to","count"}]}`.
- `rules`: `{"rules": [{"label","value"}]}` from `jobs`, `tree` and `pool`.

Not recorded, so drawn as "not recorded" and listed in `gaps`: time in each
status (only started, updated and ended times are kept, no transitions); the
builder pool's use over time; tests added and the suite's growth; flaky tests;
the smoke check; release notes; the Drafting room's plan tokens apart from the
job's; auto roll backs as a count; Donna's requests from Fox.

## Why

Steps 1 and 2 proved the frame; a third shape would make the pages harder to
follow for a newcomer. Reading the job board directly with SQLite `mode=ro`
keeps the page from ever making a `state.db`, which `jobs.ensure` would do.
Recipes are read from `self.db` with `mode=ro` rather than through
`SelfMemory`, which opens the store for writing.

## Second choice

Reading the Builds page's data (`buildboard.py`) and reshaping it. It already
reads jobs and slices, but it opens through helpers that may create the store,
and it holds none of the seven-day rollups, so the page would read two places
for one figure.
