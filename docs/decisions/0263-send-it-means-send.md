# 0263: "Send it" means send, for a text he has just seen

Date: 2026-12-15. Job 86, built on the send-rule checks at the gate (decisions 0235, 0238, 0239, job 83).

When Alfred, Fox or Donna has shown the owner a text in their last reply, as a waiting card or as a draft quoted in the reply, and his next message plainly says to send it ("send it", "yes send", "go ahead and send"), the agent's `send_imessage` with that recipient and that body is sent at once. No new card is queued. The send is recorded in the approvals table as approved, with his words as the reason, through the same `approvals.decide` a tap on Approve uses. Files: `estate/runtime/send_it.py`, `estate/runtime/approvals.py`, `estate/app.py`, `estate/runtime/texting.py`, `evals/deterministic/test_send_it.py`.

## Chosen

- **What he saw is the last reply.** `send_it.last_exchange` takes his message and the agent's reply just before this turn: from the session history for Alfred (`app.py`), from `chat_log` for Fox and Donna (`texting.exchange`). The `[tools used: ...]` note is stripped first, so text that only appeared in a tool result never counts as shown. Donna's code-composed replies (`act` in the row's meta) count as nothing shown.
- **A waiting card counts only if that reply named it.** `send_it.shown_card` takes the newest pending `send_imessage` card in this conversation, from an earlier turn in the last 30 minutes, signed by the same agent, and requires "request N" in the last reply (the waiting note always says it). A card from an older exchange is not his "next message".
- **A quoted draft counts if the reply holds it exactly.** `send_it.quoted` needs the whole body as a quotation (in quote marks, or on its own line) and every `to` and `chat_id` in the reply, so a body of "ok" never matches the word in a sentence. A turn that has read other content may still send, because what is sent must be what he saw. If a card for that exact text is already waiting in this conversation (`send_it.waiting_for`), that card is approved and sent, whatever its age and whether or not the reply named it. Otherwise the send is recorded by queuing a request and approving it at once. Any other waiting card for the same text is closed as declined ("sent as request N"), so one text never goes twice and none is left pending (Gordon's second review of PR 216).
- **Byte for byte.** Any change to body or recipient queues a card as before.
- **Only his own words.** Consent is read from `Gate.user_message`, his typed message or call transcript, and must be a short plain consent as a whole (`send_it.consents`). A share from his phone never counts.
- **Rules first.** `imessage.text_refusal` runs before the send-it branch, so a draft that breaks a send rule is refused.
- **Groups.** The group rule (decision 0239) wants his words to name the group. When send-it applies, his message before the reply (`asked`) joins his "send it" for that check, so "text the group about dinner" then "send it" sends. The agent's words never count.
- **Once per turn.** A gate uses his consent once.
- Fox and Donna keep their prefix; Donna's research desk still has no texting tool.

## Why

The owner, 15 Dec: approving a card for a text he has just read and told the agent to send is duplicated work. Reading the reply he actually saw keeps the check exact and limited to the one draft in front of him.

## Second choice

- **Match only cards, never quoted drafts.** Rejected on Gordon's review of PR 216: the brief names the quoted draft too.
- **Let the dashboard auto-approve on a "send it" message, before the turn.** Rejected: it acts without the agent confirming which draft, and it bypasses the gate's rules.

## Not done

- A quoted draft to a named person (not a number) counts only if the reply also shows the recipient exactly as the tool call sends it.
- No new notify event: an open Approvals page shows the card as pending until it reloads.
- `skills/texting/SKILL.md` and `estate/runtime/oracle/texting_skill.md` are held by job 87, so their wording is unchanged here.

Eval: `evals/deterministic/test_send_it.py`.
