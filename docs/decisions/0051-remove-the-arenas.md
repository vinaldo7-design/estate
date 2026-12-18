# 0051: Audit cut 1 of 3, the arenas removed

**Date:** 2026-12-09

The owner asked for the arenas to be removed, in his words: "yeah remove the
arenas and do the other cuts". The audit scored leanness 5 of 10, and the three
dashboard races (model, memory and judgment) were the largest part of the
dashboard that none of his turns use.

Scope: the model arena (`arena.py`, `compare_history.py`, the Compare page,
`compare.js`), the memory arena (`memory_arena.py`, its probe file and cleaner)
and the judgment arena (`judgment_arena.py`, `judgment_cases.py`,
`judgment.js`), with their routes, pages, settings and the code that only
served them. Done means: no route, page link or module of the three remains,
what stays is untouched in behaviour, every doc the removal made false is
fixed, `make eval` is green, and it is one commit that reverts alone.

## Chosen

Delete the three arenas whole, and with them every kept module's part that
only served them:

- `judge.py`: only `arena.py`, `memory_arena.py` and its own test imported it.
  The release gate, the canary and the judge evals (`evals/judge/`) do not; the
  turn judge is `turn_evals.py`.
- `pricing.MODEL_CUTOFF` and `cutoff_for`: only the arena's cutoff column.
- `scoring.case_for_message`: only the arena matched a prompt to a case.
- The Models page's Jev key card: it saved through `/api/judgment-arena/key`.
  The key stays settable on the Connections page, where `integrations.py`
  already lists `TYPESAFE_API_KEY` for the slot gate.
- `"compare"` and `"memory-arena"` in `door.INTERNAL`.

Kept: `scoring.py` (used by `scripts/shootout.py`), `pricing.py` (receipt,
ledger, observability, scheduler, catalog, ablation), the Mem0, Zep, LangMem
and Supabase stores, and the `arena` install extra under its old name.

Pinned by `test_the_removed_arenas_stay_removed` (no route, handler, module or
rail link comes back) and `test_the_arena_only_knowledge_cutoffs_are_gone`, and
by the route pins in `test_dashboard_routes.py`, the network-caller table in
`test_dashboard_background_header.py` and the rail count in
`test_design_system.py`, each updated in this change.

## Why

Each arena was a benchmark page: useful for filming a comparison, never part
of a turn. Together they were about a fifth of the dashboard's routes and two of
its largest scripts, with their own JSONL scoreboards, their own key-saving path
and their own turn sources at the front door. `scripts/shootout.py` still
compares models from the terminal and `make eval-judge` still grades quality,
so the comparison itself is not lost, only the live page.

The release gate (`release_gate.py`) and the canary (`canary.py`) import
nothing from the arenas, so neither part had to stop.

## Second choice

Rename the `arena` extra to `memory-backends`, since the race it was named for
is gone. Not done: the name is in `uv.lock`, which the workshop cannot
regenerate (`uv` is not allowed), and a hand-edited lock risks `uv sync
--locked` failing. The extra's comment now says what it installs and why it
keeps the name. A rename is one line in `pyproject.toml` plus `uv lock` for the
owner, if he wants it.

## Gaps

- `.env.example` still lists `ALFRED_MEMORY_PROBES` (line 406). The workshop
  may not edit `.env.example`; the owner removes that line. The Mem0, Zep and
  LangMem help texts in `integrations.py` still mention a bake-off and a
  benchmark; they were left as they are because the generated block in
  `.env.example` must match them word for word.
- The JavaScript changes (rail, `main.js`, `models.js`) were checked by the
  deterministic evals that read the files; no browser test ran here (no node,
  no Playwright).
- Old `compare_history.jsonl` and `judgment_arena.jsonl` files in `~/.alfred`
  are not touched. They are now unread; the owner may delete them.
