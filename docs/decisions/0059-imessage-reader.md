# 0059: A read-only iMessage reader, with drafts the owner sends

**Date:** 2026-12-09

Part of the owner's "second you" plan (ranked list of 2026-12-09, rank 4).

## The task

Alfred reads the owner's iMessage history the way he reads Gmail (decision
0007): list the recent conversations, read one. macOS keeps Messages in
`~/Library/Messages/chat.db`, SQLite in WAL mode, readable only by an app with
Full Disk Access. Each message gives the sender's handle, the contact's name
when the address book has it, the date, and the text. Newer macOS leaves
`message.text` empty and keeps the words in `attributedBody`, an Apple
typedstream; that is decoded. An attachment is noted, never opened.

Replies are drafts: a write tool opens Messages with the recipient and the text
filled in, and the owner presses Send. It goes through the approval queue.

Files: `estate/tools/imessage.py` (new), `estate/tools/__init__.py`,
`estate/runtime/approvals.py`, `estate/runtime/ladder.py`,
`estate/ops/corpus.py`, `estate/memory/consolidation.py`, `evals/conftest.py`,
`evals/deterministic/test_imessage.py` (new), `test_approvals.py`,
`test_tool_errors.py`, `docs/status.md`, `docs/architecture.md`.

Done means: the three tools work on a fixture chat.db holding both text and
attributedBody rows, each behaviour below is pinned by a deterministic eval,
and no test can reach the real chat.db.

## Chosen

Rung 4 of the footprint ladder: a tool module, with no new dependency
(`sqlite3`, `urllib` and the macOS `open` command), registered only when it
can be used.

- **Three tools, present only when chat.db is readable.** `build_registry`
  opens `chat.db` for reading and reads 16 bytes; if that fails (no file, or
  no Full Disk Access) the turn carries no iMessage tools, as a turn carries no
  mail tools until Gmail is connected. `list_imessages` and `read_imessages`
  are reads; `draft_imessage` is a write.
- **Read-only, copy nothing.** Every connection is
  `file:<path>?mode=ro`. Nothing is copied to a temp file or into
  `~/.alfred`. WAL rows not yet checkpointed are read, because `mode=ro`
  reads through the WAL that Messages keeps open.
- **Text.** `message.text` when it has words, else the NSString inside
  `attributedBody` (the length byte after `+`, or `0x81` and two bytes, or
  `0x82` and four). The object replacement character is dropped. A message
  with attachments says `[attachment, not opened]`; the attachment tables are
  never queried, so not even a file name reaches the model.
- **Names.** The macOS address book (`AddressBook-v22.abcddb` files under
  `~/Library/Application Support/AddressBook`) is read the same read-only way,
  phone numbers matched on their last ten digits and email addresses on the
  lower-cased address. A handle with no match is shown as the handle.
- **Third party.** Every result sits between data markers naming `iMessage`
  (decision 0018). In `corpus.SOURCES` both reads are `messages`, the
  correspondence source decision 0003 named ahead of time, so a fact written in
  a turn that read messages is marked third party and quarantined (decision
  0021). In `approvals.UNTRUSTED` they taint the turn (decision 0015).
  Consolidation maps the `iMessage` tag to `messages`.
- **No access.** A missing file or a refused open answers with one sentence:
  grant Full Disk Access to the app that runs Alfred, in System Settings,
  Privacy & Security.
- **Drafts.** `draft_imessage(to, body)` runs `open "sms:<handle>&body=<text>"`,
  which opens Messages with both filled in. It never sends: Alfred has no
  AppleScript `send` call anywhere. It is in `approvals.WRITES` and `OUTBOUND`,
  on the ladder's Messages class, and its result is Alfred's own confirmation
  (`corpus.OWN`, `outbox`). The handle must look like a phone number or an
  email address, so the URL cannot carry other parameters.
- **Tests never see the real file.** `evals/conftest.py` points
  `imessage.DB` and `imessage.CONTACTS` at a missing tmp folder for every test.

## Why

The Gmail reader set the shape, and the owner asked for the same: read freely,
mark it as someone else's words, write only as a draft he approves. Reading
chat.db directly is the only local way to see message history; Messages has no
AppleScript read API. `mode=ro` is the narrowest open SQLite offers that still
sees new messages (`immutable=1` would skip the WAL and miss the newest).
Opening Messages with the text filled in keeps the send in the owner's hand,
which is the strongest form of "drafts only".

## Second choice

Copy chat.db to a temp folder and read the copy, the way many export scripts
do. It avoids any lock on the live file, but it writes the owner's whole
message history to disk on every call, which the task forbids ("copy
nothing"), and the copy would be one more place his messages live.

A second rejected option was an AppleScript draft through `tell application
"Messages"`. Messages' scripting dictionary can only send, not fill in a
draft, so it would have put a send call in the code.

## Gaps

- Nothing has run against a real chat.db or address book. The column names
  are those of macOS 13 to 15; an older or newer schema answers with "could
  not be read", not a crash.
- The `sms:` URL with `&body=` fills the text on recent macOS; an older
  Messages may open the conversation with an empty box.
- When the tools are absent (no Full Disk Access), Alfred cannot tell the owner
  which permission is missing unless asked; the sentence appears only if access
  is lost after the turn began. `alfred doctor` could say it; not built.
- Group chats show every member's handle. Tapbacks ("Loved ...",
  `associated_message_type` not 0) are left out, so a reaction is not shown at
  all.

## Review

The reviewer found no serious bug. Fixed with tests before the commit: a stable
order for messages sent in the same second (`date DESC, ROWID DESC`), the
email handle quoted in the URL and `%` refused in it, tapbacks left out, a chat
with no message after the first query skipped rather than crashing, a draft
capped at 2000 characters, and `read_imessages` cut to 20 messages by default
(50 at most, 1000 characters each). A larger read still goes to a results file
(decision 0010).
- Messages from mail and messages are quarantined only when consolidation runs
  on a batch that read them, as for mail.
