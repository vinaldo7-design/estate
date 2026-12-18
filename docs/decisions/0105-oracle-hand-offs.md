# 0105: The Oracle, step 5 of 7: hand-offs

Date: 2026-12-11. Built by Claude Code from the Oracle build spec.

## Frame

What she finds is for the others: build ideas for Fox, the morning brief for Alfred to read to Mr Nair, and answers to whoever asked. All of it is web-derived, so all of it travels as data.

## Chosen

- **Proposals for Fox.** After each night, the Estate desk's items (briefed, or shelved with a score) become rows in her `proposals` table, one per link, filed once. Fox's overnight audit (`audit.run`) adds a section listing them inside a data block, after his own proposals, with a line that they are not jobs. They never become audit proposals with a draft brief, and no module of hers touches the job board (wall 6, pinned by an AST check).
- **`oracle_brief` for Alfred.** It returns the newest brief: a readout composed by code (under 400 words, about three minutes spoken, each item its headline, why it matters and what it rests on), then the items with their links, all in a data block. Alfred reads it in his own voice; "more on item three" is an `ask_oracle` with kind now.
- **Private items by channel.** `fox_desk.Turn` now carries the turn's source, which `Alfred.respond` already knows. A private item is shown only when that source's trust is the owner's (the Mac or his phone); anywhere else the readout says how many were held back.
- **The two-way street, wired.** Alfred and Fox each hold `ask_oracle` and `oracle_results`, asking as "alfred" and "fox".

## Why

A readout composed by code has a word count a test can hold, and it cannot pick up an instruction from a page. Alfred's model still speaks it, so it sounds like him.

## Second choice

Give Alfred her items and let his model compose the readout. Rejected: the word cap would be a request, not a fact, and the items' page-derived words would sit in his reasoning without a data marker around his output.

## Done means

`evals/deterministic/test_oracle_handoff.py` passes: wall 4 (Alfred's brief is in a data block and none of it reaches his prompt), wall 6 (proposals never become jobs; no module of hers touches the job board), proposals filed once and shown in Fox's audit as data, private items off shared channels, the turn's channel is noted, the readout stays under its cap and says what each item rests on. `make eval` shows no new failure. Alfred's config hash pin moves on purpose (`91c78dea269d`), and the tool lists in `test_fox` and `test_health` gain the two request tools.

## Out of scope

Speaking the readout with the call greeting, and pages (step 6). Fox's build turns keep their own researcher subagent: the spec says Fox's audit stops using his own web reader, but his audit already reads no web, and taking the researcher out of his builds changes Fox, which waits for Mr Nair's word.
