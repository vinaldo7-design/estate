# 0013: Trace and observability upgrades

**Date:** 2026-12-08

## Chosen

Component upgrades, turn 2 of 11. Every later change is measured with these,
so they come before the changes they measure. Research: the OpenTelemetry GenAI
semantic conventions (agent and tool spans, still "Development"); Langfuse and
Phoenix (sessions, filtering by cost, latency and errors, datasets made from
production traces).

Trace (`estate/ops/tracing.py`, `estate/ops/observability.py`, `estate/memory/__init__.py`, `estate/app.py`):

1. **GenAI names.** Every `llm` line also carries `gen_ai.operation.name`
   (`chat`), `gen_ai.request.model`, `gen_ai.usage.input_tokens` and
   `gen_ai.usage.output_tokens`; every `tool` line also carries
   `gen_ai.tool.name`. The old keys (`model`, `usage.in`, `tool`) stay. The
   OTel export already maps through `observability.GENAI`, and now also sends
   whatever `gen_ai.*` key the line holds.
2. **Memory and gate as events.** The `gate` event gains the gate's `query`.
   Every retrieval writes one `memory_query` event per store (`facts`,
   `episodes`) with the query, `top_k`, the hit count and `hit_ids`, and one
   `memory_injected` event with the ids and the characters that entered the
   prompt. Both are written whether or not the context manifest is on.
   Facts and episodes are plain strings with no id, so a hit id is the first
   10 hex digits of the SHA-256 of its text: the same memory gets the same id
   in every turn, and no memory text is copied into the new events.
3. **Config hash.** `turn_start` gains `config_hash` (12 hex digits) and
   `model`. The hash covers the soul file, the tool schemas, every installed
   skill's name and body, and the model; the clock line and per-turn memory
   are left out, so the same config gives the same hash.

Observability (`estate/ops/trace_search.py` new, `estate/ops/observability.py`, `estate/ops/ledger.py`, `estate/ops/golden.py`, `estate/ops/dashboard.py`, views):

4. **Trace search.** `GET /api/traces/search?q=&tool=&errors=1&since=` reads
   `traces/*.jsonl` and returns matching turns, newest first. A Trace search
   view (`views/trace-search.js`, prefix `trs`) at `#trace-search`.
5. **Slow-turn explainer.** `GET /api/turns/<id>/time` splits a turn's
   latency into gate, model, tools, subagents and waiting (the rest). A bar on
   the turn page.
6. **Promote to eval.** `POST /api/turns/<id>/promote` writes the turn as a
   golden fixture candidate to `evals/deterministic/golden/pending/`, with the
   same refusals as `alfred golden save` plus the reply text. The replay eval
   reads only `golden/*.json`, so a candidate is never replayed until the
   owner moves it up.
7. **Failure signals.** Each row of `/api/turns` gains `loop_guard` (calls the
   loop guard refused), `tool_errors`, `declined` (approvals declined for the
   turn) and `thumb` (`down` when the owner gave a thumbs down). The Turns
   page shows them as columns with a filter per signal.
8. **By config.** The Observability page's Turns tab gains one table: turns,
   median latency, median tokens and failure count per config hash.

Done means: each item has a deterministic eval, `make eval` is green, and the
docs that each change makes false are fixed.

## Why

- **Add, never rename.** Old trace readers (`describe`, `ledger`, the
  interchange map, the reflector) read `model`, `usage` and `tool`. Adding the
  semconv names beside them costs about 120 characters a line and breaks
  nothing; renaming would have needed a migration of every trace already on
  disk.
- **Hit ids from a content hash** rather than adding id columns to the fact
  and episode stores: five fact backends answer `search()` with strings, and
  the hash needs no change to any of them.
- **Config hash on `turn_start`** rather than a separate event: a search, a
  grouping or a diff reads it from the line every turn already starts with.
- **Search reads the JSONL files directly**, no index: a home has tens of
  files and the existing pages read them whole already. An index is the
  upgrade if the measured time grows.
- **Pending fixtures in a sub-folder** rather than a flag inside the file: the
  replay's glob already ignores sub-folders, so a candidate cannot turn
  `make eval` red, and keeping it is one `git mv`.

## Second choice

- Rename the trace keys to the semconv names and migrate old files: rejected,
  it rewrites the owner's data and every reader at once.
- An SQLite index over the traces for search: kept for later, if the search
  time grows past what a page load can carry.
- The `memory_query` and `memory_injected` kinds as Interchange stations:
  they are evidence for the gate audit, so the map lists them under
  NO_STATION and the gate stays the one station for retrieval.

## Measurements

| Item | Before | After |
|---|---|---|
| gen_ai keys on an `llm` line | 1 | 4 |
| gen_ai keys on a `tool` line | 3 | 4 |
| memory hit ids in the trace with the manifest off | 0 | one per hit |
| `turn_start` fields | 3 (type, turn_id, user_message) | 5 (+config_hash, model) |
| Ways to find a turn by tool or error | open each turn | one query |
| Steps to keep a turn as a fixture | 2 (copy the id, run `alfred golden save`) | 1 click |
| Failure signals on the Turns list | 0 | 4 |
| `make eval` | 2177 passed, 0 failed, 64.9 s | 2202 passed, 0 failed, 66.6 s |
| Characters added to an `llm` line by the GenAI keys | 0 | about 120 |

## Review

The reviewer read the routes, golden.py, gated_retrieve, trace_search.py and
the Turns signals and found no bug. It confirmed that the promote POST passes
the Origin and Content-Type check first, that the turn id cannot escape the
pending folder, and that no memory text reaches the new events. Open nits,
left as they are: a tool output that happens to start with "Refused" counts as
a failure in search and By config (the same rule golden.py uses), and a wrong
verb on /api/turns/<id>/ answers 200 with ok false rather than 404.
