# 0050: The Claude history import reads only sessions the owner typed

**Date:** 2026-12-09

## Spec

A dry run of `alfred import claude ~/.claude/projects` (decision 0045) found
476 "conversations", most of them not the owner. Every Claude Code transcript
line carries an `entrypoint`: 339 sessions were `sdk-py` (Alfred's own plan
route: his turns, the gate, the arenas, workshop prompts) and 20 `sdk-cli`
(scripted runs); only `claude-desktop` (117) and `cli` (4) were the owner
typing. Sampled facts were junk such as "the user prefers concise code with
no explanation", read from an arena prompt.

Three changes to `estate/ops/claude_import.py`, each pinned in
`evals/deterministic/test_claude_import.py` with fixtures only:

1. A transcript any of whose user lines has an `entrypoint` of `sdk-py` or
   `sdk-cli` is skipped whole, and counted in the dry run as "left out,
   automated runs".
2. A project folder for a temporary or scratch place is skipped whole, and
   counted the same way: Claude Code names the folder after the session's
   working directory with `/` and `.` as `-`, so `/private/tmp/...` is
   `-private-tmp-...`, `/private/var/folders/...` is
   `-private-var-folders-...`, and a Claude scratch workspace has
   `scratch-workspaces` in its name. Every transcript is also checked by the
   `cwd` of its first user line that has one (where the session started), so
   a file copied out of its folder is judged the same; a session that later
   `cd`s into `/tmp` stays the owner's. Only files that would otherwise be
   read are counted (not `MEMORY.md`, subagents or other files).
3. In a project-thread transcript the owner's turn is a
   `<wake ...>` wrapper holding `<message ...>` entries from several senders,
   `<note>`s and reminders. Only the text of a message with
   `trust="principal"`, and a `<cited author="user">` entry wherever it sits,
   is the owner's words. Notes, system reminders, other senders' messages and
   other authors' citations inside a principal message, and tool output, are
   not.

Files: `estate/ops/claude_import.py`, the eval, new fixture files under
`evals/fixtures/claude_import/projects/` and `evals/fixtures/claude_import_wake/`,
`docs/commands.md`, and decision 0045's Gaps. Done means the existing import
counts are unchanged while five automated or scratch transcripts and one
scratch memory file sit beside them in the fixture folder, and the wake
fixture yields exactly the owner's four sentences.

## Chosen

- **Skip by `entrypoint`, the whole file.** It is what Claude Code itself
  writes about who started the session. One automated user line marks the
  session automated: an SDK session's prompts are all built by code.
- **Skip by the encoded folder name, plus `cwd` for a lone file.** The folder
  name is the cwd Claude Code recorded, so no line needs reading. Only path
  parts that start with `-` (Claude Code's encoding) are matched, so a real
  folder such as pytest's own `/private/var/folders/...` tmp path, or the
  place the owner keeps an export, is never mistaken for one.
- **One count, "left out, automated runs",** in files, shown by the dry run
  and by `--apply`, so the owner sees how much was set aside.
- **Wake wrappers parsed with small regexes and `html.unescape`** (stdlib),
  only when the turn starts with `<wake` (after any leading reminders), so an
  ordinary message that mentions `<wake` stays whole. Notes and reminders are
  cut from the whole turn first. Each `<message>` is matched non-greedily, so
  a principal tag quoted inside a relay ends the relay's match and is never
  read as its own; `trust=` and `author=` must not follow a letter or `-`, so
  `data-trust="principal"` is not principal. A principal message's own
  `<cited>` blocks are cut from it, and the owner's citations are taken once
  from the rest of the turn. The reviewer found the forged-tag, `data-trust`
  and later-`cd` cases; each now has a test.

## Why

The owner's facts must come from the owner. An SDK prompt written by Alfred's
code ("the user prefers concise code") reads exactly like a preference, and
no summariser rule can tell them apart; the line's own `entrypoint` can.

## Second choice

Keep only `claude-desktop` and `cli` sessions (an allow list). It is stricter,
but a transcript from an older Claude Code with no `entrypoint` at all, such
as the existing fixture, would be dropped, and so would any new interactive
entry point. A deny list of the two automated kinds the dry run found leaves
the owner's sessions in.

## Gaps

- The scratch-workspace match is on the name `scratch-workspaces`; it was not
  checked against the real folder names, which this task did not read.
- A new automated entry point would need adding to `AUTOMATED`.
- Regexes, not a parser: a principal message nested two relays deep, or an
  attribute value holding `>`, is not handled. `/var/tmp` is not matched.
- The wake format was written from the task's description, not from a real
  project-thread transcript.
- Not run on real data: the counts above are the owner's, from his dry run.
