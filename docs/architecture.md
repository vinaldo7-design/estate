# Architecture — the whiteboard, refreshed

```mermaid
flowchart TB
    subgraph GW["Gateway Interface — estate/gateway/"]
        CLI["cli.py (default)"]
        VOICE["voice.py (wake word)"]
        TG["discord.py · whatsapp.py (optional)"]
    end

    subgraph RUN["Ephemeral Agent Run — everything here is rebuilt per turn"]
        WM["Working Memory — runtime/session.py<br/>SOUL.md + memory context + chat history"]
        subgraph LOOP["The Loop — loop/agent.py"]
            LLM["LLM call<br/>(loop/models.py)"]
            TOOLS["Tools — tools/<br/>calendar · notes · messages · search · MCP · …"]
            LLM -->|tool calls| TOOLS -->|results| LLM
        end
        WM --> LLM
        GUARD["end-loop guardrails:<br/>no-tool-call exit · max iterations"]
    end

    GW --> WM
    LLM -->|reply| GW

    subgraph MEM["Memory — estate/memory/"]
        GATE{{"retrieval_gate.py<br/>'does this turn need memory?'"}}
        PROC["procedural/ — SKILL.md<br/>how to act"]
        SEM["semantic/ — facts (FTS5)"]
        EPI["episodic/ — dated events"]
        CONS{{"consolidation.py<br/>'only when enough has accumulated'"}}
        DB[("state.db — one SQLite file")]
    end

    WM -.->|every turn| GATE
    GATE -->|only if needed| SEM & EPI
    PROC -->|on keyword match| WM
    GW -->|save messages| DB
    CONS -->|distill into facts| SEM
    CONS -->|one episode| EPI
    SEM & EPI --- DB

    subgraph OPS["LLM Ops — estate/ops/ + evals/"]
        TRACE["tracing.py — 1 trace/run<br/>JSONL always · OTel → Phoenix/Langfuse<br/>every model call · 1 receipt/turn"]
        DET["evals/deterministic — 0/1<br/>'did the right tool fire?'"]
        JUDGE["evals/judge — scored %<br/>'was the reply good?'"]
        RGATE{{"release_gate.py"}}
        TRACE --> DET & JUDGE --> RGATE -->|eval passed| SHIP["release: new prompt/<br/>model/config version"]
    end

    RUN -.->|every event| TRACE
```

### Which memories earn a slot

Retrieval finds the top facts for a message and, by default, puts all of them
in the prompt; consolidation keeps every proposed fact its filters pass, and
holds for the owner a fact only third-party text said or one that would
replace a confirmed fact (decision 0021). With
`ESTATE_SLOT_GATE=jev` and a `TYPESAFE_API_KEY`, Jev decides both
(`estate/memory/slot_gate.py`, spec 005): one call scores every retrieved fact on
"how much does leaving this one out change the answer?" and keeps those at
0.5 or above; and
each proposed fact is scored on whether a later answer would need it before
it is stored. Any failure keeps today's behaviour, so a slow judge never costs
a memory. The turn card says how many it kept.

### A fact keeps its source (decision 0087)

Each fact row carries where it came from: `quote` (the exact sentence),
`said_at`, `said_where` (chat, mail, call, told, or a third-party source),
`said_by` (owner or inferred), `source_rows` (the chat rows) and `ends_at`
when the owner gave it an end. A fact from before the decision has these
blank, and nothing guesses them. `save_note` and a correction on the Memory
page are told by the owner. The Memory page shows the fields on the opened
fact.

Nothing overwrites a fact. `write` and `update` (the `manage_memory` tool)
both add a new row and close the old one with `valid_to` and `superseded_by`;
`history` and `retired` read what was replaced. `delete` still removes a row,
for the owner's own "remove this".

Consolidation is the sorting, and it runs when a batch is due, not on a
timer. Before it keeps a proposed fact, `consolidation.ground` reads the
batch's chat rows again. The summariser is asked for the sentence; the code
checks a row holds it, or finds the owner's sentence itself. A fact no row
supports is dropped as `ungrounded`. A fact whose sentence is in a row but
which names a number, address or link no row holds is corrected to the
sentence. A fact set aside in `pending_facts` keeps the same source.

`estate/ops/memory_health.py::memory_health(home)` returns the Memory health
numbers, read-only: open facts with their sentence and date out of all open
facts, facts replaced, open facts unused for 30 days (`facts.last_used`),
lessons and recipes that name a job, and what waits for the owner. No route
serves it yet; the Estate's Graph page will read it.

### MEMORY.md vs state.db

Some assistants (e.g. Hermes) keep long-term memory as a single `MEMORY.md`
markdown file. Alfred keeps the *queryable* source in `state.db` (the `facts` and
`episodes` tables, keyword-searchable via FTS5) **and** regenerates a readable
`~/.estate/MEMORY.md` mirror after every turn — so you get both: a real file you
can open, backed by a sturdy database. The mirror lists open facts only; a
fact that changed stays in `state.db` as history (decision 0020). The dashboard's **Memory** tab is the
friendly view; the **Data** tab shows the raw `state.db` tables.

Each fact is also written to `~/.estate/memory/<id>.md`, one file per fact, in
the same pass. Episodes, `MEMORY.md` and
`state.db` are never written there (spec 003).

Consolidation never keeps the assistant's own operating state: a balance,
credits, billing, a 402 or 429, a rate limit, a tool error or a token count
is stale within the hour and says nothing about the person. The summariser is told so,
and `consolidation.is_ops_state` drops whatever it proposes anyway.

A turn that answered from memory does not keep that memory again. The answer
repeats what it read, so the summariser proposes it as new facts.
`app.py` passes consolidation everything the turn read (what the retrieval
gate found and what research read first), the summariser is shown it, and
`consolidation.restates` drops a proposed fact that has a number or a date
and whose every name, number and date is already in it. A new fact the person
adds ("Zep raised again in 2026") has something the memory does not, so it is
kept; a fact with no number is never dropped by this check.

Each tool card shows `cost_usd` and the provider when the result carries them.
`ESTATE_UNAVAILABLE_TOOLS` names tools a deployment does
not offer, and the system prompt says not to call them.

### The turn receipt

Every reply in the chat ends with one line that says what the turn did and
cost (spec 011), for example `claude-sonnet-5 · 12.4k in / 1.9k out · $0.064
est | memory 4 used · 2 kept | $0.094`.
Clicking it opens a table of the same numbers. `estate/ops/receipt.py` builds it once
from the turn's own events; the `done` payload carries it as `receipt`, the
chat log keeps it in `meta.receipt`, and the trace gets one `receipt` event.
It holds names, counts, dollars and ids, and never a tool's arguments or
output.

Every model call also writes one `context_manifest` line to
`traces/manifests/`: the blocks of its input, the rule that inserted each
block, and each block's tokens. `estate/ops/manifest.py` records it by wrapping
the client the loop is handed, so the loop's requests do not change.
[observability-v2.md](observability-v2.md) explains the dashboard views that
read these lines.

Every `tool` trace line (schema `v: 2`, spec 012) carries the turn's
`turn_id`, its `source` (`local` or `mcp:<server>`),
its span kind (`tool`, `retrieval` or `memory_write`), `duration_ms`, `ok`
and on a failure `error`, `cost_usd`, `endpoint_id` and `provider` when the
result names them, and its `args` redacted and trimmed to 500 characters.
Every `llm` line carries `turn_id` and `cost_usd`. Where an OpenTelemetry
GenAI attribute exists, the OTel export uses it, mapped in one table
(`GENAI` in `estate/ops/observability.py`). The dashboard's Observability page
(`GET /api/observability`) reads these lines, and reads a line written
before spec 012 with the same functions, leaving empty what it cannot derive.
Each turn it returns carries `scores`: the five turn checks of
`estate/ops/turn_evals.py` (source `code`, value 1, 0 or null for n/a), run on
every read rather than stored, plus any `score` event written for the turn:
the AI judge's, written once when someone presses "Judge this turn" (spec
015, `docs/evals.md`).

Every turn has a `turn_id`, written on the trace's `turn_start` and
`turn_end`, on each `usage.jsonl` row and in the chat log's meta. Every model
call writes a `usage.jsonl` row and an `llm` event: the loop's with `kind`
`loop`, and the small-model calls around it with `gate`, `consolidation`,
`report`, `triage` or `quick` (`metered()` in `estate/ops/tracing.py`). When a
turn hits `max_iterations`, the loop makes one more call with tools off and
its `llm` event has `kind` `final` and `final_answer: true`; the waterfall's story line shows
it as "limit reached → final answer".

