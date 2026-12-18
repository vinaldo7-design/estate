# Interchange: the map of what Alfred did

The architecture chart on the Overview page shows Alfred as designed.
Interchange (`#interchange` in the rail) shows Alfred as used. It draws every
recorded turn's path through the harness as a route map, in the style of a
tube map. This page explains what each mark on the map means, where each
number comes from, and what question it answers.

Start the dashboard with `uv run estate dashboard` and open **Interchange**
under Instruments.

## Three rules the map follows

1. **The map is derived, never instrumented.** `estate/ops/interchange.py`
   computes everything when the page asks, from events the trace already
   holds. It adds no trace event, calls no model and does not change what the
   loop sends. `evals/deterministic/test_interchange_payload_identical.py`
   runs one scripted turn with the map polled and with it never read, and
   compares every request.
2. **Nothing is dropped.** Every turn is on a line or counted under "other".
   Every kind of trace event is either evidence of a station or on a short
   list of kinds that are deliberately no station. A tool or an event the map
   has never seen becomes a station of its own.
3. **The page writes one kind of file.** A charter is written to
   `charters/<slug>.md` in the Alfred home, and only after a second click.
   Enforcing a charter rewrites that same file, also after a second click.
   Reading the map, its ghosts and a comparison writes nothing.

## Words used on the map

| Word | Meaning |
|---|---|
| station | one harness component: the retrieval gate, the model, one tool |
| signature | a turn's route as one string of five parts: triage, gate, skills, tools and exit |
| route | every turn with the same signature |
| line | a route that at least 3 turns in the window share |
| fare | what a line's turns cost at the median: dollars, seconds, tokens |
| leg | one of three risks a station can touch: private data, untrusted content, an outbound channel |
| charter | a line saved as a file: its name, its route and the tools it may use |
| enforced | a charter that refuses tools outside its list, not only reports them |
| ghost line | a route the trace says turns would have taken, drawn hollow |

## Stations

**It shows** one mark per harness component, in the order the code reaches
them: gateway, triage, quick reply, retrieval gate, memory search, slot gate,
skill matcher, prompt assembly, model, one station per tool, trim, step limit,
reply, report and consolidation. A tool that came from an MCP server shares
one station with the other tools of that server, named `mcp:<server>`.

A station's shape says who decides there:

| Shape | Who decides | Fare zone |
|---|---|---|
| circle | code | 1 |
| diamond | the decision model (Jev) | 2 |
| square | the small model | 3 |
| hexagon | the main model | 4 |

A station's size grows with the number of lines that stop there.

**The data comes from** the trace. This table lists the event that proves a
turn reached each station.

| Station | Evidence in the trace |
|---|---|
| gateway | `turn_start` |
| triage | a `triage` event, or a model call of kind `triage` |
| quick reply | a model call of kind `quick` |
| retrieval gate | a `gate` event |
| memory search | a `gate_retrieved` event, or a gate decision of `retrieve` |
| slot gate | a `slot` event |
| skill matcher | a `skill_match` event |
| prompt assembly | the turn's first loop call |
| model | a loop call (an `llm` event with no kind) |
| a tool | a `tool` event; its `source` field names the MCP server |
| trim | a block in the turn's context manifest whose rule starts `trim.` |
| step limit | a model call of kind `final`, or the fixed limit reply |
| reply | `turn_end` |
| report | a `report` event, or a model call of kind `report` |
| consolidation | a `consolidation` event |

**It answers:** which parts of the harness do my turns use?

## Ghost stations

**It shows** every station that no line stops at, drawn hollow, with the
reason beside its name:

- `off` means a flag switches the component off. The station's panel names
  the flag, for example `ESTATE_GRAPH_WORKFLOWS=1` for triage.
- `stub` means the tool is registered and answers with one "coming soon"
  sentence (`browse_web`, `schedule_task`).
- `unused` means the component is on and no turn in the window reached it.
- A count such as `2×` means two turns reached it and no line stops there yet.

**The data comes from** the tool list in `TOOLS` (pinned to the registry by a
test), the server names in `mcp.json`, and the running settings.

**It answers:** what does Alfred have that I am not using?

## Lines

