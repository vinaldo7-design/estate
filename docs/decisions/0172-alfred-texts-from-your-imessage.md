# 0172: Alfred texts from the owner's iMessage, signed and approved

Date: 2026-12-11. Written by Claude Code, not Fox, in the thread the owner asked to build Alfred's features directly. His words: "can i just have him read and text from my imessage account and when he sends a message he says "alfred here" when he needs to text on my behalf?"

## Chosen

- **`send_imessage(to | chat_id, body)` sends from the owner's own account** through the Mac's Messages app, with `osascript`. `to` is a phone number or an email address for one person; `chat_id` is a conversation id from `list_imessages`, for a group, sent to that conversation's guid. The words and the target go to the script as arguments, never inside it, so no text can change what the script does.
- **"Alfred here: " opens every text, added by code.** `imessage.signed` strips any opening the model wrote and puts it back once, so it is never missing and never doubled. The approval card shows the text exactly as it will be sent.
- **Every send waits for the owner.** It is in `approvals.WRITES` and `OUTBOUND`, and on the ladder's Messages class, which is capped ("sends outside the Mac"): it can never earn sending on its own. A turn that read someone's messages asks again whatever any rule says (0015).
- **Group mentions nudge.** The `imessage_mentions` check (every 5 minutes) reads chat.db for group messages from the last 24 hours, from someone other than the owner, that name Alfred as a word ("Alfredo" does not count). Each nudges once, keyed by the message. It never replies: the owner asks, Alfred drafts, the owner approves.
- **A missing permission is named, not guessed.** While Gmail is not connected, or chat.db or WhatsApp's store cannot be read, one tool (`gmail_setup`, `imessage_setup`, `whatsapp_setup`) is registered in place of the readers and returns the existing setup sentence. Before this, a turn with no mail tools answered that Fox had to build the connection, which was false.

## Why

The owner wants Alfred to act for him in his own conversations without anyone mistaking Alfred's words for his. The opening says who is talking, and code adds it so the model cannot forget it. Sending in his name is the most outward thing Alfred does, so it stays behind his Approve, on a class the ladder never promotes.

## Second choice

- **A second Apple ID for Alfred, signed in on a second macOS login.** He would text as himself and could sit in group chats. It lost on the owner's word: he asked for his own account, signed. It also needs a second login kept running on the Studio.
- **Keep drafting only (`draft_imessage`).** The owner would press Send in Messages each time. It stays, for the owner who wants to edit first; sending is the new path.

## Owner steps

- Full Disk Access for the Alfred launcher (0171), so chat.db can be read.
- On the first send, macOS asks whether Alfred may control Messages: Allow.

## Not done

- No reply is drafted by the mention check itself: drafting is a model turn, and the scheduler's built-ins make no model call.
- Not tried against the real Messages app: the evals use a fake `osascript` and a fixture chat.db. Whether `chat id` accepts every guid form macOS writes ("iMessage;+;", "any;+;") is unchecked.
- WhatsApp sending: not asked for.
