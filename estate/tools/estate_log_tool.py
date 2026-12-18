"""estate_log — read, stream and append the Estate log (decision 0215).

The agent is bound when the tool is made, never taken from the model's
arguments, so Alfred cannot write as Fox or read the raw stream as the owner.
The store (estate/runtime/estate_log.py) keeps the wall: Donna ('oracle')
never sees a private row, and only RAW_READERS may stream.
"""

from __future__ import annotations

from pathlib import Path

from estate.runtime import estate_log
from estate.tools.registry import Tool

LIMIT_DEFAULT = 20
LIMIT_MAX = 100
REFUSAL = "Only fox, gordon, claude-code and the owner may read the raw stream."


def _limit(value) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = LIMIT_DEFAULT
    return max(1, min(n, LIMIT_MAX))


def make_tool(home: Path, agent: str = "alfred") -> Tool:
    home = Path(home)

    def run(action: str = "read", agent_filter: str | None = None, kind: str | None = None,
            limit: int = LIMIT_DEFAULT, summary: str | None = None,
            links: dict | None = None, supersedes: int | None = None, **_ignored) -> str:
        # **_ignored: an `agent` the model sends is dropped; the bound one writes.
        action = (action or "read").strip().lower()
        if action == "append":
            try:
                new_id = estate_log.append(home, agent, kind or "", summary or "",
                                           links=links if isinstance(links, dict) else None,
                                           source="tool", supersedes=supersedes)
            except ValueError as exc:
                return f"Not added to the Estate log: {exc}."
            return f"Added to the Estate log as row {new_id}."
        if agent_filter == "donna":
            agent_filter = "oracle"     # decision 0216: the model sees Donna; the store keeps her old key
        filters = {"filter_agent": agent_filter or None, "kind": kind or None,
                   "limit": _limit(limit)}
        if action == "stream":
            try:
                return estate_log.summarise(estate_log.stream(home, agent, **filters))
            except PermissionError:
                return REFUSAL
        if action != "read":
            return f"Unknown action {action!r}; use read, stream or append."
        try:
            return estate_log.summarise(estate_log.read(home, agent, **filters))
        except ValueError as exc:
            return f"The Estate log could not be read: {exc}."

    return Tool(
        name="estate_log",
        description=(
            "The Estate log: what every agent did. read gives current facts, stream every "
            "row (owner, Fox, Gordon and Claude Code only), append adds one row as you. "
            "Filter by agent_filter and kind."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["read", "stream", "append"],
                           "default": "read"},
                "agent_filter": {"type": "string", "enum": ["donna" if a == "oracle" else a for a in estate_log.AGENTS],
                                 "description": "Only rows by this agent"},
                "kind": {"type": "string", "enum": list(estate_log.KINDS),
                         "description": "Row kind; required to append"},
                "limit": {"type": "integer", "default": LIMIT_DEFAULT, "minimum": 1,
                          "maximum": LIMIT_MAX},
                "summary": {"type": "string", "description": "append: one sentence"},
                "links": {"type": "object", "description": "append: related ids or files"},
                "supersedes": {"type": "integer", "description": "append: the row this corrects"},
            },
        },
        fn=run,
    )
