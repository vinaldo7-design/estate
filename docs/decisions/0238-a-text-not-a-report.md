# 0238: A text, not a report, written to the person who reads it

Date: 2026-12-13. Status: accepted. Builds on 0230 (texting for the house).

Approvals request 73, a gift-ideas text to Rosa, was approved and sent, and it
was wrong twice over: it talked about Rosa ("Ideas for her dad", "she would
need to", "If she wants just one gift") instead of to her, and it read as a
research report: seven numbered items, "Best first:", "This is the top pick",
a note on which shop stocks what, "I haven't checked prices or stock, so all
figures are rough", about 1,400 characters. Request 71 was a send_imessage
with only `{"query": "x"}`, which reached an approval card.

Spec: the texting skill says to write to the reader in the second person and
in a text register (short, in sentences, two or three picks, no list, no
headings, no method notes, under about 400 characters, more goes to Mr Nair in
the chat), with bad and good pairs from request 73 and for "tell her X". The
gate refuses, before any card, a send with no `to`/`chat_id` or no `body`, and
a draft that reads as a report or as talk about its one recipient, with a
plain reason the model sees so it rewrites. Files: `skills/texting/SKILL.md`,
`estate/tools/imessage.py`, `evals/rosa_fixture.py`,
`evals/deterministic/test_texting_register.py`,
`evals/judge/test_texting_register.py`. Done means the request 73 body is
refused, the good example passes, and `{"query": "x"}` queues nothing.

## Chosen

- `imessage.refusal()`, which the approval gate already calls for every
  send_imessage (Alfred's turns and Fox's and Donna's talk hooks alike),
  checks in order: `to` or `chat_id`, and `body` (else `NO_SEND`, naming what
  it was called with); speaking as the owner (0230); then
  `register_problem()` (else `REGISTER`).
- `register_problem()` refuses a list of more than three items (four or more
  bullet lines, or the numbers 1 to 4 all present), a report phrase ("best
  first", "top pick", "I haven't checked", "figures are rough"), and, for a
  send to one person only, the recipient written about as "her".
- The third-person rule is narrow: it needs two "her"/"she" phrases from a
  short list ("her dad", "she would", "if she wants", "tell her", "ideas for
  her"), at least one of them a phrase that only fits the reader ("ideas for
  her", "tell her", "ask her"), and no "you" anywhere in the text. A text
  about another woman ("she'll come and she needs a lift"), or one that also
  speaks to the reader, goes through.
- Report phrases are anchored to how a report says them ("Best first:",
  "This is the top pick", "I haven't checked prices"), so "my top pick for
  Saturday" is not refused.
- The 400-character length is in the skill and the refusal's wording, not
  enforced by code: a long text in sentences, written to the reader, is
  allowed. Mr Nair's own messages can run long, and a hard cut would refuse
  a real reply.

## Why

The gate is the one place every send passes before a card, so one function
covers all three texters, and `approvals.py` needs no change. A list, a report
phrase and a missing argument are things code sees reliably. "Her" is not:
code cannot know who "her" is. Requiring two phrases and no "you" catches
request 73 and "tell her he is late and she should start" while letting
ordinary texts about other people through; the evals pin six of those.

## Second choice

Pass the owner's instruction to the check and refuse "her" only when he used
"her" for the recipient. Truer, but the gate's `refusal()` sees only the
arguments, and threading the instruction through needs `approvals.py`, which
another job holds. A male recipient written about as "he" is not caught by
code at all, because "he" is usually Mr Nair; the skill and the judge eval
(`evals/judge/test_texting_register.py`) cover it.