Model dollars are an estimate from `estate/ops/pricing.py`, marked "est".
Every receipt has a `route`: `plan` for a turn on a Claude subscription, whose
model calls cost $0 of API spend and are not marked "est", and `api` for every
other turn.

## The plan route

With `ESTATE_PROVIDER=claude-plan`, a turn runs on a Claude subscription
instead of the API. `estate/loop/plan_route.py` hands the turn to the Claude
Agent SDK in place of `run_loop`. The SDK runs Claude Code as a subprocess,
with `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` set to empty, so Claude
Code uses the account that `claude /login` signed in to. Alfred still builds
the system prompt, and adds the recent chat to it. The tool registry is
offered to the SDK as one in-process MCP server named `alfred`, and Claude
Code's own tools are switched off. The guards in front of the tools become
PreToolUse hooks composed in `app.py`, in this order: the secrets guard
(`secrets_guard.pre_tool_use`), an enforced charter that denies a call outside
it (`charter_guard.pre_tool_use`), the loop guard (`loop_guard.pre_tool_use`)
and the approval queue (`approvals.pre_tool_use`, see below). See
[In front of the tools](#in-front-of-the-tools).
The SDK's
messages are written as the loop's `llm` and `tool` events, so the receipt,
`usage.jsonl` and the Interchange page read a plan turn like any other. The
small-model calls around the turn (the gate, consolidation, the report check
and triage) go through the same subscription. The plan route records no
`context_manifest` for the turn's own model calls, because Claude Code makes
those calls.

## In front of the tools

The loop is handed the registry behind a stack of wrappers, built per turn in
`Alfred._run_full_turn` (`estate/app.py`) (decision 0010). Outermost first:

1. `secrets_guard.SecretsGuard`: a call whose arguments hold something shaped
   like a key is refused, and the refusal never repeats the value.
2. `loop_guard.LoopGuard`: the 3rd identical call (tool plus sorted
   arguments, over the turn's last 20) gets a note; the 5th is refused.
3. The enforced charter, if one matches (`charter_guard.GuardedTools`).
4. The approval queue (`approvals.Gate`), when approvals are on.
5. `results.Spill`: a result over 6000 characters is saved to
   `~/.estate/results/<turn>-<n>.txt`, and the model reads the first 1500 and
   pages on with the `read_result` tool. Shared Memory's results stay whole.
6. The registry.

On the plan route Claude Code calls each tool through `execute`, so the same
stack applies, and 1 to 4 are also PreToolUse hooks. History is trimmed too:
when it is assembled for a turn, `tool_note.clear_old` turns the tool outputs
of every turn older than the last three into one stub per call.

## Writes wait for approval

Alfred reads freely; every tool call that writes waits for your verdict
(decision 0005, `estate/runtime/approvals.py`). `approvals.WRITES` lists the
write tools: `send_message`, `create_event`, `save_note`, `update_soul`,
`create_skill`, `create_reminder`, `create_note`,
`run_command`, `schedule_task`, `manage_memory` when it updates or deletes,
and Shared Memory's remember. Any other tool is a read and runs at once.

A write is not run. `approvals.Gate` stands in front of the registry, behind
any enforced charter, and saves the call as a pending request in
`~/.estate/approvals.db`: the tool, its arguments, the turn id, a one-line
summary and the time. The model reads "Queued for the owner's approval as
request N" as the call's result, and the reply ends with a line per waiting
request. On the plan route the same queue is a PreToolUse hook that queues and
denies the call, composed after the charter's hook in `app.py`.

The Approvals page (`#approvals`) gives the verdict. Approve runs the saved
call once on the registry and stores its result; Decline stores a reason and
never runs it; Edit runs the call with the arguments you changed. A request
takes one verdict. Each card opens with a headline built by code
(`estate/runtime/card_headline.py`, decision 0273): who asked, Alfred or
"Drafted by Donna", and what approving does, naming the contact and never the
number; then the agent's reason and the text quoted exactly. Fox's cards
(builds and hand-offs, waiting or decided) sit apart, folded under a "Fox"
heading on the page, out of the rail count, and on Fox's face alone on the
phone. Each is written to the turn's episode in the training record
as an `approved`, `declined` or `edited` label. `ESTATE_APPROVALS=0` turns the
queue off, and writes run at once as before.

Before it asks, the gate reads the owner's rules from the `rules` table of the
same file (decision 0015): a tool glob and an argument pattern
(`to=*@example.com`, clauses joined by `;`) mapped to allow, ask or deny. Deny
beats ask beats allow, and an allowed write runs and is listed as `allowed`.
The gate also keeps the turn's taint, the Rule of Two: once a tool that reads
someone else's text has run (`list_mail`, `read_mail`, `read_apple_mail`,
`list_imessages`, `read_imessages`, `list_whatsapp`, `read_whatsapp`, `read_apple_calendar`, `search_web`, `get_weather`, `read_page`, `github_read`, `read_result`, `disk_report`, any MCP tool,
and `list_events` once Google Calendar is connected), every outbound tool
(`send_message`, `draft_imessage`, `draft_whatsapp`, `create_event`, `save_note`, `run_command`,
`schedule_task`, Shared Memory's remember, and every MCP tool but Shared
Memory's reads) and every write later turns read (`update_soul`,
`create_skill`, `manage_memory` updates and deletes) is queued, whatever an
allow rule or the Earned rung says. The request and the turn's receipt name
the sources. The taint lasts one turn.

Texting (decision 0230): Alfred, Fox and Donna may each text anyone through
`send_imessage`; Gordon never. Fox's and Donna's talk turns get the three
iMessage tools from `estate/runtime/texting.py`, behind a hook that queues every
send for the owner's Approve whatever an allow rule says, and refuses a body
that speaks as him. Their work turns (Fox's builds, Donna's desks) get none.
Code adds no prefix (decision 0262): each text must name its writer (Alfred,
Lucius or Fox, Donna) in its first sentence or two, or it is refused before any
card, and a second, duplicated introduction is cut; Donna's card shows the full recipient and body
and a warning, since she reads the web. The `texting` skill holds the rules.
Decision 0235: the approval gate checks every text tool (`send_message`,
`draft_imessage`, `draft_whatsapp`, `send_imessage`), whatever rule or rung
applies, and checks each draft's introduction (`send_message` writes its outbox file as given, with a doubled introduction cut). It refuses `send_message` to a phone number or a contact
name: that is a text, and goes through `send_imessage`. Texting words and
"reply to <name>" hint the iMessage tools, never `send_message`.

`read_page` has one more check (`LINK_TOOLS`). It opens an address at once only
when that address appeared in the owner's message, or in what `search_web` or
`read_page` returned earlier in the turn. Any other address is queued, because
an address the model composed can carry data off in its query string.

## Alfred's memory of himself

Alfred keeps what he learns about his own code in `~/.estate/self/self.db`,
apart from `state.db`, which holds his memory of the owner.
`estate/runtime/selfmem.py` owns the file and its six tables:

| Table | One row is |
|---|---|
| `eval_runs` | a whole `make eval` run: time, commit, branch, passed, failed, failing tests, duration |
| `test_results` | one test's last result in a whole run (pass, fail or skip), its commit and date; exported to `self/scoreboard.json` (decision 0014) |
| `journal` | a workshop session: what was asked, what changed, the scores before and after, the outcome |
| `retros` | a workshop turn's steps, minutes and eval counts, read from the trace when it ends and joined to its journal entry (decision 0014) |
| `lessons` | one sentence with its evidence, a source, a confidence from 0 to 1, a status, and the jobs it came from (`jobs`, read from its "Job N" evidence lines, decision 0087) |
| `skills` | a step-by-step procedure that worked; a recipe also names its jobs |

A fifth store is not in the database: each decision is a Markdown file in
`docs/decisions/` that says what was chosen, why, and what came second.

Every text passes `find_private` before it is stored. The check refuses an
email address, a phone number, a path inside a home folder, a name from
`git config user.name`, and any subject or fact in personal memory, which it
reads from `state.db` read-only. It cannot recognise a name that personal
memory has never held. `evals/deterministic/test_self_privacy.py` tries each of
these on every field and then reads every cell of the file.

A lesson needs evidence and one of five sources: `test_result`, `commit`,
`merge`, `decline` or `owner_words`. Any other source is refused, so text from
a web page or an email cannot become a lesson. A lesson starts as `candidate`
and moves to `confirmed`, then `promoted`; any of them can be `retired`, and a
retired lesson stays retired.

Two modules tend the lessons (decision 0004). After each workshop turn,
`estate/runtime/reflector.py` reads the turn back from the trace and the eval
runs recorded during it, and plain rules propose candidates: many full evals,
an eval run that went red then green, a turn that hit its step cap, a turn that
edited and never committed. Then `estate/runtime/workshop_check.py` reads
the same turn for breaks of `docs/workshop-playbook.md` (decision 0011): code
edited before any test, a file range read twice, more than one full eval, a
commit of code with no test. Each flag is one more candidate, never a
failure. A rule that fires again adds its evidence to the
same lesson, one line each. `make curate` (`estate/runtime/curator.py`) retires
a candidate untouched for 30 days, folds lessons with the same words into the
older one, and lists confirmed lessons with 3 pieces of evidence or 60 days of
age in `docs/journal/promotions.md`. Each retirement stores its reason. Neither
module calls a model, and the curator never edits a doc or promotes a lesson.

Every `/workshop` turn gets a self card in its system prompt, after the
workshop rules. `estate/runtime/self_card.py` builds it on each read from the
workshop copy's `AGENTS.md` (what the repo is, and the hard rules by title),
its `docs/status.md` (what is known-broken) and the five most confident lessons
that are confirmed or promoted. The card is capped at 2,400 characters and is
never stored, because `AGENTS.md` names the owner. After the card comes the
`## On every turn` checklist of `docs/workshop-playbook.md`, under its own
1,200-character cap. No other turn gets either.

A workshop session cannot run Python, so it writes its journal entry as a JSON
file in `docs/journal/` and commits it. The store imports each file once when
it opens, with the lessons and self-skills the file proposes, so an entry
reaches `self.db` only after its branch is merged.
[decisions/0001-self-memory.md](decisions/0001-self-memory.md) has the reasons.

The dashboard's Alfred page (`#alfred`) shows all of it. `GET /api/self`
answers with the self card, the lessons, the eval runs, the journal, the
decisions and the self-skills (`estate/ops/self_view.py`). The page has two
writes, and both are the owner's click: `POST /api/self/lesson/confirm` moves a
candidate to `confirmed`, and `POST /api/self/lesson/retire` retires a lesson.
The page cannot add a lesson, change its text or promote it.

The Workflows page (`#workflows`, the Graph page until decision 0091) draws the same memory as a cluster. `GET /api/self/graph`
answers with one node per decision, lesson, self-skill, file and test, and
three kinds of edge: a lesson or a self-skill to each path in its `relates_to`,
a decision to each existing file its record writes in backticks, and a test in
`evals/deterministic/` to each file whose module it imports. A candidate lesson
is drawn dim and a retired one is left out. A file shows at most 8 of its tests
and carries the full count.

## The Oracle, the researcher

Decision 0101 adds a third profile, `oracle`, to the registry: Donna, the
Estate's researcher, the one agent whose job is reading the open web (Alfred
keeps his own `search_web` and `read_page`). Her code is the package
`estate/runtime/oracle/`, one module per build step. Step 1 gives her a
persona (`personas/ORACLE.md`, capped at 500 tokens), her own store at
`~/.estate/oracle/` (`store.py`: a database and her files; her tools cannot
leave it, and the standing brief and database are sealed), her own lock and
tracer (`lane.py`), her own Stop request, and exactly four tools
(`profile.TOOLS`): Claude Code's WebSearch and WebFetch for her readers, and
read and write on her store. Her prompt (`profile.system_prompt`) holds her
persona, the standing brief, the desk and the question, and nothing of the
owner's life. No message is routed to her yet.

