"""Donna's tools and prompt, and nothing else (decision 0101, walls 1 and 2).

Tools. Her readers switch on exactly two of Claude Code's built-in tools,
WebSearch and WebFetch (WEB). Beyond those she has two of her own, read and
write on her store (`tools`). TOOLS is the whole list, and an eval holds the
profile to it: nothing of Alfred's, nothing of Fox's, nothing that sends.

Prompt. `system_prompt` is built from four named parts, in this order, so
the privacy pin can check exactly what she gets:

    ORACLE.md          who she is, capped at 500 tokens
    standing brief     what she looks for (<home>/oracle/standing-brief.md)
    desk               the desk's instructions, when a run is for one desk
    question           the question, when a run answers one

No SOUL.md, no YOU.md, no memory, no people book, no self.db.
"""
from __future__ import annotations

import json
from pathlib import Path

from estate.runtime import agents
from estate.runtime.oracle import store
from estate.tools.registry import Tool, ToolRegistry

WEB = ("WebSearch", "WebFetch")            # Claude Code's built-ins, readers only
OWN = ("oracle_store_read", "oracle_store_write")
TOOLS = (*WEB, *OWN)
STORE_READ_MAX = 20_000                    # characters one read returns
STORE_WRITE_MAX = 100_000
TABLES = ("requests", "runs", "findings", "brief_items", "ledger", "proposals")
LIST_ROWS = 50


def _read(home: Path):
    def run(name: str = "", table: str = "") -> str:
        if table:
            if table not in TABLES:
                return f"No table {table!r}. Her tables are {', '.join(TABLES)}."
            found = store.rows(home, f"SELECT * FROM {table} ORDER BY id DESC LIMIT ?",  # noqa: S608 -- table is from TABLES
                               (LIST_ROWS,))
            return json.dumps(found, default=str)[:STORE_READ_MAX]
        try:
            target = store.path(home, name)
        except store.OutsideStore as exc:
            return f"Refused: {exc}"
        if target.is_dir():
            return "\n".join(sorted(p.relative_to(target).as_posix() for p in target.rglob("*")
                                    if p.is_file()))[:STORE_READ_MAX] or "(empty)"
        if not target.is_file():
            return f"No file {name!r} in her store."
        return target.read_text(encoding="utf-8", errors="replace")[:STORE_READ_MAX]
    return run


def _write(home: Path):
    def run(name: str, text: str) -> str:
        try:
            target = store.path(home, name, writing=True)
        except store.OutsideStore as exc:
            return f"Refused: {exc}"
        if len(text) > STORE_WRITE_MAX:
            return f"Refused: at most {STORE_WRITE_MAX:,} characters in one file."
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return f"Wrote {len(text):,} characters to {target.relative_to(store.folder(home).resolve())}."
    return run


def tools(home: Path) -> ToolRegistry:
    """Her own two tools. The web tools are Claude Code's, switched on per run."""
    registry = ToolRegistry()
    registry.register(Tool(
        name="oracle_store_read",
        description=("Read a file in your own store (a name like briefs/2026-12-11.md, or '.' to "
                     "list it), or the newest rows of one of your tables."),
        input_schema={"type": "object", "properties": {
            "name": {"type": "string", "description": "a file or folder inside your store"},
            "table": {"type": "string", "enum": list(TABLES)}}},
        fn=_read(home)))
    registry.register(Tool(
        name="oracle_store_write",
        description=("Write a text file inside your own store. Nothing outside it can be written, "
                     "and the standing brief and database are sealed."),
        input_schema={"type": "object", "properties": {
            "name": {"type": "string"}, "text": {"type": "string"}},
            "required": ["name", "text"]},
        fn=_write(home)))
    return registry


def standing_brief(home: Path) -> str:
    """What she looks for: the approved standing brief, else the seed without
    its Career section (estate/runtime/oracle/standing.py)."""
    from estate.runtime.oracle import standing  # noqa: PLC0415

    return standing.current(home)


def parts(home: Path, desk: str = "", question: str = "") -> dict[str, str]:
    """The four parts of her prompt, by name; an empty part is left out."""
    found = {"persona": agents.persona(home, agents.ORACLE).strip(),
             "standing": standing_brief(home),
             "desk": (desk or "").strip(),
             "question": (question or "").strip()}
    return {k: v for k, v in found.items() if v}


HEADS = {"standing": "## The standing brief", "desk": "## Tonight's desk",
         "question": "## The question"}


def system_prompt(home: Path, desk: str = "", question: str = "") -> str:
    out = []
    for name, text in parts(home, desk, question).items():
        out.append(text if name == "persona" else f"{HEADS[name]}\n\n{text}")
    from estate.runtime import agent_skills  # noqa: PLC0415
    if skill := agent_skills.load("donna", "write-finding"):   # decision 0273
        out.append(f"## How to write a finding\n\n{skill}")
    return "\n\n".join(out) + "\n"
