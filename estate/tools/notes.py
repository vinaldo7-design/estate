"""save_note — writes a durable fact into semantic memory, on request.

This is the *explicit* memory path ("remember that Alex prefers mornings").
The *implicit* path is consolidation (estate/memory/consolidation.py), which
distills facts out of chat history without being asked.

Spec 018: with Shared Memory connected, the fact is also sent there, through the
same `remember` callable consolidation uses, and the answer names where it
went. Until then the answer said "Saved to memory" while the fact stayed on this
agent, and the model told the person it was saved.
"""

from __future__ import annotations

import sqlite3

from estate.memory.semantic.store import SqliteFactStore
from estate.tools.registry import Tool

SCOPE = "global"
REASON_MAX = 80


def _reason(exc: Exception) -> str:
    """One short line a person can read: the first line of the error, cut."""
    first = (str(exc).strip().splitlines() or [type(exc).__name__])[0]
    return first[:REASON_MAX] or type(exc).__name__


def make_tool(conn: sqlite3.Connection, memory=None) -> Tool:
    def save_note(subject: str, content: str) -> str:
        subject = subject.lower().strip()
        # Read at call time: app.py sets `memory.remember` after the tool
        # registry is built, once the Shared Memory connection exists.
        remember = getattr(memory, "remember", None) if memory is not None else None
        # Decision 0003: in a turn that read someone else's mail, app.py sets
        # memory.origin to that source, and the fact keeps it.
        origin = (getattr(memory, "origin", "") or "") if memory is not None else ""
        # Decision 0020: the write decision runs first. A repeat is not saved
        # again; a change closes the fact it replaces and keeps it as history.
        # With Shared Memory, the fact is stored unsynced first and marked once
        # the send works, so a failed send is retried later (spec 006).
        written = SqliteFactStore(conn).write(subject, content, source="user", origin=origin,
                                              synced=0 if remember else 1, scope=SCOPE,
                                              # decision 0021: the owner asked for it
                                              confirmed=True,
                                              # decision 0087: told to Alfred by the owner.
                                              # No quote: the tool has only the model's
                                              # wording, not the owner's sentence.
                                              said_where="told", said_by="owner")
        if written["decision"] == "skip":
            return f"Already in memory here as fact {written['id']}; nothing new was saved."
        replaced = (f" It replaces fact {written['replaced']}, which is kept as history."
                    if written["replaced"] else "")
        if remember is None:
            return "Saved here. Shared Memory is not connected." + replaced
        try:
            memory_id = remember(content, SCOPE)
        except Exception as exc:
            return (f"Saved here. Shared Memory did not take it ({_reason(exc)}); "
                    f"it is sent again later.{replaced}")
        conn.execute("UPDATE facts SET synced = 1 WHERE id = ?", (written["id"],))
        conn.commit()
        suffix = f" (id {memory_id})" if memory_id else ""
        return f"Saved here and in Shared Memory{suffix}.{replaced}"

    return Tool(
        name="save_note",
        description=(
            "Save a durable fact to long-term memory. Use when the user tells you something "
            "worth remembering about themselves, a person, or a project — especially if they "
            "say 'remember' or share a preference. The answer says where the fact was saved; "
            "repeat it to the user exactly."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "subject": {"type": "string", "description": "Who/what this is about, e.g. 'alex' or 'acme-project'"},
                "content": {"type": "string", "description": "The fact, one sentence"},
            },
            "required": ["subject", "content"],
        },
        fn=save_note,
    )
