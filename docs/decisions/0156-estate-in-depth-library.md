# 0156: The Estate in depth, step 5 of 5: the Library (Donna)

Date: 2026-12-11. Status: accepted.

## Frame

Donna's in-depth page, inside the step 1 frame (decision 0145): the seven
sections of `/#indepth/library`, filled from her own store (`<home>/oracle/`:
`oracle.db` and `briefs/`) and from the traces tagged agent `oracle`, all opened
read-only. The centrepiece ("How it works") opens her latest night run and a
picker opens any of the last thirty. A figure nothing records is `None`, drawn
"not recorded", and has a line in `gaps`. Done means: the three slices' evals
pass, the route takes `?pick=`, `make eval` and `make lint` are green apart from
the one failure that was there before, and no private item shows more here than
on her own page (`estate/runtime/oracle/page.py`).

Files: `estate/ops/indepth_library.py`, `estate/ops/static/views/indepth-library.{js,css}`,
`estate/ops/static/views/indepth-library-works.{js,css}`, three eval files, and
the wiring (`indepth.py`, `dashboard.py`, `index.html`, the wiring and data
evals, the docs).

## Chosen

Three slices built side by side, then wired by Fox, as in steps 2 to 4.

`indepth_library.sections(home, now=None, pick="")` returns
`{"sections": {...}, "picker": {...}, "gaps": [...]}`. It exposes `NO_STORE`
(the one gap line when `oracle.db` is not a file or holds no night run, with
every section `None`) and `ALWAYS_GAPS` (a tuple of lines for what is never
recorded). It never calls `store.connect`, `store.rows` or any helper of hers
that does (those create the store): it opens `oracle.db` with
`indepth_precinct.read_only` and runs its own SQL, and it tolerates a missing
`feedback` table and a missing `topic` column. Her constants are imported from
her modules, never retyped.

The picker: `{"unit": "night run", "picked": "<run id>", "options": [{"id": "<run id>", "label": "<day>, <status>"}]}`,
night runs newest first, at most 30. `pick` that matches no option opens the latest.

Every key below is always present; a value is `None` when it is not recorded.
Times are ISO strings in UTC. Tokens are the run row's own count.

    vitals    {"tiles": [{"key", "label", "value", "unit", "baseline"}]}
              the latest night run against the mean of up to seven night runs
              before it. Keys, in order: finished (value an ISO time, unit
              "clock", baseline None), run_minutes, tokens, pages, searches,
              refusals, reader_turns, findings, repeats, kept, requests_filed,
              cache_hit, dollars, sourcing.
    did       {"run": {"id", "day", "status", "started", "ended", "minutes",
                       "tokens", "budget", "budget_pct", "window": [from, to],
                       "briefed", "note"},
               "stages": [{"key", "label", "from", "to", "minutes", "tokens"}] | None,
               "desks": [{"desk", "title", "state", "found", "kept"}],
               "log": [{"at", "stage", "what"}] | None}
              for the picked run. `budget` is what that night's brief file says
              ("Tokens: x of y"), never today's setting. `state` is the run
              note's word for the desk (ran, empty, capped, off). `log` is at
              most 40 trace entries, newest first; `what` is a label made by
              code from the trace's kind and tool name, never a prompt, a
              query or a page's text.
    works     {"run": {"id", "day", "status"},
               "plan": {"ledger_rows", "topics", "requests_due", "tasks": [{"task", "desk"}] | None},
               "readers": {"rows": [{"task", "desk", "started", "minutes", "searches",
                                     "pages", "found", "tokens", "refused"}] | None,
                           "total": {"tasks", "searches", "pages", "found", "tokens", "minutes"} | None,
                           "budget": {"desk": int, "request": int | None}},
               "refusals": [{"at", "task", "reason"}] | None,
               "finding": {"desk", "title", "claim", "source_url", "source_type",
                           "quote", "published"} | None,
               "scoring": {"rows": [{"n", "desk", "title", "claim", "source_type",
                                     "score", "fate", "item", "private", "reason"}],
                           "counts": {"brief", "shelf", "dropped"},
                           "parts": None},
               "filed": {"alfred", "fox", "private", "ledger", "shelf", "brief_file"},
               "requests": [{"id", "asker", "kind", "question", "status", "tokens", "at"}],
               "wildcards": {"sent", "cap"} | None}
    over_time {"nights": [{"id", "day", "status", "minutes", "tokens", "budget_pct",
                           "findings", "kept", "ended"}],     the last 14 night runs, oldest first
               "stages": [{"key", "label", "calls", "failed", "p50", "p95", "tokens"}] | None,
               "tools": [{"tool", "calls", "failed", "p50", "p95"}] | None,
               "models": [{"model", "tokens", "share"}] | None,
               "cache_hit", "dollars", "share_of_daily"}
    learned   {"stores": [{"key", "label", "before", "after"}],
               "patterns": [{"topic", "weeks", "this_week", "label"}] | None,
               "thumbs": {"since", "desks": [{"desk", "title", "up", "down"}]} | None,
               "sourcing": None,
               "predictions": [{"prediction", "made", "check_by", "outcome"}] | None}
    handoffs  {"in": [{"key", "label", "count"}], "out": [{"key", "label", "to", "count"}]}
    rules     {"rules": [{"key", "label", "value", "source"}]}

