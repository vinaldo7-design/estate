# AGENTS.md — read this first

Estate is Vinay's personal, local-first agent harness: one loop, one memory,
one dashboard, and evals around them. It is a port of an MIT upstream project
(see [docs/PORT_LOG.md](docs/PORT_LOG.md)). Keep it **clear, honest code a
newcomer can follow**.

This file is for everyone who changes the repo, human or coding agent. A test
caps it at 100 lines, so the detail lives in the files it points to.

## Before you… read…

| Before you | Read |
|---|---|
| run Estate for the first time | [docs/getting-started.md](docs/getting-started.md) |
| remove or rename anything | [docs/PORT_LOG.md](docs/PORT_LOG.md), and add your change to it |
| start anything non-trivial | [docs/status.md](docs/status.md): what works and what is known-broken |
| decide how much process a change needs | [conventions §2](docs/context/conventions.md#2-how-much-process-a-change-needs) |
| add capability (tool, gateway, provider, store) | [conventions §3](docs/context/conventions.md#3-where-new-capability-goes-the-footprint-ladder), the footprint ladder |
| add a skill | [CONTRIBUTING.md](CONTRIBUTING.md): no Python needed |
| add a tool | the `new-tool` skill in `.claude/skills/new-tool/` |
| touch the loop, memory, graph engine or a tool contract | [docs/architecture.md](docs/architecture.md), then conventions §2 |
| add a dashboard view | [estate/ops/static/views/README.md](estate/ops/static/views/README.md) |
| change dashboard JavaScript or CSS | [estate/ops/static/README.md](estate/ops/static/README.md) |
| note a missing view or feature | [docs/backlog.md](docs/backlog.md) |
| write a doc, UI copy, a commit message or a SKILL.md | [docs/context/writing-rules.md](docs/context/writing-rules.md) |
| hit something surprising | [docs/context/gotchas.md](docs/context/gotchas.md), and add it if it is missing |

## Hard rules

1. **Never wipe runtime data without asking.** Anything that clears `~/.estate/`,
   `~/.alfred/` or `./.estate/` (memory, calendar, chat log, traces, the `usage.jsonl` spend
   ledger), `scripts/demo_seed.py` included, needs Vinay's explicit yes right
   before each run. A yes never carries over to the next run.
2. **Never touch secrets in `estate/`:** no hidden network calls, nothing reads
   or sends `.env` or keys beyond the configured provider, and nothing runs at
   install time.
3. **No new default dependency.** The core is stdlib plus the Anthropic and
   OpenAI clients. Anything else goes behind an extra (`[voice]`, `[discord]`).
   This machine is a CPU-only Intel Mac: no GPU or local-model dependencies.
4. **Every behaviour change gets a deterministic eval** in `evals/deterministic/`
   (0/1, offline). A bug fix adds the case that would have caught it.
5. **The loop in `estate/loop/agent.py` is not modified without an eval** that
   shows what the change does.
6. **Deterministic and judge evals never mix.** `evals/deterministic/` needs no
   key and no network; anything scored by a model goes in `evals/judge/`.
7. **Nothing under `estate/` or `evals/` imports from `examples/`.**
8. **No emojis** in the dashboard, CLI output or docs prose.
9. **Fix the doc your change makes false,** in the same commit.

## What CI blocks

The `validate` workflow runs on every push. Each of these fails it:

| Blocked | Checked by |
|---|---|
| a `uv.lock` change without a `pyproject.toml` change | a step in `.github/workflows/validate-skills.yml` |
| a lint error in `estate/`, `evals/` or `scripts/` | `ruff check` |
| a skill that fails validation | `scripts/validate_skills.py` |
| a skill that loads on everyday or another skill's messages | `evals/deterministic/test_skill_triggers.py` |
| `.env.example` out of step with the integrations registry | `scripts/generate_env_example.py` |
| a colour literal, a raw size or an old token name in the dashboard | `evals/deterministic/test_design_system.py` |
| a new file over 800 lines, function over 80 lines or dead name in `estate/` (old ones are listed in `size_baseline.json`, which only shrinks) | `evals/deterministic/test_size_limits.py` |
| a second version number | `evals/deterministic/test_version.py` |
| this file over 100 lines, a broken rulebook link, an unindexed doc, an import from `examples/`, an emoji in the rulebook or README, a module-level name defined twice | `evals/deterministic/test_rulebook.py` |
| any other failing deterministic eval | `pytest evals/deterministic` |

The judge evals in `evals/judge/` need an API key, so `make gate` runs them
locally and CI does not.

## Commands

`make run` · `make dashboard` (localhost:7777) · `make voice` · `make trace` (Phoenix, 6006)
`make eval` · `make eval-changed` · `make gate` (deterministic + judge) · `make lint` · tests live in `evals/`, not `tests/`
