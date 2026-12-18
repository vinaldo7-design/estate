# 0086: The Estate, step 1 of 7: the shell

Date: 2026-12-10. Written by Fox, from the owner's approved mockup and build spec ("it looks good to go ahead and build tell fox to get on it").

## Frame

The desktop dashboard becomes The Estate, one page at a time. Step 1 is the shell only: the Estate's tokens, a top bar on every page (the name, seven tabs, each agent's state with the model that really served it, a clock), and a home under those tabs for every page the dashboard has today. No page is redrawn in this step.

Files: `estate/ops/static/design/estate.css` (new), `estate/ops/static/views/estate.js` (new), `estate/ops/static/index.html`, `estate/ops/static/js/theme.js`, `estate/ops/housekeeping.py` (new), `estate/ops/dashboard.py` (one route), `evals/deterministic/test_estate_shell.py` (new), `evals/deterministic/test_dashboard_routes.py`, and the docs. `estate/loop/agent.py` is not touched.

Done means: the evals in `test_estate_shell.py` pass (the tokens hold the spec's values, the tabs are the seven in order, every old page sits under exactly one tab, the top bar holds no sample figure, the light theme is gone, focus is visible and reduced motion is respected), `make eval` shows no new failure and `make lint` is clean.

## Chosen

- **A top bar over the dashboard that exists, not a second page.** `index.html` gains `<header id="estate-top">` above the rail. The seven tabs are links. Until a tab's own page is built, its link opens the old page that covers it best, and the rail shows only the old pages that belong to that tab. Each rail link carries its tab in `data-tab`, so the home of every old page is written in one place and an eval can read it. When step 2 builds Command, its tab link changes to `#command` and the old pages under it are retired one by one.
- **Where each old page lives for now.**
  - Command: Approvals (the tab opens here), Gateway, Inbox, Nudges, Lucius Fox.
  - Builds: Builds, Evals, What's new, Workshop stats.
  - Traces: Turns (and one turn), Trace search, Observability, Loop, Tools, Gate audit, Search, Skill trace, Cost by block.
  - Memory: Memory, Database, People, Self-memory, Memory ledger.
  - Overview: Overview.
  - Graph: Graph, Interchange.
  - Settings: Models, Connections, Behaviour.
  The page still opens on `#overview`, as before. Command becomes the landing page when it is built.
- **Tokens in one block.** `design/estate.css` opens with one `:root` block of `--estate-*` tokens holding the spec's table: ground `#01060a` with a 44px grid at 4%, the radial glow and the two edge glows, ink, muted, dim, the ice line and its highlight, Alfred white, Fox `#3d8bff`, the location dot `#ff3b30` with its white ring, and `#01060c` for text on a fill. Every colour literal in the file is in that block. The dot token is declared and used by nothing yet: the dots come in step 2.
- **The board's unit.** The board is designed at 1440 x 900. `--estate-px` is one design pixel: `100vw / 1440`, never more than 1px and never less than 0.8px. The top bar is sized in it, so it is 52px tall at 1440 wide and scales down on a 13-inch laptop with no script. The pages of the later steps use the same unit.
- **The model that really served, from the trace.** `GET /api/estate` (`estate/ops/housekeeping.py`) reads the trace. For each agent it reports the model of his newest loop call: the `model` on the `llm` line, or the `to` of a `fallback` line just before it. It is never the configured model: an agent with no recorded call has no model tag. Alfred is "working" while his newest turn is open and younger than ten minutes, else "ready". Fox's state is his newest job that is building, in review, merging or restarting, with the job's number and its step count, else "working" while his lane is held, else "ready".
- **Real or hidden.** The agents' box and the clock are empty in the HTML and filled by the script. A failed read empties the box again rather than leaving an old state on screen. There is no token bar and no "step 3 of 5": the job board counts steps taken, not steps planned.
- **Dark only.** `<html data-theme-lock="dark">` makes `theme.js` answer dark whatever was stored, and the toggle is hidden. The embedded chat (`embed.html`) has no lock and follows its host as before.
- **Focus and motion.** A tab under the keyboard gets a 2px white outline. The one transition (a tab's colour) stops under `prefers-reduced-motion`.
- **The fonts are named, not yet bundled.** `--estate-face-display` starts with Orbitron and `--estate-face-text` with Exo 2, each falling back to a bundled face. This turn cannot download a file, and `test_design_system.py` fails any `@font-face` whose file is not on disk, so no `@font-face` is declared. Once the two files below are in `design/fonts/` with their licences, the block is a paste:

  ```css
  @font-face{font-family:"Orbitron";font-weight:400 600;font-display:swap;src:url("/static/design/fonts/orbitron.woff2") format("woff2")}
  @font-face{font-family:"Exo 2";font-weight:400 600;font-display:swap;src:url("/static/design/fonts/exo-2.woff2") format("woff2")}
  ```

  with `orbitron.LICENSE.txt` and `exo-2.LICENSE.txt` beside them (both faces are SIL OFL 1.1 on Google Fonts; the variable files cover weights 400 to 600).

## Old pages with no home in the approved design, for the owner's decision

Nothing is dropped in this step. These are the pages and controls the seven mockup pages have no place for, read from the spec and each page's description, not from a line-by-line comparison:

- Database: the table browser and the SQL console.
- Loop and Tools (the tool list, the calendar and the outbox).
- Interchange: the route map and the charters.
- Search audit, Skill trace with its "should have fired" flag, and Ablate.
- Evals: the suites and the release gate. The mockup shows only "tests passing" and "last full test run".
- Inbox, as a list by category. The mockup shows counts on Alfred's desk.
- Nudges, as a list. The mockup shows a count.
- People.
- What's new (the build journal) and Workshop stats.
- Connections: keys, integrations and MCP sign-in. The mockup's Settings has services, not key entry.
- The model picker, catalog and pins. The mockup's Settings has a models table.
- Fox's voice A/B on his page.
- The chat dock's History, New chat, stats toggle, mic and Call buttons. The Command channel replaces the dock.
- The first-run setup page.
- The theme toggle. It is dropped in this step, by the owner's rule.

## Why

The owner's rule is that nothing he uses today disappears while the pages are rebuilt one PR at a time. A bar over the working dashboard keeps every route, every eval and every bookmark as they are, and each later step replaces one tab's contents without touching the others. Reading the model from the trace is the only source that survives a fallback or a job stepping up a tier; the configured model would be a guess shown as a fact.

## Second choice

Serve the mockup's fixed 1440 x 900 board at a new address, scaled with a transform, and frame the old pages inside it. It lost because a transformed frame breaks the old pages' drag handles, menus and canvases, two addresses would split his bookmarks, and the old pages would need the frame's allowance in the server's headers.

Repainting the old pages in the Estate's colours now was also weighed. It lost for this step: the context ledger tells twelve block types apart by hue and the evals page tells pass from fail by colour, so a blind repaint would break pages in use. Until each page is rebuilt it keeps the Sonar colours, which include green, amber and red. That is a known breach of the colour rule on the old pages, listed in the report.

**Update, 2026-12-11.** Mr Nair okayed the download. `orbitron.woff2` and `exo-2.woff2` (the latin subsets from Google Fonts, weights 400 to 600) are in `design/fonts/` with their OFL licences, and `estate.css` declares both.