The budgets: the reader's search budget is `reader.MAX_WEB_CALLS` and a
request's is whatever her code passes for a request, read from the code (None
if it has none of its own). The night budget rule is `night.budget()`, with
`SHARE_OF_DAILY` and the `ORACLE_NIGHT_TOKENS` name. The mockup's 12 and 20,
54% and $67 are not copied: cache hit and dollars are computed from the trace
usage of agent `oracle` when it holds cached and priced tokens, else None.

Private items. A finding is private when its brief item has `private = 1`, or
its desk is one her editor marks private (the default of `editor.items`'
`private_desks`). Her own page shows, for a private item, its desk, headline,
why it matters, what it rests on and the word "private", and it shows nothing
of a finding that was not briefed. So for a private row the scoring table
carries `private: True`, `claim` set to the brief item's headline when it was
briefed and None otherwise, and `source_type` None; `works.finding` is never a
private one; no source URL or quote of a private finding leaves the module. A
privacy refusal carries its time, task and reason, never the query. Requests
are the same rows her page shows (not cancelled, `page.REQUESTS` at most).

The page: `indepth-library.js` draws vitals, did, over_time, learned,
handoffs and rules with `indDraw("library", key, fn)`; `indepth-library-works.js`
draws works. The scoring table and the reader table are folded by default
behind a "Show all" control (a `<details>` with a `<summary>`, so it is a
keyboard control with no script), each showing its counts while shut. Colours
come from `--id-*` and `--room-library-*` tokens only. Function prefixes `idl`
(sheet) and `idlw` (works).

## Why

- The same split as the three rooms before it, so the frame, the route and the
  evals need one more branch each and no new idea.
- Her store helpers create the store on first use; a page that only reads must
  not, so the module carries its own read-only SQL.
- The contract is fixed here, so the data and the two drawings can be built at
  once and still meet.
- A per-night budget is read from that night's brief file because the run row
  does not hold it; today's setting would misstate an old night.

## Second choice

Reuse `page.data(home)` and add to it. It already applies her privacy rule, but
it creates the store, reads only the latest run, and holds none of the scoring
or trace figures; widening it would change her phone page's route for a
dashboard page's sake.

## Not recorded (listed on the page as gaps)

The score's three parts (only the total is kept), a prediction's outcome,
Gordon's sourcing verdicts (they are on his page), the per-task search query,
and whatever the `oracle` traces turn out not to hold (stage times, pages,
searches, refusals, cache hit, dollars): each is None with a gap line.
