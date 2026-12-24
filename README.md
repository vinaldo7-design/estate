# Estate

Estate is Vinay's personal, local-first agent harness: a house of four agents
(Alfred the butler, Fox the builder, Donna the researcher and Gordon the
inspector) with a terminal and browser front, built on one plain-Python loop, a SQLite memory, a set of tools and
gateways, and deterministic plus LLM-judge evals. Anthropic is the default model
provider; ten others can be switched in with one environment variable.

## Install

Python 3.11+ and [uv](https://docs.astral.sh/uv/). CPU only; no extra needed to run.

```bash
cd ~/code/alfred
uv venv && uv pip install -e '.[dev]'
cp .env.example .env          # then paste ANTHROPIC_API_KEY=... into .env
```

Optional extras: `[mcp]` (MCP servers), `[discord]`, `[whatsapp]`,
`[voice]`, `[gcal]`, `[tracing]`, `[eval]`. Alfred's one voice, the clone,
runs on a separate local server (docs/integrations.md).

## Run

```bash
uv run alfred                  # chat with Alfred in the terminal (`estate` does the same)
uv run estate dashboard        # browser dashboard on http://localhost:7777
uv run estate --help           # every command
uv run pytest evals/deterministic   # offline evals, no key needed
```

If port 7777 is busy, the dashboard takes the next free port and prints it.

## Where state lives

Everything Estate writes is under `~/.estate/` (or `$ESTATE_HOME`). A machine
whose memory is still in `~/.alfred/`, the folder's name before the rename, keeps
using it there until the folder is moved:

| Path | What |
|---|---|
| `state.db` | memory: facts, episodes, chat log, calendar (SQLite + FTS5) |
| `MEMORY.md`, `memory/` | a readable mirror of the facts, one file per fact |
| `SOUL.md` | the persona, written on first run; edit it freely |
| `traces/` | one JSONL trace per turn, per day |
| `traces/manifests/`, `traces/blobs/` | what each model call was sent: one line per call, and each block's text stored once under its hash |
| `traces/ablations/` | the result of every ablation run from the dashboard |
| `outbox/` | drafted messages |
| `mcp.json`, `.env` | connected MCP servers, and keys saved from the dashboard |

## Docs

[Getting started](docs/getting-started.md) · [Tour](docs/tour.md) ·
[Architecture](docs/architecture.md) · [Commands](docs/commands.md) ·
[Evals](docs/evals.md) · [Integrations](docs/integrations.md) ·
[Port log](docs/PORT_LOG.md) · [Backlog](docs/backlog.md) · [AGENTS.md](AGENTS.md)

## Licence

All rights reserved, see [LICENSE](LICENSE). The Estate started from
[waku-agent](https://github.com/ShenSeanChen/waku-agent) by Sean Chen: the parts that come
from it stay under the MIT licence. That notice, and those for the fonts and icons, are in
[THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES).
