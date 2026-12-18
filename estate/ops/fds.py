"""Open file descriptors: how many the process holds, and its limit (decision 0246).

On 2026-12-14 the dashboard ran out of file descriptors after about eleven
hours, and calls went silent. This module counts them cheaply (a listing of
/dev/fd, no psutil), warns in the log past 70% of the soft limit, and raises
the soft limit when the dashboard starts.
"""

from __future__ import annotations

import logging
import os

try:
    import resource
except ImportError:  # Windows has no resource module
    resource = None  # type: ignore[assignment]

log = logging.getLogger(__name__)

WARN_SHARE = 0.7
TARGET = 4096


def count() -> int | None:
    """How many file descriptors this process has open; None when unknown."""
    for path in ("/dev/fd", "/proc/self/fd"):
        try:
            return max(0, len(os.listdir(path)) - 1)   # the listing holds one itself
        except OSError:
            continue
    return None


def soft_limit() -> int | None:
    """The soft RLIMIT_NOFILE; None when it cannot be read or is unlimited."""
    if resource is None:
        return None
    try:
        soft, _hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    except (OSError, ValueError):
        return None
    return None if soft == resource.RLIM_INFINITY else int(soft)


def check(warn_at: float = WARN_SHARE) -> dict | None:
    """The open count, the limit and the share of it used. Logs a warning
    past `warn_at` of the soft limit. None when the count cannot be read."""
    n = count()
    if n is None:
        return None
    limit = soft_limit()
    share = round(n / limit, 3) if limit else None
    if share is not None and share >= warn_at:
        log.warning("open file descriptors at %d of %d (%.0f%%): something is leaking",
                    n, limit, share * 100)
    return {"open": n, "soft": limit, "share": share}


def raise_limit(target: int = TARGET) -> int | None:
    """Raise the soft RLIMIT_NOFILE to min(hard, target), never lowering it.
    Returns the soft limit after, or None when it cannot be read."""
    if resource is None:
        return None
    try:
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        want = target if hard == resource.RLIM_INFINITY else min(hard, target)
        if soft != resource.RLIM_INFINITY and soft < want:
            resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
            soft = want
    except (OSError, ValueError) as exc:
        log.warning("could not raise the open file limit: %s", exc)
    return soft_limit()
