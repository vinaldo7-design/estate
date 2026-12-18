# 0073: /workshop is retired; Fox is the only builder

Date: 2026-12-10. Written and built by Claude Code, not Fox. Mr Nair had asked for speed, and allowed Claude Code to build directly where Fox's route is slow.

## The task

Fox's Phase 1 (decision 0072) left the `/workshop` door open. Section 5 of the protected `evals/deterministic/test_workshop.py` pinned it, and Fox may not edit protected files. This change closes the door, updates that test, and drops the expected-failure mark in `test_fox.py`.

## Chosen

`/workshop` still parses as a command, but the dashboard answers it with a short notice pointing to `/fox`, and starts no turn. `_chat_turn` loses its `workshop` flag, so no dashboard path passes `workshop=True` any more. The workshop module stays, because Fox's turn uses its hook, lock, note and subagents.

## Why

Plan section 1: Fox's first job removes /workshop, so that a single builder holds the code. A notice beats silence for anyone who still types the old command.

## Second choice

Making `/workshop` an alias for `/fox`. It lost because the plan retires the name, and an alias would keep two doors to the same builder.
