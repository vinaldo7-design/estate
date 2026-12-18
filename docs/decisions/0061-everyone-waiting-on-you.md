# 0061: Everyone waiting on you

**Date:** 2026-12-09

Part of the owner's "second you" plan (ranked list of 2026-12-09, rank 9).

## The task

One list of the replies the owner owes, oldest first, across mail (the inbox
sorter's "needs a reply" rows, decision 0007) and the iMessage and WhatsApp
readers when they can be read (decisions 0059, 0060). A chat counts when its
last message is from someone else and older than a few hours; a group chat
counts only when the owner was named in it. The same view shows the opposite:
mail the owner sent that nobody answered after 3 to 30 days. A `/owed` chat
command lists it, and a scheduler built-in nudges once per thread. Each item
says who, how long, and how to open it. No message text is stored: only ids,
links and times.

Files: `estate/runtime/owed.py` (new), `estate/runtime/scheduler.py` (one
built-in), `estate/ops/dashboard.py` (one command), `docs/commands.md`,
`docs/status.md`, `evals/deterministic/test_owed.py` (new).

Done means: every rule below is pinned by a deterministic eval on fixture
databases and a fake Gmail service, and `make eval` is green.

## Chosen

**Computed when asked, never stored.** `estate/runtime/owed.py` reads its
sources each time and keeps nothing: no new table, no new file. The footprint
ladder's lowest rung that works.

- **Chats** (`chats()`): chat.db and ChatStorage.sqlite, opened read-only
  (`mode=ro`) through the readers' own `_open`. For each chat active within
  the horizon (at most 200, with a note when the cap is hit), the messages
  from others after the owner's last message. Left out: reactions, iMessage
  group events (`item_type`, when the column exists), WhatsApp system notices
  (type 6), SMS short codes (a handle that is neither an address nor 7 digits
  or more, unless the address book knows it), and WhatsApp channels and
  broadcast lists (`@newsletter`, `@broadcast`). The thread is owed when there is at
  least one, the newest is older than `WAIT_HOURS` (4) and younger than
  `HORIZON_DAYS` (30, so a dead thread from last year does not top the list).
  "How long" counts from the first unanswered message. A group (iMessage: more
  than one handle; WhatsApp: a `@g.us` id) counts only when one of those
  messages names the owner: a word of three letters or more from git's
  `user.name`, matched as a whole word. The text is read for that test inside
  the function and never leaves it.
- **Mail owed** (`mail_owed()`): the `reply` rows of inbox.db sorted within
  the horizon, opened read-only, newest first, so old answered rows never
  hide new ones. When Gmail is connected, at most 25 threads are fetched with
  `format=metadata`, the `From` header and `fields` limited to labels, dates
  and headers (no snippet), and the thread is dropped when
  its last message carries `SENT` (the owner has answered since it was
  sorted). "Who" is the sender's display name and "how long" counts from the
  first message after the owner's last one. Without Gmail, who is "a sender"
  and the time is when Alfred sorted it, and the reply says so.
- **Mail awaiting an answer** (`mail_awaiting()`): `threads.list` with
  `in:sent newer_than:30d older_than:3d`, then `threads.get` with
  `format=minimal` and `fields=messages(labelIds,internalDate)`, so Gmail
  sends labels and dates and nothing else. Drafts are skipped. The thread counts
  when its last message carries `SENT` and is 3 to 30 days old. Because only
  labels and dates are read, the item cannot say who the mail went to; it says
  "your mail" and the link opens the thread.
- **The nudge** (`replies_owed`, every 30 minutes): the chats only. It is
  local SQLite, as every built-in must be. Mail already nudges through
  `mail_needs_reply` (decision 0008), so mail is not nudged twice, and the
  sent-mail check needs Gmail's network, so it is in `/owed` only. The key is
  the channel, the chat id and the first unanswered message's id, so one
  waiting thread nudges once; a reply from the owner and a new message from
  them later is a new wait and nudges again.
- **What is kept:** nothing by `owed.py`. The nudge's text names the person
  (a contact name or handle) and how to open the chat, as promise nudges name
  people; no message text is in it.

What happens with no sources: each channel that could not be read is named in
one line ("Not checked: ..."), and with none owed the reply says nobody is
waiting.

## Why

- Everything the list needs already sits in a store Alfred can read. A copy
  would go stale the moment the owner answers on his phone, and would be one
  more file holding who he talks to.
- Counting from the first unanswered message is how long the person has
  actually waited; the last message only says whether the thread is still
  open.
- A group chat's every unanswered message is not a debt; being named is the
  plain signal that one is.

## Second choice

A `waiting` table in state.db, filled by the scheduler and read by `/owed`.
It would let `/owed` answer without Gmail's network, and let the owner dismiss
an item. Not chosen: it stores who he talks to and when, goes stale between
ticks, and the dismiss can come later as a list of ignored keys if he wants it.

## Gaps

- Sent mail cannot name its recipient (labels and dates only, by the owner's
  rule). Open the link to see.
- The owner's name comes from git's `user.name`. Without one, no group chat
  ever counts. A nickname he goes by in a group is not matched.
- A WhatsApp mention is stored as `@<number>` in the text; it is not matched,
  because the owner's own number is not known.
- `mail_needs_reply` still nudges per message, not per thread, and inbox.db's
  reply rows are never cleared; `/owed` hides the answered ones only when
  Gmail is connected.
- WhatsApp is assumed to keep reactions outside ZWAMESSAGE, and only type 6
  is treated as a system notice; if other notice types exist on the owner's
  Mac, they would count as unanswered messages.
- A 2FA text from a full phone number still counts as a person.
- `/owed` makes up to about 50 Gmail calls one after another, so with Gmail
  connected it takes a few seconds.
- Not run on real data. The chat queries use the same columns the readers use,
  so a layout the readers cannot read is skipped here with the same note.
