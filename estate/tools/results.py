"""Big tool results go to a file, and the model pages through them (decision 0010).

A tool result over LIMIT characters is saved whole to
<home>/results/<turn>-<n>.txt. The model reads the first HEAD characters, the
size and the result's id, and `read_result(id, offset, limit)` hands it any
later slice, at most PAGE characters a call. A 40,000-character search result
is then not re-sent on every step of the turn.

`Spill` wraps the registry, next to it and inside the approval queue, so both
routes get it: the plan route runs Alfred's tools through `execute` too.

A JSON object stays JSON when it is cut (`as_json`), so the receipt still
reads a treg call's cost from it. Files in results/ are never pruned yet.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from estate.tools.registry import Tool

LIMIT = 6000      # a result longer than this goes to a file
HEAD = 1500       # what the model reads of it at once
PAGE = 6000       # the most read_result returns in one call
SCALAR = 200     # a top-level JSON value this short survives a spill as it is
FOLDER = "results"
NAME = "read_result"
_SAFE = re.compile(r"[^A-Za-z0-9_.-]")
_ID = re.compile(r"^[A-Za-z0-9_.-]+-\d+$")

NOTE = ("\n\n[This result is {size} characters; the first {head} are above. The whole of it "
        "is saved as result '{id}'. Call read_result(id=\"{id}\", offset={head}) to read on.]")


def folder(home: Path) -> Path:
    return Path(home) / FOLDER


class Spill:
    """The registry, with every result over LIMIT characters saved to a file."""

    def __init__(self, registry, home: Path, turn_id: str = "", keep: tuple[str, ...] = ()):
        self._registry = registry
        self.home = Path(home)
        self.turn = _SAFE.sub("_", turn_id or "turn").lstrip(".") or "turn"
        self.n = 0
        # tools whose JSON the harness reads back from the turn (Shared Memory's
        # remember and get: reports.py finds the saved report's id in it)
        self.keep = frozenset(k for k in keep if k) | {NAME}

    def __getattr__(self, name: str) -> Any:   # schemas, get, register, _tools ...
        return getattr(self._registry, name)

    def execute(self, name: str, args: dict[str, Any], notify=None) -> str:
        result = self._registry.execute(name, args, notify=notify)
        if name in self.keep or not isinstance(result, str) or len(result) <= LIMIT:
            return result
        self.n += 1
        result_id = f"{self.turn}-{self.n}"
        try:
            folder(self.home).mkdir(parents=True, exist_ok=True)
            (folder(self.home) / f"{result_id}.txt").write_text(result, encoding="utf-8")
        except OSError:   # a full disk must not lose the result: hand it on whole
            return result
        return as_json(result, result_id) or (
            result[:HEAD] + NOTE.format(size=len(result), head=HEAD, id=result_id))


def as_json(result: str, result_id: str) -> str:
    """A spilled JSON object stays JSON: its short top-level values (a treg
    call's cost_usd, endpoint_id and status, which the receipt reads) and a
    `saved_result` entry with the head, the size and how to read on. "" when
    the result is not a JSON object."""
    try:
        obj = json.loads(result)
    except ValueError:
        return ""
    if not isinstance(obj, dict):
        return ""
    small = {k: v for k, v in obj.items()
             if isinstance(v, (str, int, float, bool, type(None))) and len(str(v)) <= SCALAR}
    small["saved_result"] = {
        "id": result_id, "characters": len(result), "head": result[:HEAD],
        "read_on": f"Call read_result(id=\"{result_id}\", offset={HEAD}) to read the rest."}
    return json.dumps(small)


def read(home: Path, result_id: str, offset: int = 0, limit: int = PAGE) -> str:
    """One slice of a saved result, with where it sits in the whole."""
    if not _ID.fullmatch(str(result_id)):
        return (f"Error: '{result_id}' is not a saved result's id. Call it again with the id "
                "the saved result named.")
    path = folder(home) / f"{result_id}.txt"
    if not path.is_file():
        return (f"Error: no saved result '{result_id}'. Call it again with the id the saved "
                "result named, or answer from what you have.")
    text = path.read_text(encoding="utf-8")
    offset = max(int(offset), 0)
    limit = min(max(int(limit), 1), PAGE)
    part = text[offset:offset + limit]
    end = offset + len(part)
    more = (f" Call read_result(id=\"{result_id}\", offset={end}) for the next part."
            if end < len(text) else " That is the end.")
    return f"[Result '{result_id}', characters {offset} to {end} of {len(text)}.{more}]\n{part}"


def make_tool(home: Path) -> Tool:
    def read_result(id: str, offset: int = 0, limit: int = PAGE) -> str:  # noqa: A002 -- the model's word
        return read(home, id, offset, limit)

    return Tool(
        name=NAME,
        description=("Read part of a long tool result that was saved to a file. Use the id "
                     "the result named, and an offset to page on."),
        input_schema={"type": "object", "properties": {
            "id": {"type": "string", "description": "the saved result's id"},
            "offset": {"type": "integer", "description": "the first character to read"},
            "limit": {"type": "integer", "description": f"how many characters, at most {PAGE}"},
        }, "required": ["id"]},
        fn=read_result,
    )
