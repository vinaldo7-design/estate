"""Claims need evidence (decision 0019).

A reply that says it sent, booked, saved or deleted something is checked
against the turn's tool calls. A word match, not a model call: free, the same
every time, and it can say exactly why it added its line.

Moved out of approvals.py unchanged (decision 0226), which still exports
`claims_note` for its callers.
"""

from __future__ import annotations

import re

_CLAIM = re.compile(r"\b(?P<who>I've|I have|I|has been|have been|was|were|is now|are now)\s+"
                    r"(?:just\s+|now\s+|also\s+|already\s+)?"
                    r"(sent|booked|scheduled|saved|deleted|removed)\b(?!\s+(?:you|me|us)\b)",
                    re.IGNORECASE)
# a passive claim about someone else's doing ("was sent to you by Sarah")
_SOMEONE_ELSE = re.compile(r"\bby\b|\bto you\b", re.IGNORECASE)
_ADDED = re.compile(r"\b(?:I've|I have|I)\s+(?:just\s+|also\s+)?added\b[^.!?\n]{0,40}"
                    r"\bto your (?:calendar|diary)\b", re.IGNORECASE)
_NEGATED = re.compile(r"\b(?:not|never|nothing|no)\b|n't", re.IGNORECASE)
# decision 0027 follow-up: a claim quoted or reported ("claiming I sent") is
# someone's words being described, not Alfred saying he did it
# (short spans opened after a non-word, so a stray inch mark cannot hide a line)
_QUOTED = re.compile(r'(?<!\w)(?:"[^"\n]{1,120}"|“[^”\n]{1,120}”|`[^`\n]{1,120}`)')
_REPORTED = re.compile(r"\b(?:claim(?:s|ed|ing)?(?:\s+that)?|(?:says|said)\s+that)\s+$", re.IGNORECASE)
# family: (verbs, tool-name fragments that make it true, the line's words)
_FAMILIES = {
    "sent": (("sent",), ("send",), "nothing was sent", "the send"),
    "booked": (("booked", "scheduled", "added"), ("create_event", "create_reminder"),
               "nothing was booked", "the booking"),
    "saved": (("saved",), ("save", "remember", "update_soul", "create_skill", "create_note"),
              "nothing was saved", "the save"),
    "deleted": (("deleted", "removed"), ("delete",), "nothing was deleted", "the delete"),
}


def _claimed(reply: str) -> list[str]:
    """The families `reply` claims as done, in the order it claims them."""
    found = []
    reply = _QUOTED.sub(lambda q: " " * len(q.group()), reply)   # same length: offsets hold
    for m in [*_CLAIM.finditer(reply), *_ADDED.finditer(reply)]:
        before = re.split(r"[.!?\n]", reply[max(0, m.start() - 40):m.start()])[-1]
        after = re.split(r"[.!?\n]", reply[m.end():m.end() + 60])[0]
        passive = m.re is _CLAIM and not m.group("who").lower().startswith("i")
        if _NEGATED.search(before) or _REPORTED.search(before) or \
                (passive and _SOMEONE_ELSE.search(after)):
            continue
        verb = (m.group(2) if m.re is _CLAIM else "added").lower()
        family = next(f for f, (verbs, *_) in _FAMILIES.items() if verb in verbs)
        if family not in found:
            found.append(family)
    return found


def _backs(family: str, call: dict) -> bool:
    name = str(call.get("tool") or "").split("__")[-1]
    args = call.get("args") if isinstance(call.get("args"), dict) else {}
    if name == "manage_memory":
        return args.get("action") == ("delete" if family == "deleted" else "update")
    return any(part in name for part in _FAMILIES[family][1])


def claims_note(reply: str, tool_calls: list[dict]) -> str:
    """A correction line for each thing `reply` says was done when no matching
    tool call ran: none at all, one that failed, or one only queued."""
    lines = []
    for family in _claimed(reply or ""):
        calls = [c for c in tool_calls or [] if isinstance(c, dict) and _backs(family, c)]
        outs = [str(c.get("output") or "") for c in calls]
        if any(not o.startswith("Queued for the owner's approval") and not _failed(o) for o in outs):
            continue
        _, _, nothing, the = _FAMILIES[family]
        lines.append(f"Correction: {the} has not run yet. It is waiting for your approval."
                     if any(o.startswith("Queued for the owner's approval") for o in outs)
                     else f"Correction: {nothing} this turn.")
    return ("\n\n" + "\n".join(lines)) if lines else ""


def _failed(output: str) -> bool:
    """A tool's own failure, read from how its output starts, so a success
    that quotes the word "failed" is not one."""
    low = output.lower().lstrip()
    return low.startswith(("error", "failed", "could not", "unable")) or "timed out" in low[:80]
