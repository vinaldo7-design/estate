"""Fox's retrospective after each job (decision 0079).

When a job closes (live, failed or cancelled), the evidence his work left
behind is read by rules, never by a model:

    review     the blind review asked for changes on the job's merge card
    rollback   the smoke check failed after the merge, and the live copy rolled back
    rework     the job went back from review to building, or was tried again
               one model tier up
    tests      the suite failed on the commit he opened the PR at

Each rule that fires proposes one candidate lesson with its evidence, into
self.db, for Mr Nair to confirm on the Self-memory page. Evidence names the
job, the PR and what happened; it never holds Mr Nair's words: a brief is
his message, and it stays out of every lesson (decision 0078's rule).
"""
from __future__ import annotations

import logging
from pathlib import Path

from estate.runtime import approvals, jobs, reflector, ship
from estate.runtime.selfmem import SelfMemory

log = logging.getLogger(__name__)

REVIEW_CHANGES = ("Before opening a pull request, ask the reviewer subagent to read the whole diff "
                  "against the brief's done-means checks.")
ROLLED_BACK = ("Before shipping a change to startup or routing, start the dashboard from the "
               "workshop copy and load its home page, as the smoke check will.")
REWORKED = "A job sent back after review needs its brief's checks read again before the first edit."
STEPPED_UP = "A brief that names several modules or a design choice should start on Fable, not Opus."
SLICE_UP = ("A slice that needed a bigger model than its size picked should be marked one size "
            "up when a job like it is split again.")
SLICE_BACK = ("A slice the reviewer or its test sent back needs a narrower done line and a "
              "named test before it is handed to a worker.")
RED_AT_PR = "Run the full suite once before ship_open_pr; never open a pull request on a red suite."


def candidates(job: dict, card: dict | None) -> list[dict]:
    """add_lesson's arguments for one closed job, from its row and its merge
    card (approvals args), by rule. No brief text appears in any of them.
    Each names its job in `jobs` (decision 0087)."""
    jid, found = job["id"], []
    pr = f" (PR {job['pr']})" if job.get("pr") else ""
    if card and card.get("review") == "changes":
        found.append({"text": REVIEW_CHANGES, "source": "review", "confidence": 0.6,
                      "evidence": f"Job {jid}{pr}: the blind review asked for changes.",
                      "relates_to": ["estate/runtime/ship.py"]})
    if job["status"] == jobs.FAILED and "rolled back" in (job.get("reason") or ""):
        found.append({"text": ROLLED_BACK, "source": "rollback", "confidence": 0.7,
                      "evidence": f"Job {jid}{pr}: the smoke check failed after the merge and "
                                  "the live copy rolled back.",
                      "relates_to": ["scripts/supervisor.py"]})
    if job.get("reopens"):
        found.append({"text": REWORKED, "source": "rework", "confidence": 0.5,
                      "evidence": f"Job {jid}{pr} went back from review to building "
                                  f"{job['reopens']} time(s).", "relates_to": []})
    if (job.get("attempts") or 0) > 1:
        found.append({"text": STEPPED_UP, "source": "rework", "confidence": 0.4,
                      "evidence": f"Job {jid}{pr} failed once and was tried again on "
                                  f"{job.get('model') or 'a bigger model'}.", "relates_to": []})
    for sl in job.get("slices") or []:   # decision 0085: what the build tree's workers did
        name = sl.get("name", "")
        if int(sl.get("step_ups") or 0) > 0:
            found.append({"text": SLICE_UP, "source": "rework", "confidence": 0.4,
                          "evidence": f"Job {jid}{pr}, slice {name}: stepped up {sl['step_ups']} "
                                      f"tier(s) to {sl.get('model', '')}.", "relates_to": []})
        if sl.get("verdict") in ("back_to_fox", "not_merged"):   # tree.BACK, tree.UNMERGED
            found.append({"text": SLICE_BACK, "source": "rework", "confidence": 0.5,
                          "evidence": f"Job {jid}{pr}, slice {name}: {sl['verdict']}"
                                      f"{': ' + sl['reason'][:120] if sl.get('reason') else ''}.",
                          "relates_to": []})
    tests = (card or {}).get("tests") or {}
    if tests.get("failed"):
        found.append({"text": RED_AT_PR, "source": "test_result", "confidence": 0.6,
                      "evidence": f"Job {jid}{pr} opened its pull request with "
                                  f"{tests['failed']} failing tests.", "relates_to": []})
    return [{**item, "jobs": [jid]} for item in found]   # decision 0087


def run(home: Path, job_id: int, store: SelfMemory | None = None) -> list[dict]:
    """The retrospective of one job: its candidates, stored. A job still open
    proposes nothing."""
    from estate.db import connect  # noqa: PLC0415

    conn = connect(Path(home))
    try:
        job = jobs.get(conn, int(job_id))
        if job is not None:
            job = {**job, "slices": jobs.slices(conn, int(job_id))}
    finally:
        conn.close()
    if job is None or job["status"] not in jobs.CLOSED:
        return []
    card = None
    if job.get("card"):
        row = approvals.Store(Path(home)).get(int(job["card"]))
        card = row["args"] if row and row["tool"] == ship.MERGE_TOOL else None
    found = candidates(job, card)
    if not found:
        return []
    return reflector.propose(store or SelfMemory(Path(home)), found)
