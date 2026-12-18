# The context ledger views

The dashboard can show what the model was sent on every call of a turn, and
which line of code put each piece there. This page explains each view: what it
shows, where its data comes from, and what question it answers.

Start the dashboard with `uv run estate dashboard`, send one message from the
chat dock, and open the turn from **Turns** in the rail.

## Three rules the views follow

1. **Recording changes nothing.** Alfred sends the same requests with recording
   on as with it off. `evals/deterministic/test_manifest_payload_identical.py`
   runs one scripted turn both ways and compares the requests.
   `estate/loop/agent.py` is not edited: the recorder wraps the client the loop
   is handed.
2. **Every reason comes from code.** A block's rule names the function that
   inserted it. No view asks a model to explain itself.
3. **A normal turn makes no extra model call.** The shadow search on the Gate
   tab is a local database search. Ablation is the one feature that spends
   tokens, and it spends them only after you press its second button.

## Words used on every view

| Word | Meaning |
|---|---|
| call | one request to a model. A turn makes several: the retrieval gate, one per loop step, and sometimes a consolidation |
| block | one piece of a call's input: the tool schemas, the soul file, a skill, a fact, a history message, a tool result |
| rule | the code path that inserted a block, such as `skill.match` or `history.window` |
| stable prefix | the tokens a loop call sent again unchanged from the call before |

Each block type has one colour, and every view uses the same colour for it. A
state (kept, dropped, trimmed, blocked) is drawn as an outlined chip or a
hatched fill, never as a block colour.

A block's token count is an estimate. Alfred counts four characters as one
token, then scales the blocks of a call so that they add up to the input total
the provider reported. Each block's detail panel shows both numbers.

## Turns (`#turns`)

**It shows** every recorded turn, newest first: the message, the reason the
loop ended, the gate's verdict, the skills that loaded, and the turn's calls,
tokens and cost. The totals leave out ablation reruns, which the
Observability page counts.

**The data comes from** the day files in `traces/` and `traces/manifests/`,
read by `GET /api/turns`.

**It answers:** which turn do I want to open?

## Turn (`#turn/<id>`)

The header shows the message, the gate's verdict, the loaded skills and a
plate that says why the loop ended. The plate reads "No tool call" when a
call asked for no tool, so its text became the answer. It reads "Step limit,
forced answer" when the loop reached `ESTATE_MAX_ITERATIONS` and one more call
with tools off wrote the answer. `build_turn` in
`estate/ops/observability.py` works this out from events the trace already
holds.

The turn has four tabs.

### Context (the default tab)

**It shows** one bar per model call, drawn on one shared token axis. Each
segment of a bar is one block, and its width is its share of the call's input
tokens. A bright segment is new in that call. A dim segment was sent
unchanged in the call before. A hatched segment was cut by a trim rule. The
call's output sits at the right end of the bar: its text tokens, each tool
call, its thinking tokens and its stop reason.

Between two loop calls a row shows what changed: the tokens appended and what
they were, the blocks trimmed and the rule that trimmed them with the size
before and after, and the tokens sent again unchanged. The appended and
unchanged tokens add up to the call's total, which the row prints beside the
total of the call before. Each call is scaled to its own total, so a block
sent again can count a few tokens more or less than it did before.

Under each bar a list repeats the call's blocks as rows: the block type, the
rule that inserted it, whether it is new or sent again, whether it is inside a
cached prefix, and its tokens. Blocks that a call sent again unchanged fold
into one row. "Hide block lists" removes the lists and leaves the bars.

Select a block to read it. The panel at the foot of the page shows the
block's text as the model was sent it, the rule and the function behind the
rule, the token count, where the block sits in the request, and whether it
was inside a cached prefix. A trimmed block also offers the text from before
the trim.

The arrow keys step through the turn. Up and Down move between calls, Left
and Right move between blocks, and Esc closes the panel. **Replay** draws the
turn again, call by call.

**The data comes from** `traces/manifests/<date>.jsonl`, which holds one
`context_manifest` line per model call, and from `traces/blobs/`, which holds
each block's text once under its hash. `estate/ops/manifest.py` writes both.
`GET /api/turn-context` joins them and works out the change between calls.

**It answers:** what did the model see on this call, and why was each piece
there?

### Ablation (inside the block panel)

