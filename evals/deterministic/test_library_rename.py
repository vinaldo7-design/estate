"""The owner's rename of 2026-12-11: Donna's Rooftop is the Library, and Fox's
written record, once the Library, is the Reference room."""

import re
from pathlib import Path

from estate.ops import command, indepth

ROOT = Path(__file__).resolve().parents[2]
SUFFIXES = {".py", ".css", ".js", ".html", ".md"}


def _files(base):
    return [p for p in (ROOT / base).rglob("*") if p.is_file() and p.suffix in SUFFIXES]


def test_no_rooftop_is_left_and_the_reference_room_is_named():
    this = Path(__file__).resolve()
    found = []
    for path in _files("estate") + _files("evals"):
        if path.resolve() == this or "__pycache__" in path.parts:
            continue
        if re.search(r"rooftop", path.read_text(encoding="utf-8", errors="ignore"), re.IGNORECASE):
            found.append(str(path.relative_to(ROOT)))
    assert not found, f"the Rooftop is still named in: {found}"
    assert command.LIBRARY == "Reference room"
    assert "library" in indepth.ROOMS
    persona = (ROOT / "estate/runtime/personas/ORACLE.md").read_text(encoding="utf-8").lower()
    assert "day" in persona and "night" in persona, "Donna researches by day and by night"
