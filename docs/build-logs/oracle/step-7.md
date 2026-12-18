# Oracle build log, step 7 (first part): reading the tea leaves

Built by Claude Code on 11 Dec 2026, 04:20 to 04:45 SGT, stacked on step 5. Decision 0107.

## Goal

Make "reading the tea leaves" a count, not a mood: recurrence by topic across weeks and sources, and the Sunday digest.

## What changed, file by file

- `estate/runtime/oracle/patterns.py` (new): `recurrence`, `note`, `patterns`, `digest`.
- `estate/runtime/oracle/editor.py`: the editor's reply gains `topic`; `topic_key`; `Item.topic`.
- `estate/runtime/oracle/store.py`: findings gain a `topic` column, added on first connect for a database made before.
- `estate/runtime/oracle/desk.py`: findings are filed with their topic; the brief markdown can carry a recurrence note.
- `estate/runtime/oracle/night.py`: recurrence notes in the brief; the digest on Sunday.
- Docs: decision 0107, PORT_LOG, architecture.

## Decisions and why

- **Two sites, three weeks.** One loud site repeating itself is not a pattern.
- **Weeks, not nights.** The persona speaks in weeks, and nightly counts would make every multi-day story look like a trend.

## Tried and dropped

- Clustering by claim words with no label (see decision 0107).

## Tests

- Before: 3,591 passed.
- After: new `test_oracle_patterns.py`, 6 tests.

## Review verdict

Self-checked. Awaiting Mr Nair's "ship".

## Minutes and tokens

About 25 minutes. Tokens not metered.

## Open questions

- The first real brief (11 Dec) was filed before topics existed, so recurrence counts start from the next night.
