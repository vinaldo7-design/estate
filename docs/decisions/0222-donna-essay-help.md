# 0222: Donna helps with the Substack essays

Status: accepted, 2026-12-13

## Context

In his interview of 2026-12-13 Mr Nair gave Donna a new job: helping him
write his Substack essays. Her persona (`estate/runtime/personas/ORACLE.md`)
loads on talk turns only and is capped at 500 tokens. The "names and forms of
address" job has shipped: its line is the last line of the persona.

Spec: add one line to ORACLE.md saying she helps Vinny with his Substack
essays by finding and checking sources, pressure-testing the argument and
suggesting structure; she does not ghost-write in his voice unless he asks;
every quote she offers is checked word for word against its source. The
shipped Donna persona's hash joins `OLD_DEFAULTS` in `estate/runtime/agents.py`
so an unedited copy in `~/.estate/agents/oracle/` is refreshed and an edited
one is left alone. `docs/architecture.md` says the same. No new tool,
dependency or web access. Done: `evals/deterministic/test_donna_essays.py`
pins the line, the cap and the refresh.

## Chosen

One persona line, placed before the address line, and a paragraph in the
architecture doc. The roster (`roster.py`) is left as it is.

## Why

The job is a way of working, not a new capability: her existing web tools
already find and read sources. A persona line is the leanest place that her
talk turns read. A roster clause was tried and dropped: the roster is part of
Alfred's and Fox's prompts, pinned in test_oracle_profile.py, and changing
their prompts for Donna's job is outside this brief. Her desk, store page and
donna.js list no jobs, so they need no change.

## Second choice

A skill file or a separate "essay desk" in `estate/runtime/oracle/`. Declined:
desks are for her night and day runs, not for talk, and a new desk would add
code and prompt weight for what one sentence carries.
