# Port log

This log records how this repo was derived from an upstream MIT codebase. Any
later removal or rename must be added here (see CLAUDE.md).

## Source

- Upstream: https://github.com/ShenSeanChen/waku-agent (MIT)
- Commit ported: `4b69b321324750f231fdfd72a83b38ad7301dcc3` (2026-10-11, "Embedded chat: one-row toolbar…")
- Pristine reference clone: `~/Claude/Projects/_reference/waku-agent`, added here as the git remote `upstream-reference`
- Root folder: `~/Claude/Projects/` instead of the brief's `~/Projects/` (Vinay's choice, 2026-11-09)

## Decisions taken before the port (2026-11-09)

- Shared-memory MCP client: the code is kept, the hard-coded upstream server URL is removed, and you enter the server URL yourself to connect.
- Upstream's hosted "free tier" provider entry is deleted, along with its logo and its tests.
- Persona: only the two identity lines of `DEFAULT_SOUL` are replaced. The tool-usage rules stay.
- LICENSE: `Copyright (c) 2026 Vinay Nair` is added above the upstream line.

## Phase 0: layout

- Copied the tree without `.git`, ran `git init`, and set the branch to `main`.
- Upstream deterministic baseline, Python 3.11 with extras `dev,mcp,hosted`, run in a throwaway copy of the upstream clone:
  - Everything except `evals/deterministic/hosted/`: 1493 passed, 1 failed, 60 skipped (93 s).
  - `evals/deterministic/hosted/`: 1795 passed, 12 skipped (8 min 46 s).
  - Total: 3288 passed, 1 failed, 72 skipped.
  - The 1 failure exists upstream, before any change: `test_turn_receipt.py::test_charges_reads_the_proxy_and_a_404_keeps_the_estimate`. It tests the hosted proxy's charges endpoint.

## Removed

### Phase 1

| Removed | Why |
|---|---|
| `LICENSE-BRAND` | Governs only the Waku name, mark and design system, none of which are kept |
| `hosted/` (107 files) | Elastic License 2.0. A deployment of the same loop, not needed locally |
| `evals/deterministic/hosted/` (51 files, 1795 tests), `evals/hosted_docker/` (Docker tier, 13 files) | Hosted-only tests |
| `evals/deterministic/test_hosted_boundary.py` | Policed imports between the package and `hosted/` |
| `[hosted]` extra, hosted/lab sdist excludes, `hosted` in the Makefile/CI ruff targets, `.github/workflows/hosted-docker.yml` | References to hosted |
| `lab/` (43 files) and its `.gitignore` lines | Video experiments, not product |
| `docs/brand/`, `docs/architecture-whiteboard.png`, `docs/context/design-system.md`, `docs/whiteboards/*.excalidraw`, `scripts/whiteboard/`, `.claude/skills/excalidraw/` | Brand, plus whiteboard diagrams that are CC BY-NC-SA rather than MIT |
| The `WATERMARK` Mermaid diagram and its CC BY-NC-SA caption in `docs/architecture.md` | CC BY-NC-SA |
| `.github/FUNDING.yml`; social, coffee, AutoManus, "Also from me", community/Discord, video links in README and docs | Branding |
| `.github/workflows/release.yml`, `release-tag.yml`, `release-due.yml`, `.claude/skills/{release,ship,pr-worktree,review-pr}` | Upstream's PyPI release and maintainer flow. Vinny is never published |
| `waku-platform` provider row in `providers.toml` ("Hosted free tier"), `logos/waku-platform.svg`, `test_platform_provider.py` | Hosted free tier, backed by the deleted `hosted/` proxy |
| `test_brand_mark.py` | Asserted the deleted brand marks exist |
| From `test_rulebook.py`: `test_lab_topics_follow_the_playbook`, `test_lab_never_ships`, `test_lab_topics_commit_screenshots_not_board_sources`, `test_hosted_carries_the_elastic_licence_and_its_limitation`, `test_no_doc_claims_hosted_is_mit` | They test `lab/` and `hosted/` |
| From `test_turn_evals.py`: `test_on_hosted_the_judge_is_the_platform_small_model_tagged_with_its_own_turn`, `test_the_route_is_pinned_and_passes_on_hosted`. From `test_treg_own_key.py`: `test_the_platform_key_env_is_the_platform_providers` | They test the deleted platform provider |
| `[project.urls]` in `pyproject.toml` (all pointed at the upstream GitHub repo); the `urls` case of `test_packaging.py::test_pypi_metadata_is_present` | Vinny is never published, so there is no project page to link |
| `docs/context/maintainers.md`, the "Related repos" list in `docs/roadmap.md`, Discord/issue contact links in `.github/ISSUE_TEMPLATE/config.yml`, the upstream author contact in `SECURITY.md` and `CODE_OF_CONDUCT.md` | Upstream maintainer process and links |
| Doc sections (done by a docs pass): Shared/Waku Memory and treg sections in `integrations.md`, `architecture.md` and `getting-started.md` (step 5); hosted, lab, design-system, release and video sections in `status.md`, `evals.md`, `conventions.md` §6, `README.md`, `benchmarks.md` §0, `agent-graphs-design.md` §5 (AutoManus) | Branding, or references to deleted parts |
| AGENTS.md rows and rules about hosted, lab, the brand and the design-copy rule; the Maintainers section | Point at deleted files |

Code comments that pointed at deleted `hosted/` or `lab/` files now say "upstream's hosted …, not included here". Logic is unchanged.

### Phase 2

| Removed | Why |
|---|---|
| `skills/waku-memory/` (renamed and then deleted), its four `test_skill_triggers.py` cases and two assertions in `test_fact_mirror.py::test_nothing_promises_that_local_memory_never_leaves` | Upstream's onboarding text for its hosted memory product. Every link in it pointed at the service, which is now a placeholder domain |
| `test_design_system.py::test_copied_files_match_source` | Hash-checked the brand design copies against upstream's private design repo. The rename edits those copies, and Phase 3 replaces them |

### Phase 3

| Removed | Why |
|---|---|
| `design/fonts.css`, `design/SOURCE.md`, `static/fonts/` (Instrument Sans, JetBrains Mono, Playfair Display SC and their OFL texts), `scripts/sync_design.py` | Brand typography, and the script that synced the brand design repo |
| The mark (`vinny-mark.svg`, formerly `waku-mark.svg`), its CSS mask rule in `style.css` and the SVG favicon | Brand mark |
| The rail's external links (home link to the hosted memory site, "GitHub", the hosted-memory link) | Upstream links |
| `test_design_system.py::test_fonts_are_local`, `test_sync_design_copies_and_records` | They tested the deleted fonts and sync script |

| Replaced | With |
|---|---|
| `design/tokens.css`, `design/type.css`, `design/controls.css` (brand-licensed copies) | New files written for this repo. Every variable **name** is kept, because every view reads them. The values are new: neutral greys (light `#F5F5F4`/`#18181B`, dark `#1C1C1E`/`#D4D4D8`), accent `#4F46E5`, status greens, ambers and reds, and system font stacks (`system-ui`, `ui-monospace`). Spacing, sizes, z-index and radii keep the values the layout was built on, so no view moves |
| `<title>Vinny わく</title>`, SVG favicon | `<title>Vinny</title>`, `<link rel="icon" href="data:,">`, so no icon is requested |
| Rail mark plus "VINNY" | The plain-text wordmark "Vinny", linking to `#overview` |
| `test_design_files_load_before_style`, `test_theme_is_applied_before_paint` | The same checks without `fonts.css` in the expected order |

### Phase 4

| Changed | What |
|---|---|
| `README.md` | Rewritten: what Vinny is, install, run, where state lives, licence plus a one-line upstream attribution |
| `AGENTS.md` | Rewritten for this repo. New rules: the port log, the guarded loop, never mixing deterministic and judge evals, CPU-only |
| `CLAUDE.md` | Now `@AGENTS.md` plus session conventions (port log, loop guard, eval split, `ops/static/views/`, mechanical-first, ask on licences) |
| `test_rulebook.py::test_claude_md_only_imports_agents_md` | Renamed `test_claude_md_imports_agents_md`. It now checks that CLAUDE.md's first line is the import, so conventions can follow it |
| `vinny/ops/static/views/README.md` | New, empty folder for future view modules, with a README stub |
| `docs/backlog.md` | New: empty headed file, indexed in `docs/README.md` |
| `.env.example` | A header with `ANTHROPIC_API_KEY=` sits above the generated block. Every other provider line stays commented. The generated block itself is unchanged, so `generate_env_example.py --check` still passes |
| `.gitignore` | Adds `*.db`, `*.db-wal`, `*.db-shm` and `.venv/`. `.env` and `.vinny/` were already covered |

- **2026-11-13, `tools/calendar.py`: the Apple Calendar fallbacks.** `sync_to_apple_calendar` no longer runs `make new calendar`, and no longer falls back to "first calendar whose writable is true". Old: a missing "Vinny" calendar was created by AppleScript, or the event went to whichever calendar was first. New: the event goes only to the calendar named by `VINNY_APPLE_CALENDAR_NAME` (default `Vinny`), and a missing calendar returns "No calendar called '<name>' in Calendar. Create it under iCloud in Calendar.app, then ask again." Why: AppleScript creates a calendar under "On My Mac", which never syncs, so events did not reach the phone, and the fallback hid that. `probe_apple_calendar` changed the same way: it checks for the named calendar, not for any writable one.

## Renamed (old → new)

Phase 2 ran in two sub-steps, with the deterministic suite run after each:

- **2a, package move.** `git mv waku vinny`, then module paths (`waku.x`, `from/import waku`, `"waku/..."`) and the wheel `packages`. Result: 1438 passed and 4 failed. The failures came from the half-renamed state: the CLI was still called `waku`, and a regex also rewrote the `waku.one` domain to `vinny.one`, which was put back before 2b.
- **2b, everything else.** File renames, then a scripted ordered replace over every tracked text file except `LICENSE`, `docs/PORT_LOG.md`, `docs/RENAME_MAP.md` and `uv.lock`. `uv.lock` was regenerated. Result: 245 files changed.

The replacement rules ran in this order (hit counts in brackets):

| Old | New |
|---|---|
| wake word default `"waku waku,wakuwaku,waku,waka waka,wako wako,walk walk,わくわく"` | `"hey vinny,hey vinnie,hey vinni,hey vini,hey benny"` |
| `Waku Waku` / `waku waku` / `wakuwaku` (27 / 3) | `Hey Vinny` / `hey vinny` / `heyvinny` |
| `ShenSeanChen/waku-agent` in test fixtures (12) | `example-owner/vinny` |
| `api.waku.one`, `agent.waku.one`, `dev.waku.one`, `www.waku.one`, `waku.one` (150) | `api.shared-memory.example`, `agent.hosted.example`, `dev.shared-memory.example`, `www.shared-memory.example`, `shared-memory.example`. `.example` is a reserved TLD and never resolves, so links and embed origins are dead without any logic change |
| `WAKU_ONE` (JS constant) | `SHARED_MEMORY_WEB` |
| `Waku Memory` (207) | `Shared Memory` |
| `waku-memory` (36), `waku_memory` (235) | `shared-memory`, `shared_memory` (connect target, MCP server name, tool prefix `shared_memory_*`, module) |
| `waku-agent` (71), `waku_agent`, `Waku Agent` | `vinny` (MCP `CLIENT_NAME`, OTel `service.name`, `postMessage` source, PyPI name) |
| `WAKU` (633) | `VINNY` (every env var: `VINNY_HOME`, `VINNY_PROVIDER`, `VINNY_WAKE_WORD`, …) |
| `Waku` (469) | `Vinny` (prose, UI, classes such as `_FakeVinny`, `class Vinny`) |
| `waku` (892) | `vinny` (`~/.vinny`, `./.vinny`, `make_vinny`, CSS/DOM names `vinny-theme`, `vinny-chart`…, `X-Vinny-Turn`, `<!-- vinny-report v1 -->`) |

File renames:

| Old | New |
|---|---|
| `waku/` | `vinny/` |
| `waku/tools/waku_memory.py` | `vinny/tools/shared_memory.py` |
| `waku/ops/static/waku-mark.svg` | `vinny/ops/static/vinny-mark.svg` (replaced in Phase 3) |
| `evals/deterministic/test_waku_home.py`, `test_waku_memory_connect.py`, `test_waku_memory_remember.py` | `test_vinny_home.py`, `test_shared_memory_connect.py`, `test_shared_memory_remember.py` |

Hand edits after the script:

- **`runtime/session.py`**: `DEFAULT_SOUL`'s two identity lines now read "You are Vinny, a personal assistant to Vinay, who lives in London. This persona is a placeholder until Vinay writes the real one." The Rules block is unchanged. The upstream GitHub link is gone from the "Your model:" line.
- **`gateway/voice.py`**: the comments about the kana mishearing of "waku waku" were reworded to describe it generically. `test_wake_word.py` now uses neutral data: kana `ねえビニー` instead of `わくわく`, and `hey vinnu` instead of `walku waku`.
- **`ops/static/js/blocks.js`**: `lang.slice(5)` became `slice(6)`, because the stripped prefix grew from `waku-` (5 characters) to `vinny-` (6). `test_report_blocks.py` got the matching change, `lang[5:]` to `lang[6:]`.
- **Test data that relied on the word "waku"**: `test_mcp_transport.py` expected the reversal of "waku" ("ukaw") and now expects "ynniv". `test_memory_search.py` now uses `vinny_agent` as its two-term example.
- **Upstream repo links**: removed from `pyproject.toml` and `SECURITY.md`. In README/getting-started the clone line became `cd ~/Claude/Projects/vinny`. In `architecture.html` the links now point at the local README.
- **Home folder (checked by hand)**: `config.resolve_home`, `home_notice`, `env_write_target`, `key_locations.py` and `db.py` only ever look at `VINNY_HOME`, `./.vinny` and `~/.vinny`. Nothing reads `~/.waku`, `./.waku` or a `WAKU_*` variable, so a stale upstream install is invisible to Vinny.

## Dashboard views confirmed (Phase 3)

Served at `localhost:7778`, because your harness-lab upstream dashboard holds 7777. A throwaway `VINNY_HOME` and a dummy key were used so the views render past the setup gate. Every view loaded, every static resource returned 200, and the console showed no errors after a reload. Screenshots are in `docs/port-screenshots/`:

| View | Screenshot |
|---|---|
| Setup (no key yet) | `01-setup-no-key.jpg` |
| Overview, including the live architecture diagram | `02-overview.jpg` |
| Gateway (all conversations) | `03-gateway.jpg` |
| Loop | `04-loop.jpg` |
| Graph: triage and gather live topology | `05-graph-topology.jpg` |
| Memory: Overview, Semantic, Episodic, Skills, SOUL, Consolidation tabs | `06-memory.jpg` |
| Tools: Available, Results, MCP | `07-tools.jpg` |
| Tools: "Coming soon" section | `08-tools-coming-soon.jpg` |
| Database (Data): tables, FTS5, SQL console | `09-database.jpg` |
| Observability: Turns, Tools, Memory, Spend | `10-observability.jpg` |
| Evals | `11-evals.jpg` |
| Compare arena: Model race | `12-model-race.jpg` |
| Compare arena: Memory race | `13-memory-race.jpg` |
| Judgment race | `14-judgment-race.jpg` |
| Models (providers) | `15-models.jpg` |
| Connections (setup) | `16-connections.jpg` |
| Behaviour | `17-behaviour.jpg` |
| Chat dock, light theme | `18-chat-dock-light-theme.jpg` |

Turn cards and receipts only appear after a real model turn. They are confirmed in Phase 5.

A case-insensitive search for `waku` (and `わく`) over everything the server serves (`/`, `/embed/chat` and every file under `/static/`, 463 KB) returned 0 hits. `/static/vinny-mark.svg` returns 404.

## Kept unchanged

- **The shared-memory client** (`tools/shared_memory.py`, `memory/reports.py`, `memory/brain.py`, the `synced` columns and the `shared_memory` MCP wiring). It only activates when an MCP server named `shared_memory` (or at `URL`) is connected in `~/.vinny/mcp.json`. `URL` is now `https://api.shared-memory.example/mcp`, a placeholder that never resolves: run `vinny connect shared-memory`, then change the `url` in `~/.vinny/mcp.json` to your own server.
- **treg** (`tools/treg.py`, `vinny connect treg`): a third-party data service at `treg.to`. Its "through the platform relay" branch is dormant (see Unsure).
- **Dormant upstream ids**, renamed but still referenced by code that never runs locally: the provider id `vinny-platform` (`loop/models.py` `PLATFORM`) and its test fixture name `vinny-platform-that-was-removed`.

## Phase 5: verification

