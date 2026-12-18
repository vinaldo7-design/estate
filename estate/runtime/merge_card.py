"""A merge card in plain words for the owner (2026-12-12).

Fox's merge cards held raw JSON, cut at the summary's length cap, and the
owner could not tell what he was approving. `merge_sentence` is used by
`approvals.summary` when a card is queued and again whenever a card is read
back, so older cards read the same way.
"""

from __future__ import annotations


def merge_sentence(a: dict) -> str:
    """A merge card in plain words for the owner, who does not read PR or job
    numbers: what the change does for him, what approving does, and how its
    checks went. The PR link sits beside the card, not in it. `plain` is the
    sentence Fox writes for him (ship_open_pr); an older card has only its
    title. A part the card does not hold is left out, never guessed."""
    what = " ".join(str(a.get("plain") or a.get("title") or "").split()).rstrip(".")
    parts = [f"Fox wants to put this live: {what}." if what else "Fox wants to put a change live.",
             "If you approve, it goes into the Estate and the dashboard restarts."]
    tests = a.get("tests") if isinstance(a.get("tests"), dict) else {}
    failed = tests.get("failed")
    if isinstance(failed, int):
        parts.append("All checks pass." if failed == 0 else
                     f"{failed} check{'s' if failed != 1 else ''} failing.")
    notes = " ".join(str(a.get("notes") or "").split()).rstrip(".")
    if a.get("gate") == "block":
        parts.append("Gordon stopped it" + (f": {notes}." if notes else "."))
    elif a.get("review") == "changes":
        parts.append("The reviewer asked for changes" + (f": {notes}." if notes else "."))
    elif a.get("review") == "approve":
        parts.append("The reviewer approved it.")
    else:
        parts.append("Not reviewed yet.")
    return " ".join(parts)
