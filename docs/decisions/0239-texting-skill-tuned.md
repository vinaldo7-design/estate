# 0239: The texting skill, tuned against published texting skills

Date: 2026-12-13. Follows 0238 (a text, not a report) and 0230 (texting for the house).
Rebased onto the merged iMessage gate (PR 189) by decision 0241.

Spec: Mr Nair asked that the texting skill be checked against published agent
texting skills. skills/texting/SKILL.md gains:

- rules on group threads, several people and one main point;
- no textspeak, written in short, active sentences;
- new edge-case rows for a group versus one person in it, several people named at once, and a request with no message.

estate/tools/imessage.py refuses a send to a group chat id unless Mr Nair's own
message names a group. The approval card names the recipient by contact and
number for every agent, not only Donna. The gate passes his message through
(estate/runtime/approvals.py). Done means that
evals/deterministic/test_texting_groups.py passes.

## Chosen

A deterministic check in `imessage.refusal`. A send to a `chat_id` with no `to`
is queued only when his message says "group", "groupchat" or "gc", or when one
of his words is a prefix of a word of the group's title ("week" for
"Weekend plans"). The check reads the title
(display_name) only, never the handles. "Text Sam" therefore never counts as
naming a group that Sam is in. The match runs one way only: "weekenders"
does not name "Weekend". A `chat_id` is checked even when a `to` is also set,
because the send goes to the chat id. A known gap: the word "group" counts
anywhere, so "not the group" passes; the approval card names the group, and
it is the last check. When the check refuses, the reason it gives says
what to do: send it to the one person with `to`, or ask in one line.

## Why

Posting to a group when he meant one person is the costly mistake: it cannot be
taken back, and everyone in the chat reads it. The skill already asks the model
to check, but a model can still pick a chat id from the thread list. A check in
code holds for every agent who texts, because Fox and Donna go through the same
gate on their talk turns.

## Second choice

Ask the model to confirm the group in its reply and rely on the approval card.
I set this aside: the card is the last line of defence, not the first. A tired
"yes" on a card that names a group is easy to give.

Ideas from: OpenClaw imsg (MIT), claude-sms by sunjinpak, Arlen Greer's
text-message skill, the mac-agent-gateway messages skill, Klaviyo's guide on
AI-written SMS, and Google Business Messages "be conversational". Ideas only;
no text was copied.
