# 0002: Alfred keeps a training record of every turn

**Date:** 2026-12-08

## Chosen

Every turn appends one episode, as one JSON line, to
`~/.alfred/corpus/YYYY-MM.jsonl`. `estate/ops/corpus.py` owns the folder. A
`/workshop` turn is recorded like any other turn.

An episode is one line in the chat fine-tuning format: a `messages` list
(`system`, the earlier turns in the chat window, the owner's message, each
assistant step with its `tool_calls`, each `tool` result, and the reply the
owner read) and a `tools` list of the tool definitions the model was offered.
Beside those two keys the line carries what the format has no place for:

| Key | Holds |
|---|---|
| `episode_id` | the turn id, the same `t_...` id the trace and the receipt use |
| `ts`, `latency_ms` | when the turn started (UTC) and how long it took |
| `route`, `provider`, `model` | `plan` or `api`, and which model answered |
| `tokens` | input and output tokens, in total and per kind of call |
| `user`, `reply` | the owner's message and the reply the owner read |
| `calls` | every model call in order: the whole request and the whole response |
| `tool_calls` | every tool call: arguments, the whole output, time, `source`, `third_party` |
| `sdk` | on the plan route, the query Alfred sent and every message the SDK yielded |
| `context` | text added to the system prompt from a tagged source (Shared Memory) |
| `history_len` | how many of `messages` are earlier turns, not this one |

No text in an episode is cut. The trace still trims arguments to 500
characters; the training record does not read the trace.

### How a turn is observed

The loop and the plan route are not edited. `app.py` hands each of them a
wrapper that passes every argument through unchanged and notes it:

- On the API route the loop gets a client whose `messages.create` and
  `messages.stream` copy the request before the call and the response after it.
- The gate, consolidation, the report check, triage and the quick reply
  already report to `metered()` in `tracing.py`. The same hook now reports to
  the episode too.
- On the plan route `plan_route.run_turn` gets a client whose `query` yields
  every SDK message to the plan route and keeps a copy.
- Tool calls arrive as the `tool` events both routes already send.

The episode is written when the turn ends, after consolidation and the
receipt. A turn that raises is written with an `error` and no reply. A failure
inside the recorder is logged and never fails the turn.

### Verdicts

A verdict is one line appended to `~/.alfred/corpus/labels/YYYY-MM.jsonl`,
naming its episode. Reading the record joins each episode to its labels, in
the order they were given. Six verdicts are accepted and no others:
`approved`, `declined`, `edited`, `undone`, `thumbs_up` and `thumbs_down`. An
`edited` label must carry both `before` and `after`. A label may name one tool
call of the episode as its `target`; without one it is about the reply.

`POST /api/corpus/label` records a verdict and `GET /api/corpus/thumbs`
returns the latest thumb per turn. The dashboard chat gets a "Thumbs up" and a
"Thumbs down" button under each reply that has a turn id.

Alfred has no approve, decline, edit or undo control today: no tool call waits
for the owner's yes. The route and the store accept those four verdicts, and
nothing in the product sends them yet. The control that asks for the owner's
yes, when it is built, calls `corpus.label`.

### Tags on tool results

Each entry in `tool_calls` has a `source` and a `third_party` flag.
`third_party` is true when the output can hold words written by someone other
than the owner or Alfred. The rule is a closed list: the tools named in
`corpus.OWN` return only Alfred's own confirmation of what the owner asked
for, and every other tool is `third_party`, an unknown tool included.

| Source | Tools | `third_party` |
|---|---|---|
| `calendar` | `create_event` | no |
| `calendar` | `list_events`, `read_apple_calendar` | yes |
| `mail` | `read_apple_mail` | yes |
| `web` | `search_web` | yes |
| `github` | `github_read` | yes |
| `shell` | `run_command` | yes |
| `subagent` | `delegate_task` | yes |
| `repo` | `Read`, `Glob`, `Grep`, `Bash`, `Edit`, `Write` (a workshop turn) | yes |
| `treg`, `shared_memory`, `mcp:<server>` | every tool of that server | yes |
| `memory` | `save_note`, `manage_memory`, `update_soul`, `create_skill` | no |
| `outbox`, `apple`, `settings` | `send_message`; `create_reminder`, `create_note`; `switch_route`, `choose_model` | no |

### The export

`alfred corpus export` writes a cleaned copy to
`~/.alfred/corpus-export/<time>/`, or to `--out`. It never changes the raw
record, it refuses to write inside `~/.alfred/corpus/`, and it never
overwrites a file.

- An email address becomes `<EMAIL_1>`, a phone number `<PHONE_1>` and a name
  `<NAME_1>`. The same value gets the same number within one episode.
  `/Users/<name>` becomes `/Users/<USER>`. A key-shaped string becomes `***`.
- A name is replaced when Alfred knows it: the words of `git config
  user.name`, every subject in personal memory, a display name written beside
  an email address, the capitalised words of a tool call's `to` and
  `attendees` arguments, and each line of `~/.alfred/corpus/names.txt`. A
  name Alfred has never been told stays in the export. A subject in personal
  memory that is an everyday word is replaced wherever it appears.
- A `third_party` tool result is replaced by `[left out: <source>]` unless
  `--include <source>` names its source. The Shared Memory text in `context`
  is cut from the system prompt the same way.