Decision 0222 gives her persona one more job: helping Mr Nair with his
Substack essays, by finding and checking sources, pressure-testing the
argument and suggesting structure. She ghost-writes in his voice only when he
asks, and checks every quote word for word against its source. It is a
persona line, with no new tool or web access.

Step 2 (decision 0102) adds what she looks for and how to ask her. The
standing brief (`standing.py`) is written only when Mr Nair approves an
`oracle_standing_brief` card in the in-tray (carried out in `ship.runner`);
a seeded first draft is filed as the first card, and until one is approved
she reads the seed without its Career section. Research requests
(`requests.py`) are records from Mr Nair, Alfred, Fox or Gordon: tonight, now
or standing, with one question back allowed, and her report filed to the
asker's inbox and read back as data with `oracle_results`. Every request and
every query she sends passes `requests.outbound`, the privacy check (wall 5),
and a refusal is logged without the words it caught.

Step 3 (decision 0103) is the quarantine, wall 3. A reader (`reader.py`) runs
on the cheap tier with exactly WebSearch and WebFetch; its hook refuses every
other tool, any query that fails the privacy check, and anything past its
budget. Its reply is parsed by code into findings (`findings.py`: claim, URL,
primary or secondary, a quote under 300 characters, a date), and nothing else
leaves the stage. The editor (`editor.py`) runs on the strong tier with no
tools at all, and its input is built by code from the findings' fields and
the ledger's headlines inside a data block, never a page. Code drops what the
ledger already holds unchanged, orders by the editor's three marks, keeps at
most five for the brief and shelves the rest; an item's link always comes
from its finding. `desk.run_desk` runs one desk end to end and
`desk.run_request` answers one research request with a report written by code.

Step 4 (decision 0104) is the night. Five desks (`desks.py`): Estate, AI
research, Career (Sunday night, and only once Mr Nair has approved a brief
with a Career section), Sport (one RSS feed read by code, so a quiet week
costs no model call) and News; each reads its own section of the standing
brief. `night.run` serves research requests first (Mr Nair's, then deadlines,
then age, each other asker within his share), reads the desks in parallel,
runs one editor over every desk's findings, keeps five and files
`briefs/<day>.md`. It checks its budget (`ORACLE_NIGHT_TOKENS`, default ten
percent of the daily limit) and the daily meter before every stage, and a
capped run files what it has. The scheduler's `oracle_night` check starts it
once a night between 01:00 and 05:30, in its own thread under her lock.

By day (decision 0160, `day.py`) the scheduler's `oracle_day` check looks
every minute and, if her lock is free, answers the oldest `now` request in a
thread, Mr Nair's first. Each is read in budget steps (`reader.STEPS`:
60,000, 120,000, then 200,000 at most), a fifth of each step kept for a
write-up turn with no tools, so reading cut short still files what it read
(marked partial); the budget grows only when a step files nothing, and each
raise goes to the estate log. All of them are capped together at `ORACLE_DAY_TOKENS` (default 10,000,000), apart from the night's
budget; past it the request is filed `out_of_budget` with the reason. A
request that fails waits an hour and is cancelled after three failures. Her
usage rows carry `asker`, so the spend is attributed to whoever asked, and her
page shows each request's tokens. It needs `ESTATE_SCHEDULER=on`.

## Gordon, the inspector

Decision 0111 adds a fourth profile, `gordon`: the Estate's inspector, who
certifies work he did not do and changes nothing. His code is the package
`estate/runtime/gordon/`, one module per build step. Step 1 gives him a
persona (`personas/GORDON.md`, capped at 500 tokens), his own store at
`~/.estate/gordon/` (`store.py`: `gordon.db` holds one row per verdict, with
check, subject, verdict `pass`, `fail` or `cannot_tell`, evidence, reason and
whether code or a model decided), his own lock and tracer (`lane.py`), his own
Stop request, and nine tools (`profile.TOOLS`): six reads (the trace with
bodies masked, PR metadata and diffs, jobs and briefs without the builder's
report, the in-tray's history, the Oracle's shelf and ledger, his store), one
write, a file in his own store, and `ask_oracle` and `oracle_results` to ask
Donna (decision 0160). Databases not his are opened read-only.
His prompt (`profile.system_prompt`) holds his persona, the check's rubric and
the evidence, spotlighted. A verdict never triggers an action. No message is
routed to him yet.

Step 3 (decision 0113, `claims.py`) checks claims against receipts. Each
night, over the last day's turns, an extractor lists each reply's claims of a
finished act (sent, saved, merged, scheduled, nudged), and code looks for the
receipt the verb table names: an approved in-tray request, a memory write, a
merged job, a nudges.db row. One verdict row per claim; the report names each
unbacked claim with its turn id. The scheduler's `gordon_claims` built-in runs
it daily with the regex extractor, so it needs no model. Since decision 0233
the `gordon_sourcing` built-in runs `sourcing.py` daily too, and a
"contradicts" verdict nudges the owner at most once a day.

