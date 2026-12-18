# 0017: The gateway: limits, one turn per message, trust, one event schema, identity

**Status:** built on `alfred/scoreboard`, 2026-12-08, waiting for the owner's review.

## Spec

Every channel (terminal, voice, dashboard, phone, Discord, WhatsApp) reaches
Alfred through `Alfred.respond(source=...)`; the dashboard and the phone also go
through `dashboard.chat_stream`. This turn puts one front door in front of
those two places, `estate/gateway/door.py`, and makes it:

1. cap one message's size and each channel's messages per minute, answering
   over-limit input with a sentence (in `respond`, so every channel gets it);
2. answer a message once when it repeats an idempotency key, or the same text
   within 10 seconds, and queue a second message while a turn runs in the same
   session, telling the sender its place (in `chat_stream`);
3. tag every turn with its channel and trust (owner on the Mac, owner on the
   phone, external) on the trace and the receipt;
4. name the stream events every channel sees in one table (turn.start,
   item.delta, tool.start, approval.request, turn.end, plus turn.queued for
   item 2), with an eval that the dashboard, phone and terminal use those names;
5. keep an identity map, (channel, handle) to person, in state.db, set by a
   pairing code, so the owner on the phone and on the Mac is one person.

Files: `estate/gateway/door.py` (new), `estate/app.py`, `estate/ops/dashboard.py`,
`estate/ops/phone.py`, `estate/ops/receipt.py`, `estate/gateway/cli.py`,
`estate/gateway/discord.py`, `estate/runtime/secrets_guard.py`, `estate/db.py`,
`estate/__main__.py`. Done means each item has a deterministic eval and the
full `make eval` passes.

## Chosen

One module, `estate/gateway/door.py`, holds the limits, the de-duplication,
the queue, the trust table, the event names and the identity map. The checks
sit in the two places every message already passes (`respond` and
`chat_stream`), so no channel can skip them by having its own code path.

## Why

Each gateway had its own guard or none: Discord a per-hour spend stop, the
phone a key, the rest nothing. Putting the checks at the choke points means one
eval per check covers every channel, and a new channel gets them for free.

## Second choice

A check in each gateway (dashboard handler, phone door, Discord, WhatsApp,
terminal). Closer to each channel's own idiom, but five copies to keep in step,
and the terminal and voice gateways would have been easy to forget.

## Before and after

Each before figure is the code at the start of the turn (`4c59963`), read
from the code and confirmed by the new eval failing or being impossible there.

| Item | Before | After | Why this design, and what it gains |
|---|---|---|---|
| 1. Input limits | 0 of 6 channels capped a message's size; 0 had a per-minute rate (Discord had a silent per-hour spend stop) | 6 of 6: 8,000 characters and 20 messages a minute per channel, answered with a sentence and no model call | In `respond`, the one place every channel passes; Discord's hourly stop now reuses the same `Window` |
| 2. Repeats and queue | The same message sent twice ran 2 turns; a second message waited on a lock with no word | 1 turn, the repeat gets the first copy's reply marked `duplicate`; a second message gets a `queued` event with its place (1) | In `chat_stream`, which the dashboard and phone share; a waiting repeat gets the real answer rather than an error, so a retried send is safe |
| 3. Trust tag | 0 turns carried channel and trust on the receipt or as a trace event (chat_log had `source` only) | every turn: a `channel` event and a receipt `channel` field, owner-mac, owner-phone or external | Derived from the source, so no channel can claim more trust than its door gives |
| 4. Event schema | 0 shared names: the dashboard and phone sent the harness's kinds, the terminal sent none | 1 table, `door.EVENTS`, 6 names; the dashboard, phone and terminal send the same sequence for the same turn | An `event` field added beside `kind`, so the dashboard's own JavaScript is untouched; renaming the kinds would have broken it |
| 5. Identity map | no table; a phone turn and a Mac turn had no person | `identities` in state.db; after one `/pair`, both turns read `owner` on the receipt and in chat_log meta | A code, not a config line, so only someone at the Mac can link a handle |

Eval counts: 2,327 passed before, 2,349 after, 0 failed.

## Left open

- "One person to memory" goes as far as the receipt and chat_log meta: the
  facts store is not yet split or filtered by person.
- WhatsApp does not pass a handle yet, so it cannot be paired; Discord and the
  phone can.
- The phone's JavaScript does not send an `idempotency_key`; its double taps
  are caught by the same-text rule.
- The new `event` field is unread by the dashboard's JavaScript, which still
  reads `kind`.
- The queue counts turns per session, but the lock is global: a turn behind a
  scheduled check or another session's turn waits without a `queued` event.
- The rate is per channel, not per sender: with no Discord allowlist, one
  stranger can spend Discord's 20 a minute and keep the owner waiting there.
- `tool.start` means a call passed the secrets check. A call the charter
  refuses or the approval gate holds has still "started"; its refusal or
  `approval.request` follows.

## Review

The reviewer found three bugs, fixed with evals in the last commit: a failed
or refused first copy held its idempotency key for an hour; the harness's own
sources (Memory arena, Compare, brief) were rate limited and tagged external;
and `redeem` could let one code bind two handles. It also asked for a lockout
after wrong codes (5 wrong codes now drop every live code), the code kept out
of the gateway's terminal log, and `tool.start` on the plan route too.
