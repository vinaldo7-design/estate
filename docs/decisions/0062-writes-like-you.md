# 0062: Writes like you

**Date:** 2026-12-09

Rank 10 of the owner's second-you list (2026-12-09). When Alfred drafts a
message for the owner to send, the draft should read as the owner's, not as
Alfred's. A small style profile is built from text the owner wrote himself, and
a short block made from it joins the prompt only on a drafting turn.

## What it does

- **The profile.** `estate/memory/writing_style.py` reads the owner's own
  messages to Alfred (`chat_log` rows with `role = 'user'` from the cli,
  dashboard, phone and voice channels only, since Discord and WhatsApp can carry
  other people's messages and brief, scheduler and workshop rows are written
  by code; slash commands and pastes over 1,500 characters left out) and counts: the
  median and 90th percentile length in words, how often a message opens with a
  greeting and which, how often it ends with a sign-off and which, punctuation
  (em-dashes, exclamation and question marks, a closing full stop, a lowercase
  start, an ellipsis), the words he uses most, and the words on a short watch
  list (formal drafting words such as "regards" and "furthermore") that he
  never uses. Nothing is sent anywhere and no model is called.
- **Where it lives.** `~/.alfred/writing_style.json`. It is rebuilt only on
  demand: `alfred style rebuild`. `alfred style` prints the block a draft would
  get. Fewer than 5 messages builds nothing and says so.
- **When it is used.** `Session.build_system` adds the block, labelled
  `system.writing_style`, after the brain block and before the clock, only when
  `writing_style.is_drafting(message)` says the turn asks for a draft (draft,
  compose, send or write a message, reply to, write to, let someone know,
  message or text or email someone) and a profile exists. A damaged profile
  file gives no block rather than a broken turn. The block says it applies to the body passed to
  `send_message`, `draft_imessage` or `draft_whatsapp`, and that Alfred's own
  reply keeps his own voice. Every other turn's prompt is exactly what it was.
- Every write is to Alfred's own home, so none goes through the approval queue.
  The drafts themselves still do, as before.

Files: `estate/memory/writing_style.py`, `estate/runtime/session.py`,
`estate/__main__.py`, `docs/commands.md`, evals in
`evals/deterministic/test_writing_style.py`. Done means the profile builder is
pinned on fixture text, the block is pinned to drafting turns only, and
`make eval` is green.

## Chosen

A counted profile (stdlib only) in one JSON file, and a rule-based drafting
check in `build_system` that adds a short block on drafting turns only.

## Why

- The main turn writes every draft itself: `send_message`, `draft_imessage`
  and `draft_whatsapp` take the body as an argument and no code makes a
  separate drafting call. So the drafting prompt is the turn's prompt, and the
  only way to keep the profile out of Alfred's own replies is to add it on
  drafting turns alone, and to say in the block what it is for.
- Counting is deterministic, free, offline and testable on fixture text. A
  model-written description would cost a call per rebuild and could not be
  pinned by a 0/1 eval.
- A tool description is sent on every turn and is capped at 400 characters,
  so putting the profile there would put it in every prompt.

## Second choice

A separate drafting call: the turn asks a small model to write the body with
the profile, and the tool saves that. It keeps the profile out of the main
prompt entirely, but it is a second model call per draft, changes three tool
contracts, and the main turn would lose control of what it drafted. Rejected
on cost and footprint.

## Gaps

- Only chat with Alfred is read. Sent mail and the owner's iMessages are the
  better sources; `owner_texts` takes more sources when those readers can
  return the owner's own sent text.
- Chat with Alfred is instructions to a butler, not messages to friends, so
  greetings and sign-offs are rarer there than in real messages.
- The drafting check is a word rule: "text Sam" adds the block, a draft asked
  for in other words does not.
