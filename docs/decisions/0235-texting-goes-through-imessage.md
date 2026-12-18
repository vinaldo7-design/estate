# 0235: Texting goes through send_imessage, signed, never as the owner

Date: 2026-12-13. Rework of job 54 (PR 185), after the owner declined request 69
("why is alfred talking like me").

## Spec

Asked to "reply to rosa on the text of space presents give her ideas", Alfred
queued send_message (an outbox file, which sends nothing and carries no
signature) with the body "Telescope is my pick. Selfridges might have the Lego
or the books too xx". Three causes: TOOL_HINTS mapped "text" and "imessage" to
send_message; the texting skill did not load on that message; and only
send_imessage was signed and checked for speaking as the owner.

Files: estate/app.py (TOOL_HINTS, hinted_tools), estate/tools/messages.py,
estate/tools/imessage.py, estate/runtime/approvals.py (draft_whatsapp is
covered by the gate, so whatsapp.py is unchanged),
estate/runtime/session.py, skills/texting/SKILL.md, docs/architecture.md and
their evals. Done means: "text", "imessage" and "reply to <person>" hint
read_imessages and send_imessage, never send_message; the skill loads on the
Rosa message; every text to a person is signed once with the sender's prefix
(Fox's is now "Lucius here: "); the request 69 body is refused for "xx" and
"my pick"; send_message to a phone number or a known contact is refused with
"use send_imessage".

## Chosen

- TOOL_HINTS: texting words hint read_imessages and send_imessage; a
  "reply to <name>" phrase does too. send_message keeps only the word
  "outbox", and its description says "Not for texting: use send_imessage."
- Fox signs "Lucius here: " on the owner's word in this brief. That
  supersedes the "Fox here: (not Lucius)" line of decision 0230; the name
  appears only in the texting prefix, the texting skill and Fox's
  send_imessage description.
- The approval gate checks every text tool (send_message, draft_imessage,
  draft_whatsapp, send_imessage) with imessage.draft_problem before anything
  queues or runs, whatever rule or rung applies (the check sits above the
  ladder's draft queue too), and signs a text's body with the turn's signer.
  send_message keeps its queued args as written and signs its outbox file
  itself, so its approval card shows the body unsigned and the file gains
  "Alfred here: " when it is written. send_message to
  a phone number or a contact name is refused and pointed at send_imessage.
- draft_problem gains a first-person-as-owner pattern: "my pick", "my choice",
  "my vote", "my favourite".

## Why

The gate is the one place every outbound call passes before the queue or the
tool, so a check there cannot be skipped by an ALLOW rule or a rung. Signing in
the gate (not in each tool) means one prefix, exactly once, for every tool.

## Second choice

Remove send_message altogether. Rejected: the outbox still serves email-style
drafts and other tests and drills rely on it; refusing it for texting targets
is enough.