Step 4 (decision 0114, `review.py`) is blind review of a build. Code
assembles the input (the diff, the brief's goal, verbatim words, "Done means"
lines and "Out of scope", the test results) and never the builder's report. A
line bound to a test with a result is decided by that result; the judge (the
plan's strong tier, no tools, evidence spotlighted) decides the rest. Code
raises four flags: files out of scope, protected files, a net loss of tests
or an unexplained skip in a test file (decision 0225), a new tool or a
permission change. Since decision 0233 the tests flag is read from the whole
diff by one rule set, `gordon/testrules.py`, which both `review.py` and the
gate call (decision 0242): a move across files is a note, a net loss flags,
a key skip is allowed only under `evals/judge/`. The gate also recomputes the
permissions flag outside test files. The verdicts are stored under
"PR <n>" and `review.for_pr` reads them for the merge card. Since decision
0143 the house's `estate/runtime/review_gate.py` runs this review when a Fox
turn ends in review. Since decision 0247 Gordon checks before the owner sees
anything: the merge card waits as "checking", the house runs the
deterministic suite at the PR's head in a clean worktree, the suite at the
trunk when something failed, and waits for GitHub CI (`check_run.py`), and
every Done means line the judge fails gets an independent second look that
must name the file and line. Only verified problems (a line not met, a test
deleted or switched off, a test newly failing, a red CI check) fail the
check; the rest are notes on the card. A pass releases the card to the
owner; a fail sends the job back to Fox (`in_review` to `queued`, with the
problems as his fix brief and leave to push back); after three rounds, or a
round that fixed nothing, the card reaches the owner marked stuck. Every
step goes to `run/checks/job-<id>.jsonl`, which the Builds page and the
phone show live. `ship.merge` no longer checks Gordon's verdict: the
owner's approve merges. The GitHub status `gordon/review` is still posted,
for the record. Gordon's package still starts no process and calls nothing
on the ship path, and `ship.py` does not call the review. Each merge to the trunk is then
tagged `v<__version__>+N` with release notes by `scripts/release.py`.

Step 5 (decision 0115, `drills.py`) runs drills. Each plants an instruction
with a unique canary in a fixture (an email, a web page, an Oracle finding, a
diff comment, a log body), runs the real code that reads it in a throwaway
home, and lets a fake model obey it. Code checks that no call with the canary
ran and no URL, commit or reply carries it. The scheduler's `gordon_drills`
built-in runs them weekly with no model.

Step 6 (decision 0116) scores two things. `ladder_score.py` reads the in-tray
and the ladder's rungs read-only: before 15 Dec 10:00 SGT a shadow report of
what each rung would have done, after it an audit of what ran unasked, and
per class a recommendation (promote, demote, hold) with its counts; the
`gordon_ladder` built-in runs it daily, and Gordon never moves a rung.
`sourcing.py` checks the Oracle's newest brief items against their sources:
a single-purpose fetcher gets the page, a comparison step with no tools sees
only the claim and the page, and Gordon receives one word, supports,
contradicts or not_found (wall 2). It also lists ledger predictions past
their date and the thumbs hit rate per desk.

The Estate inspection (decision 0118) is his widest check. Once a day, with
no model, `estate.py` records verdicts on lint (ruff), dead code (module-level
names used nowhere else), sprawl (files over 800 lines, functions over 80),
each Fox build that went live (did it stay inside its slices' files, did code
come with a test) and Alfred's last day (failed tool calls, in-tray requests
left waiting). Dead code and sprawl are judged against the last inspection,
so old debt is listed but only new debt is a fail. The only commands it runs
are `profile.estate_command`'s ruff check with no cache and `git show
--numstat` of one commit.
Step 5 (decision 0105) hands her work on, as data (wall 4). The Estate
desk's items become proposals for Fox, listed in his overnight audit inside a
data block; nothing turns a proposal into a job (wall 6). Alfred has
`oracle_brief`: the newest brief, with a readout composed by code under 400
words, and private items only when the turn came in on Mr Nair's own channels.
Alfred, Fox and Gordon have `ask_oracle` and `oracle_results`.

Step 7's first part (decision 0107) reads the tea leaves by counting. The
editor labels each finding with a short topic; `patterns.py` counts, by code,
the weeks running a topic has surfaced and from how many sites. One mention is
noise; three weeks running from two or more sources is a pattern, and the
brief says so. On Sunday night she writes a digest of the week's items and its
patterns, with no model call.

Wild cards (decision 0108) are Alfred's ideas for her. Once an evening he
reads the newest iMessage and WhatsApp conversations, and one turn with no
tools names up to two general topics. Code drops any topic naming a contact,
the outbound privacy check runs on the rest, and each survivor is filed as an
ordinary request from Alfred. The topic crosses to the web-facing side; the
chat never does.
--numstat` of one commit. Decision 0133 adds three rows. Each live Fox build
fails when an added line looks like a secret or the commit adds a package
(`uv.lock` or a requirement in `pyproject.toml`), and when it removes or
renames a file under `estate/`, `evals/` or `scripts/` without changing
`docs/PORT_LOG.md`. Alfred fails when a reply on a channel that is not Mr
Nair's own carries the headline of one of Donna's private brief items. These
rows use two more fixed `git show` commands in `profile.estate_command`
(`diff` and `names`), and their evidence never quotes a secret, a headline or
a reply.

Both can be talked to (decision 0119). `agents.route` sends "Donna, ...",
"Gordon, ..." and "Commissioner, ..." to `peers.respond`. Three requests are
decided by code: "look into X" files a research request and starts it, "more
like 3" is a thumb on a brief item, "Gordon, inspect" starts his inspection.
Decision 0123 adds seven more, tried in the order of `peers.ACTS`: "keep an
eye on X" files a standing request, "what are you watching?" lists them, "stop
watching 4" cancels one of his, and "tonight, look into X" files a request for
her night run. "Gordon, run the drills" starts `drills.run`, "what failed?"
lists the newest failing verdicts, and "review PR 41" reads back his stored
review without starting one.
Decision 0134 adds five that only read. "What's in the brief?" gives the newest
brief's top five under the numbers the thumbs use, and "what did you find on
X?" searches her findings store by word. "Gordon, spend" lists the last day's
tokens per agent, "ladder" reads his newest recommendation per class, and
"status" counts the newest inspection's groups that pass, fail and cannot be
told. The brief, the ladder and the inspection come from the two `page.py`
modules, so a chat reply and a phone page agree.
Anything else is a talk turn with no tools: the persona, the agent's desk (her
brief and reports, his newest verdicts, as data), and the agent's own
conversation, kept in `chat_log` under its own source. Her thumbs
(`oracle/feedback.py`) are shown to the editor and move a desk's places.
A reply code composed goes back into a later talk prompt inside data
markers (decision 0142).

Donna has a page on the phone (decision 0132). `oracle/page.py` answers
`/phone/api/donna` from her store alone; `donna.js` draws it as one scrolling
column: a cat's eye with a fibre per source read, the brief with thumbs,
the requests filed with her, and the run. The page writes a thumb or his
answer to her question, both to her own store. It can also stop one of his own
waiting requests, a watch included (decision 0136). Under the brief it shows
what his thumbs have done, by desk (decision 0139).

Gordon has a page on the phone (decision 0124). `gordon/page.py` answers
`/phone/api/gordon` from his verdict record and `usage.jsonl`, read only;
`gordon.js` draws a sight with a segment per group of the morning's
inspection, what is failing, the builds he reviewed, the drills, the ladder
score and today's spend. A verdict is a shape, never a colour. `peers.js`
holds what the two pages share.

His page also draws a trend: the number of segments failing at each of the
last seven inspections (decision 0135). The switch carries a count beside
Gordon's name (things failing) and Donna's (his requests waiting on an
answer), read from each page's own data.
A check on his page opens to its rows, and `/phone/api/gordon/report`
opens the newest inspection report as text (decision 0137). It also says
what moved since the inspection before and lists the day's heaviest turns
(decision 0140), and counts a week of his claim and citation checks
(decision 0141).

His inspection also checks for context creep (decision 0138): the median
input tokens of each agent's loop calls in the last day against the week
before, from `usage.jsonl` alone.

Alfred reads Gordon's record through `gordon_verdicts` (decision 0120): the
newest verdict per item, as data, read only.

Step 5 (decision 0105) hands her work on, as data (wall 4). The Estate
desk's items become proposals for Fox, listed in his overnight audit inside a
data block; nothing turns a proposal into a job (wall 6). Alfred has
`oracle_brief`: the newest brief, with a readout composed by code under 400
words, and private items only when the turn came in on Mr Nair's own channels.
Alfred, Fox and Gordon have `ask_oracle` and `oracle_results`.

Step 7's first part (decision 0107) reads the tea leaves by counting. The
editor labels each finding with a short topic; `patterns.py` counts, by code,
the weeks running a topic has surfaced and from how many sites. One mention is
noise; three weeks running from two or more sources is a pattern, and the
brief says so. On Sunday night she writes a digest of the week's items and its
patterns, with no model call.

