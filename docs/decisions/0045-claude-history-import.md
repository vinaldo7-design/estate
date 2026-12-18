# 0045: Importing the owner's Claude history

**Date:** 2026-12-09

## Why

Rank 2 of the owner's "second you" list (2026-12-09). Years of the owner's
own words sit in Claude: Claude Code's memory files about him, the claude.ai
data export, and Claude Code session transcripts. Alfred's memory starts
from none of it.

Spec: `alfred import claude <path>` reads any of the three sources and, by
default, only reports: how many conversations and messages it would import,
what it would leave out and why, and a sample of the facts the summariser
would propose. `--apply` writes. Files touched: a new
`estate/ops/claude_import.py`, a new `imported` table in `estate/db.py`, the
dispatch in `estate/__main__.py`, `docs/commands.md`, fixtures under
`evals/fixtures/claude_import/` and `evals/deterministic/test_claude_import.py`.
Done means the eval shows the dry run writes nothing, `--apply` writes
episodes on channel `claude-import`, Claude's replies never reach the
summariser, secrets are skipped, and a second run adds nothing.

## Chosen

- **What `<path>` is decides the source.** A zip holding `conversations.json`
  (the claude.ai export), that JSON itself, a `*.jsonl` transcript, a
  `memory/*.md` file, or a folder walked for all of them (so
  `~/.claude/projects` finds memory files and transcripts at once).
  Subagent transcripts (`.../subagents/`, or lines marked `isSidechain`) and
  `MEMORY.md`, the index, are skipped.
- **Memory files: one file, one subject, one fact.** The fact is the file's
  `description` (or its first paragraph). A file of type `user` is about the
  owner and becomes an owner fact, even when it names Alfred ("he wants Alfred
  to call him Master Nair"). A file of any other type (`feedback`, `project`,
  `reference`, or none) that names Alfred is about Alfred's own build: it goes
  nowhere, and the dry run lists it as left out. One of those types that does
  not name Alfred is about the owner's preferences or his other projects, and
  becomes an owner fact; the dry run lists each before anything is written.
  Self memory holds journal entries and lessons with evidence; a loose note
  from another agent has neither, so "nowhere" is the honest choice.
- **Conversations become episodes on channel `claude-import`,** dated by the
  conversation. Only the owner's own messages go to the summariser
  (consolidation's `SUMMARIZER_PROMPT` plus an import rule), so Claude's
  replies cannot become facts about him; they are counted, never read.
  Proposed facts go through consolidation's `is_ops_state` and
  `is_memory_state` filters, and a fact whose subject is Alfred is dropped.
  Kept facts are written with `SqliteFactStore.write` (source
  `claude-import`), so a fact already held is a skip, not a copy.
- **Secrets:** a message, memory file or proposed fact that
  `secrets_guard.found` flags is skipped whole and counted.
- **Idempotent:** each conversation (by its claude.ai uuid or the Claude Code
  transcript's file name, which is its session id) and each memory file (by
  its path and a hash of its text) is recorded in `imported` in the same
  commit as its episode or fact, so a crash leaves both or neither. A second
  run skips them before any model call. A conversation whose summariser call
  fails is not recorded, so the next run tries it again.
- **Secrets** are also checked in a conversation's title and the summariser's
  episode text before either is stored.
- **Writes stay in Alfred's own store.** `--apply` writes only to `state.db`:
  no Shared Memory send, nothing outside. Reading `~/.claude` is read-only.

## Second choice

Write the imported messages into `chat_log` and let ordinary consolidation
distil them. It reuses every filter for free, but it would put years of old
turns into the live chat history and session list, mix Claude's replies into
the summariser's input, and give no record to make a second run a no-op.

## Gaps

- A Claude Code session that grows after it was imported is not read again:
  its key is its session id.
- The fixture zip is built by the eval from the committed
  `conversations.json`; the workshop cannot write a binary file.
- A resumed Claude Code session's file repeats lines from the session it
  resumed, so those messages can appear in two episodes.
- Claude Code compaction summaries, meta lines, sidechains, tool results and
  tagged command or reminder text are left out of the owner's words; a new
  kind of Claude-written line in the owner's role would need adding to
  `_NOT_HIS` or `_NOT_SAID`.
- Superseded in part by decision 0050: the first real dry run found most
  transcripts were automated runs (Alfred's own SDK calls, scripted runs,
  temporary folders), and project-thread turns wrap the owner's words with
  other senders' messages. Both are now left out.
