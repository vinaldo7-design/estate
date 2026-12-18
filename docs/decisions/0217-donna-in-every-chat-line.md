# 0217: Donna in every chat line

The owner saw Donna's messages headed "oracle" on the phone's Estate chat, and
one card carried "[oracle wildcards] <<<BEGIN DATA from iMessage..." and a raw
JSON list of topics. Three causes:

1. The phone's name map (`PH_EST_NAMES`) has `donna` but not `oracle`, the key
   Donna's lines are stored under, so it printed the key.
2. Donna's own lane turns (readers, editor, wild cards) are traced with no
   channel, so `command._owner_turn` took them for the owner's turns and put the
   prompt (the spotlighted chats) and the reply (JSON) in the channel.
3. Nothing cleaned a line's text of data wrappers or JSON before it was shown.

## Chosen

- `command.display_name(key)` is the one display-name map; every channel line
  carries `name` and `to_name` from it, so old `oracle` rows read "Donna". The
  phone and the desktop draw `name` first.
- A Donna lane turn (its `turn_start` carries the `oracle` label, or its message
  starts `[oracle ...]` / `[Donna ...]`) never makes a "you" line. Only the wild
  cards make a line, Donna to you, one sentence per card:
  "Wild card: <topic>, <angle>". Readers and the editor make none: their work
  reaches the chat as the brief line from groupchat.
- `command.chat_text` strips `<<<BEGIN DATA ... >>>` blocks and lane tags and
  empties a text that is a JSON list or object. Every line, owner's or
  groupchat's, passes through it before it is shortened.
- The trace label becomes `[Donna <label>]`.
- Test: `evals/deterministic/test_chat_donna.py`.

## Why

The display map fixes old rows and new ones alike without rewriting the store.
Renaming the stored key `oracle` would touch the store folder `<home>/oracle/`,
`oracle.db`, the estate log's visibility wall, `stop.ORACLE`, the voice routes
and every reader of old traces; each would have to accept both keys. That is a
migration, not a rename, and decision 0216 already chose to keep the key.

## Second choice

Rewrite the stored agent id to `donna` in traces, chat_log and the estate log,
with a one-off migration of runtime data. Declined here: it needs the owner's
leave to touch runtime data (hard rule 1) and touches files outside this job.

## Internal keys kept as `oracle`

The agent id in traces, the estate log and chat_log `source`; `<home>/oracle/`
and `oracle.db`; the package `estate/runtime/oracle/`; `/api/voice/oracle`;
`stop.ORACLE`; the tools `ask_oracle`, `oracle_results`, `oracle_brief`; thread
names `oracle-day` and `oracle-night`; the scheduler finding id `oracle-brief:`;
CSS `data-agent="oracle"` selectors. None is shown to the owner as text.
