# Dashboard frontend — the map

Plain static files served as-is by `estate/ops/dashboard.py` (a stdlib HTTP
server). **No build step, no framework, no bundler, no dependencies.** Edit these
files to change the UI; edit `dashboard.py` to change the server/API.

- `index.html` — the shell (the Estate's top bar, sidebar nav, `<main>`, chat dock) + the ordered
  `<script>` tags.
- **The Estate (decision 0086).** The dashboard is being rebuilt as The Estate, one page per step. Step 1 is the
  shell: `<header id="estate-top">` in `index.html` (the name, seven tabs, each agent's state with the model that
  really served him, a clock), styled by `design/estate.css` and driven by `views/estate.js`. A tab whose own page
  is not built yet opens the old page that covers it, and the rail lists only the old pages of the current tab:
  each rail link names its tab in `data-tab`. `design/estate.css` opens with the `--estate-*` token block, which
  holds every colour literal the Estate uses (pale ice on near-black, Alfred white, Fox blue; no green, amber,
  yellow or purple). The bar is sized in `--estate-px`, one pixel of the 1440 x 900 design, so it scales down
  with the window. Orbitron and Exo 2 are bundled in design/fonts (OFL), so the bar
  shows the bundled faces. The old pages keep the Sonar tokens until each is rebuilt.
  `evals/deterministic/test_estate_shell.py` pins all of it.
- `embed.html` — the chat column alone, served at `/embed/chat` for shared-memory.example to
  frame (spec 008). It loads `util`, `theme`, `ui`, `blocks`, `render`, `dock` and
  `embed.js`, which stands in for `main.js`.
- `style.css` — one flat file of rules; every value comes from the tokens in
  `design/` (see "Design system" below).
- `design/` — the design tokens (`tokens.css`, `type.css`), shared control states (`controls.css`), the Sonar motion
  (`motion.css`, loaded after `style.css`: a 6s sweep on live things, brackets drawing in on a page change, a flash on a
  changed number, all off under `prefers-reduced-motion`; decision 0024) and three bundled
  fonts in `design/fonts/` (Barlow Condensed for titles, IBM Plex Sans for prose, IBM Plex Mono for every number;
  each is SIL OFL 1.1 and ships with its licence text). The dashboard is dark only since decision 0086:
  `<html data-theme-lock="dark">` locks `theme.js` and the toggle is hidden. `tokens.css` still holds the light
  values, which the embedded chat can use. `room-tokens.css` (decision 0145) holds each room's colours for the
  in-depth pages and the top bar's room links (the Manor green, the Wing blue, the Library ruby, the Precinct silver)
  and declares Michroma, Chakra Petch and Share Tech Mono for the desktop from the files already in `design/fonts/`.
- `phone/` — the phone app at `/phone/`, apart from the dashboard (decisions 0009 and 0083). `index.html` is one
  skeleton for Alfred and Fox in three states (home, call, typed chat). `phone.css` holds the phone's own token block
  in `:root`: every colour literal and raw size the app uses, and nothing outside it. `core.js` is the two cores as
  plain functions with no DOM and no network (the dial, the quiet band, the token arc, the orb, the radar, the header
  rows, the audio levels), so node can run them in the evals. `phone.js` is the call, the card, the typed log and the
  one canvas loop. The round-3 faces (Michroma, Chakra Petch, Share Tech Mono, SIL OFL 1.1) are in
  `design/fonts/` with their licences, served under `/phone/fonts/`. The first tab is Estate (decision 0161; tabs
  Estate, Alfred, Fox, Donna, Gordon): a hologram drawn on the same canvas by `holo.js` (the approved mockup's renderer, lifted as it was; no DOM) over
  `estate.js` (the rooms, the grounds against their sources, the work-to-room mapping and the walk), with the group chat sheet in `estate_chat.js`. Its data is `GET /phone/api/estate`.
  `holo.js`, `estate.js` and `estate_chat.js` load before `phone.js` and are in `phone.FILES` and `dashboard.PHONE_FILES`.
- `js/` — the app, split by concern (below).
- `views/` — the pages added after the port, one module each, with their own stylesheets `views/ledger.css`, `views/interchange.css` and `views/alfred.css`
  (see `views/README.md`). `index.html` loads them after `js/observe.js`.

## The files (`js/`), in load order

They are **classic scripts sharing one global scope** — a `function`/`let`/`const`
in one file is visible to all the others. Order matters only in that **`main.js`
runs the bootstrap and must load last**.

| file | what lives here |
|------|-----------------|
| `util.js`    | `esc`, markdown renderer, core globals (`D`, `editing`), `postJSON`, `reveal`, `stampSlots` |
| `theme.js`   | the system / light / dark toggle (`cycleTheme`), stored as `alfred-theme` like the Memory console. A page with `data-theme-lock` on `<html>` has that one theme and the toggle does nothing (`themeLock`); the dashboard is locked to dark (decision 0086) |
| `memory.js`  | inline Memory / SOUL / skill editing actions |
| `models.js`  | `applyModel` (the one `/api/settings` writer), model picker / catalog / pins |
| `blocks.js`  | a research report's five fenced blocks (`alfred-metrics`, `-chart`, `-compare`, `-timeline`, `-sources`) drawn as UI, with no label of their own (the report's heading names them) and a Copy for the raw JSON; `renderMarkdown` calls `reportBlock`, and anything it cannot read stays a code block. The bodies are model output: everything through `esc`, links only to http(s) |
| `render.js`  | formatters + chat card renderers (`stagesRow`/`teleFooter`, the turn receipt `receiptBlock`/`toggleReceipt`) + chatlog + streaming + `sendChat` |
| `diagram.js` | `archSVG` (the architecture chart) **and** its live animation (`STAGE`/`hot`/`pollEvents`) |
| `graph.js`   | graph workflows: data-driven topology chart (`graphSVG` from `d.graph.workflows`), the Overview panel (`graphPanel`), and `animateGraphStage` for `graph_*`/`route` events |
| `views.js`   | subtab/db helpers, SQL console, Memory/Tools sub-views, the `VIEWS` router object |
| `observe.js` | the Observability page (spec 012): four cards that match and open its four tabs, Turns (a waterfall per turn: a story line, failures, then one grid on one time axis with a closed row per loop; `obsTurnBadges` is the slot for a turn's badges), Tools (by source; treg endpoints first, then the actions around them), Memory, Spend; and the Evals page (`#evals`). Both read `GET /api/observability` through `loadObservability`; `#ops` still opens Observability and `#observability/evals` lands on Evals |
| `dock.js`    | chat sessions/history (`loadThreadInto`), model chip, stats toggle, the embedded chat's "..." menu |
| `call.js`    | call mode: the Call button keeps the mic open, hears when you stop talking, sends each sentence as a voice-channel turn, narrates the work (`/api/call/narrate`), speaks the reply, stops when you talk over him, and settles a waiting write with a spoken yes or no (`/api/call/verdict`) |
| `main.js`    | `render`/`refresh` loop, resizers, voice (the mic button, `speakReply` in the cloned voice), and the bootstrap (**loads last**) |
| `embed.js`   | `embed.html`'s bootstrap instead of `main.js`: the header's state from `/api/session?action=state`, the `postMessage` to the page that framed it, and the three messages it accepts back (`new-chat`; `theme`, applied but never stored; `ask`, a prompt id mapped to the frame's own fixed sentence, never free text) (**loads last there**) |

Data flows one way: `refresh()` (main.js) fetches `/api/data` into the global
`D`, then `render()` writes `VIEWS[hash](D)` into `#view`. Every mutation
(`saveProviderModal`, `saveCorrection`, …) calls `refresh()` when it's done.

## Rules that bite (read before editing)

- **Inline handlers need global names.** Buttons use `onclick="fn()"` in the
  HTML strings the JS generates. `fn` must stay a top-level name in some `js/`
  file. Rename/move a handler and forget its call sites → the button silently
  breaks. `test_static_assets.py` guards this.
- **`archSVG` is byte-frozen — do not rewrite the architecture chart.** It emits
  `data-node="…"`/`data-edge="…"` ids that the `STAGE` map (same file) drives the
  live animation from. If you ever change a node/edge id, change it in both
  places. (Both are in `diagram.js` precisely so they stay together.) Spec 016
  is the one change this rule has allowed: it redrew the LLM Ops panel only
  (Trace, Observability, Evals, Release, and the `e-release-loop` arrow back to
  the LOOP box), and `test_observability.py` pins a hash of everything before
  that panel. Decision 0024 is the second: the owner approved small live
  numbers on the wires (`archWireNums`, which moved the hash once) and the
  Self panel after the LLM Ops panel (Scoreboard, Journal, Lessons, Self card,
  each opening `#alfred`, with no wire to the memory pillars). The owner's
  polish on 0024 moved the hash twice more: the Consolidation box names the
  trigger that runs (`consolidate_trigger`, decision 0021), and the "reply"
  wire label sits above the Reply box.
- **The graph chart is data-driven — never hand-edit a topology.** `graphSVG`
  renders `Graph.describe()` served in `/api/data`, so the picture is provably
  what the engine runs (`test_graph_topology_payload.py` pins it). To change the
  chart's shape, change the workflow in `estate/graph/workflows/`. Graph ids are
  namespaced `g-<node>` / `g-<src>-<dst>` so they can never collide with archSVG's.
- **No build step / no framework / no new dependencies.** If you reach for one,
  stop — the whole point is that this reads and runs with nothing installed.
- **No emojis in UI** (project rule). Known pre-existing exception: the `★`/`☆`
  pin stars in `models.js` (typographic dingbats, not colour emoji) — left as-is.

## Design system

Colours, spacing, type, glow and motion come from CSS variables in
`design/tokens.css`; `style.css`, `views/ledger.css` and the inline styles in
`js/` and `views/` use only those variables, and the `js/ui.js` primitives
build every card, button and action.
`evals/deterministic/test_design_system.py` checks both.

Colour has two jobs and two sets of tokens. Twelve `--block-<type>` tokens
give each kind of prompt block one hue on every page. Four state tokens
(`--ok`, `--warn`, `--bad`, `--blocked`) mark outcomes.
`evals/deterministic/test_block_palette.py` simulates protanopia and
deuteranopia and fails when two of them that can meet on screen are too close.

A glow marks only a live or selected element, and an animation in
`views/ledger.css` takes its time from a `--motion-*` token. Under
`prefers-reduced-motion` those tokens are zero, so a replay shows its final
state at once.

## Verifying a change (no JS test runner exists)

Frontend logic is not unit-tested; verify in the browser preview:
`make dashboard` (or the preview tool) → hard-reload `localhost:7777` → click the
sidebar tabs and the chat dock → check the console shows **zero errors**. The
Python side (`dashboard.py` endpoints, `_thread_history`, pins, session resume)
*is* covered by `evals/deterministic/`.

**A running server does not pick up Python changes.** Static files here (`.js`,
`.css`, `index.html`) are read from disk on every request, so a hard-reload shows
them. But `dashboard.py` and everything it imports are held in memory — after
pulling or editing backend code, **restart `make dashboard`**, or the page renders
new markup against stale data (e.g. a new Settings panel that shows nothing because
the old route isn't sending its fields).
