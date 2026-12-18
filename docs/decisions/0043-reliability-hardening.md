# 0043: Reliability hardening from the 2026-12-08 audit

**Date:** 2026-12-09

## Why

The 2026-12-08 engineering audit scored reliability 7/10 and its phase 3
asked for hardening. The model arena (`estate/ops/arena.py`) had no test file
of its own; the judgment arena, the release gate and the canary each had one
thin file that pinned the happy path. Their edge cases (empty input, a broken
file, a judge that answers in the wrong shape, a failing subprocess) were not
pinned, and several crashed.

Five places in `estate/` also caught `Exception` and passed, so a failure left
no trace.

## Chosen

Spec: read each of the five modules, write a deterministic eval for every
behaviour no test reaches, and fix in the same commit any bug a new test
exposes. Give each silent `except Exception: pass` a `log.warning`, with an
eval where that is cheap. Files: `estate/ops/{arena,judgment_arena,
memory_arena,release_gate,canary}.py`, `estate/gateway/supervisor.py`,
`estate/memory/semantic/zep_store.py`, `estate/tools/mcp_client.py`, and new
or extended files in `evals/deterministic/`. Done means every new test passes
under `make eval`, with each bug fix pinned by a test that failed first.

Bugs the new tests exposed, each fixed:

1. `judgment_arena.race` with no judges picked built a
   `ThreadPoolExecutor(max_workers=0)` and raised after it had sent "start".
   It now answers `done` with an error before starting.
2. `judgment_arena._llm` on a reply that is JSON of the wrong shape (a bare
   string, a list, a `null` answer) raised `TypeError`, which fell through to
   the catch-all and failed the judge's whole column. It now counts as
   unparseable, as other bad JSON does.
3. `release_gate.gate` crashed on a `gate_cases.json` that is valid JSON but
   not an object (or whose `cases` is not an object). It is now read as no
   baseline.
4. `release_gate.releases` returned a non-object line from `releases.jsonl`,
   and the gate then crashed on `.get`. Only objects are kept.
5. `canary.run` stopped at the first fixture it could not read, without naming
   it. A broken or incomplete fixture is now a row with an `error`, the others
   still replay, and the exit code is 1.
6. `memory_arena.probe_sets` crashed on a probe file holding a JSON list (or a
   track that is not an object). It now skips them, as it skips unreadable
   files.

Silent catches given a warning: `arena.compare_stream`'s history write,
`GatewaySupervisor.shutdown` (now names the gateway), `ZepFactStore._ensure_user`
(quiet when the user already exists, a warning otherwise) and `MCPBridge.close`.

## Second choice

Turning every narrow catch in `estate/` into a logged one. The grep found
about thirty `except <specific>: pass` sites; nearly all are deliberate (a
client that hung up mid-stream, one bad line in a JSONL file, a cache write
that may fail). Logging them would make noise, not reliability. The one
broad catch left alone is `catalog.py`'s attempt to read an HTTP error's body:
the failure itself is still reported to the caller with its message, so
nothing is swallowed.

## Evals

- `evals/deterministic/test_model_arena.py` (new)
- `evals/deterministic/test_judgment_arena_race.py` (new)
- `evals/deterministic/test_release_gate_edges.py` (new)
- `evals/deterministic/test_canary_edges.py` (new)
- `evals/deterministic/test_swallowed_failures.py` (new)
- `evals/deterministic/test_memory_arena.py` (extended)
