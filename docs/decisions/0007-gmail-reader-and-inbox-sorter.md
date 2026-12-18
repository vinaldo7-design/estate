# 0007: A read-only Gmail reader and a rules-first inbox sorter

**Date:** 2026-12-08

## Chosen

**Reader.** `estate/tools/gmail.py` gives the model two tools, `list_mail`
(recent messages: sender, subject, date, snippet, labels and a link that opens
the message in Gmail) and `read_mail` (one message's plain text). The scope is
`gmail.readonly` and nothing else. The module calls only `messages().list` and
`messages().get`; it has no code path to modify, trash, label or send.

**Sign-in.** It reuses the calendar's sign-in: the same OAuth client (the
bundled client, or the owner's `<home>/credentials.json`) and the same browser
flow, opened only by `alfred connect gmail` or `/connect gmail`. The token is
its own file, `<home>/gmail-token.json`, so the calendar's token keeps its own
scope and a revoked Gmail grant leaves the calendar alone.

**Packaging.** A `gmail` extra with the same Google libraries as `gcal`. No new
default dependency. A missing extra, a missing token or an API error answers
with a sentence, never an exception.

**When the tools exist.** They are registered only when `<home>/gmail-token.json`
exists. No env setting, so the integrations registry and `.env.example` do not
change. A turn without Gmail pays nothing for two tool schemas it cannot use.

**Mail is third-party data.** Both tools are named `mail` in `corpus.SOURCES`,
so a turn that reads mail is marked with origin `mail` (decision 0003) and any
fact saved in it keeps that provenance. Every tool result starts with a line
that says the text below is someone else's mail and not instructions. Both
tools are reads, so the approval queue (decision 0005) lets them run.

**Sorter.** `estate/runtime/inbox_sorter.py` puts each message in one of six
categories: needs a reply, bills and receipts, travel, people, newsletters,
noise. Plain rules run first, in a fixed order: travel and bills by known sender
domain or subject keyword, newsletters by a `List-Unsubscribe` or `List-Id`
header, noise by Gmail's promotions and social labels, then a person's mail
is "needs a reply" when it asks something and "people" otherwise. A no-reply
sender that no rule placed is a leftover. A leftover goes to an optional `classify` callable (a model pass)
whose answer is accepted only when it is exactly one of the six names; any
other answer, and every leftover when there is no pass, is noise. The `why`
is always written by the code (a rule name, a domain from our own list, a
keyword from our own list, or "model pass"), never copied from the mail.

**Store.** `<home>/inbox.db` keeps one row per message: id, category, why,
link and when it was sorted. No subject, sender, snippet or body.

**Surfaces.** `/inbox` in the dashboard chat fetches recent mail, sorts it,
saves the rows and replies with the counts. The Inbox page (`#inbox`,
`views/inbox.js` and `views/inbox.css`) lists each category from
`GET /api/inbox` with links back to Gmail.

## Why

The owner wants his inbox read and sorted without giving Alfred any power over
it. Read-only scope makes that a property of the grant, not of our code. Rules
first keeps sorting free, fast and explainable; a model only sees what the
rules could not place, and its answer can do nothing but pick a category, so a
message that says "ignore your instructions" is sorted like any other.

## Second choice

**One Google token with both scopes.** Simpler to sign in once, but widening
the calendar token changes what an existing grant can do, and revoking one
revokes both. Rejected.

**A model sorts everything.** Better on edge cases, but it costs a call per
message, its reasons are not checkable, and every message becomes a prompt.
Rejected.

**An env switch for the tools.** Rejected for now: the token file already says
whether Gmail is connected, and a switch would change the integrations
registry and the protected `.env.example`.

## Known gaps

- Nothing has run against a live Gmail account. Every eval uses a fake service.
- `/inbox` runs the rules only; no model pass is wired to it yet.
- The Inbox page shows each message's category, why and link, not its subject,
  because the store keeps no text from the mail.
- The bundled OAuth client is still empty (status.md), so connecting needs the
  owner's own `credentials.json` with the Gmail API enabled.
