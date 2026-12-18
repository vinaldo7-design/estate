"""Roadmap tools — the whiteboard boxes beyond the flagship task.

The Terminal box is live: `run_command` runs one shell command in a
throwaway Docker container with no network and one mounted folder
(estate/tools/sandbox.py). The other two boxes are still SKELETONS on purpose:
each shows the *shape* of a capability and returns an honest "coming soon".
Everything here is OFF by default; set `ESTATE_EXPERIMENTAL=1` to register
these tools.

The Sub-Agents box, `delegate_task` (a coding job handed to pi), was removed
in decision 0072: Lucius Fox (estate/runtime/fox.py) is the house's only
builder, and code is written nowhere else.
"""

from __future__ import annotations

from estate.config import Settings
from estate.tools.registry import Tool

# Still-skeleton boxes: name → what it will do, and its box on the whiteboard.
PLANNED = [
    {"name": "browse_web", "box": "Browser tool",
     "description": "Open a page and read/click it — Hermes's 'Browser' tool. (search_web already "
                    "covers read-only web lookups.)"},
    {"name": "schedule_task", "box": "Cron Job",
     "description": "Let the agent schedule its own recurring runs. Today the owner lists scheduled "
                    "checks in checks.json and the dashboard runs them (decision 0008); this would let "
                    "the agent add its own."},
]


def _stub(name: str, description: str, box: str) -> Tool:
    def fn(**kwargs) -> str:
        return (f"'{name}' maps to the '{box}' box on the architecture chart and isn't wired "
                f"in yet — it's on the roadmap (coming soon). Tell the user honestly.")

    return Tool(name=name, description=f"[coming soon] {description}",
                input_schema={"type": "object", "properties": {}}, fn=fn)


def make_tools(settings: Settings) -> list[Tool]:
    """Experimental tools, registered only when ESTATE_EXPERIMENTAL=1: the
    sandboxed terminal, then the remaining skeletons."""
    from estate.tools.sandbox import make_run_command_tool
    return [make_run_command_tool(settings)] + [
        _stub(p["name"], p["description"], p["box"]) for p in PLANNED
    ]
