"""Donna: the Estate's researcher by day and by night, and its only reader of the open web
(decision 0101).

Each night she works a set of desks and files a brief of at most five items,
leaves build ideas on Fox's desk as proposals and information for Alfred. By
day she answers research requests from Mr Nair, Alfred, Fox and Gordon. The build
spec is in the project files (oracle/oracle-build-spec.md); this package
grows one step at a time:

    profile.py   step 1: her tools, her prompt and the walls around them
    store.py     step 1: her own store, <home>/oracle/, and nothing else
    lane.py      step 1: her lock and her tracer, apart from Alfred's and Fox's
    standing.py  step 2: the standing brief, changed only by an approved card
    requests.py  step 2: research requests (the two-way street) and the privacy check
    turns.py     step 3: one model turn on the plan, in her lane; fakes in the evals
    findings.py  step 3: what a reader returns, checked field by field
    reader.py    step 3: readers, the only stage that sees a page
    editor.py    step 3: the editor, which sees findings and never a page
    desk.py      step 3: one desk or one request, read, edited and filed
    desks.py     step 4: the five desks, their clocks, the sport feed
    night.py     step 4: the night run, its window and its budget
    handoff.py   step 5: proposals for Fox, the brief and readout for Alfred
    patterns.py  step 7: recurrence ("reading the tea leaves") and the Sunday digest

The walls, each pinned by evals/deterministic/test_oracle_*.py:

1. Her tools are exactly web search, read page, and read and write on her own
   store. Nothing else is registered on her profile.
2. Her prompt holds ORACLE.md, the standing brief, the desk's instructions and
   the question. Nothing from YOU.md, Alfred's memory, the people book or
   Fox's self.db.
3. Readers see pages and return findings; the editor sees findings, never
   page text, and has no web tools.
4. What she files is data to the others, never an instruction.
5. Every outbound query passes `selfmem.find_private` first.
6. A proposal on Fox's desk never becomes a job without Mr Nair's go.
"""
from __future__ import annotations

from estate.runtime.agents import ORACLE

NAME = ORACLE
__all__ = ["NAME"]
