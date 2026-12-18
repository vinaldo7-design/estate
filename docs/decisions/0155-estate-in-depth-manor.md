# 0155: The Estate in depth, step 4 of 5: the Manor (Alfred)

## Frame

Alfred's in-depth page, the Manor's ledger, built inside the step 1 frame
(`estate/ops/indepth.py`, `views/indepth.js`) the way decisions 0146 and 0154
built the Precinct and the Wing. Its mockup is Alfred-4 (`.workshop-input/depth/`).
The page has seven sections and is filled from what the Estate keeps, all opened
read-only:

    traces/*.jsonl   Alfred's turns (agent "alfred" only; an untagged line is not his)
    usage.jsonl      tokens by model and turn (agent "alfred")
    routing.jsonl    the router's choices: route, sticky, escalated
    approvals.db     write approvals and their verdicts
    inbox.db         the inbox sorter's categories
    nudges.db        scheduled checks and nudges
    self/self.db     lessons and the journal
    state.db         facts (superseded), episodes, pending facts: the memory counts

The real settings replace the mockup's figures: `settings.max_iterations`
(ESTATE_MAX_ITERATIONS, default 15, not the mockup's 12), `model_router.STICKY_MINUTES`
(30, not 20), `model_router.TABLE` for the three routes and `budget` for the
turn's token and time limits.

The centrepiece ("How it works") opens his latest turn: its context assembled,
its loop step by step and its budget used, with a picker (`?pick=<turn id>`) for
others. Done means: the route `/api/indepth/manor` answers with seven sections,
`?pick=` opens another turn, an empty home answers every section None and writes
nothing, and the page draws each section from a fixture with every null field
reading "not recorded".

Alongside, the owner's rename (15:56 SGT): Donna's room is the Library, not the
Rooftop (room key `library`, routes, tokens, labels, docs); the Wing's room that
was the Library becomes the Reference room; Donna is the Estate's researcher by
day and by night, with the night run one of her jobs.

Files: new `estate/ops/indepth_manor.py`, `views/indepth-manor.{js,css}`,
`views/indepth-manor-works.{js,css}` and their three evals; changed `indepth.py`,
`dashboard.py`, `index.html`, `test_indepth_wiring.py`, the rename's files, docs.

## Chosen

The decision 0146 pattern, unchanged, built as four slices with `build_slices`:
manor-data, manor-sheet (prefix `idm`), manor-works (prefix `idwm`, since the Precinct holds `idw`) and
library-rename. The shell's `_filled` gains a Manor branch and the route gains
a literal `/api/indepth/manor?` branch.

The data contract (every count an int, every time an ISO string in UTC, anything
unrecorded None):

- `vitals`: `{"tiles": [{"key","label","value","unit","baseline"}]}`, twelve tiles
  in the mockup's order over the last 24 hours, with `baseline` the seven-day
  daily mean or None: turns, tool calls, tool fails, median turn (s), escalated,
  tokens, cache hit (%), memory hit (%), API dollars, approvals, mail sorted,
  claims ok (None: Gordon's claims are his page).
- `did`: `{"from","to","channels": [{"channel","count"}], "turns": [{"at",
  "channel"}], "routes": [{"route","count"}], "escalated","sticky",
  "logbook": [{"turn","at","channel","route","tools","tokens","seconds","outcome"}],
  "inbox": [{"category","label","count"}]}`.
- `works`: `{"turn": {"id","at","channel","seconds","route","model"}, "said":
  {"you","alfred"}, "context": [{"source","tokens","cached"}], "loop": [{"step",
  "in","cached","out","tool","ms","result"}], "totals": {"in","cached","out",
  "calls","failed"}, "budget": {"tokens","tokens_limit","seconds",
  "seconds_limit","steps","steps_limit","cached_pct","dollars"}}`.
- `over_time`: `{"days", "tools": [{"tool","calls","fail","p50_ms","p95_ms"}],
  "models": [{"model","turns","tokens","dollars"}], "cache": [{"day","pct"}],
  "dollars": [{"day","dollars"}], "memory": [{"day","hits","checks"}]}`.
- `learned`: `{"counts": [{"key","label","value","week_ago"}], "superseded":
  [{"before","after","at"}], "lessons": [{"text","status"}]}`.
- `handoffs`: `{"days","flows": [{"key","label","from","to","count"}],
  "approvals": [{"id","tool","verdict","minutes"}]}`.
- `rules`: `{"rules": [{"label","value"}]}` from `model_router`, `config`,
  `budget` and `scheduler`, never from the mockup.

Not recorded, so drawn as "not recorded" and listed in `gaps`: claims against
receipts on this page (Gordon's); time in each room per turn; a consolidation
run's own counts (candidates, merged, dropped), since it writes no run log; the
self card before and after; the shadow ladder's unasked count here; latency to
first word on a call; Donna's and Gordon's handoffs from Alfred as counts.

## Why

Two pages already follow this frame; a third shape would make the pages harder
to follow for a newcomer. Every store is opened with SQLite `mode=ro` through
`indepth_precinct.read_only`, so the page never creates `state.db`, `self.db`
or `nudges.db`. The settings come from the code, so a changed limit shows on
the page without an edit to it.

## Second choice

Reshaping the Traces page's data (`logbook.py`) for the centrepiece. It already
groups a turn's steps, but it reads every agent's lines and holds no seven-day
rollups, so the page would read two places for one figure and need a second
agent filter.
