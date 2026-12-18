# 0262: Texts introduce themselves, in the agent's own words

Supersedes the prefix part of decisions 0172 and 0230. The rest of 0230 (who
holds the texting tools, the _AS_OWNER checks, every send waiting for the
owner's Approve) stands.

The owner's rule (15 Dec): a text from Alfred, Fox or Donna introduces its
writer naturally, with no fixed "<Name> here: " put in front by code.

- `estate/tools/imessage.py`: `signed()` no longer adds a prefix. It returns
  the text as written, with a second, duplicated introduction cut (`once()`).
  `refusal()`, the gate for send_imessage from every agent, refuses a text
  whose first two sentences do not name its writer (Alfred; Lucius or Fox;
  Donna), before any card is queued, with `NO_INTRO`. `text_refusal()` does
  the same for draft_imessage and draft_whatsapp. The _AS_OWNER checks stay.
- `estate/tools/messages.py`: the outbox file holds the body as written,
  introduced once, with no prefix added.
- `skills/texting/SKILL.md` rule 10, `estate/runtime/oracle/texting_skill.md`,
  `FOX.md` and `ORACLE.md` say to introduce yourself in the first line.

Done means deterministic evals in `evals/deterministic/test_texting.py` show,
for Alfred, Fox and Donna alike: a natural introduction is queued as written; a
missing name is refused before any card; a double introduction is cut to one.

## Chosen

The name check sits in the one gate every agent's send passes through, and
the model writes its own introduction. Code only cuts a second one. The tool
descriptions and the skills tell the model the rule, and the refusal tells it
again, with its own name, when it forgets.

send_message (the email outbox) is not checked for an introduction: it is
already refused for anyone the owner texts, and an email has a From line. Its
file is written as the body says, with a duplicated introduction cut.

The spoken greetings in `call.py` (lines 152 to 193), `call.js` (`CALL_HELLO`,
line 35) and `phone.js` (`PH_HELLO`, line 375) ("Alfred here.", "Donna here,
Vinny.") are said to the owner himself on a call, not texted to anyone, so
they stay. None of `render.js`, `call.js` or `phone.js` holds "here: " or
strips a prefix: `render.js` shows the card as the gate built it. In
`call.py`, `ask_line` names a send by its recipient, the summary before the
first ": ", which does not depend on a prefix; its comment now says so, and
`test_call_sends.py` pins it with a naturally introduced text.
`estate/runtime/texting.py`'s docstring no longer describes the prefix.

## Why

A fixed prefix reads like a machine and was the first thing a recipient saw.
The owner wants the agent to sound like a person who says who they are. The
safety it gave (the recipient always knows it is not Mr Nair) is kept by
refusing a text that does not name its writer, so nothing reaches a person
without it.

## Second choice

Skip the introduction in a thread where the agent already introduced itself
that day. It needs a read of the thread at gate time and a rule for what
"already" means; the brief made it optional. Every text names its writer for
now, which is never wrong, only sometimes a little more than needed.
