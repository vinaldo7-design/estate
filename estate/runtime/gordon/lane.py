"""Gordon's lane: his own lock and his own tracer (decision 0111).

His runs hold gordon_lock, never Alfred's agent_lock, Fox's fox_lock or the
Donna's oracle_lock, so an inspection never waits on a chat or a build and
never holds one up. The lock raises a "turn" busy flag (estate/runtime/busy.py),
so the restart supervisor waits for a run to finish rather than cutting it
off. Every trace line his runs write says agent "gordon".
"""
from __future__ import annotations

from estate.runtime.agents import GORDON
from estate.runtime.busy import FlaggedLock

gordon_lock = FlaggedLock("turn")
_tracer = None


def tracer():
    """His own Tracer, on the same day files as the others, labelled his."""
    global _tracer
    if _tracer is None:
        from estate.config import load_settings  # noqa: PLC0415
        from estate.ops.tracing import Tracer  # noqa: PLC0415

        _tracer = Tracer(load_settings())
        _tracer.agent = GORDON
    return _tracer
