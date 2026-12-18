# Fox baseline (Phase 1, decision 0072)

Date: 2026-12-10, measured on branch `claude/project-thread-yhmc9f` at
9cab493 plus this change. Later phases are measured against these numbers.

## What could not be measured, and why

The brief asked for the last 10 workshop turns from `~/.estate/traces` and
the runner logs in `/private/tmp/claude-501/s/963137732542/scratchpad/logs`.
Neither could be read: the workshop hook refuses every path outside the
workshop copy, for Read, Glob and Bash alike ("paths must stay inside the
workshop copy"). So this report has **no per-turn numbers**: no steps,
minutes, full eval runs or output tokens for real turns. None are guessed.

To fill that table, run this in the live checkout, where the trace is
readable:

    make workshop-stats          # steps, minutes, evals per workshop turn

The Workshop stats page shows the same table. Paste its last 10 rows into
the table below and commit it as the baseline.

| Turn | Prompt tokens | Steps | Minutes | Full `make eval` runs | Output tokens |
|---|---|---|---|---|---|
| (not readable from the workshop) | | | | | |

## What was measured: the always-loaded prompt, block by block

Measured from the code with `estate.ops.manifest.estimate` (characters / 4,
rounded up per block). That is the harness's own estimate, the one the
context ledger and the 6,000-token cap use. It is not a tokenizer count.
Claude Code's built-in tool definitions, which the SDK adds on both routes,
are not in the system prompt and are not counted here.

### A workshop turn (`/workshop`, before this change)

| Block | Tokens | Characters |
|---|---:|---:|
| Workshop note (`workshop.system_note`) | 491 | 1,961 |
| Self card and playbook (`self_card.note`) | 556 | 2,221 |
| Code map, 4 names a module, no budget (`code_map.note`) | 5,143 | 20,571 |
| **Coding blocks** | **6,190** | |
| Alfred's tool definitions, default registry (18 tools) | 2,887 | 11,548 |
| **Coding blocks plus tools** | **9,077** | |

A workshop turn also carried Alfred's persona (SOUL.md), the owner's
YOU.md (capped at 1,200 tokens, decision 0068), memory hits and skills. Those
depend on the owner's own files and memory, which the workshop cannot read,
so they are not measured. With more integrations on, the registry holds up to
28 tools, and the tool block grows with it.

### Fox's turn (`/fox`, this change)

| Block | Tokens | Characters |
|---|---:|---:|
| FOX.md, shipped default (cap 500) | 218 | 869 |
| Workshop note | 491 | 1,961 |
| Self card and playbook | 556 | 2,221 |
| Code map, 2 names a module, cut to the room left | about 4,620 | |
| **System prompt before the brief** | **5,885** | 23,539 |
| Alfred's tools | 0 | |
| The brief (cap 1,500) | the owner's message | |

The map's figure is the total less the other three blocks.

### The comparison

- Fox's prompt before the brief: **5,885**, under the 6,000 cap (decision
  0071 holds it there by construction).
- A workshop turn's coding blocks and tools alone: **9,077**, before SOUL.md,
  YOU.md, memory and skills.
- So Fox starts each build at least **3,192 tokens (35%) lighter**, and
  carries nothing about the owner's life.

## state.db and WAL

`estate/db.py` `connect()` opens `<home>/state.db`, sets
`PRAGMA busy_timeout=3000`, and never sets `journal_mode`. No other module
sets it. A state.db created by this code is therefore in SQLite's default
rollback-journal mode (`delete`), **not WAL**. The journal mode is stored in
the file, so a live file someone switched by hand would stay WAL. The live
`~/.estate/state.db` could not be opened from the workshop to confirm.
To check it on the Mac:

    sqlite3 ~/.estate/state.db 'PRAGMA journal_mode;'

Phase 2 runs two agents at once, and that is where WAL is worth turning on
(one PRAGMA in `connect()`, with an eval).
