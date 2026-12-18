# Roadmap

The whiteboard has boxes beyond the flagship scheduling task. This page says
which ones are live, which are still skeletons, and how each default upgrades
when you outgrow it.

## The boxes beyond the flagship task

These live in [`estate/tools/experimental.py`](../estate/tools/experimental.py),
off by default; `ESTATE_EXPERIMENTAL=1` registers them.

**Sub-Agents was removed** (decision 0072). `delegate_task` handed coding jobs
to pi. Lucius Fox (`/fox`, decision 0070) is now the house's only builder.

The rest are still deliberate **skeletons**: the intent is drawn so the diagram
maps to something, but nothing is over-promised. They report "coming soon",
and the dashboard's **Tools** tab lists them under **Coming soon**:

| Whiteboard box | Tool | Status |
|---|---|---|
| Sub-Agents | `delegate_task` | **removed** (decision 0072): Fox builds |
| Graph workflows | [`estate/graph/`](../estate/graph) | **live** behind `ESTATE_GRAPH_WORKFLOWS=1` — [triage-first turns](tour.md#graph-workflows) |
| Terminal tool | `run_command` | **live** — one shell command in a throwaway Docker container ([below](#the-terminal-tool)) |
| Browser tool | `browse_web` | skeleton — `search_web` already covers read-only lookups |
| Cron Job | `schedule_task` | skeleton — `make brief` + a system cron line covers it today |

A teaching repo's point is a readable core, so these come alive one at a time,
tested.

### The terminal tool

`run_command` ([`estate/tools/sandbox.py`](../estate/tools/sandbox.py)) runs
one shell command in a fresh container and removes the container when the
command ends. It needs Docker Desktop or OrbStack, and `ESTATE_EXPERIMENTAL=1`.

| Guard | Setting |
|---|---|
| network | none; `ESTATE_SANDBOX_NETWORK=1` gives it a network, and the Interchange map then marks it as touching untrusted content and an outbound channel |
| files | only the sandbox folder (`<home>/sandbox`, or `ESTATE_SANDBOX_DIR`), mounted at `/work`; files there survive between calls |
| root filesystem | read-only, with a 64 MB `/tmp` |
| privileges | the nobody user, every Linux capability dropped, no privilege escalation |
| limits | 512 MB memory, 1 CPU, 128 processes (`ESTATE_SANDBOX_MEMORY`, `ESTATE_SANDBOX_CPUS`) |
| time | 60 seconds a command (`ESTATE_SANDBOX_TIMEOUT`, at most 600); then the container is killed by name |
| image | `python:3.12-slim` (`ESTATE_SANDBOX_IMAGE`); pin a digest for a fixed environment |

Try it:

```bash
ESTATE_EXPERIMENTAL=1 uv run alfred
# "use run_command to work out the 40th Fibonacci number in Python"
```

**When Alfred itself runs in a container**, this tool needs the Docker CLI
and the host's Docker socket inside that container. A mounted socket can
start any container on the host, which is root on the host in all but name.
Decide that on purpose before mounting it, or run a rootless Docker or a
socket proxy that allows only `run` and `kill`.

## Upgrade paths

| Default (zero setup) | Upgrade | How |
|---|---|---|
| Mock calendar (ICS + SQLite) | Apple / Google Calendar | `ESTATE_APPLE_CALENDAR=1` (macOS) or `ESTATE_GOOGLE_CALENDAR=1` with `pip install -e '.[gcal]'` — the tool schema stays |

Facts stay in SQLite FTS5. The hosted fact stores (Supabase, Mem0, Zep,
LangMem) were removed in decision 0052: Alfred is local-first and none was used.
