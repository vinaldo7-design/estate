# Vinny port: proposed rename map (for approval)

Upstream: `ShenSeanChen/waku-agent` @ `4b69b321324750f231fdfd72a83b38ad7301dcc3` (2026-10-11).
Size: 591 tracked files; 6,435 case-insensitive `waku` hits in 470 files.
Of those files, 101 sit in `hosted/` and `lab/` and are deleted rather than renamed.

## Phase 1: deletions

| Path | Why |
|---|---|
| `LICENSE-BRAND` | Covers only the brand, which we drop |
| `hosted/` (107 files) | Elastic License 2.0, not needed locally |
| `evals/deterministic/hosted/` (51 files), `evals/hosted_docker/` | Hosted-only tests |
| `evals/deterministic/test_hosted_boundary.py` | Exists only to police the waku/hosted import boundary |
| `.github/workflows/hosted-docker.yml` | Hosted CI |
| `[hosted]` extra in `pyproject.toml`; `hosted` in the Makefile `ruff` target; the hosted sdist excludes | References to hosted |
| `lab/` (43 files), the `/lab/**` sdist exclude | Video experiments |
| `docs/brand/`, `docs/architecture-whiteboard.png`, `docs/context/design-system.md` | Brand |
| `docs/whiteboards/*.excalidraw`, `scripts/whiteboard/`, `.claude/skills/excalidraw/` | Whiteboard sources (same diagrams as the CC BY-NC-SA image) |
| Mermaid block with the `WATERMARK` node and its CC BY-NC-SA caption in `docs/architecture.md` | CC BY-NC-SA. The rest of architecture.md stays |
| `waku/ops/static/waku-mark.svg`, `logos/waku-platform.svg` | The mark |
| `waku/ops/static/design/` (tokens, controls, type, fonts.css, SOURCE.md), `scripts/sync_design.py` | Brand design system (LICENSE-BRAND, not MIT). Replaced by our own neutral `design/tokens.css` + `controls.css` that define the **same CSS variable names**, so no view or layout changes |
| `waku/ops/static/fonts/` (Instrument Sans, JetBrains Mono, Playfair SC) | Brand typography. Falls back to system fonts |
| `.github/FUNDING.yml`; Buy-me-a-coffee, social, AutoManus, treg and Waku Memory marketing lines in README and docs | Branding |
| `.claude/skills/release`, `ship`, `pr-worktree`, `review-pr`, `release*.yml` workflows | Upstream PyPI release and maintainer flow. Vinny is never published |
| Brand-enforcing tests: `test_brand_mark.py`, the hash/"copied file" checks in `test_design_system.py`, and the brand/hosted/Waku Memory rows in `test_rulebook.py` | They assert the brand files exist unedited, so they fail the moment the brand is removed. Every non-brand check in those files is kept |

Kept as-is (renamed only): `examples/`, `skills/`, `sql/`, `scripts/` (minus the two above), `.claude/skills/new-tool`, `validate-skills.yml`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`.

## Phase 2: renames (applied in this order, tests after each)

1. `git mv waku vinny`. Imports `from waku` / `import waku` change to `vinny`.
2. `pyproject.toml`: `name = "vinny"`, script `vinny = "vinny.__main__:main"`, `packages = ["vinny"]`, force-include `skills` → `vinny/skills`, version path, license `MIT`, license-files `["LICENSE"]`, authors and URLs → Vinay. `uv.lock` is regenerated.
3. Env vars: every `WAKU_*` → `VINNY_*` (`WAKU_HOME`, `WAKU_PROVIDER`, `WAKU_MODEL`, `WAKU_WAKE_WORD`, … about 60 names). Non-prefixed ones (`ANTHROPIC_API_KEY`, `TELEGRAM_BOT_TOKEN`, `OTEL_*`) are unchanged.
4. Home: `~/.waku` → `~/.vinny`, `./.waku` → `./.vinny`, `COPY_COMMAND`, `HomeChoice.rule` value `"WAKU_HOME"` → `"VINNY_HOME"`. File names under it (`state.db`, `MEMORY.md`, `memory/`, `outbox/`, `traces/`, `mcp.json`, `usage.jsonl`, `.env`) are unchanged.
5. Hand-checked: `config.py` (`resolve_home`, `home_notice`, `env_write_target`), `key_locations.py`, `db.py` migrations. Rule: no code path reads `~/.waku` or `./.waku`, so a stale upstream install is invisible.
6. Identifiers and strings:
   - `Waku` / `waku` (prose, UI copy, CLI help, docstrings) → `Vinny` / `vinny`
   - `waku-agent` (MCP `CLIENT_NAME`, OTel `service.name`, `postMessage` source) → `vinny`
   - `<!-- waku-report v1 -->` → `<!-- vinny-report v1 -->`
   - CSS/JS/DOM names `waku-theme`, `waku-chart`, `waku-compare`, `waku-timeline`, `waku-console`, `waku-arena-` → `vinny-*`
   - Headers `X-Waku-Turn`, `X-Waku-Background` → `X-Vinny-*`
   - Test helpers `make_waku`, `_FakeWaku` → `make_vinny`, `_FakeVinny`
   - Waku Memory: module `tools/waku_memory.py` → `tools/shared_memory.py`; server key `waku-memory` → `shared-memory`; tool prefix `waku_memory_*` → `shared_memory_*`; `WAKU_MEMORY_*` → `VINNY_SHARED_MEMORY_*`; `WakuMemoryWallet` → `SharedMemoryWallet`. The code is kept and only activates when that kind of MCP server is connected
   - Wake word: `"waku waku,wakuwaku,…,わくわく"` → `"hey vinny,hey vinnie,hey vinny!"`. The kana/CJK normalisation comment is dropped
7. `DEFAULT_SOUL` in `runtime/session.py` (no SOUL.md file ships; it is written to `~/.vinny/SOUL.md` on first run). Only the two identity lines change; the Rules block is kept, with paths changed to `~/.vinny`.
8. Dashboard: `<title>Vinny</title>`, plain-text "Vinny" wordmark where the SVG mark was, no favicon (or an empty data URI so the browser does not request /favicon.ico).
9. `.gitignore`: `.waku/` → `.vinny/`, plus `.env`, `*.db`.

## Phase 3: palette

New `design/tokens.css` keeps every variable name in use and sets neutral greys (light and dark), accent `#4f46e5`, `system-ui` / `ui-monospace` font stacks. Views to confirm and screenshot: chat, turn cards, receipts, Memory, Data, Tools (incl. Coming soon), Observability, Compare arena, graph topology, setup/connections, and the embed chat.

## Phase 5 baseline

Before the port I run upstream's own `pytest evals/deterministic` in a throwaway venv (Python 3.11 via uv; no extras with GPU or torch). That gives the "before" count. The "after" count is then baseline − hosted tests − removed brand tests, each listed by name.

## Decisions already answered

- Root folder is `~/Claude/Projects`.
- The `waku-platform` provider is deleted. The shared-memory default URL is removed, so you enter the server URL to connect.
- `DEFAULT_SOUL`: only the identity lines change.
- LICENSE line is `Copyright (c) 2026 Vinay Nair`.
- treg: `tools/treg.py` and `vinny connect treg` are kept (third-party `treg.to`, no `waku` in the name). treg marketing in the docs is removed.
