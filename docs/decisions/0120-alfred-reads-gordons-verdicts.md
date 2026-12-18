# 0120: Alfred reads Gordon's verdicts

Date: 2026-12-11. Built by Claude Code at Mr Nair's request.

## Frame

Alfred could read Selina's brief and Fox's job board, but nothing of Gordon's. Asked "what did Gordon find?", he had no answer. Mr Nair asked for the four to be peers.

## Chosen

- **One read-only tool, `gordon_verdicts`.** It returns the newest verdict for each thing Gordon checks, failing ones with their evidence, inside data markers. `show: fail` lists only the failing ones.
- **Labelled private and untrusted.** A verdict may quote a diff, a log or a page, and it describes Alfred's own day.
- **Nothing else.** Alfred cannot clear, answer or start a check. Gordon still calls nobody and nobody calls him.

## Why

A verdict is information for Mr Nair, and Alfred is who he asks. A read costs Gordon's walls nothing: the tool never writes to his store, and a test checks the database is byte for byte unchanged after a read.

## Second choice

Put a summary of the verdicts in Alfred's prompt each turn. It would cost tokens on every turn for something asked about rarely, and it would put text quoted from diffs into his system prompt.