**It shows** one coloured line per route that at least 3 turns in the window
share. A line's weight is its number of turns. The 8 busiest routes are
drawn. Every other turn is on one thin dotted line called "other", and the
table under the map lists every route, drawn or not. Each line carries a
letter. A route gets its letter when it first reaches 3 turns, and it keeps
that letter in every window.

A line stops at a station when at least half of its turns reached it. The
line's panel prints the exact count for a station that only some turns
reached, for example "triage (2 of 3)".

**The signature** has five parts:

1. `quick` when triage answered with a quick reply. A triage verdict of
   `full` means the normal loop ran, so it is left out. The API answer keeps
   the raw triage route in `signature.triage`.
2. The retrieval gate's decision: `retrieve` or `skip`.
3. The skills that loaded, sorted.
4. The tool stations in order of first use, with repeats collapsed.
5. Why the loop ended: `no_tool_call`, `max_iterations_final_answer`,
   `max_iterations_no_answer`, `quick_reply`, `unfinished` or `unknown`.

**The data comes from** `GET /api/interchange?window=7d|30d|all`.

**It answers:** which routes do my turns repeat?

## Fare zones and fares

**It shows** four bands behind the map, one per decider. Zone 1 is code and
costs nothing. Zone 4 is the main model. A line that climbs into a higher
zone is making a more expensive decision there.

Select a line to read its fare: median cost, median seconds, median tokens in
and out, and how its turns ended.

**The data comes from** the same per-turn figures the Observability page
uses (`observability.build_turn`).

**It answers:** what does this route cost, and where does it spend?

## Selecting a line, a station or a turn

A click on a line lights it, dims the others and lists its turns. A turn's
row opens that turn's context ledger (`#turn/<id>`). A click on a station
shows how many turns reached it, how many calls ran there, the median
duration of a call, how many calls failed, and which lines stop there.

A duration is recorded for a model call and for a tool call. A station that
only code runs through, such as prompt assembly, shows "not recorded".

## The live train

**It shows** a turn while it runs. When a message arrives, a train leaves the
gateway and rides the track to each station as that station's event reaches
the trace. The track it rode stays lit, and the departure board lists each
event with its station and the seconds since the turn began. When the turn
ends, the board says which line the turn joined.

**The data comes from** `GET /api/events`, the same stream that lights the
architecture chart. It carries turns from every gateway, not only the
dashboard's chat dock.

**It answers:** what is Alfred doing right now?

## Charters

A charter turns a line into a rule to check turns against. On its own it
blocks nothing. An enforced charter also refuses (see "Enforcing a charter").

**Propose.** Select a line with 5 or more turns and press "Propose charter".
The draft shows a name, the signature, the tools the line's turns used, the
legs those tools touch and the ids of the source turns. Nothing is written.
"Write charter file" then writes `charters/<slug>.md` in the Alfred home. The
file holds turn ids and no message text. A charter can be renamed or deleted
from its panel, and a delete takes a second click.

**Audit.** Every turn in the window gets one of three classes:

- **on charter**: every tool the turn used is on its charter's allowed list.
- **drifted**: the turn used a tool that is not on the list. The panel names
  the tool, its station and the last stop before it. The map rings that
  station and prints the number of turns that left a charter there.
- **blocked**: the turn reached for a tool that is not on the list, and an
  enforced charter refused it. The tool never ran.
- **unchartered**: no charter covers a turn that starts this way.

A trace does not record what a turn was for. The audit therefore matches a
turn to a charter by its head: the triage verdict, the gate's decision and
the loaded skills, which are known before any tool runs. When two charters
share a head, the turn is checked against the one whose allowed list covers
more of its tools.

**The three-leg flag.** A line or a charter that touches private data,
untrusted content and an outbound channel in one turn is flagged. The legs
come from a table in `estate/ops/interchange.py` (`TOOL_LEGS`). A tool the
table does not know is shown as "legs unknown" and is never counted as
touching nothing.

**It answers:** did this turn stay on the route I approved?

## Enforcing a charter

**What it does.** Press "Enforce" on a charter's panel, then "Confirm
enforce". From the next turn, on a turn whose head matches the charter, a
call to any tool outside its allowed list is refused. The tool does not run.
The model reads a refusal that names the charter and the allowed tools, and
the turn goes on. "Stop enforcing" turns it back into an audit, with one
click.

