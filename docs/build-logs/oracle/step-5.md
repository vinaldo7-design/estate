# Oracle build log, step 5: hand-offs

Built by Claude Code on 11 Dec 2026, 03:45 to 04:20 SGT, stacked on step 4. Decision 0105. Held as a draft until Fox's Estate pages merge, because it touches Alfred's tool list.

## Goal

Hand her work on as data: proposals to Fox's desk, the brief and a spoken readout for Alfred, and the request tools in both their hands.

## What changed, file by file

- `estate/runtime/oracle/handoff.py` (new): `propose_from_night`, `proposals`, `audit_section`, `newest_brief`, `readout`, `brief_text`, `brief_tool`.
- `estate/runtime/oracle/night.py`: files proposals after each night.
- `estate/runtime/oracle/desk.py`: no doubled full stop after a confidence note (seen in the first real brief).
- `estate/tools/__init__.py`: Alfred gains `oracle_brief`, `ask_oracle`, `oracle_results`.
- `estate/runtime/fox.py`: Fox gains `ask_oracle`, `oracle_results`.
- `estate/tools/fox_desk.py` and `estate/app.py`: the turn's source is noted for the desk.
- `estate/runtime/audit.py`: the Oracle's proposals section.
- `estate/ops/interchange.py`, `estate/ops/corpus.py`: stations, legs and sources for the three tools.
- Evals: `test_alfred_unchanged_by_fox.py` pin, `test_fox.py` and `test_health.py` tool lists, new `test_oracle_handoff.py`.
- Docs: decision 0105, PORT_LOG, architecture.

## Decisions and why

- **The readout is written by code**, so its word cap is a fact and a page cannot speak through it.
- **The channel comes from the turn**, not from the model: private items are shown only on Mr Nair's own doors.
- **Her proposals sit in Fox's audit as data**, after his own, never as his proposals with a draft brief, so nothing of hers can become a `/fox` line by copy and paste of a draft.

## Tried and dropped

- Moving Fox's web research to her now. Left for Mr Nair's word (see open questions).

## Tests

- Before: 3,581 passed.
- After: 3,591 passed; new `test_oracle_handoff.py`, 10 tests (listed in decision 0105).

## The first real night

Run by hand from the build worktree against `~/.alfred` at 03:35 SGT, before this step: 5 briefed, 26 shelved, 273,201 tokens of a 30,000,000 budget, 119 seconds. Desks: Estate, AI research, Sport and News ran; Career off. The brief is at `~/.alfred/oracle/briefs/2026-12-11.md`.

## Review verdict

Self-checked. Awaiting Mr Nair's "ship", after the Estate pages.

## Minutes and tokens

About 35 minutes. Tokens not metered.

## Open questions

- Should Fox's build turns stop using their own researcher subagent and ask the Oracle instead? The spec says so for his audit; his audit reads no web today.
- Speaking the readout with Alfred's morning greeting on a call needs the call page, which is Fox's Estate work tonight.
