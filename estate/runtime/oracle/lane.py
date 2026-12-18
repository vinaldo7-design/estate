"""Donna's lane: her own lock and her own tracer (decision 0101).

Her runs hold oracle_lock, never Alfred's agent_lock or Fox's fox_lock, so a
night run never waits on a chat or a build and never holds one up. The lock
raises a "turn" busy flag (estate/runtime/busy.py), so the restart supervisor
waits for a run to finish rather than cutting it off. Every trace line her
runs write says agent "oracle".
"""
from __future__ import annotations

from estate.runtime.agents import ORACLE
from estate.runtime.busy import FlaggedLock

oracle_lock = FlaggedLock("turn")
_tracer = None
# Who asked for the request now running, "" otherwise. Her usage rows carry it,
# so a request's tokens are counted against the asker (decision 0160). One
# value is enough: only the holder of oracle_lock runs.
asker = ""


def tracer():
    """Her own Tracer, on the same day files as the others, labelled hers."""
    global _tracer
    if _tracer is None:
        from estate.config import load_settings  # noqa: PLC0415
        from estate.ops.tracing import Tracer  # noqa: PLC0415

        _tracer = Tracer(load_settings())
        _tracer.agent = ORACLE
    return _tracer
