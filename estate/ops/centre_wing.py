"""The Wing's command centre: Fox (decision 0202).

Option B, workbench: the chat with Fox on the left, and on the right a
working surface with four tabs the chat drives: Job (the job on the bench:
its build tree slice by slice, its checks, the live workshop log, the change
so far and its title block), Board (every job by status), Diff (files and
lines, the last test run) and Recipes (the proven ones).

The board, the job and the last test run are the Builds page's own payload
(estate/ops/buildboard.py), so the two pages never disagree; the recipes are
Fox's page's (estate/runtime/recipes.py). Read-only. A value that cannot be
read is None, and the page says "not recorded".
"""

from __future__ import annotations

import logging
from pathlib import Path

from estate.ops import buildboard, centre

log = logging.getLogger(__name__)


def _recipes(home: Path) -> list[dict] | None:
    from estate.runtime import recipes  # noqa: PLC0415

    try:
        bank = recipes.view(home)
    except Exception:
        log.exception("Fox's recipes could not be read")
        return None
    return [{"name": r.get("name"), "status": r.get("status"), "when_to_use": r.get("when_to_use"),
             "stale": bool(r.get("stale")), "runs": ((r.get("graph") or {}).get("runs"))} for r in bank]


def _group(board: dict | None, key: str) -> list:
    for g in (board or {}).get("groups") or []:
        if g.get("key") == key:
            return g.get("jobs") or []
    return []


def _line(board: dict | None, job: dict | None) -> str | None:
    """The head's sentence, from the board as read; None when there is no board."""
    if board is None:
        return None
    said = []
    building = _group(board, "building")
    if building:
        j = building[0]
        said.append(f"J{j['id']} on the bench: {j.get('title') or 'untitled'}")
    else:
        said.append("Nothing on the bench")
    waiting = _group(board, "needs_you")
    if waiting:
        said.append(f"{len(waiting)} waiting for your word")
    queued = _group(board, "queued")
    if queued:
        said.append(f"{len(queued)} queued")
    return ", ".join(said) + ", Mr Nair."


def build(home: Path, query: dict) -> dict:
    picked = query.get("job") or None
    bb = buildboard.payload(home, job_id=picked)
    job = bb.get("job")
    model = centre.rows(home / "state.db",
                        "SELECT model FROM jobs WHERE agent = 'fox' AND model != '' ORDER BY id DESC LIMIT 1")
    return {
        "line": _line(bb.get("board"), job),
        "chat": {"rows": centre.chat_for(home, "fox"), "model": model[0][0] if model else None,
                 "title": "Today with Fox"},
        "board": bb.get("board"),
        "builders": bb.get("builders"),
        "job": job,
        "suite": bb.get("suite"),
        "recipes": _recipes(home),
    }
