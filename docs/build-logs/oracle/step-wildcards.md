# Oracle build log: wild cards from the owner's chats

## Goal

Mr Nair asked that Alfred pass the Oracle themes he discusses with family and friends on iMessage and WhatsApp, so she can research them and he learns more.

## What changed, file by file

- `estate/runtime/oracle/wildcards.py`, new: gathers the newest conversations through Alfred's read-only chat tools, runs one spotting turn with no tools, checks each topic, files it as a request from Alfred and keeps a record of the day. It also builds the brief's "Wild cards" section.
- `estate/runtime/oracle/night.py`: the brief gets the "Wild cards" section.
- `estate/runtime/scheduler.py`: a new built-in, `oracle_wildcards`, runs hourly and acts once an evening.
- `evals/deterministic/test_oracle_wildcards.py`, new: 12 tests.
- Docs: decision 0108, PORT_LOG, architecture.

## Decisions and why

- **Topics cross; chats do not.** The spotting turn has no tools, and its reply is parsed to topic strings only.
- **The checks are made by code.** A contact-name word drops a topic, then the standard outbound privacy check runs. A canary test proves no chat text reaches her store.
- **Rate.** At most two a day; no repeat within 30 days. An off switch is in the environment.

## Tried and dropped

- Matching contact names as whole tokens with apostrophes kept, which let "Priya's" through. It now matches letter runs, so the possessive is caught.

## Tests before and after

3,600 passed before; 3,612 after (12 new), with 225 skipped. Ruff is clean.

## Live check

From the build shell, neither chat database could be opened (no Full Disk Access), so `gather()` returned nothing and no model was called. Alfred's traces from 9 Dec show his own process reading Messages, and also a "WhatsApp is not installed" answer. Not yet run against real chats.

## Review verdict

Self-reviewed against the walls. Gordon's injection drills do not cover the spotting turn yet.

## Minutes and tokens

About 25 minutes; no model tokens (fakes only).

## Open questions

- Should wild cards also draw on email? He named only chats, so it reads only chats.