**How it decides.** Before the loop starts, Alfred works out the turn's head:
the retrieval gate's decision and the skills that loaded. These are the same
three facts the audit binds a turn by. When several enforced charters share
that head, the turn may use any tool any of them allows. A charter file that
cannot be read never stops a turn. The page lists it under "Not a charter
this version can read".

The skills part of the head is read from the `skill_match` trace event,
which is written only with `ESTATE_CONTEXT_MANIFEST=1`. With the manifest
off, the audit and the guard both see "no skills", so they still agree.

**What it changes on disk.** The charter file gains one line, `enforce:
true`. Stopping enforcement removes the line, and the file is then byte for
byte what it was.

**What the model sees.** The tool list never changes, so a turn with nothing
to enforce sends exactly the request it always sent. The refusal is a tool
result, so the attempt stays on the trace, which is how a blocked turn
reaches the audit.

**The data comes from** a `charter_block` trace event: the tool, the charters
that refused it and their allowed tools. The map counts it as "deliberately
no station", because the `tool` event beside it already places the attempt.

**It answers:** can I hold a route I trust to the tools I approved?

## Ghost lines

**It shows** routes the trace says turns would have taken, drawn as hollow
dashed lines under the real ones. "Hide ghosts" takes them off the map. A
click on a ghost opens its panel. There are three kinds.

| Ghost | When it appears | What it draws |
|---|---|---|
| skipped memory | a line's turns where the gate said skip and the shadow search found something | the line, plus the memory search it skipped, in the line's colour |
| ablation rerun | an ablation whose rerun took another next step than the recorded call | the turn up to the model, then the tools the rerun asked for, or the reply |
| gone since last window | with the comparison on, a line of the window before that is not a line now | that route's stops in the earlier window |

A rerun is one model call, so an ablation ghost stops one step past the
fork. A rerun that changed nothing is no ghost.

**The data comes from** the `gate_shadow` events in the trace (written with
`ESTATE_CONTEXT_MANIFEST=1`, on the local memory stores), and
`traces/ablations/<date>.jsonl`. Ghosts get a layout of their own
(`ghost_layout` in the answer), so drawing them moves no real line.

**It answers:** what would my turns have done if the gate, or one block of
the prompt, had gone the other way?

## Comparing two windows

**It shows** the 7-day or 30-day window beside the window of the same length
just before it. Press "Compare with the window before". The panel lists turns
then and now, the median cost then and now, how many routes are new and how
many are gone, each line's turns then and now, and the stations whose
traffic moved most. A line's own panel shows its change. Lines that were
lines before and are not now are drawn as ghosts. The all-time window has no
window before it, so it has no comparison.

**The data comes from** `GET /api/interchange?window=7d&compare=1`.

**It answers:** what changed in how I use Alfred since last week?

## What the map cannot show

- The trace does not record which gateway a turn came through, so the map has
  one gateway station.
- A crashed or killed turn has no `turn_end`. Its route ends with
  `unfinished`, and its line stops where the trace stops.
- The slot gate's call to Jev leaves no cost in the trace. The map shows that
  the gate ran, from the `slot` event.
- These leave nothing in this home's trace and are not on the map: the
  `/triage` slash command and ablation reruns.
- Lines written between turns (a gather run, a judge's score, a provider
  switch) are counted in the line under the route table.

## Where the data lives

| Path under the Alfred home | Holds |
|---|---|
| `traces/<date>.jsonl` | the events every station, line and fare is derived from |
| `traces/manifests/<date>.jsonl` | the block rules that show a trim |
| `mcp.json` | the MCP server names |
| `charters/<slug>.md` | one charter per file |
| `traces/ablations/<date>.jsonl` | the ablation reruns the ghost lines are drawn from |

## Running two dashboards side by side

The dashboard listens on `ESTATE_DASHBOARD_PORT`, then `PORT`, then 7777. Two
checkouts can serve the same Alfred home on two ports:

```bash
make dashboard
```

```bash
ESTATE_DASHBOARD_PORT=7778 uv run --env-file ../alfred/.env python -m estate.ops.dashboard
```

The second command runs from a worktree that has no `.env` of its own, and
reads the first checkout's.
