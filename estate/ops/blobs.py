"""Blob store: the text of every prompt block, kept once.

A context manifest (estate/ops/manifest.py) lists the blocks of one model
call but never holds their text: a 3,000-token SOUL.md would be copied into
every line. Each block's text is stored here instead, under a name made from
its own content, so the same text sent on forty calls is one small file.

    <home>/traces/blobs/<block_id>

`block_id` is the first 24 hex characters of the text's SHA-256. Files are
written once with mode 0600 (they hold prompt text, which can hold anything
the person said). Using a blob again refreshes its modified time, and
`sweep` deletes the ones no call has used for ESTATE_BLOB_RETENTION_DAYS.
A swept blob costs the dashboard that block's text, never a turn: the
manifest still shows its type, rule and size.
"""

from __future__ import annotations

import hashlib
import os
import re
import time
from pathlib import Path

ID_CHARS = 24
_BLOB_NAME = re.compile(rf"^[0-9a-f]{{{ID_CHARS}}}$")
SWEEP_MARKER = ".swept"
DAY_SECONDS = 86400


def blob_dir(home: Path) -> Path:
    return Path(home) / "traces" / "blobs"


def block_id(text: str) -> str:
    """The name a text is stored under: the same text always gets the same id."""
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:ID_CHARS]


def put(home: Path, text: str) -> str:
    """Store `text` and return its id. Text already stored is not rewritten;
    its modified time is refreshed so the sweep sees it is still in use."""
    name = block_id(text)
    folder = blob_dir(home)
    path = folder / name
    if path.exists():
        os.utime(path)
        return name
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / f"{name}.{os.getpid()}.part"
    fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(text.encode("utf-8", "surrogatepass"))
    os.replace(partial, path)
    return name


def get(home: Path, name: str) -> str | None:
    """The text stored under `name`, or None when it was swept or never
    existed. A name that is not a block id reads nothing: the id is the whole
    path, so it cannot point outside the blob folder."""
    if not isinstance(name, str) or not _BLOB_NAME.match(name):
        return None
    path = blob_dir(home) / name
    try:
        return path.read_bytes().decode("utf-8", "surrogatepass")
    except OSError:
        return None


def sweep(home: Path, retention_days: int, now: float | None = None) -> int:
    """Delete blobs unused for `retention_days`; return how many went.

    Runs at most once a day (a marker file in the folder holds the time of
    the last run) and only ever deletes files in the blob folder whose name
    is a block id. `retention_days` of 0 or less keeps everything."""
    folder = blob_dir(home)
    if retention_days <= 0 or not folder.is_dir():
        return 0
    now = time.time() if now is None else now
    marker = folder / SWEEP_MARKER
    try:
        if now - marker.stat().st_mtime < DAY_SECONDS:
            return 0
    except OSError:
        pass
    cutoff = now - retention_days * DAY_SECONDS
    removed = 0
    for path in folder.iterdir():
        if not _BLOB_NAME.match(path.name):
            continue
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            continue
    marker.touch()
    os.utime(marker, (now, now))
    return removed
