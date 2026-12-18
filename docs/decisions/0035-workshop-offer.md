# 0035: Code work asked for in chat gets an offer, not a turn

**Date:** 2026-12-08

## Why

An ordinary chat turn has no files and no shell. On 2026-12-08 Vinay asked in
the dashboard chat to start piece 1 of a project. A whole Opus turn ran,
checked two things, and ended by asking him to send the message again with
`/workshop` in front. He asked for the switch to be offered instead, and never
made by Alfred on his own.

## Chosen

`estate/runtime/workshop_offer.py`, called from `dashboard.chat_stream` before
a turn runs.

1. **Plain rules, no model call.** `asks(message)` looks for a verb of doing
   (fix, build, run, add, edit...) with a thing in code at most six words
   after it (bug, evals, test, file, `piece 2`, `alfred/...`, `name.py`). A
   message that starts as a question (what, why, how...) is answered, not
   offered. Calendar events, notes and memories are not things in code.
2. **One line, two buttons.** The chat answers at once with "That's workshop
   work, sir. Shall I start it?". Yes sends `/workshop <message>`. No sends
   the message again with `plain`, which runs an ordinary turn and is not
   checked again. Either press removes the buttons.
3. **Typed dashboard chat only.** A call (Mac call mode, the phone app) and
   any other channel run the turn as before: there is no button to press.
4. **Nothing is stored for the offer.** The message is kept when it runs,
   after Yes or No.

## Second choice

Let the model decide, with a tool it calls to make the offer. Rejected: the
whole cost of the turn this saves would be spent deciding, and the rule is
easy to read and to test. A miss costs what it cost before; a false offer
costs one press of No.

## Risks

- A message that names a tool or a view in passing ("write a note about the
  search tool") is offered. No answers it.
- The rules are English only.

The evals are `evals/deterministic/test_workshop_offer.py`.