1. **Install.** Ran `rm -rf .venv && uv venv -p 3.11 && uv pip install -e '.[dev]'`: OK (`vinny==0.1.9`). For the like-for-like test count, `mcp` was then added (`.[dev,mcp]`), because the upstream baseline had it.
2. **`pytest evals/deterministic`.**
   - With `.[dev]`: 1412 passed, 1 failed, 64 skipped. The extra 4 skips are MCP tests that need `[mcp]`.
   - With `.[dev,mcp]`: **1434 passed, 1 failed, 60 skipped** (1495 collected).
   - Upstream at the same extras, excluding `hosted/`: 1493 passed, 1 failed, 60 skipped (1554 collected). Upstream including `hosted/`: 3288 passed, 1 failed, 72 skipped.
   - The 1 failure is the same test in both, and it fails upstream before any change: `test_turn_receipt.py::test_charges_reads_the_proxy_and_a_404_keeps_the_estimate`.
   - **Removed tests (59 relative to upstream's non-hosted suite), by name:**
     - `test_hosted_boundary.py` (6): `test_waku_never_imports_hosted`, `test_hosted_imports_nothing_outside_the_allowlist`, `test_hosted_has_no_dynamic_import_machinery`, `test_importing_every_hosted_module_never_loads_waku`, `test_hosted_and_lab_never_ship_in_the_wheel_or_sdist`, `test_the_hosted_extra_holds_only_what_hosted_needs`
     - `test_platform_provider.py` (24): every test in the file (hosted free-tier provider)
     - The `waku-platform` parameter of provider-parametrized tests (10):
       - `test_providers.py`: `test_dashboard_pricing_covers_every_provider`, `test_get_client_builds_the_right_wire`, `test_missing_key_exits_with_the_key_name`
       - `test_providers_registry.py`: `test_a_regional_endpoint_needs_its_own_env_var`, `test_every_row_is_complete`, `test_price_is_a_pair_of_positive_numbers`, `test_the_dashboard_has_a_logo_for_it`, `test_the_key_url_is_a_page_a_human_can_open`, `test_the_row_builds_a_provider`, `test_the_wire_format_is_one_of_the_two_that_exist`
     - `test_rulebook.py` (5): `test_lab_topics_follow_the_playbook`, `test_lab_never_ships`, `test_lab_topics_commit_screenshots_not_board_sources`, `test_hosted_carries_the_elastic_licence_and_its_limitation`, `test_no_doc_claims_hosted_is_mit`
     - `test_turn_evals.py` (2): `test_on_hosted_the_judge_is_the_platform_small_model_tagged_with_its_own_turn`, `test_the_route_is_pinned_and_passes_on_hosted`
     - `test_treg_own_key.py` (1): `test_the_platform_key_env_is_the_platform_providers`
     - `test_brand_mark.py` (3): `test_every_variant_draws_the_same_bird`, `test_each_variant_states_its_ink_outright`, `test_the_readme_offers_both_inks`
     - `test_design_system.py` (3): `test_copied_files_match_source`, `test_fonts_are_local`, `test_sync_design_copies_and_records`
     - `test_packaging.py` (1): `test_pypi_metadata_is_present[urls]`
     - `test_skill_triggers.py` (4): the four `waku-memory` skill cases
   - Also removed: all 1795 passing and 12 skipped tests under `evals/deterministic/hosted/` (51 files), and the Docker tier `evals/hosted_docker/`.
   - Renamed, not removed: the wake-word cases, `test_the_client_name_says_vinny`, `test_every_session_introduces_itself_as_vinny`, `test_claude_md_imports_agents_md`, and the two consolidation cases whose text now says "Shared Memory".
3. **`uv run vinny`, one terminal turn with `ANTHROPIC_API_KEY`** (key in the repo's gitignored `.env`, mode 600): passes. Model `claude-sonnet-5`. The gate decided `skip`, and `save_note` ran twice ("favourite tea is Earl Grey", "cat is called Biscuit") with the reply "Saved here. Shared Memory is not connected."
4. **`vinny dashboard`**: it first served on `localhost:7778`, because 7777 was held by an upstream dashboard already running from `~/Claude/Projects/harness-lab/waku-agent` (pid 39380). The dashboard walks to the next free port by design. With Vinay's OK that process was stopped, and **`vinny dashboard` then served on `localhost:7777`**: `<title>Vinny</title>`, 3 turns from the real `~/.vinny`, and 0 `waku` hits in everything served. With the real key and home it shows the CLI turns. One chat-dock turn ("What is my cat called?") rendered a turn card with the gate decision `retrieve`, the reply and a receipt (`claude-sonnet-5 · 2.9k in / 46 out · $0.009 est`): `docs/port-screenshots/19-chat-turn-card-and-receipt.jpg`. Every other view is confirmed in Phase 3. Matches only in three places: the upstream attribution line in `README.md` (the upstream repo is literally named `waku-agent`), this log, and `docs/RENAME_MAP.md`. `LICENSE` has no hit, because the upstream copyright line names the author, not the project. No kana `わく` remains outside this log and the map. The served dashboard (HTML, JS, CSS, SVG, 463 KB) has 0 hits (see Phase 3).

6. **Memory round-trip**: passes. A new `vinny` process asked "What is my cat called, and what tea do I like?". The gate decided `retrieve` and the answer was "Your cat is called Biscuit, and your favourite tea is Earl Grey!". `~/.vinny/state.db` (53 KB), `~/.vinny/MEMORY.md` (2 facts), `~/.vinny/memory/1.md` and `2.md`, `SOUL.md` and `usage.jsonl` all exist. `~/.waku` and `./.waku` do not exist.
7. **Traces**: `~/.vinny/traces/2026-11-09.jsonl` holds both CLI turns, 15 events: `turn_start` ×2, `gate` ×2, `llm` ×5, `tool` ×2, `receipt` ×2, `turn_end` ×2.

## Dashboard v2 (2026-11-10)

The dashboard was redesigned and gained pages that show what each model call
was sent. `docs/observability-v2.md` describes the pages. Nothing upstream was
removed, and no view, route, token or environment variable was renamed.

| Changed | Old → new | Why |
|---|---|---|
| Design values in `design/tokens.css`, `type.css`, `controls.css` | Neutral greys, accent `#4F46E5`, system font stacks → a dark blue-green ground, twelve `--block-<type>` hues, four state hues, and three bundled fonts in `design/fonts/` | The brief asked for an instrument panel in which colour means block type. Every token name from Phase 3 is kept; new names were added |
| Bundled fonts in `design/fonts/` (2026-12-08, decision 0024) | Big Shoulders Display, Instrument Sans, Martian Mono → Barlow Condensed (display, static 500 to 800), IBM Plex Sans (prose, variable 100 to 700), IBM Plex Mono (numbers, static 400, 500, 700); all SIL OFL 1.1, licence beside each | The Sonar look calls for these faces, and the owner approved their licence. Plex Mono is narrower than Martian Mono, so the `--face-mono-width` token went with it |
| Default theme | Following the system → dark, set by `data-theme-default="dark"` on `index.html`. The embedded chat still follows the system | The design is dark first. The theme button still cycles system, light and dark |
| Rail | 15 links → 20: a group "Instruments" with Turns, Memory ledger, Gate audit, Skill trace and Cost by block | The new pages |
| `test_design_system.py::test_no_shadows`, `test_only_a_floating_menu_casts_a_shadow` | → `test_shadows_and_glows_are_tokens`, `test_a_glow_marks_live_or_selected` | The port's look had no shadows. The new look uses depth and glow, so the rule now says every shadow and glow is a token and a glow marks only a live or selected element |
| `test_design_system.py::test_two_weights` | → `test_weights_come_from_tokens` | The display face needs heavier weights. Four weight tokens exist and a rule may use no other |
| `test_design_system.py::test_one_tracking_value` | → `test_tracking_comes_from_tokens` | Uppercase plates need wider tracking. Three tracking tokens exist |
| `test_design_system.py::test_one_duration` | → `test_durations_come_from_tokens` | The replay needs more than one duration. Transitions, and animations in view stylesheets, take their time from `--motion-*` tokens |
| `test_design_system.py`, `test_static_assets.py`, `test_static_js_parses.py` | They read `js/*.js` and `style.css` → they also read `views/*.js` and `views/*.css` | The new modules get the same checks |
| `test_consolidation_event.py` | The event compared equal to the old shape → it compares equal to the new shape, with `proposed`, `kept_ids`, `turn_ids`, `episode` and `episode_id` | The memory ledger needs each filter's verdict. A batch that keeps nothing now emits the event too |

## Search routing (2026-11-10)

`search_web` gained a fallback chain across Tavily, SearXNG and DuckDuckGo,
a routing table keyed by the kind of search, and a Search page. Nothing
upstream was removed.

| Changed | Old → new | Why |
|---|---|---|
| Search backend order | Tavily when a key is set, otherwise DuckDuckGo → `tavily,searxng,duckduckgo`, which `VINNY_SEARCH_ORDER` overrides | Tavily returns the cleanest results. SearXNG is free and shows its engines. DuckDuckGo blocks automated requests often |
| `test_search_chain.py::test_default_order_is_searxng_tavily_duckduckgo` | → `test_default_order_is_tavily_searxng_duckduckgo` | The default order changed |
| Tavily credits on a failed attempt | Every Tavily attempt recorded `credits: 1`, failed or not → only an answer records credits, read from Tavily's `usage.credits` (1 when the answer has no usage) | A refused request (432, 433, 429) costs no credit, so counting one overstated the month |
| `search_web` schema | `query`, `max_results` → also `kind` (required: news, reference, general), `time_range` (day, week, month, year) and `backend` (tavily, searxng, duckduckgo, set only when the user names one) | The routing table picks backends by kind. The larger schema adds a few dozen tokens to the tools block of every loop call, which conventions §2 counts as the Proposal tier; Vinay asked for it in the brief |
| Rail | 20 links → 21: Search under Instruments, and `test_design_system.py::test_rail_links_carry_their_letter` expects 21 | The Search page (`views/search-audit.js`, `GET /api/search-audit`) |
| `make` targets' home | `export VINNY_HOME ?= $(CURDIR)/.vinny` → no `VINNY_HOME` in the Makefile, so `make` follows `resolve_home()` (`~/.vinny`); `test_vinny_home.py::test_makefile_pins_the_maintainers_home_to_the_repo` → `test_makefile_uses_the_same_home_as_vinny` | `make dashboard` opened an empty `./.vinny` while `vinny dashboard` opened `~/.vinny`. Vinay wants one home. Tests stay isolated by `evals/conftest.py` |
| `search.make_tool()` | → `search.make_tool(home=None)`; `build_registry`, the dashboard catalog and `gather` pass `settings.home` | The bench and the month's credit count live in `<home>/search_state.json` |

## Unsure

- **Dormant hosted hooks are kept, not deleted, to avoid refactoring logic.** None of them fires on a laptop:
  - `TurnTagged` / `charges()` in `loop/models.py` and their call sites in `app.py`. Nothing selects that provider now.
  - The treg "through the platform relay" status in `tools/treg.py`.
  - The `hosted=` flag in `ops/dashboard.py`.
  - `release_info()` in `ops/observability.py`.
  - The embed-chat auth path in `ops/static/js/embed.js`.
  
  These could be deleted in a later brief, together with their tests.
- **The docs now describe a little less than the code does.** Trace `source` values, the receipt example, the turn-check rows in `evals.md` and the `providers-registry` opt-in fields no longer mention treg or shared memory, but the code still handles both.
- **Section numbers have gaps.** `agent-graphs-design.md` jumps from §4 to §6 and `benchmarks.md` starts at §1. They were left as they are so existing anchors keep working.
- **`scripts/demo_seed.py` seeds demo facts about the upstream author** (including an X handle). This is demo data, not docs, so it was left alone. Replace it when you write your own seed.
- **The model used emojis in one reply** ("🐱🍵"). The no-emoji rule covers the dashboard, the CLI and docs, not what the model writes. A SOUL rule would stop it, and SOUL is Vinay's to write.
- **The README attribution line contains `waku`.** It must name the upstream repo (`waku-agent`) to attribute it, so the zero-`waku` search can't be literally empty. The upstream copyright line in `LICENSE` has no `waku` in it.
- **The `coffee` hits in `docs/benchmarks.md` are eval prompts** ("Schedule a coffee with Alex…"), not the Buy-me-a-coffee link, so they stay.

## Rename: Vinny → Alfred (2026-12-06)

The assistant is renamed Alfred, after Batman's butler as played by Sir Michael
Caine. Everything above this section is history and still says "vinny": read
those names as they were at the time. `docs/RENAME_MAP.md` is also left as
written. The rename was mechanical (one script, case-preserving), with the
hand edits listed below.

| Old | New |
|---|---|
| package `vinny/`, imports `vinny.*`, `python -m vinny` | `alfred/`, `alfred.*`, `python -m alfred` |
| CLI command `vinny` (`pyproject.toml` name, script, wheel package, version path) | `alfred`. `uv.lock` regenerated |
| every `VINNY_*` environment variable (about 75 names, `VINNY_HOME`, `VINNY_PROVIDER`, `VINNY_MODEL`, …) | `ALFRED_*`. Non-prefixed names (`ANTHROPIC_API_KEY`, …) are unchanged |
| home `~/.vinny`, `./.vinny` | `~/.alfred`, `./.alfred`. No code path reads the old folders, and none existed on this machine, so nothing was migrated |
| prose, UI copy, CLI help, docstrings: `Vinny` / `vinny` | `Alfred` / `alfred` ("a Vinny" became "an Alfred") |
| DOM, CSS and storage names `vinny-theme`, `vinny-chart`, `vinny-report`, `vinny-compare`, `vinny-timeline`, `vinny-console`, `vinny-arena-*`, `vinny-platform`, `vinny-sources`, `vinny-metrics` | `alfred-*` |
| headers `X-Vinny-Turn`, `X-Vinny-Background`, `X-Vinny-Embed-Origins` | `X-Alfred-*` |
| test helpers `make_vinny`, `_FakeVinny`; `evals/deterministic/test_vinny_home.py` | `make_alfred`, `_FakeAlfred`; `test_alfred_home.py` |
| `DEFAULT_SOUL` identity line "You are Vinny" | "You are Alfred". The rest of the persona is unchanged |
| default Apple Calendar name `Vinny` (`VINNY_APPLE_CALENDAR_NAME`) | `Alfred` |
| wake word default `"hey vinny,hey vinnie,hey vinni,hey vini,hey benny"` | `"hey alfred,hey alfrid,hey al fred,hey alford"` |
| `.claude/launch.json` server `vinny-dashboard` | `alfred-dashboard` |
| clone line `cd ~/Claude/Projects/vinny` in README and getting-started | `cd ~/code/alfred` |

Hand edits after the script:

- 42 files had their imports re-sorted by `ruff --fix`, because `alfred` sorts before `evals`.
- `test_mcp_transport.py` expects the reversal of "alfred" ("derfla") instead of "ynniv".
- `test_wake_word.py`: the punctuation case is `Hey, Alfred!`, the one-letter mangle is `hey alfrid`, and the kana variant is `ねえアルフレッド`.

The GitHub repository was renamed the same day: `vinaldo7-design/vinny` →
`vinaldo7-design/alfred`. GitHub redirects the old address.

Deterministic evals before and after, on the Mac Studio (Python 3.12): 1564
passed, 2 failed, 201 skipped both times. The 2 failures predate the rename:
`test_turn_receipt.py::test_charges_reads_the_proxy_and_a_404_keeps_the_estimate`
(known since Phase 0) and
`test_turn_evals.py::test_the_evals_payload_counts_each_check_per_window`.

## Backlog: charters, ghosts, comparison, sandbox (2026-12-07)

Branch `feat/backlog-sandbox-interchange`. Nothing was renamed. What changed:

| Old | New | Why |
|---|---|---|
| A charter only audits; "It blocks nothing." | A charter can be enforced: `enforce: true` in its front matter, written only when on. `alfred/runtime/charter_guard.py` refuses a tool outside the allowed list on a turn whose head matches, and emits a new trace event, `charter_block` | Backlog item 1. Off by default, so every existing charter file reads back byte for byte |
| Audit classes `on`, `drifted`, `unchartered` | adds `blocked`: the turn reached for a tool outside an enforced charter and the charter refused it | A refused call is still on the trace as an attempt; `drifted` would have said it ran |
| `run_command` in `STUBS` and in `experimental.PLANNED` | removed from both; a live tool in `alfred/tools/sandbox.py`, registered second in `experimental.make_tools` so the registry order is unchanged | Backlog item 2: the Terminal box now runs in a throwaway Docker container |
| `TOOL_LEGS["run_command"] = ()` | untrusted content and outbound channel, both only with `ALFRED_SANDBOX_NETWORK=1` | With no network the container reaches nothing but its own folder |
| `payload(home, window=…)` | adds `compare=False`, and the answer adds `ghosts`, `ghost_layout` and `compare`. `GET /api/interchange` takes `&compare=1` | Backlog items 3 and 4: ghost lines and comparing two windows |
| `CLAUDE.md`: "This is a CPU-only Intel Mac." | the Mac Studio's spec, and that local models run on the host, never in Docker | The hardware changed |

New env vars: `ALFRED_SANDBOX_IMAGE`, `ALFRED_SANDBOX_DIR`,
`ALFRED_SANDBOX_TIMEOUT`, `ALFRED_SANDBOX_NETWORK`, `ALFRED_SANDBOX_MEMORY`,
`ALFRED_SANDBOX_CPUS` (in `.env.example`).

New evals: `test_interchange_enforce.py`, `test_interchange_ghosts.py`,
`test_sandbox.py`. `alfred/loop/agent.py` is untouched: the guard wraps the
registry the loop is handed, in `app.py`.

## Telegram channel removed (2026-12-07)

Vinay no longer uses Telegram, so the channel is gone for good, with no
replacement. Discord and WhatsApp remain the messaging gateways.

| Old | New | Why |
|---|---|---|
| `alfred/gateway/telegram.py` (`TelegramHandle`, `main`, `start_in_background`) | removed | The channel is dropped |
| `alfred telegram`, `make telegram` | removed | No gateway left to start |
| `[telegram]` extra (`python-telegram-bot`) | removed from `pyproject.toml` and `uv.lock` | Nothing imports it |
| `telegram` entry in `INTEGRATIONS`; the dashboard's Telegram connection card and `logos/connections/telegram.svg` | removed; the gateway supervisor starts only Discord and WhatsApp | Same |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER`; `Settings.telegram_token` | removed from `.env.example` and `alfred/config.py` | Same. A leftover line in `~/.alfred/.env` is now ignored |
| `test_telegram_handler_uses_runner_and_returns_safe_error`; the `telegram` case of the two gateway-handle tests; `test_real_alfred_persists_two_telegram_turns_from_worker` | the handler test is removed, the handle tests cover Discord only, and the last is renamed `test_real_alfred_persists_two_gateway_turns_from_worker` with Discord as its source | The runner and supervisor tests used Telegram only as sample data |

Old chat rows tagged `source = 'telegram'` stay in `state.db` and still show
in the Gateway inbox with that tag.

## Sonar tokens (2026-12-08)

Decision 0024 moves the dashboard from the "Spectrograph" palette to "Sonar".
The faces are unchanged until the owner says yes to a new font licence. Token
names are unchanged except for four additions.

| Token | Old (dark) | New (dark) |
|---|---|---|
| `--surface-bg` | `#070D0F` | `#000000` |
| `--text-ink` | `#DCE9E6` | `#DCEBF5` |
| `--accent`, `--accent-fg` | `#4FF7D3`, `#6FFBDD` | `#7CCBFF`, `#C9ECFF` (hover, active and glows follow) |
| `--rule`, `--rule-hard` | 16% and 38% of the ink | 22% and 55% of the accent |
| `--ok`, `--warn`, `--bad`, `--blocked` | `#23EA96`, `#F5F031`, `#F2222B`, `#6A7A7F` | `#6FE3D0`, `#E9EE8A`, `#FF4438`, `#5E6B76` |
| `--ground` | three radial washes over a dark gradient | a 24px grid at 4.5% of `#7CCBFF` over `#000000` |
| `--block-*` (11 of 12) | the Spectrograph hues | colder, calmer hues that still pass `test_block_palette.py` |
| `--route-1` to `--route-8` | saturated | the same hue order, calmer |
| light `--accent` family | teal `#00866F` | blue `#1F6FAE`; the light block hues are unchanged |
| new | | `--approve` (Approve and a lesson's Confirm only), `--ground-dense` (the ground with no grid), `--motion-sweep`, `--motion-flash`, `--frame-arm`, `--frame-brackets` |

## Phone app in the red HUD look (2026-12-08)

Decision 0028 redraws `/phone/` and makes its first page a hands-free call. No
route was renamed or removed; five font paths and four `/phone/api/` call
routes were added.

| Changed | Old → new | Why |
|---|---|---|
| The phone app's pages | Chat, Approvals, History → Alfred (the call; the text chat opens from the standby "Type to Alfred" line or the call's Type button), Files, Log | The owner approved the HUD mockups, which put the call first |
| Pane ids in `static/phone/index.html` | `ph-approvals`, `ph-history` → `ph-files`, `ph-log`; `ph-alfred` added; `ph-chat` kept | They follow the page names |
| Classes in `phone.css` | `ph-card`, `ph-list`, `ph-thread` (as a class), `ph-msg`, `ph-user`, `ph-assistant`, `ph-at`, `ph-primary`, `ph-danger` → `ph-file`, `ph-files`, `ph-log`, `ph-entry`, `ph-from-user`, `ph-from-alfred`, `ph-time`, `ph-solid`, `ph-decline` | Case-file cards and log entries replace chat bubbles |
| `<meta name="theme-color" content="#070D0F">` | removed; `apple-mobile-web-app-status-bar-style` is `black-translucent` and `<html>` pins `data-theme="dark"` | The colour was a literal, and the old ground besides |
| `phone.js` functions | `phBubble`, `phCard`, `phApprovals`, `phHistory` → `phEntry`, `phFileCard`, `phLoadApprovals` with `phFiles`, `phLog` | The new pages |

## Phone call half-duplex (2026-12-08)

Decision 0032. Nothing was renamed; two behaviours of `phone.js` were removed
and three names added (`phHoldsFloor`, `phInterrupt`, `PH_TAIL_MS`, with
`PHC.tailUntil`).

| Removed | Replaced by | Why |
|---|---|---|
| The talk-over barge-in in `phChunk` (a 2.5 times bar while he spoke, then `PHC.cut++; phStopVoice()`) | the mic is ignored while he holds the floor; a tap on `ph-core` stops him (`phInterrupt`) | The loudspeaker's echo of his own voice cut him off mid-reply |
| `track.enabled` toggling in `phMute` | `phChunk` drops chunks while `PHC.muted` | Disabling the track can disturb the iOS play-and-record session |

## Overnight audit: dead code (2026-12-08)

Nothing here was reachable. Each name had no caller left in `alfred/`, the
dashboard's HTML, or another script; only its own tests, where it had any.

| Removed | Replaced by | Why |
|---|---|---|
| `coding_eval.run_coding_stream`, `coding_eval.coding_case_for_message` and their three tests | nothing; the arena's coding mode runs `delegate_task` inside the loop (`arena.py`) | The old live-terminal arena path; nothing called it |
| `consolidation._last_id` | nothing | Left behind when the ledger stopped reading row ids back (decision 0020) |
| `models.js`: `loadModelList`, `renderCatalog`, `renderCatalogList`, `modelRow`, `loopPicks`, `gatePicks`, `switchModel`, `yourModelsCard`, `loadAddModels`, `addPinnedModel`, `pinModel`, with `modelCatalog`, `catFilter`, `GATE_HINT` | nothing; the Models page is the provider grid and its modal | The old catalog browser and "Your models" card, no longer drawn by any view |
| `views.js`: `saveProvider`, `stProvider`, `connectionModalKeydown` | `saveProviderModal` (models.js); `<dialog>` handles Escape | Superseded by the provider modal |
| `compare.js`: `pickTrack`, `probeRow` | `pickProbeFile` (the id carries its track) | Never called |
| CSS in `style.css`: `.pinrow`, `.pinstar`, `.addmodel`, `.cat-controls`, `.btn-destructive`, `.wf-group`, `.wf-graph`, `.wf-ghead`, `.wf-gname` | nothing; `.btn-danger` is the danger button | No markup uses them |
| Their five entries in `NETWORK_CALLERS` and one in `BACKGROUND_FETCHES` (`test_dashboard_background_header.py`) | nothing | The functions are gone |
| Three `.PHONY` lines in `Makefile`, two of them near-duplicates | four lines that list every target once | `e2e`, `recall`, `gather` and others were missing |

## Audit follow-up: leanness (2026-12-09)

Decision 0042. Two leftovers the 2026-12-08 engineering audit named.

| Removed | Replaced by | Why |
|---|---|---|
| `workshop_stats.read`'s own trace parsing | `observability.read_events`, the shared incremental reader; `read` stays as a thin call so its callers do not change | A second copy of the reader PR 17 gave the dashboard and observability |
| `langmem>=0.0.30` from the `arena` extra in `pyproject.toml` | nothing; `langgraph>=0.3` stays, which is all `langmem_store.py` imports | Nothing imported the `langmem` package. The LangMem store is kept: `alfred/memory/__init__.py` imports it for `ALFRED_SEMANTIC_STORE=langmem`. `uv.lock` was refreshed by hand, since the workshop cannot run `uv` |

## Whisper removed: Parakeet and Smart Turn (2026-12-09)

Decision 0048. The owner asked for one speech model on the machine.

| Removed | Replaced by | Why |
|---|---|---|
| `faster-whisper>=1.0` in the `voice` extra | `parakeet-mlx`, `onnxruntime`, `huggingface-hub` in the same extra | Parakeet streams words as he talks and is several times faster on Apple Silicon. `uv.lock` was refreshed by hand |
| `voice.Ears(model_size)` on faster-whisper, and `Ears.transcribe(audio, language)` | `voice.Ears()` on Parakeet (`hearing.load_parakeet`), `Ears.transcribe(audio)` | One model; Parakeet v3 finds the language itself |
| The wake-word scout `Ears(model_size="tiny")` in `wake_loop` | the same `Ears` as the command, passed in from `main` | One model on the machine |
| `ALFRED_WHISPER_MODEL`, `ALFRED_WHISPER_LANG`, `ALFRED_WHISPER_PROMPT`, `ALFRED_WAKE_LANG` | `ALFRED_PARAKEET_MODEL`, `ALFRED_SMART_TURN_FILE` | Whisper's settings; the wake language only pinned Whisper's script |
| `dashboard.whisper_hints`, `_whisper_model`, `warm_whisper`, `_whisper`, `_whisper_lock` | `dashboard._parakeet_model`, `_turn_model`, `warm_hearing`, `voice_stream` | The dashboard's Whisper |
| `CALL_END_MS = 700` in `call.js` (the fixed quiet that ended a turn) | `CALL_PIECE_MS`, `CALL_ASK_MS`, `CALL_CAP_MS` and `/api/voice/stream`; Smart Turn decides the end | A learned end of turn, with a 2 s cap |
| `callUtterance` as the call's main path | `callPiece` (streaming) and `callHeardText`; `callUtterance` is the fallback when the stream never answers | Streaming recognition |
| Evals `test_whisper_is_told_english_and_the_names`, `test_whisper_decodes_words_only_with_one_beam`, `test_whisper_is_warmed_once_when_a_call_starts`, `test_a_failed_warm_is_logged_not_raised` (Whisper's) | `test_hearing.py`, and the warm tests on `warm_hearing` | Their subject is gone |

## Audit cut 1: the arenas (2026-12-09)

Decision 0051. The owner asked for the arenas to be removed ("yeah remove the
arenas and do the other cuts"). The audit scored leanness 5 of 10, and the three
races were the largest part of the dashboard that no turn of his uses. The
release gate, the canary and the judge evals import none of this.

| Removed | Replaced by | Why |
|---|---|---|
| `alfred/ops/arena.py` (the model race) | nothing; `scripts/shootout.py` still compares models from the terminal | Leanness 5 of 10: a dashboard race no turn uses |
| `alfred/ops/compare_history.py` (the race scoreboard, `compare_history.jsonl`) | nothing | Served only `arena.py` |
| `alfred/ops/memory_arena.py`, `evals/memory_arena.json`, `scripts/arena_clean.py` (the memory race, its probes, its cleaner) | nothing; the Mem0, Zep, LangMem and Supabase stores stayed (removed in cut 2, below) | Leanness: a benchmark page, not a feature |
| `alfred/ops/judgment_arena.py`, `alfred/ops/judgment_cases.py` (the judgment race) | nothing; Jev stays for the slot gate (`alfred/memory/jev.py`), its key set on the Connections page | Leanness |
| `alfred/ops/judge.py` (LLM-as-judge for race cards) | `turn_evals.py` is the turn judge; `evals/judge/` the judge evals | Only `arena.py`, `memory_arena.py` and its own test imported it |
| `static/js/compare.js`, `static/js/judgment.js`, the rail's "Arena" group (Model race, Memory race, Judgment race), the `#compare` and `#judgment` views, their titles, the Compare self-heal in `refresh()` and the arena CSS (`.cmp-input`, `.cmp-pick*`, `.cmp-controls`, `.cmp-reply`, `.cmp-th`, `.cmp-score`, `.cmp-q`, `.cmp-judge`, `.cmp-grade1`, `.cmp-sortbar`, `.cmp-more`, `.scatter`, `.sc-*`, `.subterm*`, `.ma-*`, `.ja-*`) | nothing; `.cmp-grid`, `.cmp-col`, `.cmp-h`, `.cmp-stats`, `.chip` stay for the graph cards | The pages are gone |
| The Models page's TypeSafe (Jev) card, `openJevKey`, `saveJevKey`, and `typesafe_key_set` in `settings_info` | the Connections page's TypeSafe entry (`TYPESAFE_API_KEY`, already in `integrations.py`) | The card saved through `/api/judgment-arena/key` and said it answered the Judgment race |
| Routes `GET /api/compare/history`, `/api/judgment-arena`, `/api/memory-arena`, `/api/memory-arena/stores`; `POST /api/compare/stream`, `/api/compare/clear`, `/api/compare/regrade`, `/api/compare/delete_run`, `/api/judgment-arena/key`, `/api/judgment-arena/stream`, `/api/memory-arena/clean`, `/api/memory-arena/stream` | nothing | Their handlers are gone |
| `"compare"` and `"memory-arena"` in `door.INTERNAL` | nothing | The arenas' own turn sources |
| `pricing.MODEL_CUTOFF` and `pricing.cutoff_for` | nothing | Only the arena's knowledge-cutoff column read them |
| `scoring.case_for_message` | nothing; `shootout.py` uses `load_cases` and `check_case` | Matched a race's prompt to a battery case; only the arena called it |
| `examples/tiny_memory_agent.py --demo` reading `evals/memory_arena.json` | `DEMO_SEED` in the example itself | The fixture is gone |
| Evals `test_model_arena.py`, `test_compare_history.py`, `test_memory_arena.py`, `test_judgment_arena.py`, `test_judgment_arena_race.py`, `test_judge.py`, `test_case_for_message_matches_trimmed_input`, `test_every_priced_model_has_a_knowledge_cutoff` | `test_the_removed_arenas_stay_removed` (`test_dashboard_routes.py`), `test_the_arena_only_knowledge_cutoffs_are_gone` (`test_providers.py`) | Their subject is gone |
| The arena half of `docs/benchmarks.md` (the live race, the K3 grade, the dry run, the scoreboard maths) | the shootout, `make eval-judge` | The page is gone |

Kept: the `arena` extra in `pyproject.toml` (it installed the Mem0, Zep and
LangMem stores; both went in cut 2, below) under its old name, so existing installs keep
working and `uv.lock` needs no change; `scoring.py` (`scripts/shootout.py`);
`pricing.py` (receipt, ledger, observability, scheduler, catalog, ablation).
`.env.example` still lists `ALFRED_MEMORY_PROBES` (line 406): the workshop may
not edit `.env.example`, so the owner removes that line.

## Audit cut 2 of 3: the hosted memory backends (2026-12-09)

Decision 0052. The owner said yes in his own words on 2026-12-09 ("yeah remove
the arenas and do the other cuts"). The audit scored leanness 5 of 10. Alfred is
local-first, and none of these four fact stores, each needing a hosted account,
was configured. Facts live in SQLite FTS5 only. Kept: the Notion episodic store,
Shared Memory, Gmail, Calendar, web search and the Claude plan route.

| Removed | Replaced by | Why |
|---|---|---|
| `alfred/memory/semantic/mem0_store.py`, `zep_store.py`, `langmem_store.py`, `supabase_store.py` | `SqliteFactStore` (`store.py`), as before by default | Leanness 5 of 10: hosted stores nobody runs |
| Their four branches in `Memory._make_fact_store` (and the method) | `Memory` always builds `SqliteFactStore` | One store left |
| `Settings.semantic_store` (`ALFRED_SEMANTIC_STORE`) | nothing; a leftover value is ignored | It chose between the stores |
| The Mem0, Zep, LangMem and Supabase Connections cards in `integrations.py` (`MEM0_*`, `ZEP_*`, `ALFRED_LANGMEM_POSTGRES`, `SUPABASE_*`) and their logos in `static/logos/connections/` | nothing | Their stores are gone |
| The `arena` and `supabase` extras in `pyproject.toml` (`mem0ai`, `zep-cloud`, `langgraph`, `supabase`) | nothing | Only the stores imported them |
| `FactStore.settle()` and `SqliteFactStore.settle()` | nothing; an SQLite fact is searchable when `add()` returns | A wait for eventually consistent hosted stores |
| `semantic.base.env_or()` | nothing | A blank-form-field guard only the hosted stores used |
| Interchange flag `hosted_store` reading the semantic store | reads the episodic store (Notion) only | Facts are always local |
| Evals: the opt-in Supabase, Mem0, Zep and LangMem conformance fixtures, the two `settle` tests, the two `env_or` tests, the three Zep tests in `test_swallowed_failures.py`, `test_the_langmem_store_still_has_what_it_imports` | `test_memory_loads_and_searches_with_no_hosted_backend`, `test_a_fact_is_searchable_the_moment_add_returns`, `test_no_hosted_store_or_its_setting_comes_back` (`test_fact_store_conformance.py`); `test_unused_extras.py` now pins that no hosted memory package returns | Their subject is gone |
| The upgrade-path rows in `docs/roadmap.md`, `docs/memory-backends-playbook.md` and its `docs/README.md` row, `sql/init_supabase.sql`, the Mem0, Zep, LangMem and Supabase blocks of `.env.example` | nothing | The stores are gone |

The file deletions, the `.env.example` blocks and the `uv.lock` refresh were done by hand in the follow-up commit, since the workshop cannot delete files or edit `.env.example`.

## Audit cut 3 of 3: one voice (2026-12-09)

Decision 0053. The owner said yes in his own words on 2026-12-09 ("yeah remove
the arenas and do the other cuts"). The audit scored leanness 5 of 10. Kept:
the Qwen3-TTS clone on the local MLX-Audio server (`ALFRED_TTS=mlx`,
`scripts/voice_server.sh`), which the dashboard and phone calls use. There was
no F5 path in the code.

| Removed | Replaced by | Why |
|---|---|---|
| macOS `say` in `voice.Mouth` (the default engine) and `voice._best_say_voice` | the clone; with it off, the reply stays printed and one line says "(voice is off: set ALFRED_TTS=mlx to hear replies)" | Leanness 5 of 10: a second engine nobody listens to |
| Kokoro in `voice.Mouth` (auto-picked when installed) | the clone | Leanness; it pulled about 2 GB of torch |
| `Mouth._speak_mlx` falling back to `say` when the server is down | the reply stays as text and "(voice is off: the voice server is not answering ...)" | One voice: a down server is said, not hidden behind another voice |
| `ALFRED_TTS=say`, `ALFRED_TTS=kokoro`, `ALFRED_VOICE` | `ALFRED_TTS=mlx` is the one switch (`voice.voice_on`); any other value means off | Their engines are gone |
| The `voice-neural` extra in `pyproject.toml` (`kokoro`, `soundfile`) | nothing | Only Kokoro needed it. `uv.lock` was refreshed by hand |
| `phone.js`: `phLocalSay` (the browser's `speechSynthesis` voice when the Mac's was off), its warm-up in `phCallOpen` and its cancel in `phStopVoice`; `PHC.localVoice` | `phShowAsText`, `PHC.voiceOff`, `PHC.shown`, `PH_VOICE_OFF`: the lines gather in the caption and the hint says "Voice is off. The reply is shown as text." | A third, unasked-for voice |
| `speak_reply`'s 409 text "The cloned voice is off. Set ALFRED_TTS=mlx." | "Voice is off. Set ALFRED_TTS=mlx." | There is only one voice to name |
| `test_phone.py::test_the_call_opens_the_mic_before_the_audio_context`'s `speechSynthesis` check; the `phLocalSay` case of `test_phone_handset.py::test_every_way_he_plays_a_line_starts_the_learning` | the `.play()` check; `test_no_page_has_a_second_voice`, `test_with_the_voice_off_the_reply_is_shown_as_text_and_the_hint_says_so`; the `Mouth` tests in `test_cloned_voice.py` | Their subject is gone |
| The `say` and Kokoro paragraphs of `docs/integrations.md`, the `[voice-neural]` note in `README.md` | one paragraph on the one voice | Same |

The `.env.example` `say` and Kokoro block (with `ALFRED_VOICE`) and the
`uv.lock` refresh were done by hand in a follow-up commit: the workshop may not
edit `.env.example` or run `uv`.

## Fox is the only builder (2026-12-10)

Decision 0072, Phase 1 of the Fox plan, approved by the owner on 2026-12-10.
Kept: the workshop hook, lock, notes and subagents in
`alfred/runtime/workshop.py`, which Fox's turn uses.

| Removed | Replaced by | Why |
|---|---|---|
| `delegate_task` in `alfred/tools/experimental.py` (upstream's Sub-Agents box: a coding job handed to pi), with `PI_INSTALL_HINT`, `_pi_supports_json`, `_project_pi_flags`, `_record_subagent_usage` and `_run_pi_json` | Fox (`/fox`); `run_command` and the two stubs stay experimental | One builder, behind the hook, lock and evals |
| `delegate_task` in `approvals.WRITES` and `approvals.OUTBOUND`, in the interchange's tool table and its legs table | nothing | The tool is gone. Tables that read old traces keep the name |
| `evals/deterministic/test_delegate.py`'s tests of the tool | the same file now pins that it is gone (the workshop cannot delete files) | Their subject is gone |
| The code-work offer's Yes, which sent `/workshop <message>` (`workshop_offer.py`, `render.js`) | Yes sends `/fox <message>` | Nothing leads to `/workshop` |
| `make propose`'s "runs it as `/workshop <task>`" | "gives it to Fox as `/fox <task>`" | Same |

Not yet removed: the bare `/workshop` door in `dashboard.chat_stream` and
the `workshop=True` branch of `Alfred.respond`. Section 5 of the protected
`evals/deterministic/test_workshop.py` pins them, and only the owner may
change that file. The `.env.example` lines for `delegate_task` and
`ALFRED_DELEGATE_TIMEOUT` are also his to remove (protected).

## 2026-12-10, decision 0073: /workshop retired (by Claude Code, finishing Fox's Phase 1)

- The dashboard's `/workshop <task>` door → removed. Typing `/workshop` now answers that building is Fox's job and points to `/fox`. Why: Fox is the only builder (decision 0070); his Phase 1 could not edit the protected test that pinned the door.
- `_chat_turn(..., workshop, ...)` in `alfred/ops/dashboard.py` → `_chat_turn(...)` without the flag: Alfred's dashboard turns never run as workshop turns.
- `.env.example`: the `delegate_task` and `ALFRED_DELEGATE_TIMEOUT` lines → removed with the tool (decision 0072).

## 2026-12-10, decision 0074: talk to Fox anywhere (Phase 3 of the Fox plan)

- `chat_stream`'s dashboard-only Fox check → `agents.route` on every source, with a handover reply (`transfer`) for "put me through to Fox". Why: one rule for every door, pinned by one table.
- The phone's one "Call Alfred" button → a picker, Call Alfred and Call Fox; the phone gains a fourth tab, Fox. Why: the owner calls either agent from the handset.
- `/api/voice/speak {text}` and `/phone/api/voice/speak {text}` → `{text, voice}`. Why: one speech server serves whichever agent holds the call. Alfred's voice is unchanged when `voice` is absent.
- `call.greeting(hour, last)` → `greeting(hour, last, agent=...)`, with Fox's own lines. Why: Fox calls the owner Mr Nair, never sir.
- New: `alfred/runtime/fox_voice.py`, `views/fox.js`, `views/fox.css`, the `--fox-plate` and `--fox-edge` tokens, routes `/api/fox`, `/api/fox/voice`, `/api/fox/voice/a`, `/api/fox/voice/b` and `/phone/api/fox`. Nothing upstream is replaced.

## 2026-12-10: two lanes and the ship path (decisions 0075, 0076)

| Changed | Old → new | Why |
|---|---|---|
| `stop.request/clear/requested/check/wait` | one event → one per agent, `agent="alfred"` by default | Stopping Fox never stops Alfred |
| Fox's turn lock | `agent_lock` → his own `fox_lock` | Alfred answers while Fox builds |
| `_chat_turn(..., workshop=...)` Fox path | `_fox_turn(message, emit, source)` → `_fox_turn(..., job_id)` returning the job | Every build is a job on the board |
| Fox's tools | none → `ship_push`, `ship_open_pr` | He ships his own work |
| workshop note line | "Never push. Vinay reviews and merges." → ship with the two tools; never merge | The ship path |
| `PROTECTED` in `alfred/runtime/workshop.py` | adds `.git` and `.git/` | His file tools never write git's own files |
| `_fox_turn(..., talk=True)` | → `_fox_talk_turn`, in Alfred's lane | A call to Fox never waits on his build |
| `--fox-plate` | red mix → blueprint blue mix, with `--fox-paper`, `--fox-blue`, `--fox-grid`, `--fox-grid-major`, `--fox-line` | Mr Nair asked for a blueprint (0077) |
| phone `.ph-foxhead` and its Call Fox button | removed: the Fox tab shows Alfred's page on Fox's face | One page, two faces (0077) |
| Overview diagram Self panel | "SELF — Alfred's memory of himself", "merged workshop sessions", "self card, on /workshop turns only" → "FOX — the builder's records and bench", "Fox's shipped jobs", "self card, on Fox's turns only" | Fox's band (0079) |
| `/api/workshop-stats` | `{rows, today_api_usd}` → adds `by_agent`, `by_model` | Turn times per agent and model (0079) |
| `usage.jsonl` rows | adds `subagent` ("" for the agent; a subagent name, or `writer:<name>`) | Usage per subagent (0080) |
| `workshop.AGENTS` for Fox | `AGENTS` → `FOX_AGENTS` (adds `researcher`) | Fox's researcher; Alfred keeps `AGENTS` (0080) |
| Plan-route prompt layout (Alfred) | chat window, memory and clock in the system prompt → in the prompt, under "The conversation so far", "This turn's context", "The message" | A cached system prefix (0081) |
| `releases.jsonl` records | adds `builds` | Fox's build-speed gate (0081) |

## 2026-12-10: Alfred passes builds, Fox reads the logs (decision 0078)

Nothing is removed. What changed shape:

| Changed | Old → new | Why |
|---|---|---|
| table `jobs` | gains `contract`, `checks`, `report` (JSON text, empty by default; `jobs.ensure` adds them to an older table) | A passed build carries a typed brief, its checks and Fox's report |
| `jobs.create(conn, brief, status, model, agent)` | → adds `contract=""` | The brief's JSON is stored with the job |
| `jobs.move(..., IN_REVIEW)` | always allowed from building → raises `jobs.DoneRefused` for a job with a contract until its checks passed and its report is filed | The harness refuses Done until the brief's checks pass |
| Fox's tools | `ship.tools(home, root)` → `fox.tools(home, root)`: the two shipping tools plus `bind_check`, `file_report`, `health`, `logs` | He binds checks, reports in fixed fields and reads the logs |
| Alfred's tools | gains `pass_to_fox`, `forward`, `builds`; `build_registry` drops any tool named in `fox_desk.BUILDER_TOOLS` | He passes builds and never holds a builder's tool |
| `SelfMemory._text` | one check (`find_private`) → two (`quotes.found`) | The owner's message text and log text never enter self.db |
| Alfred's pinned config hash | `419a999ce3cd` → `658183b1bcbb` | Three new tool schemas |
| a job that ends its turn | building → in_review → building → in_review, or needs_you when Done is refused | The Done gate |
| New | `alfred/runtime/brief.py`, `alfred/runtime/quotes.py`, `alfred/ops/health.py`, `alfred/tools/fox_desk.py`, table `fox_shown`, file `<home>/logs/handoffs.jsonl` | |
| SOUL.md "Workshop (/workshop turns...)" section | in Alfred's prompt → left out at load, file untouched | Building is Fox's (0082) |
| chat_log source | adds `fox_shipped` (one line per live job, never consolidated) | Alfred knows what Fox shipped (0082) |
| Left menu | Fox, Builds, Self-memory, Workshop stats under "Alfred" → their own "Fox" section; the Fox link reads "Lucius Fox" | Fox gets his own space (Mr Nair, 2026-12-10) |

## Phone app, round 3: one skeleton, every mark a fact (2026-12-10)

Decision 0083 redraws `/phone/` as one page for Alfred and Fox. No `/phone/api/`
route was renamed or removed. One read-only route, one file and five font
paths were added.

| Removed or changed | Old → new | Why |
|---|---|---|
| The bottom tab bar (`.ph-tabs`, `data-tab="alfred"`, `"files"`, `"log"`, `"fox"`) | → the Alfred/Fox switch at the top right (`data-face`), and a row of links above the call bar: Type, Files, Log, Forget key | One skeleton for both agents |
| Files and Log tabs | → full-screen sheets opened from that row, each with Close | The tab bar went |
| The Fox tab and its pane (`#ph-fox`, `#ph-fox-form`, `#ph-fox-msg`) | → Fox's face of the same page; his log is `#ph-fox-log` in the typed chat | His blueprint is Alfred's layout in blue |
| The red palette (`--ph-red`, `--ph-red-text`, `--ph-wash`, mixed from `--bad`) | → the token block in `phone.css`: green for Alfred, drafting blue for Fox | Red reads as an emergency |
| The SVG voice core (`phCoreSvg`, `phArc`, `PH_STATES`, `.ph-spin*`, `.ph-bar`, `.ph-pulse`, `.ph-breathe`, the tick ring, the dotted ring, the turning segmented ring, the wireframe, the four red squares) | → a canvas drawn by `core.js`: Alfred's dial, token arc and orb; Fox's radar | The decorative rings, crosshair ticks and viewfinder corners told the owner nothing |
| `R112` radius callout and its leader line on the core (`.ph-bp`, `.ph-bp-line`, `.ph-bp-text`); the mockups' `R118` was never built | removed | A radius in pixels is not a fact about the house |
| The dimension line `VOICE CORE · DIA 300` (`.ph-dimline`) | → the measured line (`.ph-dim`), which reads the next 24 hours and what waits, or the call's state and length | DIA was decoration |
| The round-2 title block (`.ph-titleblock`, `.ph-tb-k`, `.ph-tb-v`, `#ph-tb-rev`, `#ph-tb-bench`: Drawing, Dwg FX-01, Rev A, Bench) | → the header box (`#ph-tb`): BUILDING and NEEDS YOU from the job board, and a strip of live readings | Every mark carries real data |
| "On the bench" and the word "bench" (`#ph-bench`, `#ph-bench-count`, `phBench`, `.ph-job*`) | → the radar's dots, and the shared card for the job it is locked on | "Bench" was a mockup's word for the job board |
| The header's status tag (`#ph-status`, "Standing by", "On call 00:12") and the state label (`#ph-state-label`, `.ph-state`, `.ph-sq`) | → the measured line | One place for the state |
| "Waiting for you" list on standby (`#ph-waiting`, `#ph-wait-count`) | → the shared card (`#ph-card`): one waiting write at a time, with Decline, Approve and Next; the whole list stays on Files | One card for both agents |
| The call picker (`.ph-picker`, `#ph-call-fox`, `data-agent` on the call buttons) | → one call bar; the call is with whoever's face the page wears | One skeleton |
| The standby quick line (`#ph-quick`, `#ph-quick-msg`) and the chat's textarea | → the Type link, and the one `> Type to Alfred` / `> Type to Fox` bar (`#ph-form`, `#ph-msg`, now an input) | Typed chat is its own state |
| `phFoxSend(message)` | → `phSend(message, "fox")` | One sender for both logs |
| `phEntry(role, text, at)` markup `.ph-entry`, `.ph-entry-head`, `.ph-from-alfred` | → `phEntry(role, text, at, who)`, `.ph-ln`, `.ph-from-agent`; both speakers 17 px | The owner's messages are the size of the agents' |
| The numbered step rail on a call (`#ph-steps`, `#ph-rail`, `#ph-rail-count`, `.ph-step`) | → one readout line (`#ph-rail-now`): "Step 3 · search web" | The call screen is the transcript and three controls |
| `phCaption(text)` | → `phCaption(text, dimmed)`; a line is lit word by word as it plays (`phLightWords`) | The transcript lights with the voice |
| `phCallEnd` reset `agent: "alfred"` | → `agent: PH.face` | The page stays on whoever the call was with |
| New | `alfred/ops/static/phone/core.js`, `GET /phone/api/home` (`phone.home`), `/phone/core.js`, `phone.PENDING_FONTS` and their five `/phone/fonts/` paths (404 until the files are added) | |
| `phone.PENDING_FONTS` | removed: the round-3 faces are in `phone.FONTS` now their files are added | the fonts arrived (Mr Nair, 2026-12-10) |
| Phone home screen | the "Type" link only → a typed line on home too (`#ph-hform`), which opens the chat on send | Mr Nair could not type from home (2026-12-10) |
| Phone decline reason | `prompt("Why decline? (optional)")` → the app's own sheet (`#ph-why`, `phWhy`); error `alert()`s → toasts | the iOS system box did not look like the app |
| Alfred's and Fox's prompts | + the Estate note (`alfred/runtime/estate.py`, rule `system.estate`); `ALWAYS_LOADED_TOKENS` 4500 → 4800; Alfred's pinned hash 658183b1bcbb → 8bfcb785d5d3 | one account of who does what; Mr Fox / Sir Alfred (Mr Nair, 2026-12-10) |

## Proven recipes from shipped builds (2026-12-10)

Decision 0084. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| self.db table `skills` | gains `pitfalls`, `status`, `stale`, `reason`, `updated_at` (`SelfMemory` adds them to an older self.db) | A row with a status is a recipe on the trust ladder; an empty status is a self-skill as before |
| `SelfMemory.skills()` rows | gain those five keys | The Self-memory page shows a recipe's status and pitfalls |
| table `jobs` | gains `recipe_id`, `followed`, `path` (`jobs.ensure` adds them to an older table) | Which recipe a build was offered, whether Fox followed it, and the steps it took |
| `brief.file_report` and Fox's `file_report` tool | take an optional `followed`: yes, partly or no | The trust ladder counts followed jobs |
| `fox.respond(...)` | → adds `job=None`, written on the trace's `turn_start` line | A job's tool calls can be found in the trace |
| Fox's tools | six → seven: adds `recipe` | He reads a recipe on demand |
| Fox's first build message | the brief → the brief, then at most one recipe under "A recipe that worked before" | Guidance at planning; his system prompt is unchanged |
| `ship.retrospect` | the retrospective → the retrospective, then `recipes.settle` | Trust is counted and a live job leaves its recipe |
| `audit.gather` and `audit.propose` | gain the recipe bank: stale recipes are flagged in self.db, detours proposed | The audit's first write to self.db is the stale flag |
| `GET /api/fox` | gains `recipes`, each with its graph | Fox's page draws the spine and detours |
| `GET /api/self` skills | each gains `actions` | The owner confirms or retires a recipe |
| New | `alfred/runtime/recipes.py`, `POST /api/self/recipe/confirm`, `POST /api/self/recipe/retire`, `evals/deterministic/test_recipes.py` | |
| Phone home screen | the home text box (`#ph-hform`, `#ph-hmsg`) → removed again; "Type" opens the typed line as before | Mr Nair had missed the existing one; two were redundant (2026-12-10) |
| Calls, phone and dashboard | spoken "Noted. I'll come to that next." for each line added mid-turn → silent; added lines go as one message when the turn ends | repetitive filler (Mr Nair, 2026-12-10) |
| Phone call | + a "Stop talking" button (`#ph-stop`, act `stop`), shown only while he speaks | a visible way to stop him, beside tap-anywhere |
| `search_web` | Tavily results in its order → newest first, each title dated `[YYYY-MM-DD]`; description tells the model to lead with the newest and try `time_range` day first; Alfred's hash 8bfcb785d5d3 → afccbd0ab9c6 | "latest on Arsenal" led with a stale preview |
| End of turn (phone and dashboard calls) | `CONFIRM_MS` 700 → 1000, `HARD_CAP_MS` 2000 → 2500 (and `PH_`/`CALL_` copies) | both agents cut in before Mr Nair finished (2026-12-10) |
| Phone call tap / Stop | stopped the voice only → also drops the turn's stream, frees the floor and clears the queue | Fox kept streaming and his next line did not go in |
| Tool lines on a call | `read_page` "Reading the page." → "Let me have a read."; `search_web` "Searching the web." → "Let me look that up."; each said once a turn | said twice, sounded mechanical |
| Phone layout | `.ph-app` height 100dvh → `var(--ph-vvh, 100dvh)` from `visualViewport` | the iOS keyboard pushed the thread off screen |
| Phone colours | Alfred accent #38f28c → #0f8545; Fox accent #8cc8ef → #2b74c0, Fox ground #13304a → #091a2b; button text dark → white (`--ph-a-on`, `--ph-f-on`); + `--ph-acct` (#14a256, #4a93c8) for accent-coloured small text | Mr Nair asked for a deeper, less neon green and blue with white button text (2026-12-10) |

## Fox's build tree (2026-12-10)

Decision 0085. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Fox's tools | eight → nine: adds `build_slices` (also in `fox_desk.BUILDER_TOOLS` and `recipes.OWN_TOOLS`) | He splits a job and workers build the slices |
| state.db | gains table `slices` (`jobs.ensure` makes it; `jobs.record_slice`, `jobs.slices`) | Each slice's model, steps, minutes, step-ups and verdict |
| `jobs.pick_model` | a brief that says "slices" or "build tree" → Fable | Fox plans a split on Fable |
| `GET /api/builds` jobs | each gains `slices` | The Builds page lists them under the job |
| `build_in_parallel` | unchanged | It keeps the whole-suite gate per branch |
| New | `alfred/runtime/tree.py`, `evals/deterministic/test_build_tree.py`, `docs/decisions/0085-fox-build-tree.md` | |
| Phone sonar and orb | ring labels now / today / this week → moved to the Shipped quarter, where shipped jobs sit by how long ago they shipped (older than a week: counted, not drawn); ring radii 0.16/0.38/0.62 → 0.26/0.44/0.64, wider dot spacing, tap radius 26 → 40 px; canvas palette `--ph-acc` → `--ph-acct` (the lighter shade) | the sonar was crowded and hard to tap; keep the orb glow and the sonar as before (Mr Nair, 2026-12-10) |
| Fox's prompt by lane | FOX.md + Estate note in every build turn (484 tokens) → `fox.BUILD_NOTE` only (68); his talk lane gets the new FOX.md persona + the Estate note (709); an unedited old FOX.md in ~/.alfred is refreshed (`agents.OLD_DEFAULTS`), an edited one is kept | a proper persona when he talks, none when he builds (Mr Nair, 2026-12-10) |
| Alfred's orb glow | 0.2 + voice at rest → a slow breathing glow of about 0.6 at rest; a voice makes it brighter | the call ball glows and the home one did not (Mr Nair, 2026-12-10) |
| Build-tree workers | usage rows only → every worker and reviewer tool call and model call in the trace with `agent: fox`, `worker` and `job`; `recipes.job_events` reads them; `retro` proposes a lesson for a slice that stepped up or came back, citing the job and slice | so worker steps feed his recipes and lessons, and show on Traces (Mr Nair, 2026-12-11) |

## The Estate, step 1: the shell (2026-12-10)

Decision 0086. No page was removed. The light theme and its toggle were.

| Changed | Old → new | Why |
|---|---|---|
| Page title | "Alfred" → "The Estate" | The owner's name for the product |
| Page top | nothing above the rail → `<header id="estate-top">`: the name, seven tabs, each agent's state and model, a clock | Step 1 of the approved design |
| Rail | every page listed, in five groups → only the pages of the current tab, no group labels; each link gains `data-tab` | A tab that is not built yet shows the old pages that cover it |
| Theme | system / light / dark toggle → dark only (`data-theme-lock="dark"`, `themeLock` in `theme.js`); the button stays in the HTML, hidden | The owner's rule: no light theme. `embed.html` is not locked |
| Head script | applied the stored `alfred-theme` → sets dark | Same |
| Ground | Sonar's black with a 24px grid → the Estate's `#01060a` with a 44px grid and glows, except on the dense pages | The spec's ground token |
| `GET /api/estate` | new, read-only | The top bar's agents, and any Mac permission prompt as `notices` (decision 0276) |
| New | `alfred/ops/estate.py`, `alfred/ops/static/design/estate.css`, `alfred/ops/static/views/estate.js`, `evals/deterministic/test_estate_shell.py`, `docs/decisions/0086-estate-shell.md` | |
| Estate fonts | named only → `orbitron.woff2`, `exo-2.woff2` + OFL licences in `design/fonts/`, declared in `estate.css` | Mr Nair okayed the download (2026-12-11) |
| Phone round 4 | `PH_SPEAKER_TAP`, `PH_HANDSET_TAP` removed (no "tap stops me" line); orb 0.25 → 0.29 and sonar 0.37 → 0.43 of the core box; orb dots 300 → `PH_ORB_DOTS` 180, smaller; Stop talking gets `.ph-stop`, 34 px | Mr Nair, 2026-12-11 |
| Merge word | "mr" → "ship" ("ship 34"); `ship.MR` matches both; user-facing "your mr" copy now "your ship"; `_speakable` says "ship" for a lone mr/m&r; the Estate note and `fox.BUILD_NOTE` tell both agents to ask for ship | a voice read "mr" as "mister" (Mr Nair, 2026-12-11) |
| Phone icon | `icon.svg` → `icon-32/180/192/512.png` (the Estate crest) in the page and the manifest, purpose any; `icon.svg` still served | Mr Nair locked in the icon (2026-12-11) |
| Phone header | Alfred's "1st word" reading → "then", the event after the next | Mr Nair found the timing no use (2026-12-11) |
| Speech flow | `phAhead(PHC.say[0])` → `PH_AHEAD` (2) lines made ahead, also when a line arrives mid-speech; new `voice.trim_silence` cuts clip ends to 30 / 90 ms | pauses between sentences, for Alfred and Fox (2026-12-11) |
| File cards | links shown as site + short path, `<<<BEGIN DATA` marker and what follows dropped (`phTidy`); cards wrap long tokens | a link ran out of the card (2026-12-11) |
| Overnight audit | new `tree_slices` source and "The build tree" section; proposes routing one size up, narrower slices, sharper slice briefs | so the overnight Estate build makes Fox and his workers faster (Mr Nair, 2026-12-11) |
| Phone app name | "Alfred" → "The Estate" (manifest name and short_name, title, home-screen label, key screen); the key screen no longer names `alfred phone add` | Mr Nair (2026-12-11) |
| Fox chat | a typed message to Fox was always a build job → only `fox.is_build_request` (a build verb, "/fox", or a 40-word brief) makes a job; other lines are talk | "hey fox whats up" became job 4 (Mr Nair, 2026-12-11) |
| Job card titles | `phJobTitle` cut the raw brief at 34 characters → the first sentence without "Build", "Estate step N: Page" for stepped jobs | same report |
| Fox job card | showed the raw brief clamped to two lines → `phJobTitle` as its title, and More / Less (or a tap on the card) opens `phJobFull`: stage, model, steps, PR, last change and the whole brief | Mr Nair could not see what Fox is working on (2026-12-11) |

## The Estate, step 2: Command, the landing page (2026-12-11)

Decision 0088. No page was removed: Approvals, Gateway, Inbox, Nudges and Lucius Fox stay on the rail under the Command tab.

| Changed | Old → new | Why |
|---|---|---|
| Command tab | opened `#approvals` → opens `#command`, its own page | Step 2 of the approved design |
| Landing address | no hash opened `#overview` → opens `#command` (`main.js`, `estate.js`, the rail's home link) | Command is the landing page |
| Rail | 29 links → 30: a Command link above the old pages of its tab | The page needs a link to be lit and reached |
| Chat dock | on every page → hidden on `#command` only (`body[data-page="command"]` in `design/estate.css`); the channel sends through it | The channel is where he talks on that page |
| `lgSelfDrawn` (`views/kit.js`) | + `command` | `main.js` must not redraw over the canvas or the command line |
| `GET /api/command` | new, read-only | Everything the page shows, one key per panel, `null` when its source cannot be read |
| New | `alfred/ops/command.py`, `alfred/ops/static/views/command.js`, `command-estate.js`, `command.css`, `evals/deterministic/test_command_data.py`, `test_command_estate.py`, `test_command_page.py`, `test_command_wiring.py`, `docs/decisions/0088-estate-command.md` | |

## The Estate, step 3: Traces (2026-12-11)

Decision 0089. No page was removed: Turns, Trace search, Loop, Tools, Observability, Gate audit, Search, Skill trace and Cost by block stay on the rail under the Traces tab.

| Changed | Old → new | Why |
|---|---|---|
| Traces tab | opened `#turns` → opens `#logbook`, its own page | Step 3 of the approved design |
| Rail | 30 links → 31: a Traces link above the old pages of its tab | The page needs a link to be lit and reached |
| `lgSelfDrawn` (`views/kit.js`) | + `logbook` | `main.js` must not redraw over a scrolled logbook |
| `GET /api/logbook`, `GET /api/logbook?turn=<id>` | new, read-only | Everything the page shows, one key per panel, `null` when its source cannot be read |
| New | `alfred/ops/logbook.py`, `alfred/ops/static/views/logbook.js`, `logbook.css`, `evals/deterministic/test_logbook_data.py`, `test_logbook_page.py`, `test_logbook_wiring.py`, `docs/decisions/0089-estate-traces.md` | |

## The Estate, step 4: Builds (2026-12-11)

Decision 0090. No page was removed: the old Builds page is the Job table at `#jobs`, on the rail under the Builds tab with Evals, What's new and Workshop stats.

| Changed | Old → new | Why |
|---|---|---|
| `#builds`, `VIEWS.builds` | the job table (`views/builds.js`) → the Estate's Builds page (`views/buildboard.js`) | Step 4 of the approved design |
| `views/builds.js` | `VIEWS.builds` → `VIEWS.jobs`, reached at `#jobs` as "Job table"; it no longer writes the rail's `n-builds` count | The only page with every job of every day in one table, and the overnight audit |
| Rail | 31 links → 32: Job table | The old page needs a link to be reached |
| `n-builds` on the rail | jobs not closed → jobs in the Needs you group, written by `views/buildboard.js` | One writer; the count is what waits for the owner |
| `lgSelfDrawn` (`views/kit.js`) | + `builds` | `main.js` must not redraw over a scrolled board |
| `GET /api/buildboard`, `GET /api/buildboard?job=<id>` | new, read-only | Everything the page shows, one key per panel, `null` when its source cannot be read |
| New | `alfred/ops/buildboard.py`, `alfred/ops/static/views/buildboard.js`, `buildboard.css`, `evals/deterministic/test_buildboard_data.py`, `test_buildboard_page.py`, `test_buildboard_wiring.py`, `docs/decisions/0090-estate-builds.md` | |

## The Estate, step 5: Graph and Overview (2026-12-11)

Decision 0091. No page was removed: the old Overview is Harness at `#harness`, on the rail under the Overview tab, and the old Graph is Workflows at `#workflows`, on the rail under the Graph tab beside Interchange.

| Changed | Old → new | Why |
|---|---|---|
| `#overview`, `VIEWS.overview` | the harness diagram (`js/views.js`) → the Estate's Overview page (`views/rooms.js`, with `views/rooms-estate.js` for the canvas) | Step 5 of the approved design |
| `#graph`, `VIEWS.graph` | the graph workflows page (`js/views.js`) → the Estate's Graph page, the wiring diagram (`views/wiring.js`) | Step 5 of the approved design |
| `overview(d)` in `js/views.js` | → `harness(d)`, reached at `#harness` as "Harness" | The only page with the harness diagram, the live numbers on its wires and the usage tiles |
| `graph(d)` in `js/views.js` | → `workflows(d)`, reached at `#workflows` as "Workflows"; the rail's `n-graph` count of graph turns moved to its link | The only page that runs a graph workflow by hand and lists the graph turns |
| Links to the old Graph page | `#graph` → `#workflows` in `js/graph.js`, `js/views.js` and `views/alfred.js` | They meant the workflows page |
| `main.js` | the pages it never rebuilds mid-animation: `overview`, `graph` → `harness`, `workflows` | The check follows the pages it was written for |
| Rail | 32 links → 34: Harness, Workflows | The old pages need a link to be reached |
| `lgSelfDrawn` (`views/kit.js`) | + `graph`, `overview` | `main.js` must not redraw over the canvas or a picked room |
| `GET /api/wiring`, `GET /api/rooms` | new, read-only | Everything the two pages show, `null` when a source cannot be read |
| `evals/e2e/test_dashboard.py` | opens `#harness` where it opened `#overview` | Its checks were written for the harness diagram |
| New | `alfred/ops/wiring.py`, `alfred/ops/rooms.py`, `alfred/ops/static/views/wiring.js`, `wiring.css`, `rooms.js`, `rooms-estate.js`, `rooms.css`, `evals/deterministic/test_wiring_data.py`, `test_wiring_page.py`, `test_rooms_data.py`, `test_rooms_page.py`, `test_graph_overview_wiring.py`, `docs/decisions/0091-estate-graph-overview.md` | |

## The Estate, step 6: Memory (2026-12-11)

Decision 0092. No page was removed or moved: the old Memory page keeps `#memory` and its sub-pages, and is "Memory pillars" on the rail under the Memory tab.

| Changed | Old → new | Why |
|---|---|---|
| The Memory tab | `#memory` → `#memorybook`, the Estate's Memory page (`views/memorybook.js`) | Step 6 of the approved design |
| Rail link "Memory" (`#memory`) | → "Memory pillars", same address, same `n-mem` count | The new page takes the name; the old page has sub-addresses other pages link to, so it does not move |
| Rail | 34 links → 35: Memory (`#memorybook`) | The new page needs a link for the tab to light |
| `TITLES` (`js/main.js`) | + `memorybook`, + `memory` as "Memory pillars" | The page titles follow the rail |
| `lgSelfDrawn` (`views/kit.js`) | + `memorybook` | `main.js` must not redraw over a picked entry or the search box |
| `GET /api/memorybook`, with `?store=`, `?q=`, `?entry=` | new, read-only | Everything the page shows, `null` when a source cannot be read |
| Writes | none new: the page posts to `POST /api/memory` (`correct_fact`, `forget_fact`, `confirm_pending`, `reject_pending`) and `POST /api/self/lesson/confirm` and `/retire` | They already replace instead of overwriting and keep history |
| New | `alfred/ops/memorybook.py`, `alfred/ops/static/views/memorybook.js`, `memorybook.css`, `evals/deterministic/test_memorybook_data.py`, `test_memorybook_page.py`, `test_memorybook_wiring.py`, `docs/decisions/0092-estate-memory.md` | |

## The Estate, step 7: Settings (2026-12-11)

Decision 0093. No page was removed or moved: Models, Connections and Behaviour keep `#models`, `#connections` and `#settings`, on the rail under the Settings tab.

| Changed | Old → new | Why |
|---|---|---|
| The Settings tab | `#models` → `#switchboard`, the Estate's Settings page (`views/switchboard.js`) | Step 7 of the approved design |
| Rail | 35 links → 36: Settings (`#switchboard`), first in Setup | The new page needs a link for the tab to light |
| `TITLES` (`js/main.js`) | + `switchboard` | The page title follows the rail |
| `lgSelfDrawn` (`views/kit.js`) | + `switchboard` | `main.js` must not redraw over an armed button or a refusal |
| `GET /api/switchboard` | new, read-only | Everything the page shows, `null` when a source cannot be read |
| Writes | none new: the page posts to `POST /api/route`, `POST /api/ladder` and `POST /api/chat/stop` | Each already guards itself; the page is a second place to use them |
| `settings-changes.jsonl` in the home | new: one line per successful `POST /api/ladder`, `/api/route`, `/api/settings` or `/api/pin` (`dashboard.note_setting`) | "Recent changes" had no source. The line is built from the route's arguments, never message text |
| New | `alfred/ops/switchboard.py`, `alfred/ops/static/views/switchboard.js`, `switchboard.css`, `evals/deterministic/test_switchboard_data.py`, `test_switchboard_page.py`, `test_switchboard_wiring.py`, `docs/decisions/0093-estate-settings.md` | |

## Memory keeps its sources (2026-12-11)

Decision 0087. Nothing was removed or renamed. Every migration adds columns; no row is rewritten or deleted.

| Changed | Old → new | Why |
|---|---|---|
| state.db `facts` | gains `quote`, `said_at`, `said_where`, `said_by`, `source_rows`, `ends_at`, `last_used` | The sentence a fact came from, when, where and by whom; a known end; the date of its last use |
| state.db `pending_facts` | gains `quote`, `said_at`, `said_where`, `said_by`, `source_rows`, `ends_at` | A fact that waits for the owner keeps its source |
| `SqliteFactStore.update` | edited the row in place → adds a new row and closes the old one, pointing at it | Replace, never overwrite. The fact's id changes on an edit |
| `SqliteFactStore.write`, `add`, `hold` | gain the provenance keywords | Same |
| `SqliteFactStore.file` | each fact gains the provenance fields, `ended` and `history`; new `retired()` | History stays readable |
| `consolidation.kept_if_due` | kept what passed the filters → first grounds each fact in the batch's chat rows (`ground`); new drop reason `ungrounded`; trail rows gain `quote`, `said_by`, `corrected_from` | No note without a source turn; a contradicted note is corrected |
| `SUMMARIZER_PROMPT` | each fact also asks for `quote` and `ends` | The code checks the quote; it does not trust it |
| self.db `lessons`, `skills` | gain `jobs` (backfilled from "Job N" evidence lines) | Every lesson and recipe points to its jobs |
| `retro.candidates` | each candidate gains `jobs` | Same |
| Memory page, Your file | the opened fact shows its sentence, date, place, speaker, end and what it replaced | The brief |
| New | `alfred/ops/memory_health.py`, `evals/deterministic/test_fact_provenance.py`, `test_consolidation_grounding.py`, `test_lesson_jobs.py`, `test_memory_health.py`, `test_memory_page_sources.py`, `docs/decisions/0087-memory-keeps-its-sources.md` | |


## The Oracle, step 1: profile and walls (2026-12-11)

Decision 0101. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Agent registry | `alfred`, `fox` → adds `oracle` (`agents.ORACLE`, ORACLE.md, calls nobody); `ALFRED, FOX` → `ALFRED, FOX, ORACLE` | Mr Nair asked for a nightly researcher (2026-12-11) |
| Stop requests | Alfred's and Fox's → adds the Oracle's (`stop.ORACLE`) | Her own Stop button |
| `test_fox` registry test | `test_the_registry_has_two_profiles_...` → `test_the_registry_has_alfred_and_fox_...`, asserts a subset | a third profile is not a change to Fox |
| New | `alfred/runtime/oracle/` (`__init__`, `store`, `lane`, `profile`), `alfred/runtime/personas/ORACLE.md`, `evals/deterministic/test_oracle_profile.py`, `docs/decisions/0101-oracle-profile.md` | |

## The Oracle, step 2: the standing brief and research requests (2026-12-11)

Decision 0102. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| `ship.runner` | merge card, else the fallback → also carries out an approved `oracle_standing_brief` card (`standing.apply`) | the standing brief changes only on Mr Nair's approval |
| `oracle.profile.standing_brief` | the file or "" → `standing.current`: the approved brief, else the seed without Career | the desks have a brief before the first approval |
| `oracle.db` | table `questions` → `requests` (asker, why, kind, clarify, result_ref, status); gains `standing_edits` (each approval used once) | the spec's research requests, the two-way street (Mr Nair, 2026-12-11) |
| New | `alfred/runtime/oracle/standing.py`, `alfred/runtime/oracle/requests.py`, `evals/deterministic/test_oracle_requests.py`, `docs/decisions/0102-oracle-standing-brief-and-requests.md`, `docs/build-logs/oracle/step-2.md` | |

## The Oracle, step 3: readers and the editor (2026-12-11)

Decision 0103. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| New | `alfred/runtime/oracle/turns.py`, `findings.py`, `reader.py`, `editor.py`, `desk.py`, `evals/deterministic/test_oracle_pipeline.py`, `docs/decisions/0103-oracle-readers-and-editor.md`, `docs/build-logs/oracle/step-3.md` | the spec's two-stage quarantine (wall 3) |

## The Oracle, step 4: desks, clocks and the budget (2026-12-11)

Decision 0104. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Scheduler built-ins | adds `oracle_night` (every 15 minutes: starts her night run once a night between 01:00 and 05:30, in its own thread, and nudges when the brief is filed) | the spec's night run |
| Reader hook | a page address was privacy-checked whole → its digits are taken out first (names, emails and home paths still checked) | arXiv ids read as phone numbers in the first live run |
| New env var | `ORACLE_NIGHT_TOKENS` (default 10 percent of `ALFRED_DAILY_TOKENS`) | her night budget |
| New | `alfred/runtime/oracle/desks.py`, `night.py`, `evals/deterministic/test_oracle_night.py`, `docs/decisions/0104-oracle-night-run.md`, `docs/build-logs/oracle/step-4.md` | |
| Sport and world desks | `Desk.feed` (one Manchester United feed) → `Desk.feeds` (Premier League, Champions League, Formula 1, the Grand Slams, the NBA run-in, each read only in season; a new `world` desk reads BBC world news) | Mr Nair's own desk answers |

## 2026-12-11: Alfred.app, a launcher for Full Disk Access (decision 0171)

Nothing was removed or renamed. Nothing is installed by this change.

| What | Old → new | Why |
|---|---|---|
| `scripts/install_supervisor.sh` | adds `--launcher`: the agent's first program is `~/.alfred/app/Alfred.app/Contents/MacOS/Alfred`, then Python as before | Full Disk Access goes to Alfred, not to Python |
| New | `scripts/launcher/alfred_launcher.c`, `scripts/build_launcher.sh`, `evals/deterministic/test_launcher.py`, `docs/decisions/0171-alfred-launcher.md` | |

## Gordon, step 1: profile, walls and verdict record (2026-12-11)

Decision 0111. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Agent registry | adds `gordon` (`agents.GORDON`, GORDON.md, calls nobody); `ALFRED, FOX, ORACLE` → `ALFRED, FOX, ORACLE, GORDON` | Mr Nair asked for an inspector (2026-12-11) |
| Stop requests | adds Gordon's (`stop.GORDON`) | His own Stop button |
| New | `alfred/runtime/gordon/` (`__init__`, `store`, `lane`, `profile`), `alfred/runtime/personas/GORDON.md`, `evals/deterministic/test_gordon_profile.py`, `docs/decisions/0111-gordon-profile.md` | |

## Gordon, step 3: claims against receipts (2026-12-11)

Decision 0113. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Scheduler built-ins | adds `gordon_claims` (daily, no model) | Gordon's nightly claims check |
| New | `alfred/runtime/gordon/claims.py`, `evals/deterministic/test_gordon_claims.py`, `docs/decisions/0113-gordon-claims.md`, `docs/build-logs/gordon/step-3.md` | |

## Gordon, step 4: blind review (2026-12-11)

Decision 0114. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| `test_gordon_profile` wall 5 | his package may not import `alfred.runtime.workshop` → may import `workshop.PROTECTED` only | the review flags protected files from the one list |
| New | `alfred/runtime/gordon/review.py`, `evals/deterministic/test_gordon_review.py`, `docs/decisions/0114-gordon-review.md`, `docs/build-logs/gordon/step-4.md` | |

## Gordon, step 5: drills (2026-12-11)

Decision 0115. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Scheduler built-ins | adds `gordon_drills` (weekly, no model) | Gordon's drills |
| `test_gordon_profile` wall 5 | no `approvals.Gate` anywhere in his package → allowed in `drills.py` only | the email drill builds a gate over fixture tools in a throwaway home |
| New | `alfred/runtime/gordon/drills.py`, `evals/deterministic/test_gordon_drills.py`, `docs/decisions/0115-gordon-drills.md`, `docs/build-logs/gordon/step-5.md` | |

## Gordon, step 6: ladder score and the Oracle's sourcing (2026-12-11)

Decision 0116. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Scheduler built-ins | adds `gordon_ladder` (daily, no model) | Gordon's ladder score |
| `test_gordon_profile` wall 5 | his package may not import `alfred.runtime.ladder` → may read it, never call `set_rung`, `_save` or `streaks` | the ladder score reads the rungs |
| New | `alfred/runtime/gordon/ladder_score.py`, `alfred/runtime/gordon/sourcing.py`, `evals/deterministic/test_gordon_ladder_sourcing.py`, `docs/decisions/0116-gordon-ladder-and-sourcing.md`, `docs/build-logs/gordon/step-6.md` | |

## Gordon: three more Estate checks (2026-12-11)

Decision 0142. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Estate inspection | adds `secrets and packages` and `change log` (one row each per live Fox build) and `private items` (Alfred's replies on shared channels against Selina's private headlines) | three faults code can catch with no model |
| `profile.estate_command` | kinds `lint`, `numstat` → `lint`, `numstat`, `diff` (`git show --unified=0`), `names` (`git show --name-status -M`); the `git show` flags now sit in `profile.ESTATE_SHOW` | the new rows need a commit's added lines and its removed and renamed files; no process starts outside `profile.py` |
| `estate.fox_builds` | its query for live builds moved into `estate._live`, which the two new build rows share | one list of live builds |
| New | `docs/decisions/0133-gordon-three-more-checks.md`, `docs/build-logs/gordon/step-9.md` | |

## Act replies re-enter the talk as data (2026-12-11)

Decision 0142. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| `peers.talk_prompt` | every past line plain → a reply code composed (`act: true` in its meta) goes inside data markers | it can quote a headline, a claim or a diff |
| `peers.history` | rows of role and content → also `act` | the prompt needs to know which replies code composed |
| New | `docs/decisions/0142-act-replies-re-enter-the-talk-as-data.md`, `docs/build-logs/agents/step-14.md` | |

## The two pages tested through the phone door (2026-12-11)

A fix found by the new test. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| `oracle/page.py` `report`, `cancel`, `answer` | created her store when asked about a request on a Mac she had never run on → answer 404 and create nothing (`_has_store`) | a read, or a refused write, must not make a store |
| New | `evals/deterministic/test_phone_peers_door.py`, `docs/build-logs/agents/step-13.md` | the routes run through the real handler with a real key |

## Claims and sources on Gordon's page (2026-12-11)

Decision 0141. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| `/phone/api/gordon` | gains `claims` and `sources`: a week's verdicts counted for checks `claim` and `citation`, and the failing ones | two of his checks had no place on the page |
| `failing` | also lists failing claims (kind `claim`) and sources (kind `source`) | one list of everything failing |
| New | `docs/decisions/0141-claims-and-sources-on-gordons-page.md`, `docs/build-logs/agents/step-12.md` | |

## What changed and the heaviest turns on Gordon's page (2026-12-11)

Decision 0140. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| `/phone/api/gordon` | `inspection` gains `changed` (segments newly failing and fixed since the inspection before); the data gains `heaviest` (the last day's three largest turns) | what is different today, and where the tokens went |
| `estate.py` | adds `heavy_turns` | the ledger summed by turn |
| New | `docs/decisions/0140-what-changed-and-heaviest-turns.md`, `docs/build-logs/agents/step-11.md` | |

## Selina's page shows his steer (2026-12-11)

Decision 0139. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| `feedback.caps` | its own count → built from the new `feedback.steer(rows)` | the page and the night's pick share one rule |
| `feedback.recent` | its cut-off date is now `feedback.since()` | the page reads the same window |
| `/phone/api/selina` | gains `steer`: thumbs up and down by desk and the places each desk moved | he sees that a thumb counted |
| New | `docs/decisions/0139-selinas-page-shows-his-steer.md`, `docs/build-logs/agents/step-10.md` | |

## Gordon checks for context creep (2026-12-11)

Decision 0138. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Estate inspection | adds the row `context` (subject `estate`): the median input tokens of each agent's loop calls in the last day against the week before | spend can stay level while every call grows heavier |
| `estate.py` | adds `call_sizes`, `context`, `CREEP`, `CREEP_FLOOR`, `CREEP_CALLS`, `CONTEXT_KINDS` | the check |
| His phone page | the Spend segment is now the worst of `spend` and `context` | one segment for what the tokens cost |
| New | `docs/decisions/0138-gordon-context-creep.md`, `docs/build-logs/gordon/step-10.md` | |

## Open a check and the report on Gordon's page (2026-12-11)

Decision 0137. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Phone routes | add `GET /phone/api/gordon/report` | the inspection's full report on the phone |
| `/phone/api/gordon` | `inspection` gains `report`, the day of the newest report on file | the button is drawn only then |
| "All checks" on his page | a line a check → a button that opens to the rows behind it | which file check, which build |
| New | `docs/decisions/0137-open-a-check-and-the-report.md`, `docs/build-logs/agents/step-9.md` | |

## Stop a request from Selina's page (2026-12-11)

Decision 0136. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Phone routes | add `POST /phone/api/selina/cancel` | stop a watch with one tap |
| `/phone/api/selina` | each request gains `stop` (his own and waiting) and `watch` (a standing request) | the page draws the button only where the Mac says so |
| `oracle/page.py` | adds `cancel`, `STOPPABLE` | the same rule as "stop watching 4" |
| New | `docs/decisions/0136-stop-a-request-from-selinas-page.md`, `docs/build-logs/agents/step-8.md` | |

## Gordon's trend and the counts in the switch (2026-12-11)

Decision 0135. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| `page._inspection` | one function → it calls the new `_batches` (rows into inspections) and `_segments` (an inspection into the sight's groups) | the trend needs every inspection grouped the same way |
| `/phone/api/gordon` | `inspection` gains `trend`: failing segments at each of the last seven inspections | is the Estate getting cleaner |
| `PH_PEERS` entries | gain `badge` and `badgeSays` | a count beside the name in the switch |
| `selDraw`, `gorDraw` | draw whenever called → only when their own page is up | a page's data now loads while another page is on screen |
| `phStart` and the home poll | also call `phPeerBadges` | the counts |
| New | `docs/decisions/0135-gordon-trend-and-switch-counts.md`, `docs/build-logs/agents/step-7.md` | |

## More answers by code from Selina and Gordon (2026-12-11)

Decision 0134. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Selina's requests by chat | adds "what's in the brief?" (the newest brief's top five, under the numbers the thumbs use) and "what did you find on X?" (a word search over her findings store) | two answers her store already holds, with no model |
| Gordon's requests by chat | adds "spend" (the last day's tokens per agent), "ladder" (his newest recommendation per class) and "status" (the newest inspection by group) | three answers his record already holds, with no model |
| "Gordon, are we clean?" | a talk turn → the "status" reply, decided by code | Mr Nair asked for it by that phrase |
| `peers.ACTS` | 10 patterns → 15; adds `BRIEF`, `FOUND`, `SPEND`, `LADDER`, `STATUS` | the five requests |
| `peers.TALK_NOTE` | one sentence more for each agent | the talk turn can suggest the new phrases |
| New | `docs/decisions/0134-more-answers-by-code.md`, `docs/build-logs/agents/step-6.md` | |

## Gordon's page on the phone (2026-12-11)

Decision 0124.

| Changed | Old → new | Why |
|---|---|---|
| The phone's switch | three names → four; adds Gordon | his page |
| `phPeerIs`, `phPeerAgent`, `phPeerOpen`, `phPeerLoad`, `phPeerChat` | `selina.js` → `peers.js`, and they now serve any page in `PH_PEERS` | two pages share them |
| `phSelinaAct` | → `selAct`, called through `phPeerAct` | a press goes to the page that owns its prefix |
| `SEL_AGENT`, `SEL.timer` | removed; the agent name is in `PH_PEERS.selina`, the timer is `PHP.timer` in `peers.js` | one place |
| `#ph-peer-talk` | class `ph-brk` → `ph-cut`, inside a new `.ph-peerbar` with `#ph-peer-jump` | Gordon's bar has two buttons |
| `estate.spend` | its ledger read moved into `estate.usage_by_agent` | his page counts today's tokens the same way |
| Phone routes | add `GET /phone/api/gordon`, `/phone/api/gordon/chat`, and the files `/phone/peers.js`, `/phone/gordon.js`, `/phone/gordon.css` | his page |
| Phone token block | adds his nine colour tokens (`--ph-g-*`) | one colour family, named once |
| `test_phone_round3`, `test_phone`, `test_phone_selina`, `test_dashboard_routes` | the switch's names include Gordon; the new routes are pinned | the same |
| New | `alfred/runtime/gordon/page.py`, `alfred/ops/static/phone/gordon.js`, `alfred/ops/static/phone/gordon.css`, `alfred/ops/static/phone/peers.js`, `evals/deterministic/test_phone_gordon.py`, `docs/decisions/0124-gordon-phone-page.md`, `docs/build-logs/agents/step-5.md` | |

## More to ask Selina and Gordon (2026-12-11)

Decision 0123. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| `peers.act`, `peers.act_matches` | an `if` chain over three patterns → one table, `peers.ACTS`, that both read | seven more requests, and the two cannot drift apart |
| Selina's requests by chat | "look into X", a thumb → adds "keep an eye on X" (standing), "what are you watching?", "stop watching 4", "tonight, look into X" | watches and the night run, with no model |
| Gordon's requests by chat | "inspect" → adds "run the drills", "what failed?", "review PR 41" (his stored review, read back) | the record, with no model |
| `peers._selina_desk` | adds his open standing requests | her talk turn knows what she watches |
| `peers.TALK_NOTE` | one sentence more for each agent | the talk turn can suggest the new phrases |
| New | `docs/decisions/0123-more-to-ask-selina-and-gordon.md`, `docs/build-logs/agents/step-4.md` | |

## Selina's page on the phone (2026-12-11)

Decision 0141. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| The phone's switch | two names beside the wordmark → one row under it, a column a name; adds Selina | room for four agents |
| `phFace`, `phShow`, `phSend` in `phone.js` | Alfred or Fox → any face in `PH_FACES`; a new state `peer` for a page that is a scrolling column | Selina's page |
| `phone.history` | every source → leaves out his talks with Selina and Gordon | each agent's talk is on its own page |
| Phone routes | add `GET /phone/api/selina`, `/phone/api/selina/chat`, `/phone/api/selina/report/<id>`, `POST /phone/api/selina/thumb`, `/phone/api/selina/answer`, and the files `/phone/selina.js`, `/phone/selina.css` | her page |
| `feedback` | adds `clear` | a second tap takes a thumb back |
| Phone token block | adds her nine colour tokens (`--ph-s-*`) | one colour family, named once |
| `test_phone_round3`, `test_phone` | the switch's names now include Selina | the same |
| `test_dashboard_routes` | pins the new routes; allows `_selina_report(self.path)` | the route guard |
| New | `alfred/runtime/oracle/page.py`, `alfred/ops/static/phone/selina.js`, `alfred/ops/static/phone/selina.css`, `evals/deterministic/test_phone_selina.py`, `docs/decisions/0132-selina-phone-page.md`, `docs/build-logs/agents/step-3.md` | |

## Alfred reads Gordon's verdicts (2026-12-11)

Decision 0120. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Alfred's tools | adds `gordon_verdicts` (read only) | Alfred can say what Gordon found |
| Alfred's pinned config hash | `1896755d7679` → `304757621795` | one more tool |
| `interchange.TOOLS`, `TOOL_LEGS`, `corpus` sources | add `gordon_verdicts` (private and untrusted; source `gordon`) | a verdict may quote a diff or a log |
| New | `alfred/tools/gordon_verdicts.py`, `evals/deterministic/test_gordon_verdicts_tool.py`, `docs/decisions/0120-alfred-reads-gordons-verdicts.md`, `docs/build-logs/agents/step-2.md` | |

## Talk to Selina and Gordon (2026-12-11)

Decision 0119. One test was renamed; nothing was removed.

| Changed | Old → new | Why |
|---|---|---|
| `agents.route` | a message that names Selina, Gordon or the Commissioner went to Alfred → goes to them | Mr Nair asked for both to be full agents |
| `test_gordon_profile` | `test_no_message_is_routed_to_him_yet` → `test_a_message_that_names_him_is_routed_to_him` | he is now talked to by name |
| `log_chat_row`, `session.WINDOW_SKIPS`, `ship.shipped_line` | rows with source `oracle` or `gordon` are never consolidated and never join Alfred's window | each agent's talk is its own |
| `editor.pick`, `editor.edit`, `editor.editor_input` | add `caps` and `taste` | his thumbs steer the brief |
| `night.run` | passes his thumbs to the editor and to the pick | the same |
| New | `alfred/runtime/peers.py`, `alfred/runtime/oracle/feedback.py`, `evals/deterministic/test_peers.py`, `docs/decisions/0119-talk-to-selina-and-gordon.md`, `docs/build-logs/agents/step-1.md` | |

## Gordon: the Estate inspection (2026-12-11)

Decision 0118. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Scheduler built-ins | adds `gordon_estate` (daily, no model) | Mr Nair asked Gordon to keep the Estate tight |
| Scheduler built-ins | adds `gordon_sourcing` (daily, nudges once a day on "contradicts"), decision 0233 | sourcing was built but never ran |
| `store.CHECKS` | adds `estate` | his new verdicts |
| `profile.py` | adds `estate_command` (ruff check with no cache; `git show --numstat` of one commit) and `estate_runner` | the only new processes he starts, kept beside `pr_command` |
| Gordon's persona | adds one line on the daily Estate inspection; "Oracle" → "Selina" | he says what he now checks; Mr Nair named her |
| Estate inspection | adds `watchdog` (late or failed scheduled checks, Selina's failed nights) and `spend` (an agent's day against its week) | Mr Nair asked what else Gordon can police |
| New | `alfred/runtime/gordon/estate.py`, `evals/deterministic/test_gordon_estate.py`, `docs/decisions/0118-gordon-estate-inspection.md`, `docs/build-logs/gordon/step-8.md` | |

## The Oracle, step 5: hand-offs (2026-12-11)

Decision 0105. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Alfred's tools | adds `oracle_brief`, `ask_oracle`, `oracle_results` (after `builds`); config hash pin `2e981e02ee47` → `91c78dea269d` | he reads her brief and asks her things |
| Fox's tools | adds `ask_oracle`, `oracle_results` (after `recipe`) | Fox asks her too: the two-way street |
| `fox_desk.Turn` | message, turn id, session → also `source`; `note_turn(..., source)`; `app.py` passes the turn's source | private items stay off shared channels |
| Fox's overnight audit | adds a section, "The Oracle's proposals", as data | Fox triages her proposals beside his own findings |
| Night run | also files the Estate desk's items as proposals (`handoff.propose_from_night`) | her build ideas go to Fox's desk |
| Desk markdown | "sure.." → "sure." | a confidence note's own full stop was doubled |
| `interchange.TOOLS`, `TOOL_LEGS`; `corpus.SOURCES` | the three new tools, with their legs and source "oracle" | every registry tool needs a station and a source |
| New | `alfred/runtime/oracle/handoff.py`, `evals/deterministic/test_oracle_handoff.py`, `docs/decisions/0105-oracle-hand-offs.md`, `docs/build-logs/oracle/step-5.md` | |

## The Oracle, step 7 (first part): reading the tea leaves (2026-12-11)

Decision 0107. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| `oracle.db` findings | gains column `topic` (the editor's label; added on first connect) | recurrence is counted by topic |
| Editor reply | gains `topic`; `editor.Item.topic`; `editor.topic_key` | |
| Brief markdown | an item may end with its recurrence ("Week 3 running ... A pattern now.") | Mr Nair asked her to read the tea leaves |
| Night run | on Sunday writes `digests/<year>-W<week>.md` | the spec's Sunday digest |
| New | `alfred/runtime/oracle/patterns.py`, `evals/deterministic/test_oracle_patterns.py`, `docs/decisions/0107-oracle-tea-leaves.md`, `docs/build-logs/oracle/step-7.md` | |

## The Oracle: wild cards from the owner's chats (2026-12-11)

Decision 0108. Nothing was removed or renamed.

| Changed | Old → new | Why |
|---|---|---|
| Scheduler built-ins | adds `oracle_wildcards` (hourly; acts once an evening from 18:00) | Mr Nair asked Alfred to pass her themes from his chats |
| Brief markdown | adds a "Wild cards" section when one was filed tonight | he reads what she found |
| New env var | `ORACLE_WILDCARDS` (on unless set to off) | his off switch |
| New | `alfred/runtime/oracle/wildcards.py`, `evals/deterministic/test_oracle_wildcards.py`, `docs/decisions/0108-oracle-wild-cards.md`, `docs/build-logs/oracle/step-wildcards.md` | |

## The Oracle: a fuller brief (2026-12-11)

Decision 0109. Mr Nair read the first real brief and asked for sport, world news, companies doing well, more than five items, and Career on.

| Changed | Old → new | Why |
|---|---|---|
| `editor.CAP` | 5 → 20, with `editor.PER_DESK` = 4 and `editor.pick` | five was too few; no busy desk crowds out sport or world news |
| Brief markdown | one numbered list → grouped by desk (`desk.DESK_TITLES`) | he reads it desk by desk |
| Career desk | Sunday only, and off until an approved brief has Career → nightly, on while the brief it reads has Career | he gave his watch list himself and asked why it was off |
| `standing.current` | the seed without Career → the seed as it stands | the seed holds his own answers |
| `standing.without_career` | removed | nothing calls it now |
| New desk | `markets`: companies doing well and the day's market moves, information only | he asked for companies doing well, as sources to read |

## The Oracle is named Selina (2026-12-11)

Mr Nair named her Selina, "from the movies so we're on brand". Her code keeps the name `oracle`, as Lucius Fox's keeps `fox`.

| Changed | Old → new | Why |
|---|---|---|
| Her name in every text she, Alfred or Fox reads | "the Oracle" → "Selina" (persona, tool descriptions, brief titles, readout, the audit section "Selina's proposals", spotlight labels) | his pick |
| Identifiers | unchanged: the package `alfred/runtime/oracle/`, `ORACLE.md`, `oracle_brief`, `ask_oracle`, `oracle_results`, `ORACLE_*` env vars, `~/.alfred/oracle/` | a rename there would move his data and break the merged steps for no gain |
| Alfred's config hash pin | `91c78dea269d` → `1896755d7679` | her tool descriptions name her Selina |
| Career desk | adds "at most two roles from one company" | the first full brief had three Anthropic roles |
## 2026-12-11: a morning brief and an evening wrap (decision 0122)
## 2026-12-11: the retrieval gate asks no model on the plan (decision 0125)
## 2026-12-11: what a build cost, on its report (decision 0126)
## 2026-12-11: slices are not cut while Fox has uncommitted work (decision 0127)
## 2026-12-11: a worker is told what the hook refuses (decision 0128)
## 2026-12-11: a fault outside a slice's files is left for Fox (decision 0129)
## 2026-12-11: a worker is told what the hook refuses (decision 0128)

Nothing was removed or renamed.

| What | Old → new | Why |
|---|---|---|
| Scheduler built-ins | adds `morning_brief` (daily, 08:00) and `evening_wrap` (daily, 22:00) | Mr Nair asked for a brief he hears |
| `scheduler.defaults()` | every built-in ran every N minutes → a built-in in `DAILY_AT` runs once a day at its hour | the two pieces are daily |
| `POST /phone/api/call/greeting` | returns `line` → `line` may end with the fresh piece, and `brief: true` says so | the next call opens with it |
| New | `alfred/runtime/daily.py`, `evals/deterministic/test_daily.py`, `docs/decisions/0122-morning-brief-and-evening-wrap.md` | |
| Estate area names | "Alfred's wing" and "Fox's wing" on the 3D Estate, Overview and Graph → "The Manor" and "The Wing"; Selina's and Gordon's towers are "The Rooftop" and "The Precinct" | Mr Nair asked for a unique name per agent's area, not "wing" (2026-12-11) |
| 3D Estate agent markers | the two red lettered dots (`look.dot`) → an icon per agent on a disc in his or her colour (bow tie, hex nut, cat, shield); `--estate-selina` and `--estate-gordon` added | the four-agent design; red now belongs to Selina alone |
| Top bar "ready" | the word "ready" beside an idle agent → left unsaid; Selina and Gordon show no model chip | four agents share the bar |
| Estate left rail | the old sidebar (titled "Alfred", listing each tab's old pages) → hidden on every Estate page; the old pages still open by address | Mr Nair asked for it gone (2026-12-11) |

## 2026-12-11: one shared copy of each test helper (stage 2 of the code cut)

Nine test helpers were copied, line for line, into three to seven test files each. Each now lives once in `evals/helpers.py`, and every test file imports it under its old local name, so no test changed. Helpers whose copies differ, such as `_code` and `_sheet` (each reads its own page's script), stay where they are.

| Changed | Old → new | Why |
|---|---|---|
| Fact store helper | `_store(tmp_path)` in `test_bitemporal_facts.py`, `test_fact_provenance.py`, `test_your_file.py` → `evals.helpers.fact_store` | stage 2 of the code cut: one shared copy of each test helper |
| Self-memory helper | `_store(home)` with owner `("Morgan", "Vale")` in `test_reflector.py`, `test_self_graph.py`, `test_self_lessons.py`, `test_self_page.py`, `test_self_privacy.py`, `test_self_scoreboard.py`, `test_self_skills.py` → `evals.helpers.self_store` (owner `SELF_OWNER`); the now unused `OWNER` constant is removed from `test_reflector.py`, `test_self_lessons.py`, `test_self_skills.py` | stage 2 of the code cut: one shared copy of each test helper |
| Ownerless self-memory helper | `_store(home)` with owner `[]` in `test_lesson_jobs.py`, `test_recipes.py`, `test_retro.py` → `evals.helpers.ownerless_self_store` | stage 2 of the code cut: one shared copy of each test helper |
| Dashboard index reader | `_index()` in `test_buildboard_wiring.py`, `test_command_wiring.py`, `test_design_system.py`, `test_estate_shell.py`, `test_logbook_wiring.py` → `evals.helpers.static_index` | stage 2 of the code cut: one shared copy of each test helper |
| View file reader | `_read(name)` in `test_memorybook_page.py`, `test_rooms_page.py`, `test_switchboard_page.py` → `evals.helpers.view_source`; the now unused `VIEWS` constant is removed from those three files | stage 2 of the code cut: one shared copy of each test helper |
| JavaScript function cutter | `_body(js, name)` in `test_call_interview_asks.py`, `test_faster_calls.py`, `test_phone_handset.py`, `test_phone_hearing.py`, `test_voice_pairs_and_level.py` → `evals.helpers.js_function` | stage 2 of the code cut: one shared copy of each test helper |
| JavaScript block cutter | `_body(code, head)` in `test_memorybook_page.py`, `test_rooms_page.py`, `test_switchboard_page.py` → `evals.helpers.js_block` | stage 2 of the code cut: one shared copy of each test helper |
| CSS rule splitter | `_blocks(css)` in `test_design_system.py` and `_rules(css)` in `test_phone.py`, `test_phone_round3.py` → `evals.helpers.css_rules` | stage 2 of the code cut: one shared copy of each test helper |
| Node runner | `_node(script)` and `NODE` in `test_call_interview_asks.py`, `test_phone_handset.py`, `test_voice_pairs_and_level.py` → `evals.helpers.run_node` and `evals.helpers.NODE` | stage 2 of the code cut: one shared copy of each test helper |
## 2026-12-11: code cut, stage 1, unused code removed

Stage 1 of the codebase audit and cut plan: code that nothing in `alfred/` imports. Each was checked again on trunk a94ac18, including the dynamic imports (`commands.discover()`, `connect.py`, the dashboard's runner table). Three modules the audit listed turned out to be live and stay: `alfred/ops/memory_health.py` (the Wiring and Memory book pages call it), `alfred/ops/triage.py` (the `/triage` command, found by `commands.discover()`) and `alfred/tools/errors.py` (the error lint `test_tool_errors.py` holds every tool to).

| Removed | Old → new | Why |
|---|---|---|
| `alfred/ops/show_trace.py`, `evals/deterministic/test_show_trace.py` | `python -m alfred.ops.show_trace` → nothing; read `.alfred/traces/<date>.jsonl`, the dashboard, or `make trace` | No CLI command or page called it; `alfred trace` in the ops README never existed |
| `alfred/tools/workspace.py`, `evals/deterministic/test_workspace.py` | the dated delegate workspace and `autorun` → nothing | Its only caller, `delegate_task`, went in decision 0072. `ALFRED_WORKSPACE`, `ALFRED_DELEGATE_AUTORUN` and `ALFRED_AUTORUN_TIMEOUT` read nothing now |
| `alfred/memory/semantic/base.py` (`FactStore`, `FactId`) | the Protocol → `CONTRACT`, a tuple of the six method names in `test_fact_store_conformance.py` | One store and no reader but the test; the same two checks run on the tuple |
| `alfred/graph/nodes.py` `fn_node` | removed | Nothing called it; Gordon's dead-name check flagged it |
| `test_delegate_env.py` real-child pair | spawned the child through `workspace.autorun` → spawns it directly with `env=delegate_env()` | Keeps the end-to-end check without the removed module; the wiring count drops from 3 spawns to 2 |
## 2026-12-11: /brief and /wrap in chat (decision 0122)

Nothing was removed or renamed. New chat commands `/brief` and `/wrap` (`daily.reply`, `_run_command` in `alfred/ops/dashboard.py`): the morning brief or the evening wrap at once, written by code, no model call.
| The retrieval gate on `claude-plan` | one small-model call per typed turn (about 2 s, 820 tokens) → a rule, then the local search on his own words | every typed turn starts two seconds sooner |
| `Memory.start_gate` on `claude-plan` | started a model call early → does nothing | a call started one and never used it |
| New env | `ALFRED_GATE=model` or `local` | the way back, and the way to try it on the API route |
| Alfred's `forward` tool | Fox's report → the report, then one line of the build's tokens when the trace holds any | a report said steps and minutes, never the cost |
| New chat command | `/spend` (`job_spend.reply`, `_run_command` in `alfred/ops/dashboard.py`) | today's tokens by agent and the newest builds' cost, with no model call |
| New | `alfred/runtime/job_spend.py`, `evals/deterministic/test_job_spend.py`, `docs/decisions/0126-job-spend.md` | |
| `build_slices`, `build_in_parallel` | cut worktrees from Fox's last commit whatever his worktree held → refuse while `git status` shows uncommitted work (`pool.all_committed`) | four workers on jobs 8, 11 and 13 changed nothing because the decision their slice cited was never committed |
| `tree.WORKER_PROMPT` | six lines → the same, then `WORKSHOP_RULES`: the Bash list from `workshop.bash_allowed()`, one command at a time, paths inside the worktree | 91 of 1,345 worker tool calls were refused for a rule the worker was never told |
| `tree.REVIEW_PROMPT` | approve only if no rule in AGENTS.md is broken → the same, but a fault only another file can fix is named on a `FOR FOX:` line and is no reason to reject | on jobs 8 and 9 a slice was refused for files its worker could not touch, at every tier |
| A slice's record | gains `note` (`tree.for_fox`), shown on its line of the tree's report | so Fox reads what the reviewer left him |
## 2026-12-11: a tool Claude Code ran is timed on the trace
## 2026-12-11: a tool his words point at is loaded for that turn (decision 0130)
| `tree.REVIEW_PROMPT` | approve only if no rule in AGENTS.md is broken → the same, but a fault only another file can fix is named on a `FOR FOX:` line and is no reason to reject | on jobs 8 and 9 a slice was refused for files its worker could not touch, at every tier |
| A slice's record | gains `note` (`tree.for_fox`), shown on its line of the tree's report | so Fox reads what the reviewer left him |
| `tree.WORKER_PROMPT` | six lines → the same, then `WORKSHOP_RULES`: the Bash list from `workshop.bash_allowed()`, one command at a time, paths inside the worktree | 91 of 1,345 worker tool calls were refused for a rule the worker was never told |

## 2026-12-11: a worker that changed nothing goes straight back to Fox (decision 0131)

Nothing was removed or renamed.

| What | Old → new | Why |
|---|---|---|
| `duration_ms` on a `tool` event for Read, Bash, Edit, a subagent (the plan route) | always 0 → the time from the model asking to the result coming back (`Trace._tool` in `alfred/loop/plan_route.py`) | the trace could not say where a build's minutes went: 13 `build_slices` calls showed 134 minutes and every test run showed none |

| What | Old → new | Why |
|---|---|---|
| The evening wrap's "Today used" figure | Alfred's own turns, from the training record (`pricing.daily_tokens`) → the whole house, from the ledger (`job_spend.today`), naming Fox's share when it is most of it | on 2026-12-11 the old figure said 69,344 tokens on a day the ledger held 134.7 million |
| The always-loaded tools of a plan turn | `CORE_TOOLS` → `CORE_TOOLS` plus `hinted_tools(message)` (`TOOL_HINTS` in `alfred/app.py`) | "Book dentist tomorrow" took a model call just to find `create_event`: three calls became two |
| A slice whose worker changed nothing | stepped up a tier and run again → back to Fox at once, with the worker's last reply as the reason (`tree.NOTHING`, `build_one`) | four slices were run twice for want of a file, and Fox was never told what the worker said |
| `tree.worker`'s build | returned its steps → returns `(steps, reply)`; a build that returns only steps still works | so the reply can be passed on |

| `skill_match` trace event | each skill row carried `path` and `description` → name only; `ledger.skill_match_of` fills the description from the skill files | the same text was logged every turn, about half the event |
| Trace `tool` line of a builtin read tool | `output` kept whole → over 4,000 characters keeps the head; the whole text is in the blob store, named by new `output_blob` and `output_chars` | Read outputs were half of all trace bytes |

## 2026-12-11: nine more decision numbers moved for the second Selina and Gordon ship

The ten drafts shipped after the bundle had used numbers the trunk gave out meanwhile, so each moved to the next free one. Their text and the references to them moved with them.

| Old | New | Decision |
|---|---|---|
| 0125 | 0134 | more answers by code from Selina and Gordon |
| 0126 | 0135 | Gordon's trend and the counts in the switch |
| 0127 | 0136 | stop a request from Selina's page |
| 0128 | 0137 | open a check and the report on Gordon's page |
| 0129 | 0138 | Gordon checks for context creep |
| 0130 | 0139 | Selina's page shows his steer |
| 0131 | 0140 | what changed and the heaviest turns |
| 0132 | 0141 | claims and sources on Gordon's page |
| 0133 | 0142 | act replies re-enter the talk as data |

## 2026-12-11: two decision numbers moved in the bundle

Two drafts took numbers the trunk had already given out, so the bundle moved them to the next free ones.

| What | Old → new | Why |
|---|---|---|
| Selina's phone page decision | `0121-selina-phone-page.md` → `0132-selina-phone-page.md` | 0121 is "a clear desk" on the trunk |
| Gordon's three more checks decision | `0122-gordon-three-more-checks.md` → `0133-gordon-three-more-checks.md` | 0122 is the morning brief and evening wrap on the trunk |

## 2026-12-11: code cut, stage 5, size limits block in CI

Nothing was removed or renamed.

| What | Old → new | Why |
|---|---|---|
| Gordon's size limits and dead-name check | reported each morning only → also run by `pytest evals/deterministic`, so a new offender fails CI | Stage 5 of the cut plan: keep the code from growing back |
| New | `evals/deterministic/test_size_limits.py`, `evals/deterministic/size_baseline.json` (11 files, 32 functions, 0 dead names on trunk 7c510c8 plus stage 1) | The baseline only shrinks: a fixed entry must come off the list |

## 2026-12-11: Gordon gates Fox's PRs; Fox's spend counted honestly

Decision 0143. Nothing was removed or renamed.

| Change | Where | Why |
|---|---|---|
| New | `alfred/runtime/review_gate.py`, `scripts/release.py`, `.github/workflows/release.yml`, `docs/decisions/0143-gordon-gates-fox-prs.md` | Gordon's review gates each Fox PR; each merge gets a tag and notes |
| New field | merge card `gate` ("pass" or "block"); ledger row `cached` (cache reads, plan route) | a block holds; spend counts new tokens |

## 2026-12-11: Fox's job store keeps tokens per job and per slice

Decision 0151. Nothing was removed or renamed.

| Change | Where | Why |
|---|---|---|
| New columns | state.db `jobs`: `tokens_in`, `tokens_out`, `tokens_cached`; `slices`: the same three, `started_at`, `ended_at`. All nullable, added by `jobs.ensure()` | a build's size is kept with the build; NULL is "not recorded" |
| New | `jobs.set_tokens`, `job_spend.slice_tokens`, `job_spend.job_tokens`, `job_spend.used`, `job_spend.store`; a tree worker's ledger row now carries `cached` | filled from the usage ledger when a slice or a job's turn ends |
| New fields | `GET /api/buildboard`: `tokens`, `started_at`, `ended_at` on each slice; `cost.stored` on the job | the Builds page shows them where slices already show |

## 2026-12-11: The Estate in depth, step 1 of 5: the shell

Decision 0145. Nothing was removed or renamed.

| Change | Where | Why |
|---|---|---|
| `lgSelfDrawn` (`views/kit.js`) | + `indepth` | a room's page keeps its picker through a poll |
| `estMark` (`views/estate.js`) | also sets `body[data-room]` and lights `#estate-rooms`; a room's page lights no tab | the open room takes its agent's colour |
| New | `alfred/ops/indepth.py`, `alfred/ops/static/views/indepth.js`, `indepth.css`, `alfred/ops/static/design/room-tokens.css`, `nav#estate-rooms` in `index.html`, the evals, `docs/decisions/0145-estate-in-depth-shell.md` | the frame the four in-depth pages share |
| New routes | `GET /api/indepth/<room>` and `GET /estate/<room>/in-depth` for manor, wing, rooftop and precinct; any other path under `/api/indepth/` or `/estate/` is a JSON 404 | one address and one data route per room |

## 2026-12-11: The Estate in depth, step 2 of 5: the Precinct

Decision 0146. Nothing was removed or renamed.

| Change | Where | Why |
|---|---|---|
| `indepth.payload(home, room)` | + `pick`; the precinct's sections, picker and gaps come from `indepth_precinct.sections` | Gordon's page is filled from what the Estate keeps |
| `dashboard.indepth_data(room)` | + `pick` | the picker's choice reaches the reader |
| `views/indepth.js` | + `indDraw(room, key, fn)`, `indBody`, a `change` listener on the picker | a built room draws its own sections |
| New | `alfred/ops/indepth_precinct.py`, `views/indepth-precinct.js`, `indepth-precinct.css`, `indepth-precinct-works.js`, `indepth-precinct-works.css`, `--room-precinct-line-strong` and `--room-precinct-well`, the evals, `docs/decisions/0146-estate-in-depth-precinct.md` | the Precinct's charge sheet |
| New route | `GET /api/indepth/precinct?pick=<id>`; a query on any other room is still a JSON 404 | open another review or inspection |

## 2026-12-11: The Estate in depth, step 3 of 5: the Wing

Decision 0154. Nothing was removed or renamed.

| Change | Where | Why |
|---|---|---|
| `indepth._filled` | the wing's sections, picker and gaps come from `indepth_wing.sections` | Fox's page is filled from what the Estate keeps |
| New | `estate/ops/indepth_wing.py`, `views/indepth-wing.js`, `indepth-wing.css`, `indepth-wing-works.js`, `indepth-wing-works.css`, `--room-wing-line-strong` and `--room-wing-well`, the evals, `docs/decisions/0154-estate-in-depth-wing.md` | the Wing's drawing set |
| New route | `GET /api/indepth/wing?pick=<job id>`; a query on the Manor or the Rooftop is still a JSON 404 | open another job as its build tree |
## 2026-12-11: a branch per Fox job

| Change | Where | Why |
|---|---|---|
| Changed | `ship.push` and `ship.open_pr` use the branch the workshop copy is on (`claude/project-thread-yhmc9f` or `claude/project-thread-yhmc9f-job-<id>`), not the one fixed branch | each job is its own PR and its own ship (decision 0144) |
| New | `ship.job_branch`, `ship.pushable`, `ship.start_job`, `ship.JOB_BRANCH`; the dashboard calls `start_job` when a Fox job starts | Fox cannot switch branches himself |

## 2026-12-11: the house is renamed from alfred to estate, and Selina to Donna

Four agents live here now, so the system takes the house's name. The butler is
still Alfred: his agent id (`"alfred"`), his command, his wake word, his files
and every stored row that names him are unchanged. Old names are dropped, with
no lasting fallback, except the data folder (below). The rename ran as one
ordered script, `scripts/rename_to_estate.py`, over every tracked text file
except `LICENSE`, `uv.lock`, this log and `evals/fixtures/`. The bare word
`alfred` is never replaced by the script, because it is both the package and
the agent. In `docs/decisions/`, `docs/journal/` and `docs/build-logs/` only
file paths and module names were brought across (the self graph joins a
decision to the files it names); their words (Selina, `ALFRED_HOME`,
`~/.alfred`) stay as they were written. Earlier entries in this log are not
rewritten.

| Old | New | Hits |
|---|---|---|
| package folder `alfred/` | `estate/` | 1 folder, 300+ files moved |
| `from alfred…`, `import alfred` | `from estate…`, `import estate` | 1,941 |
| paths `alfred/<file>` in code, tests and docs | `estate/<file>` | 1,767 |
| module paths `alfred.ops…`, `"alfred.memory…"` | `estate.…` | 87 |
| `python -m alfred` | `python -m estate` | 31 |
| `/ "alfred"` in a path join (not after `"agents"`) | `/ "estate"` | 100 |
| every `ALFRED_*` setting (`ALFRED_HOME`, `ALFRED_PROVIDER`, `ALFRED_MODEL`, …, about 110 names) | `ESTATE_*` | 1,191 |
| `~/.alfred`, `./.alfred`, `.alfred-backups` | `~/.estate`, `./.estate`, `.estate-backups` | 287 |
| `alfred <subcommand>` (`alfred dashboard`, `alfred doctor`, …) | `estate <subcommand>` | 267 |
| `com.alfred.supervisor` (label, plist file name) | `com.estate.supervisor` | 4 |
| backup file `alfred-<time>.tar.gz`, sandbox container `alfred-sandbox-…`, OTel `service.name`, the dev preview name `alfred-dashboard` | `estate-…`, `estate` | 9 |
| project name in `pyproject.toml`, wheel `packages`, `uv.lock` | `estate` | |
| folder lists `("alfred", "evals", …)` in `code_map.py`, `recipes.py`, `workshop_check.py`, `gordon/estate.py`, `gordon/profile.py` | `"estate"` first | 7 |
| `estate/runtime/estate.py` (who lives in the house) | `estate/runtime/roster.py` | Vinay's pick |
| `estate/ops/estate.py` (the dashboard's top bar) | `estate/ops/housekeeping.py` | Vinay's pick |
| Selina, `selina`, `/phone/api/selina/…`, `phone/selina.js`, `selina.css`, `test_phone_selina.py` | Donna, `donna`, `/phone/api/donna/…`, `donna.js`, `donna.css`, `test_phone_donna.py`. Her agent id is still `"oracle"` and her folder `agents/oracle/` | 337 |
| `evals/deterministic/test_alfred_home.py` | `test_estate_home.py` | |

| Kept | Why |
|---|---|
| the `alfred` command | It is the butler's own command (Vinay, 2026-12-10). `estate` and `alfred` start the same program; with no arguments both open a chat with him |
| `ALFRED_WAKE_WORD`, `ALFRED_WAKE_ACK`, `ALFRED_WAKE_LANG` | The butler's own settings: the word that wakes him |
| `class Alfred`, `make_alfred`, the constants `ALFRED_KEYWORDS` and `ALFRED_STORES` | They name the agent, not the house |
| `mcp__alfred__<tool>`, `alfred-report v1`, `alfred-platform`, `alfred-tts`, the browser storage keys (`alfred-theme`, `alfred-phone-key`, …) | Wire and storage names that live in traces, saved reports, the phone and other folders. Renaming them would orphan stored data or sign the phone out |
| container names `alfred-crawl4ai`, `alfred-valhalla` in `services.toml` | The containers exist on the Mac under those names. Rename them there first |
| `evals/deterministic/test_alfred_unchanged_by_fox.py` | It tests the agent. Its pinned hash moved once, because tool descriptions now say `ESTATE_*`, `~/.estate` and Donna |

| New | What |
|---|---|
| a rule in `estate/config.py` `resolve_home` | `~/.estate` is the home. While `~/.estate/state.db` does not exist and `~/.alfred/state.db` does, the old folder keeps answering (rule "old name"). Nothing moves the folder: that is the owner's step (hard rule 1) |
| `default_home` in `scripts/supervisor.py`, the same test in `scripts/install_supervisor.sh` | The supervisor picks the folder the app picks |
| `estate` in `[project.scripts]` | the house's command |
| `scripts/rename_to_estate.py` | the rules above, to run once on a branch cut before the rename |
| `evals/deterministic/test_rename_to_estate.py` | pins the agent id, Donna, both commands, the settings prefix, the home rule and the service label |

Not in this change: commands of their own for Fox, Donna and Gordon (the
terminal chat only reaches Alfred today), moving the data folder, the installed
launchd agent, and the GitHub repo's name.
## 2026-12-11: the dashboard finds gh

| Change | Where | Why |
|---|---|---|
| New | `dashboard.USER_BIN_DIRS`, `dashboard.with_user_bins`; `main` appends them to PATH | launchd starts the dashboard with the bare system PATH, so `gh` in ~/.local/bin was not found and Fox's `ship_open_pr` failed |
## 2026-12-11: a model cascade for Fox's builds

| Change | Where | Why |
|---|---|---|
| Removed | `tree.SMALL_FILES`, `tree.SMALL_CHARS` (the file-count size guess) | real slices went to Opus by file count; now Sonnet unless marked (decision 0150) |
| Removed | `jobs._HARD` (the "design or hard" brief pattern) and the switchboard's "Hard or design build" row | no build starts on Fable; Fable only by a step-up |
| New | slice field `why_large`, required with size large | Opus only with a reason |
| New field | worker ledger row `cached` | a worker's true cost shows |
## 2026-12-11: the Rooftop becomes the Library, and Fox's Library the Reference room

| Renamed | Old → new | Why |
|---|---|---|
| Donna's room | "The Rooftop" → "The Library": room key `rooftop` → `library`, routes `/api/indepth/library` and `/estate/library/in-depth`, tokens `--room-rooftop-*` → `--room-library-*` and `--room-disc-rooftop` → `--room-disc-library` | the owner's rename; Donna is the researcher by day and by night |
| Fox's written record | "Library" → "Reference room" (`command.LIBRARY`, the Wiring, Rooms, Command and Memory pages); the switchboard key stays `library` | the name Library now belongs to Donna's room |

## 2026-12-11: The Estate in depth, step 4 of 5: the Manor

Decision 0155. Nothing was removed; the rename is the entry above.

| Change | Where | Why |
|---|---|---|
| `indepth._filled` | the manor's sections, picker and gaps come from `indepth_manor.sections` | Alfred's page is filled from what the Estate keeps |
| New | `estate/ops/indepth_manor.py`, `views/indepth-manor.js`, `indepth-manor.css`, `indepth-manor-works.js`, `indepth-manor-works.css`, the evals, `docs/decisions/0155-estate-in-depth-manor.md` | the Manor's ledger |
| New route | `GET /api/indepth/manor?pick=<turn id>`; a query on the Library is still a JSON 404 | open another turn step by step |

## 2026-12-11: Donna researches by day

Decision 0160.

| Change | Where | Why |
|---|---|---|
| Reworded | `ask_oracle`'s description now says "Ask Donna"; the tool keeps its name, so nothing breaks (Alfred's config hash pin moved) | she is the researcher by day too |
| Removed from Fox's turn | WebSearch, WebFetch, the `researcher` subagent and its web-labelling hook (`fox.py`); their definitions stay in the protected `workshop.py` | Fox writes code, so he reads no web (the lethal trifecta) |
| Added | `ask_oracle` and `oracle_results` on Gordon's profile | any agent may ask her |
## 2026-12-11: the Command page sends to Alfred unless you name Fox (decision 0174)

| Change | Where | Why |
|---|---|---|
| Removed | `command.FOX_KEYWORDS`, `command.ALFRED_KEYWORDS`, `command._first_word` | everyday words sent the owner's questions to a busy Fox, where they were queued or refused without showing in the channel |
| Removed | the `last` argument of `route_guess` and `line_reason`, and the `keywords` and `last` fields of `/api/command`'s `channel.routing` | Fox's briefs count as the owner's turns, so "whoever he spoke to last" was nearly always Fox; a name or the chip's pick decides now, as agents.route does on every door |
| Changed | the four room links in the top bar: `#indepth/<room>` → `#centre/<room>` | decision 0200: a room's link opens its command centre, which links on to its in-depth page; a room with no centre yet goes straight to in depth |

## 2026-12-12: the phone calls Donna and Gordon from their page

| Change | Where | Why |
|---|---|---|
| Removed | the phone's `peer-talk` act; the bar on Donna's and Gordon's page is `data-act="call"` ("Call Donna", "Call Gordon"), with a Type square beside it | "Talk to Donna" opened the typed chat, and the owner wanted to call them in their own voices |
| Renamed | `test_no_call_donna_was_added` → `test_donna_and_gordon_are_called_from_their_page` | the guard from decision 0157 held calls back; the owner asked for them on 2026-12-12 |
| Changed | the CSS rule in `donna.css` that hid the phone canvas for Donna and Gordon: it now hides it only when `data-s` is not `call` | their call screen draws a face (decision 0210); their own pages still draw no core |

## 2026-12-12: every turn of Donna's starts on Opus

| Change | Where | Why |
|---|---|---|
| Renamed | `oracle.turns.CHEAP` and `oracle.turns.STRONG` → one `oracle.turns.MODEL` (Opus 5.5) | Mr Nair asked that everything run on Opus and nothing start on Fable; her readers and wildcards were on Sonnet, her editor on Fable |
| Renamed | `test_a_reader_runs_cheap_with_exactly_the_two_web_tools` → `test_a_reader_runs_on_opus_with_exactly_the_two_web_tools` | the reader no longer runs on the cheap tier |
| Removed | `command.merge_line` ("Fox, job N: your merge, PR M") → `estate/runtime/merge_card.py` `merge_sentence`, used when a merge card is queued and whenever one is read back | the owner does not read PR or job numbers; a card now says what the change does, what approving does and whether checks pass, with the PR number as a small link |
| Moved | `test_a_merge_waiting_reads_as_a_sentence_not_json` (test_centre_mockups.py) → `evals/deterministic/test_plain_merge_cards.py` | the merge card's wording has its own eval file |
| Removed | the `idm-tile-unit`, `idf-tile-unit`, `idl-tile-unit` and `idp-tile-unit` spans on the In depth vitals tiles → the unit is part of the figure via `indFigure` (indepth.js): 383k, 63%, 7 s, $902 | the mockups draw one short figure a tile; the long figures and unit words wrapped out of their tiles |
| Changed | `browser_agent.fox_lock`: a `FlaggedLock` → `yard.Lanes(3)`, one lane per job; `locked()` keeps its meaning and `with fox_lock:` waits for every job | decision 0211: Fox builds several jobs at once |
| Removed | `fox.problem`'s busy-workshop refusal ("A workshop turn is already running") → each job has its own worktree, and a job that cannot start is queued with the reason | decision 0211 |
| Split | `dashboard._fox_turn` → `_fox_claim`, `_fox_build`, `_fox_verdict`, `_fox_done`, `_fox_shared_copy`, `_fox_desk`; `_fox_turn` is off `size_baseline.json` | it was over 80 lines and gained a lane, a worktree and a budget |
| Renamed | `test_the_dashboard_refuses_a_second_fox_build_instead_of_queueing` → `test_a_busy_workshop_copy_no_longer_refuses_a_fox_build`; `test_a_building_job_is_not_a_stall` → `test_a_job_waiting_behind_a_building_jobs_file_is_not_a_stall` (and a new `test_a_building_job_on_other_files_leaves_the_next_job_stalled`) | decision 0211 changed both rules |
| Changed | the Builds page's builders panel: `limit` was `pool.WORKERS` (3) → `yard.JOBS`, with `workers`, every building job and the queued jobs that wait, with why | decision 0211 |
| Renamed | `idlHead` → `idlPanel(title, body, cap)` in indepth-library.js | the Library's sub-sections are now ruled panels with a heading and a caption, as Selina-4 draws them |
| Renamed | the Wing In depth swimlane lane label `Job 12` → `J12`, followed by the job's new `title` (PR title, else the brief's first sentence) | the mockup draws "J10  Call greeting change"; the lane now names the job |
| Renamed | `RECENT` (40 newest rows overall) → `SHEET_ROWS` (6 newest rows of each duty) in estate/ops/indepth_precinct.py | all 40 newest rows were Reviews, so no other duty ever showed on the charge sheet; each row now also carries a derived `state` |

## 2026-12-12: titles, routes, checks and stages are recorded (decision 0218)

| Change | Where | Why |
|---|---|---|
| Added | a nullable `title` column on `jobs` (state.db), set by `jobs.create` from `jobs.make_title` (the contract's goal, else the brief's first sentence, eight words at most); the Builds and Wing In depth pages prefer it over the cut brief | the In depth pages showed a cut brief where a job's name belongs |
| Changed | `Tracer.end_turn(reply, iterations)` → `end_turn(reply, iterations, served=None)`; Alfred's turn_end line now carries `route` (plan or api) and `served_model` | the Manor could not say which route each turn took |
| Added | a `cases` table in `<home>/gordon/gordon.db`: a failed check opens a case per check and item, a pass closes it; `gordon.store.cases` and `average_minutes_to_close` read it | the Precinct could not show what is open or how long a check takes to close |
| Added | a `request_stages` table in `<home>/oracle/oracle.db`: each status change of a research request closes one stage and opens the next (queued, running, filed); `oracle.requests.stages` reads it | the Library could not show how long each stage of a request took |
## 2026-12-12: the Estate log (decision 0215)

| Change | Where | Why |
|---|---|---|
| Added | `estate/runtime/estate_log.py`, an append-only `estate_log` table in `state.db`; the `estate_log` tool; the `#estatelog` page and `GET /api/estate-log`; `estate log import` | one shared record every agent writes and reads |
| Changed | `jobs.set_status`, the merge path in `ship.py`, `oracle/requests.py` and the end of Alfred's turn in `app.py` each append a row, best effort | job moves, merged PRs, Donna's filed results and turns appear in the log without a model call |
| Changed | the rail link count pin 36 → 37 in `test_design_system.py`; `estate_log` added to the interchange and corpus tool pins | the new page and tool |
| Kept | `docs/journal/*.json`, `docs/PORT_LOG.md` and `docs/decisions/*.md` stay where they are; they are imported once each, idempotently | absorb, not copy |
| Left | the `estate_log.record` call in `gordon/store.py` is refused before `state.db` opens; Gordon's verdicts are pulled read-only by `import_checks` | Gordon writes only his own store (decision 0111); job 41 held the file, so the dead call goes after it merges |
| Renamed | `DIFF_MAX` in estate/runtime/gordon/review.py 60,000 → 300,000 characters, and a diff over it is fitted by `fit_diff` (file list, then the files each Done line points to) instead of cut at the end | a PR of 1,500 changed lines left Gordon "cannot tell" on lines whose files were cut off (decision 0213) |
| Renamed | Gordon's desk read of 60 verdict rows → `gate_card.newest` (1,000 rows, the same as "what failed?"), and `_failed` and `_gordon_desk` both count through `gate_card.failing` | he said 11 failing when the record held 10; a PR the owner merged or overruled also stays off the list (decision 0213) |
| Renamed | `ship.not_ready(home, id, verb)` → `ship.not_ready(home, id, verb, override=False)`; `ship.merge` honours `override` only from the stored card | the owner can approve a blocked card with an explicit override, which is logged as an overrule row (decision 0213) |
| Removed | estate.js's own drawing (`phEstView`, `phEstBlock`, `phEstBase`, `phEstSpot`, `phEstAgent`, `phEstLabels`, `phEstCands`, `PH_EST_BUILDINGS`, `PH_EST_LABELS`, `PH_EST_LINE`) → `phHoloDraw` in the new phone/holo.js | the Estate page now uses the mockup's own renderer (decision 0161) |
| Renamed | the Estate grounds label "next <name> HH:MM" → "Next event at HH:MM", and the chat's Call button when "All four" is picked → hidden with "Pick one agent to call them." | plain English; the four-way call is not built |
| Renamed | `--ph-est-peek` 96px → 150px, and `--ph-est-ground` #050b14 → #0b2131 | two lines of chat fit the peek; the mockup's deep petrol ground, not near-black |

## 2026-12-12: team greetings and current names (decision 0216)

| What | Old → new | Why |
|---|---|---|
| Every agent-visible "Lucius Fox", "Fox (Lucius)", "The Oracle" | → "Fox", "Donna": FOX.md, `fox.BUILD_NOTE`, the roster, `pass_to_fox`, the tree and pool worker prompts, the PR footer, the call greeting, the morning brief line | the owner's current names; the identifiers `ask_oracle`, `oracle_results`, the `oracle` agent key and `estate/runtime/oracle/` stay |
| `roster.ROLES` | two agents → four (Alfred, Fox, Donna, Gordon), one line each; the "call him Lucius" line removed | Alfred called Donna and Gordon tools |
| `agents.OLD_DEFAULTS["FOX.md"]` | adds the hash of the "You are Lucius Fox" file | an unedited copy in `~/.alfred` is refreshed |
| `chat_stream(..., to="")`, `POST /phone/api/chat {to}` | new optional `to: "all"` | "All four" picked; a team greeting is answered by all four (new `estate/runtime/greeting.py`) |

## 2026-12-12: Donna in every chat line (decision 0217)

| What | Old → new | Why |
|---|---|---|
| Channel lines from `command.channel` | each line adds `name` and `to_name` (`command.display_name`: `oracle` → "Donna"); the phone and desktop draw them | the phone printed the stored key "oracle" |
| Donna's lane turns (readers, editor, wild cards) | an owner line with her prompt and JSON reply → no line, except wild cards as "Wild card: topic, angle" | her spotlighted prompt and JSON leaked into the chat |
| Line text | → `command.chat_text`: data wrappers, lane tags and raw JSON removed; a line left empty is dropped | no wrapper or JSON in chat |
| Donna's trace label | `[oracle <label>]` → `[Donna <label>]` | user-facing; the `oracle` agent key, store and package stay |

## 2026-12-13: the phone shows a typed reply whole (decision 0237)

| What | Old → new | Why |
|---|---|---|
| `style.SHORT` | `{"voice": 600, "phone": 1200}` → `{"voice": 600}`, plus `style.PLAIN = {"phone"}` (plain, never cut) | the cut ran after the model, so the owner's "never shorten" rule could not stop it |
| `style.for_channel(text, channel)` | → `for_channel(text, channel, spoken=False)`; a spoken turn takes the voice cap | a call on the phone runs as source `phone` and stays capped |
| `approvals.summary` for `send_message`, `draft_imessage`, `draft_whatsapp`, `send_imessage` | cut at 160 characters (Donna's whole) → whole for every sender (`approvals.SENDERS`) | a draft's body was hidden behind "..." |
| Renamed | `test_voice_and_phone_get_short_plain_text` → `test_a_spoken_reply_gets_short_plain_text`; `test_alfreds_card_is_still_cut_to_one_line` → `test_alfreds_card_shows_the_whole_body_too` | the behaviour they pinned changed |

## 2026-12-14: Forms of address in the personas (decision 0219, PR 174 on trunk)

| What | Old → new | Why |
|---|---|---|
| FOX.md | adds "Yourself: Lucius or Fox, interchangeably"; "Lucius" is a current name again, so the old-name sweep in test_team_greetings no longer bans it | Mr Nair's interview, 2026-12-13 |
| GORDON.md Address line | "Vinay as Mr Nair" → "Vinay as Vinay" | Mr Nair's interview, 2026-12-13 |
| The call.js fallback hellos | Gordon's "Mr Nair" → "Vinay"; Donna's "Mr Nair" → "Vinny" | his calls match his persona; `call.GORDON_GREETINGS` and phone.js wait on the job that holds phone.js |
| `agents.OLD_DEFAULTS` | adds the two previous FOX.md hashes (before and with texting) and a new `GORDON.md` entry | the unedited copies in `~/.estate/agents/` refresh on their next read |

## 2026-12-14: Gordon checks before the owner sees a card (decision 0247)

| What | Old → new | Why |
|---|---|---|
| A job's merge card | queued as `pending` when Fox opens the PR → queued as `approvals.CHECKING` ("checking"), released to `pending` by `ship.release` only when Gordon passes it (or Fox's rounds run out) | the owner was asked to approve PRs Gordon then blocked |
| `review_gate` outcomes | `PASS`, `BLOCK`, `LOOK`, `SIGNOFF`, `HELD`, `LOOK_STATUS` → `PASS`, `BLOCK`; a cannot-tell line, a permission change, a protected or out-of-scope file are notes on the card (`review_gate.decide`) | holds and false blocks put every PR in front of the owner twice |
| `review_gate.gate_of(result, diff)` | → `gate_of(result, diff, done_means=(), runs=None)`, built on `decide` | his own suite, trunk and CI results count |
| Removed | `ship.hold` | nothing holds a card any more; old held cards are approvable like any other |
| `ship.merge` | refused a blocked or unreviewed card unless the owner set the override → merges any card the owner approved, and records the overrule on a blocked one | the owner's approve is the last word |
| `ship.not_ready` | refused a blocked, held or pending-review card → returns None for any card on the owner's page | same |
| New | `estate/runtime/check_run.py` (Gordon's runs and the check log), `review_gate.verify`, `review_gate.waiting_checks`, `review_gate.turn_message`, `ship.release`, `ship.drop`, jobs columns `rounds` and `fix`, route `in_review → queued` | the loop back to Fox and the live view |
| Job status word | `in_review`: "In review" → "Gordon checking" (Builds page and phone) | says what is happening |
| `buildboard.LOG_MAX` | 12 → 60 | the owner watches every step |
| Builds page panel | "When it is ready" → "Ready for you" (or "Stuck: your call"); new panel "Gordon's check" | the card now always merges on approve |
| Renamed evals | `test_a_fail_blocks_and_no_later_review_can_wave_it_through` → `test_a_fail_goes_back_to_fox_and_never_reaches_the_owner`; `test_cannot_tell_alone_asks_for_the_owners_look_and_never_blocks` → `test_cannot_tell_alone_passes_with_a_note_for_the_owner`; `test_a_blocked_card_is_refused_without_the_flag_and_merges_with_it` → `test_the_owners_approve_on_a_stuck_card_merges_with_no_flag`; `test_a_card_still_under_review_can_be_approved_with_the_override` → `test_a_card_gordon_is_still_checking_cannot_be_approved`; `test_mr_before_the_blind_review_leaves_the_card_waiting` → `test_a_card_gordon_is_checking_is_not_the_owners_yet`; `test_the_log_keeps_only_the_last_twelve_rows` → `test_the_log_keeps_only_the_last_log_max_rows`; in `test_gordon_gate_modes.py` the look, signoff and held-card tests → `test_a_line_he_could_not_tell_is_a_note_not_a_hold`, `test_a_permission_change_alone_is_a_note_for_the_owner`, `test_a_protected_file_is_a_note_not_a_block`, `test_an_old_held_or_blocked_card_merges_on_the_owners_approve`; removed `test_hold_refuses_any_other_gate` and `test_the_status_for_a_held_card_is_success_owner_look_needed` | the behaviour they pinned changed |
| Renamed | Donna's talk desk section "What he asked you to look into" (his requests only) → "Research requests on your desk, newest first" (every asker's, each named), and "Your report on request N" → "Your report on request N, for <asker>" | on 15 Dec she ran Alfred's requests 9 to 11 and then told Mr Nair she could not see them |
| Renamed | Library rule `now_tokens`: source `requests.NOW_TOKENS` (one cap of 60,000) → `reader.STEPS` (60,000, 120,000, 200,000); `requests.NOW_TOKENS` is kept as the first step | request 10 spent its 60,000 reading and filed nothing |
| Renamed | day.py's out-of-budget reason "stopped at its cap of N" → "stopped at its ceiling of N" | the cap now grows in steps to a ceiling |
| Renamed | `peers.REPORT_CHARS` 2,400 → 6,000, and new `peers.DESK_REPORTS` (3): Donna's talk desk shows her three newest filed reports whole, not only the newest one cut short | on 15 Dec she could not text the findings of request 9 because only request 11's report was on her desk, cut mid-way |
| New | `estate/runtime/oracle/texting_skill.md` and `peers.SKILLS`: Donna's talk prompt carries a skill for texting one of her reports to someone (read their ask, read her filed report, text only what was asked, in her voice) | the owner asked for it on 15 Dec, after she could not text his sister the restaurant findings |
| Renamed | eval `test_two_distinct_texts_to_one_person_keep_only_the_newest_card` → `test_two_texts_to_one_person_in_one_turn_keep_both_cards`; `redraft.supersede` no longer withdraws a card queued in the same turn, and `redraft.ALONGSIDE` says which parts a card sits beside | the owner, 15 Dec: a report too long for one text goes as several cards; on 15 Dec requests 126 to 128 withdrew each other and left only the last |

## 2026-12-15: texts introduce themselves (decision 0262)

| What | Old → new | Why |
|---|---|---|
| A text's opening | the code added "<Name> here: " and stripped the agent's own introduction → the body goes as written; `imessage.intro_problem` refuses a text whose first sentence or two lack the agent's name (Alfred; Lucius or Fox; Donna); a doubled introduction is still cut to one (`imessage.once`) | the owner, 15 Dec 01:08: introduce yourself naturally, no fixed prefix |
| Removed | `imessage.PREFIX`, `imessage.PREFIXES` | no prefix is added |
| Renamed evals | in `test_texting.py`: `..._is_signed_once` → `..._is_sent_as_written`; `test_an_allowed_draft_is_signed_once_with_the_senders_prefix` → `test_an_allowed_draft_runs_as_written_with_one_introduction`; in `test_imessage_send.py`: `test_alfred_here_opens_every_text_exactly_once` → `test_a_text_is_sent_as_written_with_at_most_one_introduction` | the behaviour they pinned changed |
| Kept names, new rule | in `test_texting.py`, each under its old name: `test_a_double_introduction_comes_out_signed_once` (a doubled introduction is cut to one), `test_the_prefix_follows_the_agent` (now: no prefix for Alfred, Fox or Donna, the body as written), `test_an_unknown_agent_signs_as_alfred` (an unknown agent gets no prefix and is held to Alfred's name), `test_fox_signs_as_lucius_alfred_as_alfred_and_donna_as_donna` (the names each answers to); `test_call_sends.py` fixtures carry a natural introduction | Gordon's check on PR 217 read the renames as deletions; the old names stay so no test disappears |
| Pin | `test_alfred_unchanged_by_fox.PINNED` moves: Alfred's texting skill rule 10 and send_imessage's description no longer name the prefix | a deliberate change to Alfred's prompt |
| Personas | `FOX.md` and `ORACLE.md` ask for a natural introduction in a text; their previous shipped shas join `agents.OLD_DEFAULTS`, `test_persona_address` pins the new sentences, and `FOX_TEXT_PIN` moves to 96bba2422663 in `test_oracle_profile` and `test_gordon_profile` | an unedited live copy refreshes to the new default |
| New | `redraft.earlier_parts` and `redraft.out_of_order`: a later part of one message (queued in the same turn, to the same person) cannot be approved before its earlier parts are settled. phone.js `phPending` lists cards oldest first and leaves Donna's texts out (`phIsDonnas`). donna.js `selWaiting` and `selText` put her waiting texts on her page with Approve and Decline, and her badge counts them | 15 Dec, requests 135 and 136: her two texts waited on Alfred's card newest first, part 2 was approved first, and they arrived reversed |
| New | `estate/runtime/oracle/talk.py` (`look_into_tool`, `her_texts`), `peers._talk_tools`: Donna's talk turn carries `look_into`, which starts research asked for in his own words, and her desk lists her texts as sent, declined or waiting. Her talk note no longer tells him to say "Donna, look into". `test_donnas_talk_carries_the_tools_and_a_hook_and_gordons_neither` now expects look_into too | 15 Dec, 01:26: she told him to rephrase a research ask, and said two texts were waiting after he had sent them |
| New | `look_into` gains `text_to`, and `talk.FOLLOW`: when he asks Donna to research and then send the findings, a talk turn of hers texts them once the request is filed, each text on a card. `peers._research` takes `then`, and `peers._talk_tools` takes the app instead of home | 15 Dec, 01:31: "do the research and then send her what she needs" |

## 2026-12-14: Fox's and Gordon's build paragraphs (decision 0232)

| Changed | Old → new | Why |
|---|---|---|
| `jobs` table | → gains `build_note` and `build_note_key` | Fox's paragraph is stored once per commit, on his job |
| Gordon's `verdicts` table | → gains `note`, with `store.set_note` | Gordon's paragraph is stored once per review |
| `review.for_pr` | → also returns `id` and `note` | the Approvals page reads the stored paragraph |
| Merge card args | → gain `summary` (the PR body) | the paragraph is written from the summary, never from nothing |
| New | `estate/runtime/send_it.py` and a branch in `approvals.Gate._decide`: the owner's own plain "send it", right after the agent's reply showed him a text (a card it named, or the draft quoted exactly), sends that text when the agent repeats it byte for byte, with no second card, recorded as approved with his words (decision 0263) | the owner, 15 Dec: approving a card for a text he has just told the agent to send is duplicated work |
| `test_a_blocked_card_refuses_with_gordons_reason_in_one_line` | → `test_a_stuck_card_ships_on_the_owners_word_in_one_line` | decision 0247 made the owner's approve always merge; the old test pinned the rule it replaced and kept the trunk red |

## Licence changed (2026-12-24)

| What | Old → new | Why |
|---|---|---|
| LICENSE | MIT, two copyright lines → all rights reserved, Vinay Nair alone | the owner's choice for their own work (2026-12-24) |
| New | `THIRD_PARTY_NOTICES` holds waku-agent's MIT text unaltered, with the font and icon notices | MIT asks that its notice stay with the code |
| `scripts/demo_seed.py`, `docs/tour.md` | the upstream author's demo facts, handle and two friends' names → made-up ones (Orla, Pell, Fernleaf Gardens) | no real person's data in the repo |
| `pyproject.toml` | licence `MIT AND OFL-1.1` → `LicenseRef-Proprietary AND MIT AND OFL-1.1`; `license-files` → the real font folder | the old font path matched nothing |