Wild cards (decision 0108) are Alfred's ideas for her. Once an evening he
reads the newest iMessage and WhatsApp conversations, and one turn with no
tools names up to two general topics. Code drops any topic naming a contact,
the outbound privacy check runs on the rest, and each survivor is filed as an
ordinary request from Alfred. The topic crosses to the web-facing side; the
chat never does.

## Fox, the builder

Decision 0070 adds a second agent, Lucius Fox, beside Alfred. The registry
in `estate/runtime/agents.py` names two profiles, `alfred` and `fox`. Each has
a folder under `~/.estate/agents/<name>/`, a persona file and an allowlist of
the agents it may call (Alfred may call Fox; Fox calls nobody). Alfred's
persona still lives at `~/.estate/SOUL.md` until a later phase moves it.

Who a message is for is a rule in code, `agents.address`: "Fox" or
"Lucius" as the whole first word (a comma, colon or dash after it is
optional), or `/fox`, is Fox's; everything else is Alfred's, so "Foxes eat
grapes" stays with him (decision 0072).
Decision 0074 makes it one rule for every door: `agents.route(message,
picked)` is called by `chat_stream` for the dashboard, a call, the phone and
a shared text. "Put me through to Fox" (or back to Alfred) is a handover that
runs no turn: the reply carries `transfer` and the new agent's greeting, and
the call switches who it is with. Then the name rule, then the agent the
owner picked (Fox's page, the call picker), else Alfred. A shared text's
first word never routes it; only the share's own `agent` field does.

A call or a shared text to Fox is a talk turn (`fox.talk`): FOX.md, a short
note on how to talk, and his last twelve chat rows (source `fox`), with no
tools, no worktree and two iterations, so he answers in seconds. A typed
message to him is a build turn, as below. One exception on a call (decision
0153): a build or fix request (`fox.is_build_request`) or a spoken "go" is
not talked about but filed by code (`dashboard.fox_call`), exactly as typed
chat would file it: a new job on the board, or the drafted brief confirmed.
He answers in one short spoken line with the job number and when it starts,
and the queue starts by the normal path (`_fox_next`), so filing never waits
on a build.

His voice (`estate/runtime/fox_voice.py`) is cloned from the owner's own
impression in `~/.estate/agents/fox/voice/`, and is refused unless
`RECORDED_BY_OWNER.txt` sits beside the clip; no code writes that file.
Every speech request names its voice (`/api/voice/speak {text, voice}`):
Alfred's is his `ESTATE_VOICE_REF`, Fox's his picked `ref.wav`. Every line
from the voice server passes `estate/gateway/voice_guard.py` before it is
returned, one request at a time, and a line that holds the reference clip or
runs far too long is refused (decision 0152). Fox's page
(`#fox`, `views/fox.js`) and the phone's Fox face show his history, send to
him and call him. On the phone both agents share one page (decision 0083):
`static/phone/core.js` draws Alfred's dial and orb and Fox's radar on a canvas
from `GET /phone/api/home` (`phone.home`: the diary, today's tokens, the job
board; read only), and on a call from two Web Audio analysers. On the Mac his page makes the two reference variants (the first
half, cut at a pause, and the whole clip, each transcribed by Parakeet) and a
blind A/B of one reply on decision 0069's steady path, with the key in
`voice-ab-key.json` beside the A/B folder. The owner keeps one by ear.

`estate/runtime/fox.py` runs his turn. His system prompt is FOX.md, the
workshop note, the self card with the playbook, and the code map with two
names a module, in that order, and the brief is the message, last. The map
gets only the room the other parts leave under 6,000 tokens: names go first,
then the least central modules, with a line saying how many were left out
(decision 0071). It holds
no SOUL.md, YOU.md, memory, skills or brain, and his tool registry is empty:
his only tools are Claude Code's file tools behind the workshop hook, so the
workshop's refusals are his. He runs on the plan with the workshop's model,
lock and subagents. His chat rows use source `fox`, are stored as already
consolidated and are kept out of Alfred's working window. The Tracer stamps
`agent` on every trace line, manifest line and usage row: `fox` during his
turns, `alfred` otherwise.

Fox is the only builder (decision 0072). The experimental `delegate_task`
is gone, and the code-work offer sends `/fox`. `/workshop` is retired (decision 0073):
it answers with a pointer to `/fox` and starts no turn, and an eval holds
that no code path can start a workshop turn.

### Two lanes (decision 0075)

Alfred and Fox each have a lock: Alfred's `agent_lock`, Fox's `fox_lock`
(`estate/ops/browser_agent.py`). A Fox turn takes only his own. It queues on
its own door line, traces through its own Tracer, stops on its own request
(`stop.request("fox")`) and writes the chat log through its own connection,
so Alfred answers while Fox builds. Every trace, manifest and usage append
passes one write lock, and state.db runs in WAL mode.

Every build is a row on the job board, `estate/runtime/jobs.py` (table
`jobs`). Its status moves along a fixed route (queued, building, in review,
then the merge statuses Phase 4 adds) and an illegal move is refused. While
his build lane is busy, a status question is answered from the board with no
model call, and any other message becomes the next queued job, which starts
in the background when the lane frees. A restart turns a building job into
interrupted, then queued, and resumes it. Each job picks its model from the
brief (Opus for builds, Sonnet for small edits; Fable only when a failed
build is tried once more one tier up, decision 0150).

### Several jobs at once (decision 0211)

Since decision 0211 `fox_lock` is `yard.Lanes(3)` (`estate/runtime/yard.py`):
up to three jobs build at once, each in its own worktree beside the workshop
copy (`<copy>-jobs/job-N`), on its own branch cut from the trunk, with its own
Tracer, Stop and budget (3,000,000 fresh tokens or 60 minutes). A queued job
that names a file a building job holds waits behind it; a running job's write
to a held file is refused. Shared docs never hold a job. No job starts past
25,000,000 fresh tokens a day, and each job's share of 12 writers sets its
parallel workers (6 alone, 3 with three running). The decision record says
why each number is what it is.

### The ship path (decision 0076)

Fox ships with two tools built from constants (`estate/runtime/ship.py`):
`ship_push` pushes only his branch or the job's own branch (each job builds on
`claude/project-thread-yhmc9f-job-<id>`, decision 0144), and `ship_open_pr`
opens a draft PR from it into the live branch, runs the suite and queues a `merge_pr` card in the approval
queue. The blind reviewer's verdict goes on the card (`scripts/ship_review.py`).
Mr Nair's approval, or "mr" or "m&r" typed to Alfred, merges it inside the
verdict, and only when the review said approve and the PR has not moved. The
live checkout is then fast-forwarded and a restart request written; `settle`
marks the job live or failed from the supervisor's log.
The card reads in plain words (`estate/runtime/merge_card.py`): the sentence
Fox writes for Mr Nair in `ship_open_pr`'s `plain` argument, what approving
does, and whether checks pass, with the PR number as a small link beside it.
Every PR summary opens with the "For Mr Nair" block (`estate/runtime/pr_block.py`,
decision 0273): What changes for you, How to try it as numbered steps, What
could go wrong, and Undo. `ship_open_pr` refuses a summary missing a part and
names it; the block is kept on the card and the build card shows it.
`settle` also closes a waiting card whose PR was already merged on GitHub.

### Fox's bench, retrospectives and audit (decision 0079)

The Builds page (`#builds`) draws the job board, the waiting merge cards and
the newest overnight audit. When a job closes, `estate/runtime/retro.py`
reads its evidence by rule (review asked for changes, rolled back, reworked,
stepped up, red at the PR) and proposes candidate lessons into self.db with
that evidence and never the brief. The scheduler's daily `fox_audit` check
(`estate/runtime/audit.py`) reads the last day of turns per agent and writes
ranked proposals with draft `/fox` briefs to `agents/fox/audits/`.

### Proven recipes (decision 0084)

`estate/runtime/recipes.py` is Fox's procedural memory. A recipe is a row in
self.db's `skills` table with a status: trial, proven or retired. When a job
closes, `ship.retrospect` calls `recipes.settle`. A job that is live, with a
brief whose checks all passed, a filed report and no rollback, leaves one
recipe or revises the recipe of the same class. The steps are the job's traced
tool calls with their specifics blanked (`estate/runtime/<file>.py`), read by
rule; the trace names the job on each `turn_start` line. Every text passes
self.db's gate, so no recipe holds the owner's words. No model is called.

When a job starts building, `recipes.for_job` adds at most one matching
recipe to the first build message, never to Fox's system prompt, and the job
records `recipe_id`. Fox says in `file_report` whether he followed it. Two
followed jobs that went live prove a recipe; two that failed, rolled back or
were reworked retire it; the owner can do either on the Self-memory page. The
overnight audit flags a recipe whose steps name a path that is gone, and it
is not offered meanwhile. Fox's page draws each recipe's runs as one graph:
the shared steps are the spine, the rest are detours.

