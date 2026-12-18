"""A short "What you can do" section, built from what an agent really has.

Asked "who are you and what do you do?", the agents answered from static
persona text that went stale as tools were added (decision 0212). This builds
the section each turn from the live tool registry (or, for a talk with no
tools, from the acts code answers), plus one fixed role line, so a new tool
shows up with no edit here.
"""
from __future__ import annotations

import re

CAP = 1200                       # characters, the section's ceiling
SKIP = {"tool_search"}           # plumbing, never offered as a capability
ASK = ("When asked who you are or what you can do, answer from this list; "
       "do not undersell it.")

ROLES = {
    "alfred": "You are Alfred, the butler: the house, memory, calendar and messages.",
    "fox": ("You are Fox, the head engineer: you build and maintain the whole Estate, "
            "including Alfred, Donna and Gordon."),
    "oracle": "You are Donna, the researcher of the open web.",
    "gordon": "You are Gordon, the inspector who checks work he did not do.",
}

# Scheduled work that is not a tool or an act, one line each.
SCHEDULED = {
    "oracle": "Each night you work your desks and file a brief of at most five items.",
    "gordon": "On a schedule you inspect the Estate and run the injection drills.",
}


def first_sentence(text: str, limit: int = 60) -> str:
    one = " ".join((text or "").split())
    one = re.split(r"(?<=[.!?])\s", one, maxsplit=1)[0].rstrip(".")
    return one if len(one) <= limit else one[:limit].rstrip() + "..."


def _fit(head: str, items: list[str], tail: str, cap: int) -> tuple[str, bool]:
    """Head, the items as one list, tail. Items are dropped from the end
    (with a count) until it fits the cap; the flag says whether any were."""
    shown = list(items)
    while True:
        more = len(items) - len(shown)
        body = "; ".join(shown) + (f"; and {more} more" if more else "")
        text = f"{head}\nYou can: {body}.\n{tail}"
        if len(text) <= cap or not shown:
            return text[:cap], bool(more)
        shown.pop()


def section(agent: str, tools=None, acts: tuple[str, ...] = (), cap: int = CAP) -> str:
    """The section for `agent`. `tools` is a ToolRegistry (or None), `acts` the
    phrases code answers for an agent that has no tools in a talk. Tools carry
    their first sentence; if that does not fit, names only keep every tool."""
    head = "\n## What you can do\n\n" + ROLES[agent]
    tail = SCHEDULED.get(agent, "") + (" " if agent in SCHEDULED else "") + ASK
    named = [s for s in (tools.schemas() if tools is not None else [])
             if s["name"] not in SKIP]
    tail_items = list(acts)
    text, cut = _fit(head, [f"{s['name']} ({first_sentence(s['description'])})"
                            for s in named] + tail_items, tail, cap)
    if cut:
        text, _ = _fit(head, [s["name"] for s in named] + tail_items, tail, cap)
    return text + "\n"
