# docs — what is in here

Start with [AGENTS.md](../AGENTS.md) at the repo root: it routes every kind of
change to the one file that covers it. This folder holds those files, sorted
into three groups.

## Start here

- [getting-started.md](getting-started.md) — install and the first run, with a
  check at the end of every step.
- [tour.md](tour.md) — the dashboard, things to try, the loop, graph workflows
  and skills.
- [status.md](status.md) — what works, what is known-broken, what is
  deliberately not built. Rewritten whole rather than appended to, so it
  cannot become a changelog. Read it before opening a PR.

## The rulebook

| file | what it answers |
|---|---|
| [context/conventions.md](context/conventions.md) | how much process a change needs, where capability goes, testing, git, scope |
| [context/writing-rules.md](context/writing-rules.md) | how we write docs, UI copy and commit messages |
| [context/gotchas.md](context/gotchas.md) | traps someone already stepped on |
| [PORT_LOG.md](PORT_LOG.md) | how this repo was derived from upstream: removals, renames, decisions |
| [RENAME_MAP.md](RENAME_MAP.md) | the approved rename map for the port |
| [backlog.md](backlog.md) | missing dashboard views and features, listed by Vinay |

## Reference — how the system works

| file | what it answers |
|---|---|
| [architecture.md](architecture.md) | the four pillars, and which file is which diagram box |
| [loop-vs-graph.md](loop-vs-graph.md) | when a turn needs shape, and why the loop never changes |
| [agent-graphs-design.md](agent-graphs-design.md) | the graph engine's design and its fail-open rule |
| [providers-registry.md](providers-registry.md) | adding a model provider: one table in `estate/providers.toml` |
| [workshop-playbook.md](workshop-playbook.md) | how Alfred codes in a `/workshop` turn: frame, slice, red-green-refactor, lean context, small diffs, review (decision 0011) |
| [benchmarks.md](benchmarks.md) | what has been measured, and how |
| [integrations.md](integrations.md) | voice, Apple, Google Calendar, MCP — all opt-in |
| [commands.md](commands.md) | every `alfred` and `make` command |
| [evals.md](evals.md) | the two kinds of eval, the release gate, traces and spend |
| [observability-v2.md](observability-v2.md) | the context ledger views: what each one shows, where its data comes from, and what question it answers |
| [interchange.md](interchange.md) | the Interchange map: the routes turns take through the harness, the stations no route uses, and charters |
| [roadmap.md](roadmap.md) | what is live, what is still a skeleton, upgrade paths |

## Alfred's own records

Alfred writes these himself in workshop mode, and
[architecture.md](architecture.md#alfreds-memory-of-himself) explains how they
are used.

- [decisions/](decisions/0001-self-memory.md) — one file per decision: what was
  chosen, why, and what came second.
- [journal/](journal/README.md) — one JSON file per workshop session, imported
  into `~/.estate/self/self.db` after its branch is merged.
- [reports/](reports/2026-12-08-overnight-build.md): build reports the owner
  read, kept as snapshots; `own_work` answers chat questions from them
  (decision 0027).

## Deliberately not in docs/

- [../examples/](../examples/README.md) — short runnable lessons about Alfred
  itself.

[conventions §6](context/conventions.md#6-examples) has the
rules for it.
