# estate/ops — the Eval/LLM-Ops pillar

Everything here answers one of two questions: **what did the agent just do?**
(tracing, the dashboard) and **is it any good?** (turn evals, scoring, the
release gate). Nothing here is part of the agent loop — you can delete this
whole directory and alfred still runs. That's deliberate: ops observes, it never
participates.

`static/` has its own map — see [static/README.md](static/README.md) for the
frontend.

## Backend map

| File | Owns |
|---|---|
| `dashboard.py` | The stdlib HTTP server: routes, SSE, `collect()`. Serves everything below. |
| `browser_agent.py` | The ONE shared `Alfred` behind the browser gateway + its dated chat session. |
| `catalog.py` | What models a provider can serve + your pinned `provider:model` shortlist. |
| `pricing.py` | `$/M` rate tables and the spend ledger summary. |
| `settings_api.py` | Reading the live config, and swapping provider/model without a restart. |
| `scoring.py` | Deterministic completion scoring for `scripts/shootout.py` — did the right tool fire, with the right args? |
| `coding_eval.py` | The coding battery `scripts/shootout.py` runs through pi. |
| `tracing.py` | The JSONL trace writer every gateway appends to (+ optional OTel). |
| `interchange.py` | The Interchange map: each turn's route through the harness, read from the trace; lines, fares, the layout, and charters with their audit. |
| `release_gate.py` | `make gate`: deterministic must pass, judge must clear the threshold. |
| `brief.py` | The morning brief. |

## Which way the arrows point

```
dashboard  ──→  pricing                    scoring (scripts/shootout.py)
    │                        ↑
    ├───────→  settings_api ─┼─→  catalog  ──→  pricing
    │                        │
    └───────→  browser_agent ┘        (settings_api also rebuilds the agent)
```

One rule keeps this readable: **arrows never point back up.** `catalog` doesn't
know settings_api exists; `pricing` doesn't know anything exists. If you find
yourself needing an import that reverses one of these arrows, the function is
probably in the wrong file.

`dashboard.py` is the only module that knows what an HTTP request is. Everything
else takes plain Python arguments and returns plain dicts — which is why they're
testable without starting a server, and why `evals/deterministic/` can call them
directly.

## The one global

`browser_agent` holds a module-level agent shared by every browser tab, because
the dashboard is multi-threaded and long-lived in a way the CLI is not. Two
callers mutate it (`dashboard` builds it on the first chat, `settings_api`
rebuilds it on a provider switch), so **import the module, not the name**:

```python
from estate.ops import browser_agent
browser_agent.current()          # sees a later swap
```

```python
from estate.ops.browser_agent import _agent   # frozen at None forever
```
