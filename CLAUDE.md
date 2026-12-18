@AGENTS.md

# Conventions for Claude Code sessions in this repo

- **Keep the port log current.** Any removal or rename, of a file, an
  identifier, an env var or a dashboard view, gets a line in
  [docs/PORT_LOG.md](docs/PORT_LOG.md) in the same commit: what changed, old →
  new, and why. Vinay learns the codebase from that log.
- **The loop is guarded.** Do not modify `estate/loop/agent.py` without an eval
  in `evals/deterministic/` that pins the behaviour you are changing.
- **Deterministic and judge evals never mix.** Offline 0/1 checks live in
  `evals/deterministic/`; model-scored checks live in `evals/judge/`. A test
  never does both.
- **New dashboard views go in their own module** under
  `estate/ops/static/views/` (see its README), so the overview stays modular.
  Do not grow `js/views.js` with new pages.
- **Mechanical first.** Upstream logic is kept as it was unless a brief says
  otherwise. Ask before refactoring or "improving" it.
- **Ask, don't guess,** on anything ambiguous, especially licences.
- Use `uv` and Python 3.11+. This runs on a Mac Studio: Apple M5 Max (arm64),
  18-core CPU, 40-core GPU, 64 GB unified memory. Local models run natively on
  the host (Metal), never inside Docker, which on macOS has no GPU access.