**It shows** what one call would have returned without one block. "Ablate
this block" makes no model call: it shows the input tokens the rerun would
send and its estimated cost. "Run it for about $X" then sends that one call
without the block. The result marks text that was only in the recorded
output as struck and text that is only in the rerun as underlined.

The rerun never runs a tool. If the model asks for one, the panel says so and
stops. A tool call and its result are removed together, and the message the
turn answers cannot be removed.

**The data comes from** `POST /api/ablation`, served by
`estate/ops/ablation.py`. Each run is saved to `traces/ablations/` and its
spend is added to `usage.jsonl` with the kind `ablation`.

**It answers:** did this block change what the model did?

### Skills

**It shows** every skill and its result for the turn's message: the words
the message and the skill share, the score (how many words), the threshold
of 2, and whether the skill loaded. At most two skills load.

Press "Should have fired" on a skill that did not load to add the turn and
the skill to the miss list.

**The data comes from** the `skill_match` trace event, which logs the rows
`SkillLoader.ranked` computed when it chose the skills. The event names each
skill without its description; the turn context fills the description in from
the skill files (`ledger.skill_match_of`). The miss list is the
`skill_miss` table in `state.db`.

**It answers:** why did this skill load, or fail to load, for this message?

### Gate

**It shows** the retrieval gate's verdict for the turn and the gate model's
one-line reason. On a "yes" turn it lists the facts and episodes that were
put into the prompt, each linked to its block in the Context tab. On a "no"
turn it lists what the same search would have returned, marked as never sent
to the model.

**The data comes from** the `gate` trace event and, on a "no" turn, the
`gate_shadow` event that `Memory.gated_retrieve` writes after a local
search.

**It answers:** did the gate make the right call on this turn?

### Timeline

This tab is the turn's event waterfall from the Observability page,
unchanged.

## Memory ledger (`#ledger`)

**It shows** how chat becomes stored memory. The counter at the top says how
many exchanges are waiting for the next consolidation, for example "4 of 6".
Below it, the filters are listed in the order they run. Then each
consolidation shows the turns it read, every fact the summariser proposed,
and each fact's verdict: "kept" with the id it was stored under, or
"dropped" with the filter that dropped it and that filter's reason. A row of
chips under each fact gives one verdict per filter: "passed", "dropped", "not
reached" when an earlier filter had already dropped the fact, or "did not
run" when the filter did not run on that batch. A consolidation recorded
before the `filters_run` field existed shows no chips, and a note on it says
so. The episode written to
the episodic store closes each consolidation.

"Show the turns it came from" on a kept fact opens the turns of its batch
and marks the fact's words in them. The summariser reads a whole batch in
one call, and this list ranks the batch's turns by the words each shares with
the fact. From decision 0087 on, a kept fact also stores the chat row it came
from, with its sentence and date, and the Memory page shows them; a fact kept
before that has its batch only.

**The data comes from** the `consolidation` trace event, which
`estate/memory/consolidation.py` writes with one verdict per proposed fact
and the list of filters that ran,
read by `GET /api/memory-ledger`.

**It answers:** what did Alfred decide to remember from these turns, and what
did it throw away, and why?

## Gate audit (`#gate`)

**It shows** every turn's gate verdict in one table, with the reason and
either what was sent to the model or what the shadow search found.

**The data comes from** the same `gate` and `gate_shadow` events, read by
`GET /api/gate-audit`.

**It answers:** how often does the gate say "no" when memory held something
relevant?

Since decision 0019 it also shows how each verdict was reached (a rule, the
hour's cache, or the model call), any date window, and the gate's accuracy on
its labelled set (`retrieval_gate.LABELLED`): the rule path computed live, the
model path from the last judge run (`<home>/self/gate_accuracy.json`).

## Search (`#search`)

**It shows** one row per web search: the query, the turn's message, the
kind the model asked for (news, reference or general) and its time range,
then one tag per backend the route tried. A tag such as "Tavily kind
benched" names the backend, why the route tried it (`kind`, `override` when
the user named a backend, or `fallback`), and what happened. Hovering a tag
shows the reason and the parameters sent. The engines column lists the
SearXNG engines that answered, and strikes out each engine that failed with
its reason, such as "arxiv timeout". A row opens the turn's context ledger.
The header shows Tavily's credits this month, whether Tavily is benched
after an HTTP 432 or 433, the share of searches each backend answered, and
how many searches needed a fallback.

