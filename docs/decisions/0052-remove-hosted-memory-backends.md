# 0052: Audit cut 2 of 3, remove the hosted semantic-memory backends

**Date:** 2026-12-09

## Why

The 2026-12-09 audit scored leanness 5 of 10. Four semantic-memory backends
came over from the upstream port, each needing a hosted account: Mem0, Zep,
LangMem (an OpenAI embeddings bill, and Postgres to keep anything) and Supabase
pgvector. The owner runs none of them, nothing in his `.env` configures them,
and Alfred is local-first. He said yes to this cut in his own words on
2026-12-09: "yeah remove the arenas and do the other cuts".

Spec: facts live in SQLite FTS5 and nowhere else. Remove the four stores (the
owner deleted the files and their connection logos with `git rm`), their
branches in `estate/memory/__init__.py`, the `ALFRED_SEMANTIC_STORE` setting,
their four Connections cards in `estate/integrations.py`, the `supabase` and
`arena` install extras, and what only they needed: `FactStore.settle()` (a wait
for eventually consistent stores; SQLite returned True) and `env_or()` (a blank
form field guard written for Zep). Fix every doc and eval the removal makes
false. Keep, exactly as they behave today: the SQLite fact store, the Notion
episodic store, Shared Memory (the owner's own MCP server), Gmail, Calendar,
web search and the Claude plan route.

Done means: no code path can pick a hosted fact store, a deterministic eval
proves memory loads and searches with no hosted backend configured (and with a
stale `ALFRED_SEMANTIC_STORE=mem0` left in the environment), and `make eval` is
green.

## Chosen

Delete outright, no deprecation shim. `Memory` always builds a
`SqliteFactStore`. A leftover `ALFRED_SEMANTIC_STORE` in someone's `.env` is
ignored rather than an error: the facts it pointed at were in a hosted account
Alfred no longer talks to, and failing the whole agent over it would help
nobody. The `FactStore` protocol and its conformance suite stay, now run
against SQLite alone, because the contract still documents what the dashboard
and `manage_memory` rely on.

`brain.py` and `consolidation.py` had no backend branches. Their "Mem0" and
"Zep" mentions are research subjects in examples ("the competitors of mem0"),
not the stores, so they stay; so do the eval fixtures that research them.

The interchange map's `hosted_store` flag now reads the episodic store only
(Notion), since that is the one hosted store left.

## Why

Each backend was about 200 lines of code plus a Connections card, an extra,
docs and opt-in tests that never ran in CI. None served the owner. Keeping the
protocol costs a few lines and keeps the one store honest.

## Second choice

Keep the stores behind the `arena` extra, unadvertised. Rejected: code that
no test runs and no one uses rots silently, which is the leanness problem the
audit named.

## Gaps

- `uv.lock`, `sql/init_supabase.sql`, `docs/memory-backends-playbook.md` and
  the `.env.example` blocks were handled by hand in a follow-up commit, since
  the workshop cannot delete files, edit `.env.example` or run `uv lock`.
