# 0060: A read-only WhatsApp reader, with drafts the owner sends

**Date:** 2026-12-09

Part of the owner's "second you" plan (ranked list of 2026-12-09, rank 5).
Mirrors the iMessage reader (decision 0059).

## The task

Alfred reads the owner's WhatsApp history the way he reads iMessage: list the
recent chats, read one. WhatsApp Desktop for Mac keeps its chats in
`~/Library/Group Containers/group.net.whatsapp.WhatsApp.shared/ChatStorage.sqlite`,
a Core Data SQLite file (tables `ZWACHATSESSION` and `ZWAMESSAGE`), readable
only by an app with Full Disk Access. Each message gives the sender, the
contact's name when known, the date and the text. Media is noted, never opened.

Replies are drafts: a write tool opens `whatsapp://send` with the number and the
text filled in, and the owner presses Send. It goes through the approval queue.
Alfred never logs in as the owner and never runs a bot on his number: WhatsApp
bans numbers driven by unofficial clients.

Files: `estate/tools/whatsapp.py` (new), `estate/tools/__init__.py`,
`estate/runtime/approvals.py`, `estate/runtime/ladder.py`,
`estate/ops/corpus.py`, `estate/memory/consolidation.py`, `evals/conftest.py`,
`evals/deterministic/test_whatsapp_reader.py` (new), `test_approvals.py`,
`test_tool_errors.py`, `test_corpus_tags.py`, `docs/status.md`,
`docs/architecture.md`.

Done means: the three tools work on a fixture ChatStorage.sqlite with the
documented columns, each behaviour below is pinned by a deterministic eval, a
file with an unknown layout answers with a sentence rather than a crash, and no
test can reach the real file.

## Chosen

Rung 4 of the footprint ladder: one tool module, no new dependency (`sqlite3`,
`urllib`, the macOS `open` command), registered only when it can be used. It
reuses the iMessage module's address book reader and date conversion.

- **Three tools, present only when the file is readable.** `list_whatsapp`
  and `read_whatsapp` are reads; `draft_whatsapp` is a write. No file, or no
  Full Disk Access, and the turn carries none of them.
- **Read-only, copy nothing.** Every connection is `file:<path>?mode=ro`,
  which reads through the WAL WhatsApp keeps open.
- **Columns relied on** (as documented by forensic write-ups of WhatsApp for
  iOS and Mac, which share the Core Data model):
  - `ZWACHATSESSION`: `Z_PK`, `ZCONTACTJID`, `ZPARTNERNAME`.
  - `ZWAMESSAGE`: `Z_PK`, `ZCHATSESSION`, `ZISFROMME`, `ZMESSAGEDATE` (seconds
    since 2001-01-01), `ZTEXT`, `ZFROMJID`, `ZMESSAGETYPE`.
  - Optional: `ZWAMESSAGE.ZGROUPMEMBER` and the `ZWAGROUPMEMBER` table
    (`Z_PK`, `ZMEMBERJID`, `ZCONTACTNAME`), for who said what in a group.
- **Fail soft on the layout.** Before any query the reader checks the required
  columns with `PRAGMA table_info`. One missing answers with one sentence
  naming it and telling the owner the reader needs updating. A missing
  optional part only loses group senders' names ("a group member").
- **Text and media.** `ZMESSAGETYPE` 0 (text) and 7 (link) are text. Type 6
  (system notices such as "messages are end-to-end encrypted") is left out.
  Any other type is media: its caption, if any, then `[media, not opened]`.
  `ZWAMEDIAITEM` is never queried, so no file path reaches the model.
- **Names.** A number is matched against the macOS address book first (the
  iMessage reader's read-only `contact_names`), then WhatsApp's own name for the
  chat (`ZPARTNERNAME`) or the group member (`ZCONTACTNAME`), then the bare
  number. The `status@broadcast` chat (Status updates) is not listed.
- **Third party.** Every result sits between data markers naming `WhatsApp`
  (decision 0018). Both reads are `messages` in `corpus.SOURCES` and
  `approvals.UNTRUSTED`, so a turn that read WhatsApp is tainted (decision
  0015) and its facts are quarantined (decision 0021). Consolidation maps the
  `WhatsApp` tag to `messages`.
- **No access.** One sentence: install WhatsApp Desktop and grant Full Disk
  Access to the app that runs Alfred.
- **Drafts.** `draft_whatsapp(to, body)` runs
  `open "whatsapp://send?phone=<digits>&text=<text>"`. The number must start
  with `+` and its country code (WhatsApp needs it), and only its digits go in
  the URL, so `to` cannot add a parameter. It is in `approvals.WRITES` and
  `OUTBOUND`, on the ladder's Messages class, and its result is Alfred's own
  line (`corpus.OWN`, `outbox`). There is no send code: the module has no
  network call, no AppleScript and no WhatsApp Web session.
- **Tests never see the real file.** `evals/conftest.py` points
  `whatsapp.DB` at a missing tmp folder for the whole session.

## Why

The iMessage reader set the shape and the owner asked for the same. The
WhatsApp Desktop database is the only local copy of his chats; the official
APIs (the Business Cloud API that `estate/gateway/whatsapp.py` uses) work on a
separate business number and cannot see his personal chats. Unofficial clients
that log in as him (WhatsApp Web bridges) can, but they risk a ban on his
number and would hold a live session able to send. The `whatsapp://send` link
is WhatsApp's own documented way to start a message with text filled in, and it
leaves the send in his hand.

## Second choice

Log in through a WhatsApp Web bridge (such as a Baileys or whatsmeow client) and
read chats over its session. It would see chats even without WhatsApp Desktop,
but it is an unofficial client on the owner's number (ban risk), holds a
session that can send, and is a new dependency. Rejected.

A copy-then-read approach (copy ChatStorage.sqlite to a temp folder) was
rejected for the same reason as in 0059: it writes his whole history to disk.

## Gaps

- **Unsure of some columns.** The required ones above appear in every
  published description of the file. `ZGROUPMEMBER` / `ZWAGROUPMEMBER` and the
  meaning of `ZMESSAGETYPE` 7 (link) are less certain; the reader treats the
  first as optional and an unknown type as media with its caption. Nothing has
  run against a real WhatsApp Desktop file.
- Newer WhatsApp builds name some contacts and group members by an `@lid`
  id rather than a phone number. Those are shown by WhatsApp's name (or the
  raw id) with no number, so a draft to them needs the owner to give the
  number.
- A number not in international form cannot be drafted to, nor one written
  with a trunk zero such as `+44 (0)7700 ...`; a group cannot be
  drafted to at all (`whatsapp://send` takes a phone number only).
- Reactions, edits and deleted messages are shown as whatever row WhatsApp
  keeps for them; not tested.
- As with iMessage, when the tools are absent Alfred cannot say which
  permission is missing unless asked.

## Review

The reviewer found no serious bug. Fixed with a test before the commit: a
number written `+44 (0)7700 ...` kept its trunk zero and would have drafted to
the wrong number; it is now refused. The `@lid` case is recorded above.
