# 0067: A memory approval says exactly what it is

**Date:** 2026-12-09

The owner was asked to approve "Delete fact 83" and could not tell what he was
approving.

## Chosen

`approvals.summary` writes a memory request out in full:

- `save_note`: `New fact (topic): "the whole fact"`.
- `manage_memory` delete: `Forget fact 83: "the whole fact"`, read from
  `state.db` (read only) when it is queued; `(no longer in memory)` if gone.
- `manage_memory` update: `Change fact 83 from "old" to "new"`.
- `update_soul`: `New standing rule: "the rule"`.

Each ends with `You said: "..."`, his message that led to it (the Gate's
`user_message`, up to 300 characters). These tools are capped at
`MEMORY_MAX` (900) instead of the usual 160, so nothing is cut. Other writes
keep their short line.

## Why

The summary is what both the dashboard's Approvals page and the phone's card
show, and the cards already wrap long text, so one change reaches both.

## Second choice

A separate detail panel per card with old, new and source as fields. Clearer
still, but two pages of new layout for the same words.

## Evals

`evals/deterministic/test_memory_cards.py`.
