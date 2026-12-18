# 0042: Leanness follow-up from the 2026-12-08 audit

**Date:** 2026-12-09

## Why

The 2026-12-08 engineering audit scored leanness 5/10. Two pieces of dead
weight were named:

1. `estate/ops/workshop_stats.py` kept its own trace reader (`read`), a second
   copy of what `observability.read_events` has done since PR 17: the shared,
   incremental reader the dashboard and observability use.
2. The `langmem` package in the `arena` extra of `pyproject.toml` is never
   imported.

## Chosen

One commit each.

1. `workshop_stats.read` becomes a thin call to `observability.read_events`.
   Its callers (`proposals.py`, `reflector.py`, the dashboard page and
   `make workshop-stats`) keep the same function and get the cached reader.
   Nothing they do changes an event dict, which the cache requires.
2. Only the `langmem>=0.0.30` requirement goes. Grep found that
   `estate/memory/semantic/langmem_store.py` IS imported (by
   `estate/memory/__init__.py` when `ALFRED_SEMANTIC_STORE=langmem`, and by the
   conformance eval). It needs only `langgraph`, which stays in `arena`, so
   the store file and its integration stay.

Behaviour differences of the shared reader, stated:

- A last line with no newline yet is read on the next call, once its newline
  lands. The tracer ends every line, so real traces read the same. One eval
  fixture (`test_self_retro.py`) wrote a trace with no final newline and now
  ends its lines as the tracer does.
- A file that is not UTF-8 is skipped and reported, where the old reader
  decoded it with `errors="replace"`. The tracer refuses to write such files.
- Only JSON objects are kept; the old reader kept any JSON value, which would
  have crashed `summarize`.

`uv.lock` is left as it was: the workshop cannot run `uv`. The owner runs
`uv lock` after merging, which drops `langmem` and the packages only it needs.

## Second choice

Giving `read_events` a mode that parses an unterminated last line, to keep
the old reader's behaviour exactly. That changes the shared reader for every
caller to serve one hand-written test fixture, and a half-written line is the
case the wait exists for.

## Evals

`evals/deterministic/test_workshop_stats_reader.py` pins that the rows
`summarize` and `payload` give are the same through the shared reader as from
the events written (with a bad line and a bare number in the file), that an
unterminated line waits for its newline, and that a read fills the shared cache.