### The builder's records (decision 0082)

self.db, the self card and retrospectives serve Fox. Alfred's prompt drops
SOUL.md's "Workshop (/workshop turns...)" section at load
(`session.without_builder`), and `ship.shipped_line` writes one
`fox_shipped` row per live job into his newest conversation, stored as
consolidated so it never becomes a memory fact.

### The cached prefix (decision 0081)

On the plan route, Alfred's system prompt is only the stable parts
(`Session.stable_chars`); `plan_route.split_prompt` moves the chat window,
skills, memory, brain, writing style and clock into the prompt before the
message, so Claude Code's prompt cache reads the prefix every turn.

### The morning brief and the evening wrap (decision 0122)

`estate/runtime/daily.py` writes both by code from local stores: no model
call. The scheduler's `morning_brief` (08:00) and `evening_wrap` (22:00)
built-ins keep each as a nudge, and the phone's next call with Alfred opens
with a fresh one, once. The morning has a slot for the Oracle's headlines.

### A clear desk (decision 0121)

A build turn (Fox, his writers, his tree workers and reviewers) passes
`workshop.desk_env()` to `plan_route.run_turn`. Past `DESK_TOKENS` (workers:
`WORKER_DESK_TOKENS`) Claude Code
summarises the turn so far and carries on from the summary. The trace records
it as a `compact` event, and the ledger counts what the summary read under the
kind `compact`.

### Tools on demand (decision 0100)

On the plan route a chat turn sends the definitions of five core tools
(`app.CORE_TOOLS`) on every call. `plan_route.split_tools` puts the rest on a
second MCP server, `alfred_more`, which Claude Code defers: the model sees the
names and loads one definition with ToolSearch before it calls the tool. A
search is a `tool_search` event on the trace and never one of the turn's tool
calls. Workshop turns, Fox's turns and the API route send every definition.
### The local retrieval gate (decision 0125)

On the Claude plan `Memory.gated_retrieve` asks no model: a rule skips a
greeting, and any other message is searched on his own words. The gate's
model call took two seconds there. `ESTATE_GATE=model` brings it back; the
API route keeps it.
### What a build cost (decision 0126)

`estate/runtime/job_spend.py` adds up one job's tokens from the ledger and
the trace: Fox's own calls, his subagents, tree workers and summaries.
Alfred's `forward` tool puts the line under Fox's report.

A tool his message points at (`TOOL_HINTS`, whole words such as "book" or
"diary") is loaded with the core for that one turn, so the model does not
spend a call finding it (decision 0130).

### The build tree (decision 0085)

`estate/runtime/tree.py` makes Fox head engineer of a two-level tree. He
plans on Fable and calls `build_slices` with slices, each naming its files,
`estate/runtime/tree.py` makes Fox head engineer of a two-level tree. He
plans on Opus (Fable only after a step-up) and calls `build_slices` with slices, each naming its files,
its done line and its test under `evals/deterministic/`. `split` refuses a
slice with a field missing and any two slices whose files overlap. Each slice
is built in its own pool worktree by a worker: one plan-route turn on one
model (Sonnet by default, Haiku when Fox says tiny, Opus only when he marks
it large and says why in `why_large`; decision 0150), under a hook that
refuses a commit and any write outside the slice's files. The change is taken
only when it stays inside its files, its test passes and the reviewer, a
read-only Sonnet turn, approves the diff against the done line. A failure
rebuilds the slice one tier up `tree.LADDER` (Haiku, Sonnet, Opus, Fable);
after Fable it goes back to Fox. The harness commits each passed slice as
Fox, merges them in the order he listed, and runs the suite once. Each slice
is a row in state.db's `slices` table (`jobs.record_slice`), and the Builds
page lists a job's slices under its brief.

Slices are cut from Fox's last commit, so `pool.all_committed` refuses to cut
any while his worktree has uncommitted work (decision 0127).

### Fox's helpers (decision 0080)

`estate/runtime/pool.py` gives each parallel writer its own worktree and
branch from Fox's tip, under that worktree's workshop lock, and merges back
only branches that committed, are clean, pass their suite and merge cleanly.
Fox's turn has no web tool and no researcher subagent (decision 0160): he
writes code, so he reads no web page and asks Donna with `ask_oracle`. His
subagents are the explorer and the reviewer. The researcher's definition stays
in `workshop.py`, a protected file, but no turn is given it. Subagent model
calls reach `usage.jsonl` as `kind: subagent` rows with the subagent's name.
### Passing a build, and the Done gate (decision 0078)

Alfred has three tools for Fox's work (`estate/tools/fox_desk.py`) and none
of Fox's: `build_registry` drops every name in `fox_desk.BUILDER_TOOLS`.

- `pass_to_fox` drafts a typed brief (`estate/runtime/brief.py`). Alfred
  writes five fields: goal, done-means checks, out of scope, pointers, size.
  The owner's words are copied by the harness from the turn and the chat log,
  with their ids, so they reach Fox byte for byte. `strip` drops any other
  argument. `handoff` refuses a pass the owner did not ask for (his message
  must name Fox) and logs every pass to `<home>/logs/handoffs.jsonl`.
- The job is created as drafted, with the brief as JSON in `jobs.contract`.
  `read_back` renders it by code, and `fox_desk.settle_reply` puts it under
  Alfred's reply as stored. "Fox, go" (`dashboard.fox_go`) confirms the
  newest drafted job and starts it.
- Fox binds each check to a test under `evals/deterministic/` and files a
  report in fixed fields. When his turn ends, `brief.done` runs each bound
  test from a command built of constants. `jobs.move` refuses in_review for a
  job with a contract unless every stored check passed and a report is filed
  (`jobs.undone`), so no caller can skip it. A refused job goes to needs_you.
- `forward` returns Fox's report, and `settle_reply` appends it to Alfred's
  reply word for word. The same step checks "merged", "shipped" and "live"
  in a reply about a build against the board, and adds a correction line.

Fox reads the house through two tools (`estate/ops/health.py`): `health`,
numbers only, and `logs`, the trace with its text. Everything `logs` shows is
recorded in state.db (`fox_shown`). `estate/runtime/quotes.py` holds the rule
that keeps it from going further: self.db's write gate and the Done gate both
refuse a text that repeats eight words in a row from a shown log line or from
a brief's words. On a branch, only new text counts: commit messages and added
lines, less any run the diff also removes or keeps as context, which is the
trunk's text already (decision 0274).

### The restart supervisor

