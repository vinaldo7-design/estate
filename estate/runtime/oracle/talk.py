"""What Donna's talk turn carries beyond her desk (15 Dec).

    look_into_tool   she starts research asked for in his own words, the same
                     request "Donna, look into" files, instead of telling him
                     to rephrase it
    her_texts        her recent texts and what became of each card, so she
                     never says a sent text is still waiting
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from estate.runtime.agents import ORACLE
from estate.tools.registry import Tool

BODY_CHARS = 160


def _cut(text, chars: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= chars else text[:chars].rstrip() + "..."


# The message her follow-up talk turn answers, once the research is filed.
FOLLOW = ("[Your research request {id} is filed, and he asked you to text {to} the findings. Read what "
          "they asked for in the thread, take it from your report on request {id}, and text them as your "
          "skill for texting a report says. Each text waits on a card for his Approve.]")


def look_into_tool(home: Path, research: Callable[..., str]) -> Tool:
    """Her talk turn's one research tool (15 Dec): he asked her, in his own
    words, for more research, and she could only tell him to say "Donna, look
    into". It files the same request "look into" does, and starts it now."""
    return Tool(name="look_into",
                description="Start a research request now, as Vinny's: one clear question naming the topics, "
                            "places and what matters. Never a person's name. Returns the request number.",
                input_schema={"type": "object", "properties": {
                    "question": {"type": "string"},
                    "text_to": {"type": "string", "description": "Only when he also asked for the findings to "
                                "be texted: the person's number from the thread. You text them once it is filed."}},
                    "required": ["question"]},
                fn=lambda question="", text_to="": research(home, question, text_to))


TEXTS_SHOWN = 6
TEXT_STATE = {"pending": "waiting for his Approve", "held": "approved, sending soon", "running": "sending",
              "declined": "declined"}


def her_texts(home: Path) -> list[str]:
    """Her recent texts and what became of each card (15 Dec: she said two
    texts were waiting after he had approved and sent them)."""
    from estate.runtime import approvals, redraft  # noqa: PLC0415

    if not (Path(home) / approvals.FILE).is_file():
        return []
    rows = [r for r in approvals.Store(home).all(limit=100)
            if r["tool"] == "send_imessage" and (r["args"] or {}).get("agent") == ORACLE]
    out = []
    for r in rows[:TEXTS_SHOWN]:
        state = ("withdrawn, replaced by a redraft" if redraft.withdrawn(r)
                 else "sent" if r["status"] == "approved" and str(r.get("result") or "").startswith("Sent")
                 else "approved, but the send failed" if r["status"] == "approved"
                 else TEXT_STATE.get(r["status"], r["status"]))
        a = r["args"] or {}
        out.append(f"- request {r['id']} to {a.get('to') or a.get('chat_id')} ({state}): {_cut(a.get('body'), BODY_CHARS)}")
    return out