**The data comes from** the `search_route` events in the trace and from
`search_state.json` in the Alfred home, read by `GET /api/search-audit`.

**It answers:** which backend is answering the searches, and how many Tavily
credits are left this month?

## Skill trace (`#skills`)

**It shows** the miss list (the turn, the skill, the message, the score and
the shared words) and every turn with the skills it loaded. "Clear" removes
a miss. A turn's row opens its Skills tab.

**The data comes from** the `skill_miss` table, read by
`GET /api/skill-misses`, and from `GET /api/turns`.

**It answers:** which skills keep missing messages they should match?

## Cost by block (`#cost`)

**It shows** where the input tokens went across all turns: each block
type's tokens, its estimated cost and its share, drawn to scale. It also
shows the stable prefix as a share of loop input, the cache hit rate, the
same totals by rule and by call kind, and one stacked bar per turn. A rule
that inserts more than one block type, such as `gate.retrieve`, lists each
type.

Calls to Anthropic's own API ask for prompt caching (decision 0025), and the
Claude plan route caches on its own; other providers do not, and there the
cache hit rate reads 0%. The stable prefix figure says what caching could reuse.

"Estimate error" is how far the four-characters-per-token estimate was from
the provider's count before scaling, at the median call.

**The data comes from** every `context_manifest` line, priced with the
model's input price, read by `GET /api/cost-blocks`.

**It answers:** which part of the prompt costs the most?

## Trace search, time, signals and configs (decision 0013)

**Trace search (`#traces`)** finds turns across every day file by words in
the message, reply or a tool call, by a tool, by a failed call and by date:
`GET /api/traces/search?q=&tool=&errors=1&since=` (`estate/ops/trace_search.py`).

**Where the time went.** A turn page shows a bar splitting its latency into
gate, model, tools, subagents and waiting (the rest):
`GET /api/turns/<id>/time` (`observability.time_split`). Times come from the
gap between trace lines, and a tool's own `duration_ms` where it has one.

**Promote to eval.** A button on a turn page writes its message, tool calls and
reply to `evals/deterministic/golden/pending/<id>.json`
(`POST /api/turns/<id>/promote`), under the refusals of `estate golden save`.
Keep a candidate by moving it up to `golden/`, where `make eval` replays it, or
delete it.

**Failure signals.** Each row on `#turns` shows loop-guard refusals, failed tool
calls, approvals declined and a thumbs down, and a button per signal filters
the list.

**By config.** Each `turn_start` line carries `config_hash` (the soul, tool
schemas, installed skills and model) and `model`. The Observability page's
Turns tab ends with a table per hash: turns, median time, median tokens and
failures.

**In the trace.** `llm` lines carry `gen_ai.request.model` and
`gen_ai.usage.input_tokens` / `output_tokens`, tool lines `gen_ai.tool.name`,
beside the old keys. The `gate` event carries its query; `memory_query` (one
per store) and `memory_injected` record hit ids, a 10-digit hash of each
memory's text, and the characters that entered the prompt, whether or not the
manifest is on.

## Where the data lives

| Path under the Alfred home | Holds |
|---|---|
| `traces/<date>.jsonl` | the turn's events, among them `skill_match`, `gate`, `gate_shadow`, `memory_query`, `memory_injected`, `consolidation` and `search_route` |
| `search_state.json` | Tavily's bench date and this month's credit count |
| `traces/manifests/<date>.jsonl` | one `context_manifest` line per model call |
| `traces/blobs/<hash>` | the text of each block, stored once |
| `traces/ablations/<date>.jsonl` | the result of each ablation run |
| `state.db`, table `skill_miss` | the miss list |

Two settings control recording. `ESTATE_CONTEXT_MANIFEST=0` turns it off.
`ESTATE_BLOB_RETENTION_DAYS` (default 30) is how long an unused block's text
is kept; 0 keeps every block. The sweep deletes files in `traces/blobs/`
only. It never deletes a trace file.

## Limits

- The cache figures read zero on providers that do not cache.
- A kept fact links to the turns of its batch, not to one turn.
- A block's token count is an estimate scaled to an exact total.
- An ablation reruns one call and never runs a tool.