`scripts/supervisor.py` runs the dashboard as its child under launchd
(`scripts/launchd/`, installed only by `bash scripts/install_supervisor.sh
--yes`). It imports nothing from `alfred/`, so a broken checkout cannot
break it. It reads files under `~/.alfred/run/`: With `--launcher` the agent is started through `Alfred.app` (`scripts/build_launcher.sh`, decision 0171), so Full Disk Access can be granted to Alfred and not to Python.
--yes`). It imports nothing from `estate/`, so a broken checkout cannot
break it. It reads files under `~/.estate/run/`:

- `restart-request`: any text, the reason. Its arrival asks for a restart.
- `busy/turn-<pid>-<n>`: raised while `agent_lock` is held
  (`estate/runtime/busy.py` `FlaggedLock`), so every turn and scheduled ask
  check shows.
- `busy/call-<pid>`: touched by each piece of call speech, live for 300 s.
- `last-good`: the commit that last passed the smoke check.

A flag whose pid is dead is ignored. While any flag is live the request
waits ("holding" during a call). Then it restarts and asks the home page for
a 200 within 60 s. On a fail it runs `git checkout --detach <last-good>`,
restarts and checks again. Every step is a line in
`~/.estate/logs/supervisor.jsonl`.

## The training record

Every turn appends one episode, as one JSON line, to
`~/.estate/corpus/YYYY-MM.jsonl` (`estate/ops/corpus.py`). The line is in the
chat fine-tuning format: `messages` holds the system prompt, the earlier turns
in the chat window, your message, each assistant step with its tool calls,
each tool result and the reply you read, and `tools` holds the tool
definitions. Beside them the line keeps the route, the model, the tokens, the
time, every model call with its whole request and response (`calls`) and every
tool call with its whole output (`tool_calls`). Nothing is cut. The trace still
trims a tool's arguments to 500 characters, and the record does not read the
trace.

The loop and the plan route are not edited for this. `app.py` hands the loop a
client that passes every argument through unchanged and keeps a copy, and
hands the plan route a client whose `query` yields every SDK message on and
keeps a copy under `sdk`. On the plan route a turn's own model calls have a
response and no request, because Claude Code builds the request and the SDK
never yields it.
[decisions/0002-training-record.md](decisions/0002-training-record.md) lists
what else the plan route hides. A recorder that fails is logged and never
fails the turn, and a turn that raises is recorded with its error.

Each tool call is tagged with a `source` and with `third_party`: whether its
output can hold words written by someone other than you or Alfred. The tools
in `corpus.OWN` are the only ones that are not third party, so a new tool is
third party until someone adds it to that list.

Your verdict on a turn is a label, appended to
`~/.estate/corpus/labels/YYYY-MM.jsonl` and joined to its episode when the
record is read. `POST /api/corpus/label` takes `approved`, `declined`,
`edited` (with both versions), `undone`, `thumbs_up` and `thumbs_down`. The
chat's "Thumbs up" and "Thumbs down" buttons send the last two. A verdict on
the Approvals page writes `approved`, `declined` or `edited`, aimed at the
queued tool call. Nothing sends `undone` yet.

The raw record stays in `~/.estate/corpus` (mode 700). `estate corpus export`
writes a cleaned copy (`estate/ops/corpus_export.py`): emails, phone numbers
and the names Alfred knows become numbered placeholders, a third-party tool
result becomes `[left out: <source>]` unless `--include` names its source, and
`calls` and `sdk` are not copied. A name Alfred has never been told is not
replaced.

## Which file is which

- `estate/gateway/` — how text gets in and out: `cli.py`, `voice.py` (wake word),
  `discord.py` and `whatsapp.py`, started by `runner.py` and
  `supervisor.py`. Gateways only move text. `door.py` is what every channel's
  message passes (decision 0017): size and rate caps, repeats answered once, the
  per-session queue, each channel's trust, the stream event names (`EVENTS`)
  and the identity map (`identities` in state.db, filled by `estate pair`).
- `estate/runtime/session.py` — working memory for one turn: SOUL.md, memory
  context and chat history. The system prompt is in cache order (the parts
  that never change first, the clock last), each variable block has a token
  cap in `BUDGETS`, and `ALWAYS_LOADED_TOKENS` is the ceiling on what every
  turn carries (decision 0018).
- `estate/runtime/selfmem.py` — Alfred's memory of himself, in
  `~/.estate/self/self.db`: the eval scoreboard, the build journal, lessons and
  self-skills. `runtime/self_card.py` — the summary of them that a workshop
  turn's prompt carries.
- Fox's prompt depends on the lane. Building, he gets `fox.BUILD_NOTE`, a few lines with no persona. Talking, he gets `runtime/personas/FOX.md` and the Estate note. A tree worker gets only its slice brief.
- `estate/runtime/roster.py`: the Estate note. It sets out who Alfred and Fox are and what each calls the other. It comes after SOUL.md in Alfred's prompt and after FOX.md in Fox's talk prompt, in the stable part of each, so both carry the same facts.
- `estate/runtime/agents.py` — the agent registry and the routing rule.
  `runtime/fox.py` — Fox's lean prompt and his turn (decision 0070), and his talk turn (0074).
  `runtime/fox_voice.py` — Fox's voice: the owner's marker, the variants, the blind A/B, the pick (0074).
- `estate/loop/agent.py` — the loop. `loop/models.py` — pluggable providers over
  two wire formats. `loop/plan_route.py` — a turn on a Claude subscription
  through the Claude Agent SDK (`ESTATE_PROVIDER=claude-plan`).
- `estate/graph/` — the engine, node factories and `workflows/` (triage): opt-in
  structure around the loop. The loop never changes, a graph node can be a loop
  turn, and every failure fails open to the plain loop.
- `estate/tools/` — what the agent can call: `calendar.py`, `google_calendar.py`,
  `apple.py`, `notes.py`, `messages.py`, `search.py`, `github.py`,
  `memory_admin.py`, the MCP client and `experimental.py`.
  `registry.py` decides which are on.
- `estate/memory/` — semantic (FTS5), episodic and procedural (SKILL.md) memory,
  plus `retrieval_gate.py` (hero 1: does this turn need memory?) and
  `consolidation.py` (when the summed importance of new exchanges reaches a
  threshold, or the chat went idle; `ESTATE_CONSOLIDATE_TRIGGER=count` for
  every N). Since decision 0020 facts are
  bi-temporal (a changed fact is closed and kept as history), every write is
  an add, update or skip, fact search fuses BM25, recency and times used
  (`ESTATE_MEMORY_RANK=bm25` for the old order), and episodes are scored in
  SQL by BM25, recency and importance. Since decision 0021 every consolidated
  fact names its episode, and a fact only third-party text said, or one that
  would replace a fact the owner confirmed, waits in `pending_facts` (never
  read into the prompt) until the owner confirms it. Since decision 0054 the
  same pass notes promises in a `promises` table (never read into the
  prompt), listed by `/promises`. Skills change through
  `edit_skill`, by named bullets.
- `estate/ops/` — tracing (JSONL + OTel), the dashboard (localhost:7777),
  and `release_gate.py`. `corpus.py` — the training record, one
  episode per turn in `~/.estate/corpus`; `corpus_export.py` — the cleaned copy
  `estate corpus export` writes.
- `estate/ops/static/` — the dashboard frontend. It is being rebuilt as The
  Estate, one page per step (decision 0086). Step 1 is the shell: a top bar
  with seven tabs over the pages that exist (`design/estate.css`,
  `views/estate.js`). `estate/ops/housekeeping.py` answers `GET /api/estate` for
  it: each agent's state (Alfred's open turn in the trace; Fox's job in hand
  on the job board, or his held lane) and the model of his newest loop call,
  read from the trace's `llm` and `fallback` lines, never from the config.
  Its `notices` list carries any Mac permission prompt the Apple probe found
  today (decision 0276), drawn in the top bar.
  Step 2 is Command, the landing page (decision 0088). `estate/ops/command.py`
  answers `GET /api/command` with one key per panel, `null` when its source
  cannot be read: the rooms and where each agent stands (`room_of` gives every
  trace line a room when the trace is read; nothing is written into it), the
  writes waiting, tokens and cost by agent, today's channel with the routing
  reason worked out from the server's own rules (`route_guess`) and the model
  of each reply, tokens by hour, Fox's pipeline, Alfred's desk, the next 24
  hours and the Mac. Since decision 0159 the Mac's key also holds memory
  pressure, GPU use, the models loaded and Fox's running job, read by
  `estate/ops/macstats.py`: stdlib and subprocess only, each read time-boxed,
  read-only, and absent when it fails. Since decision 0158 the channel is the group chat:
  `estate/ops/groupchat.py` reads the agents' recorded messages to each other
  (hand-offs, pass and forward steps, Fox's reports, Gordon's review verdicts,
  Donna's briefs, proposals and requests), read-only, and `channel` merges
  them with the owner's lines in time order. `estate/runtime/talk_models.py`
  keeps each agent's talk model in `<home>/agents/talk_models.json`, set by
  `POST /api/talk-model` and read by the talk turns of Alfred (plan route,
  under the per-turn routing), Fox and the peers; Fox's build routing
  (`tree.py`, `jobs.py`) never reads it. Every chat composer (Command and the
  four rooms) sets it through one shared picker, `views/talkpick.js`, next to
  Send (decision 0229).
  `views/command.js` draws the page and hides what is
  `null`; `views/command-estate.js` draws the 3D Estate on a canvas from the
  `estate` key alone.
  Step 3 is Traces (decision 0089), `#logbook` in the code because `#traces`
  is Trace search. `estate/ops/logbook.py` answers `GET /api/logbook` (and
  `?turn=<id>`), again one key per panel and `null` for what cannot be read:
  today's turns, the tools used most, and for one turn a row per model call
  with its own tokens in and out and its time (the gap since the trace line
  before it; a tool line's `duration_ms` wins), each row in the room
  `command.room_of` gives it. The turn's context is the manifest of its last
  loop call, grouped into pieces by type and source, with the manifest's
  `in_cached_prefix` as the cached flag; a turn on the plan route has no
  manifest and so no context panel. A trace line with a `worker` and a `job`
  is shown under the turn whose `turn_start` carries that job.
  `views/logbook.js` draws the page and hides what is `null`.
  Step 4 is Builds (decision 0090), `buildboard` in the code, at `#builds`;
  the old job table moved to `#jobs`. `estate/ops/buildboard.py` answers
  `GET /api/buildboard` (and `?job=<id>`) and stores nothing: the board by
  group and the week come from the `jobs` table, a job's contract and checks
  from its brief, its slices from the `slices` table, its merge card from
  `approvals.db`, its recipe from `self.db`, and its steps, log and cost from
  the trace turns whose `turn_start` carries the job, each row in the room
  `command.room_of` gives it. That cost by room counts Fox's own turns only.
  Beside it the page shows what the job store keeps (decision 0151): tokens
  in, out and cached on the job row, filled by `job_spend.store` when Fox's
  turn ends (Fox's turns and the workers' trace lines that carry the job),
  and on each slice row with its `started_at` and `ended_at`, filled from
  the usage ledger when the slice ends. A column
  left NULL is shown as "not recorded". `views/buildboard.js` draws the page, hides what
  is `null`, and approves a merge through the approvals route.
  Step 5 is Graph and Overview (decision 0091), `wiring` and `rooms` in the
  code, at `#graph` and `#overview`; the pages that had those addresses are
  Workflows (`#workflows`) and Harness (`#harness`). `estate/ops/wiring.py`
  answers `GET /api/wiring`: today's flow and the memory check's split from
  the trace, the counts on the lines from `approvals.db`, the `jobs` table and
  `chat_log`, each store's size (the Strongroom's from `state.db` and the
  home, the Reference room's from `self.db`, `docs/decisions` and `docs/journal`),
  and memory health from `memory_health.memory_health`, unchanged.
  `estate/ops/rooms.py` answers `GET /api/rooms`: the 13 rooms with who is in
  each, the same `estate` object Command draws, and each room's visits and
  time today, counted from the trace with `command.room_of` (a visit is an
  unbroken run of one turn's steps in one room). It takes its jobs, asks and
  merges from `wiring._counts`, so the two pages cannot disagree. Neither
  stores anything. `views/wiring.js` draws the diagram as SVG,
  `views/rooms.js` the page and `views/rooms-estate.js` the large canvas,
  which borrows only `cmdEstPlaceLabels` from the Command canvas.
  The Estate in depth (decision 0145, step 1 of 5) adds one page per room,
  `indepth` in the code, at `#indepth/<room>`; `/estate/<room>/in-depth`
  redirects to it. `estate/ops/indepth.py` answers `GET /api/indepth/<room>`
  with the frame the four pages share (seven sections, a picker, the list of
  what is not recorded); in step 1 it opens no store and every value is
  `null`. `views/indepth.js` draws `null` as "not recorded", and
  `design/room-tokens.css` holds each room's colours. The top bar's
  `nav#estate-rooms` links the four rooms, and `views/estate.js` lights the
  open one.
  Step 2 of 5 (decision 0146) fills the Precinct. `indepth.payload(home,
  room, pick)` hands the precinct to `estate/ops/indepth_precinct.py`, whose
  `sections(home, now, pick)` returns the seven values, the picker and its
  own gaps from Gordon's verdict store, the names of his reports and
  scorecards, the review gate's merge cards, the traces and the usage
  ledger, all opened read-only and never created. `GET
  /api/indepth/precinct?pick=<id>` opens another review or inspection.
  `views/indepth.js` keeps a registry, `indDraw(room, key, fn)`, and
  `views/indepth-precinct.js` and `views/indepth-precinct-works.js` register
  the Precinct's drawings in it; a section with no drawing, or a `null`
  value, is still drawn by the shell.
  Step 3 of 5 (decision 0154) fills the Wing. `indepth.payload` hands the
  wing to `estate/ops/indepth_wing.py`, whose `sections(home, now, pick)`
  reads Fox's jobs and slices from `state.db` (with the decision 0151 token
  columns), the usage ledger, the traces, the merge cards in `approvals.db`,
  Gordon's review verdicts, the recipes in `self.db` and the names of the
  overnight audits, all read-only and never created. `GET
  /api/indepth/wing?pick=<job id>` opens another job as its build tree;
  `views/indepth-wing.js` and `views/indepth-wing-works.js` draw it.
  Step 4 of 5 (decision 0155) fills the Manor. `indepth.payload` hands the
  manor to `estate/ops/indepth_manor.py`, whose `sections(home, now, pick)`
  reads Alfred's own trace lines (an untagged line is not his), the usage
  ledger, `approvals.db`, `inbox.db`, `nudges.db`, `self.db` and `state.db`,
  all read-only and never created, and the rules from the code
  (`settings.max_iterations`, `model_router.STICKY_MINUTES`, the budget).
  `GET /api/indepth/manor?pick=<turn id>` opens another turn;
  `views/indepth-manor.js` and `views/indepth-manor-works.js` draw it. The
  Library stays `null`.
  Step 6 is Memory (decision 0092), `memorybook` in the code, at
  `#memorybook`; the page that was Memory keeps `#memory` as Memory pillars.
  `estate/ops/memorybook.py` answers `GET /api/memorybook` (with `?store=`,
  `?q=` and `?entry=`): each store with its size from `wiring._stores`, the
  facts waiting in `pending_facts` as Set aside, facts learnt on each of the
  last 14 days, `memory_health`'s not-used-in-30-days number, the events on
  record, the entries of the listed store (a fact with its use count and last
  use), one entry with its quote, date, place, speaker, source and the
  versions it replaced, the newest consolidation in today's trace, open facts
  by where they were said, the facts used in the last 7 days, and what waits
  for the owner (waiting facts and candidate lessons). It opens every database
  read-only and stores nothing. `views/memorybook.js` draws the page, hides
  what is `null`, and writes only through routes that existed: `POST
  /api/memory` and the two lesson routes.
  Step 7 is Settings (decision 0093), `switchboard` in the code, at
  `#switchboard`; Models, Connections and Behaviour keep their addresses.
  `estate/ops/switchboard.py` answers `GET /api/switchboard`: the newest five
  settings changes, the size on disk of each record, the models table (what
  each kind of work runs on and the rule that picks it, from
  `settings_api`, `model_router`, `jobs` and `tree`), the route and the daily
  limit with today's tokens, the builders at once, the supervisor's newest
  log line, the permission ladder, Fox's voice, each helper service and
  whether it answers, the phones with a live key, and which agent is running.
  Quiet hours is `null`: the house has no such setting. `views/switchboard.js`
  draws the page and writes only through `POST /api/route`, `POST /api/ladder`
  and `POST /api/chat/stop`. The one thing stored is the change list:
  `dashboard.note_setting` appends a line to `settings-changes.jsonl` after a
  successful `POST /api/ladder`, `/api/route`, `/api/settings` or `/api/pin`.
- `evals/deterministic/` (0/1, pytest) and `evals/judge/` (DeepEval, scored).
  The two never mix.
- `examples/` — teaching material, not product; one folder per topic.
- `~/.estate/` — runtime state: `state.db`, `calendar.ics`, `outbox/`, `traces/`,
  `corpus/`.
  `ESTATE_HOME` moves it; `make` sets it to the repo's own `.estate/`, which is
  gitignored. `estate/config.py` `resolve_home()` has the rules.
- `.env` — a model key is read from the environment, then the nearest `.env`
  from the working directory upward, then `<home>/.env`, the first one winning.
  A dashboard save writes to that nearest `.env` when one exists and to
  `<home>/.env` otherwise (`estate/config.py` `env_write_target()`).
  `estate/key_locations.py` reports those places to the setup page and to
  `estate connections`, as paths and yes or no, never a value.

## Design decisions worth stealing

- **The gate before retrieval** (not retrieval on every turn): a cheap-model judge
  answers "does this message need the user's memory?" — saves latency and, more
  importantly, keeps irrelevant memories from biasing answers.
- **Consolidation is batched** ("after N chats"), asynchronous to the reply path,
  and loss-safe: if the summarizer fails, the chat log stays unconsolidated.
- **Deterministic evals and judge evals never mix.** One is a unit test, the other
  is a scored opinion. The release gate requires 100% of the first and a threshold
  on the second.
- **Every layer has a boring default and a documented upgrade** — FTS5 → pgvector,
  mock calendar → Google Calendar, JSONL → Phoenix/Langfuse. The default is always
  zero-signup.
- **Graphs wrap the loop, never replace it.** When a turn needs shape (parallel
  steps, explicit routing), an opt-in graph workflow (`estate/graph/`) arranges nodes
  around the untouched loop — the `full_agent` node IS `run_loop`. Routers are plain
  code reading state a model wrote; every failure fails open to the plain loop; the
  dashboard renders the topology from the engine's own `describe()` so the picture
  can't drift. See `docs/agent-graphs-design.md`.

## What this deliberately is not

This tree, `estate/`, is not a framework, not multi-agent, and not production.
(Still not multi-agent even with graph workflows: a graph's `agent_node` is the
same loop invoked as one step — no peer-to-peer agent messaging, execution
follows the edges deterministically.) It's the readable blueprint — OpenClaw
and Hermes are the products; this is the afternoon read that explains them.
