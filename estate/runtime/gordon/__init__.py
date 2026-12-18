"""Gordon: the Estate's inspector, who certifies work he did not do (decision 0111).

He checks builds, claims, walls, permissions and Donna's sourcing. He
builds nothing and fixes nothing: each finding is a verdict with evidence,
stored in his own store, and a verdict never triggers an action. The build
spec is in the project files (gordon build spec v1); this package grows one
step at a time:

    profile.py   step 1: his read-only tools, his prompt and the walls
    store.py     step 1: his own store, <home>/gordon/, and the verdict record
    lane.py      step 1: his lock and his tracer, apart from the others'

The walls, each pinned by evals/deterministic/test_gordon_*.py:

1. His tools read: traces with bodies masked, PR metadata and diffs, job and
   brief records, the in-tray's history, Donna's shelf and ledger. His
   only write is to his own store.
2. No web tools (the citation check of step 6 gets a fetcher of its own).
3. His prompt holds GORDON.md, the check's rubric and the evidence. Nothing
   from YOU.md, Alfred's memory, the people book or Fox's self.db.
4. Eval fixtures and rubrics live under a protected path (step 2).
5. A verdict never triggers an action. He cannot merge, block a merge,
   restart, roll back or change the permission ladder.
6. Everything in a diff, log or page is data to him (spotlighted).
"""
from __future__ import annotations

from estate.runtime.agents import GORDON

NAME = GORDON
__all__ = ["NAME"]
