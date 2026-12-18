# 0145: The Estate in depth, step 1 of 5: the shell

Date: 2026-12-11

Renamed later the same day (decision 0155): Donna's room, the Rooftop below, is
now the Library (room key `library`, `/estate/library/in-depth`,
`/api/indepth/library`), and Fox's former Library is the Reference room.

## Frame

The owner approved the in-depth design: one page per room that shows what its
agent did, how it works and what it learned. This is step 1 of 5 and builds
only what the four pages share: one address per room, the four rooms in the
top bar with their icon discs, the seven-section frame, the "not recorded"
convention, each room's colours as tokens, and the mockups' three typefaces
on the desktop. No figure is read yet, so every value on every page says
"not recorded". Steps 2 to 5 fill the sections, one room at a time.

Files: `estate/ops/indepth.py`, `estate/ops/static/views/indepth.js` and
`indepth.css`, `estate/ops/static/design/room-tokens.css`, and the shared
wiring in `dashboard.py`, `index.html`, `design/estate.css`,
`views/estate.js`, `views/kit.js` and `js/main.js`.

Done means: each of the four addresses opens its page; the page draws seven
numbered sections with "not recorded" in each from an empty home; the active
room's link takes its agent's colour; nothing is written anywhere; the
design-system and shell evals stay green.

## Chosen

- **Four page addresses, each a literal path.** `/estate/manor/in-depth`,
  `/estate/wing/in-depth`, `/estate/rooftop/in-depth` and
  `/estate/precinct/in-depth` answer with a redirect to `/#indepth/<room>`.
  The dashboard is one page with hash routing, so the hash is where the view
  lives; the path is the address a person can type, link and test.
- **Four data addresses, each a literal path.** `GET /api/indepth/manor`,
  `/wing`, `/rooftop` and `/precinct` return `indepth.payload(home, room)`.
  All eight paths are pinned in `test_dashboard_routes.py`. `do_GET` enters
  the branch by two literal prefixes, `/api/indepth/` and `/estate/`, also
  pinned; a room that is not one of the four gets a JSON 404.
- **The payload is the frame, with every value `null`.** `payload` returns
  the room, its locked name, its agent, the unit the picker will choose
  (turn, job, night run, review), the seven sections in order (`vitals`,
  `did`, `works`, `over_time`, `learned`, `handoffs`, `rules`), a picker
  with no options, and `gaps`, the list of what is not recorded. Step 1
  opens no store at all, so it cannot write and cannot invent.
- **One function draws a missing value.** The view draws `null` as the words
  "not recorded" in one place, `indNone`, and nothing else on the page may
  print a figure that the payload did not hold.
- **The rooms sit in a second nav in the top bar.** `nav#estate-rooms` comes
  after the seven tabs: the Manor, the Wing, the Rooftop, the Precinct, each
  with its 22 pixel disc copied from the mockups. The link for the page that
  is open carries `aria-current="page"` and takes the room's fill with white
  text. Until the command centres land, each link opens the in-depth page.
- **Room colours live in `design/room-tokens.css`.** `estate.css` may hold
  only greys and blues, by its own eval, so the greens, rubies and silvers
  get their own stylesheet with one `:root` block and their own eval. The
  view and the top bar use the tokens and hold no colour literal.
- **The three typefaces are declared for the desktop, not fetched again.**
  Michroma, Chakra Petch and Share Tech Mono are already in
  `design/fonts/` with their licence files (decision 0083 bundled them for
  the phone). This step adds the desktop `@font-face` rules and the
  `--room-face-*` tokens and downloads nothing.
- **Built as three slices in the build tree**, no two sharing a file: the
  data module, the view, and the tokens. The shared wiring is done by the
  planner, who is the only committer.

## Why

- A literal path per room keeps the route eval honest: it reads the source
  for literal paths, and a pattern would escape the pin.
- A redirect to the hash costs four lines and leaves the router alone. The
  router, the rail, the cache and every view assume the hash.
- A payload of nulls makes the data rule testable from the first step: the
  eval runs it on an empty home and on a missing one, and checks that no
  file appears.
- A second nav leaves the seven tabs, their order and their eval untouched.

## Second choice

Serve `index.html` at each `/estate/<room>/in-depth` path and teach the
router to read the path as well as the hash. The address bar would keep the
path, which reads better. It was not chosen because every view, `lgGo`, the
self-drawn list and the top bar's marking read the hash, so the change would
touch the router that all thirteen pages share for a gain that is cosmetic.
It can be done later without changing any address above.
