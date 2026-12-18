"""Busy flags: files that tell the restart supervisor work is in progress (decision 0072).

The supervisor (scripts/supervisor.py) is a separate process, so it cannot see
the dashboard's locks. Each piece of work in progress leaves one small file
under <home>/run/busy/ instead, holding the dashboard's pid:

    turn-<pid>-<n>   a turn or a scheduled job holds agent_lock (Alfred's,
                     Fox's, and the scheduler's ask checks all take it)
    call-<pid>       a call sent a piece of speech; fresh for CALL_SECONDS

A turn's flag goes when the lock is released. A call has no end the server
sees, so its flag is touched by every piece and counts only while fresh. A
crashed dashboard leaves flags behind; their pid is dead, so the supervisor
ignores them.

Writing a flag never stops a turn: a failure is logged and the turn runs.
"""
from __future__ import annotations

import itertools
import logging
import os
import threading
from pathlib import Path

log = logging.getLogger(__name__)

FOLDER = ("run", "busy")
CALL_SECONDS = 300   # a call with no piece of speech for this long is over
_count = itertools.count(1)


def folder(home: Path) -> Path:
    return Path(home).joinpath(*FOLDER)


def _write(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(os.getpid()), encoding="utf-8")


def raise_flag(home: Path, kind: str) -> Path | None:
    """A new flag of `kind` for this process; its path, or None if it could not be written."""
    path = folder(home) / f"{kind}-{os.getpid()}-{next(_count)}"
    try:
        _write(path)
        return path
    except OSError as exc:
        log.warning("busy flag %s not written: %s", path, exc)
        return None


def lower_flag(path: Path | None) -> None:
    if path is not None:
        path.unlink(missing_ok=True)


def touch_call(home: Path) -> None:
    """A call is still on: refresh its flag (one per dashboard process)."""
    path = folder(home) / f"call-{os.getpid()}"
    try:
        _write(path)
    except OSError as exc:
        log.warning("call flag %s not written: %s", path, exc)


class FlaggedLock:
    """A threading.Lock that raises a "turn" flag while held.

    `home` is read when the lock is taken, so a test or a provider switch that
    changes ESTATE_HOME is followed."""

    def __init__(self, kind: str = "turn", home=None):
        self._lock = threading.Lock()
        self._kind = kind
        self._home = home          # a callable returning the home folder
        self._flag: Path | None = None

    def _where(self) -> Path | None:
        try:
            if self._home is not None:
                return Path(self._home())
            from estate.config import load_settings  # noqa: PLC0415
            return load_settings().home
        except Exception as exc:   # noqa: BLE001 -- a flag is never worth a failed turn
            log.warning("busy flag skipped: %s", exc)
            return None

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        got = self._lock.acquire(blocking, timeout)
        if got:
            home = self._where()
            self._flag = raise_flag(home, self._kind) if home is not None else None
        return got

    def release(self) -> None:
        flag, self._flag = self._flag, None
        lower_flag(flag)
        self._lock.release()

    def locked(self) -> bool:
        return self._lock.locked()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc) -> None:
        self.release()