- `calls`, `sdk`, `context`, `receipt` and `routing` are not exported. `calls`
  and `sdk` hold each request whole, and a request repeats earlier tool
  results in places no tag reaches.
- The export does not know whose words are in the owner's own message, or in
  a reply that quotes a tool result. A fact Alfred kept in memory is known to
  be someone else's only when it was written in a turn that read their mail
  (decision 0003).
- The "[tools used: ...]" note is cut from earlier turns, because it quotes up
  to 300 characters of a tool result whose source that turn did not record.
- `--strict` drops every episode that had a tool result left out, since the
  reply may quote it. `--bare` writes only `messages` and `tools` on each line.

### What stays on the Mac

`corpus.py` imports only the standard library and Alfred's own modules, and an
eval fails if it imports anything else. No dashboard route returns an episode.
The folder is created with mode 700 and each file with mode 600. Alfred cannot
stop a backup tool, a sync folder or a shell command from copying the folder.

## The plan route: what is recorded and what is hidden

On the plan route Claude Code makes the model calls, and Alfred sees only what
the Claude Agent SDK yields. The episode keeps all of it under `sdk`:

- the query: the prompt, the system prompt Alfred sent, the model, the turn
  limit, the names of the tools switched on and the working folder
- every `AssistantMessage` with all its blocks (text, thinking when the SDK
  yields it, tool use), its model, message id, usage and stop reason
- every `UserMessage` with its tool result blocks, a sub-agent's messages
  included
- every `SystemMessage`, and the `ResultMessage` with its usage, cost,
  duration and session id when the SDK reports them
- every stream event except `content_block_delta`. A delta repeats, a few
  characters at a time, text that the next `AssistantMessage` carries whole.
  Their count is kept as `sdk.deltas_dropped`.

The plan route hides these, so no episode can hold them:

- **The request Claude Code sends for each model call.** The SDK yields what
  came back, never the request body. `calls` has no `request` for a plan
  turn's own model calls.
- **Anything Claude Code adds to the request itself**: the definitions of its
  built-in tools (`Bash`, `Read`, `Edit`...), and any text it places around
  Alfred's system prompt or the conversation. The `tools` list names a
  built-in tool without its parameters.
- **Input tokens per call as sent.** A message reports usage with cached and
  uncached input apart; Alfred adds them. Output tokens come from the stream.
- **Retries and context compaction.** A call Claude Code retried, or history
  it shortened before a later call, is not announced as such.
- **Thinking, unless the SDK yields a thinking block.**
- **The exact tool result the model read, for Alfred's own tools.** Alfred
  records what its tool returned. Claude Code may shorten a long result before
  the model sees it, and does not say so.

The gate, consolidation and the report check on the plan route go through
`PlanClient.messages.create`, so their `calls` entries hold the request Alfred
built and the text that came back, and nothing about how Claude Code sent it.

This list was written from the messages `plan_route.py` reads and from the SDK
stand-ins in the evals. It was not checked against a live SDK session.

## Why

- A wrapper at each seam records the turn without a change to the loop or the
  plan route, and an eval shows the wrapped client is sent the same request.
- Labels are appended to their own file because a verdict arrives after its
  episode, sometimes days later. No line in the record is ever rewritten, so a
  crash mid-write cannot damage an episode.
- The tag rule is a closed list of safe tools, so a tool added next month is
  left out of an export until someone decides it is safe.
- The export drops `calls` whole because a request repeats tool results inside
  message history, and a cut that misses one copy leaks the words it meant to
  leave out.

## Second choice

Building the record from the trace files came second. It needs no new
wrapper. It was not chosen because a trace line trims and redacts arguments,
holds no request and no assistant text between tool calls, and can be reset
for a demo.

Storing each request once and each later call as a difference came second for
`calls`. It saves disk: a 15-step turn stores its system prompt 15 times. It
was not chosen because trimming changes earlier messages between calls, so a
reader would have to replay the differences to learn what one call was sent.

Rewriting an episode's line to add a label came second for verdicts. It keeps
one file. It was not chosen because it rewrites a month of the record on every
click.

## Stages

Each stage is one commit on `alfred/scoreboard`, with `make eval` and
`make lint` green.

| Stage | What it adds | State |
|---|---|---|
| 1 | The episode: `estate/ops/corpus.py`, the wrappers in `app.py`, one line per turn on the API route, with `evals/deterministic/test_corpus_episode.py`. | Done, commit `b11572b` |
| 2 | Verdicts: the labels file, `POST /api/corpus/label`, `GET /api/corpus/thumbs`, and the two buttons under a reply, with `test_corpus_labels.py`. | Done, commit `ebe0122` |
| 3 | Tags: `source` and `third_party` on every tool result, with `test_corpus_tags.py`. | Done, commit `02f722e` |
| 4 | `alfred corpus export` in `estate/ops/corpus_export.py`, with the cleaning and the left-out sources, and `test_corpus_export.py`. | Done, commit `699cecf` |
| 5 | The plan route: the `sdk` section, and a workshop turn recorded, with `test_corpus_plan.py`. | Built in the commit after `699cecf` |

No protected file was changed. No live turn has written an episode: every
eval runs a scripted model or stand-ins for the SDK's classes.
