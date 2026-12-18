"""The in-depth pages' data: one frame per room.

The Estate has one in-depth page for each of four rooms, showing what its
agent did, how it works and what it learned. The frame is what the four pages
share:

    room, name, agent, who, role, unit
               the room asked for and who works in it
    rooms      the four rooms in the top bar's order
    sections   the seven numbered sections, each with a value or None
    picker     the unit the page chooses between, and its options
    gaps       one line for each thing that is not recorded

No store is read here, so this module cannot change a file and cannot invent
a figure. A room that has been built fills its sections from its own module,
which reads what the Estate keeps and never writes: the Precinct's is
estate/ops/indepth_precinct.py, the Wing's estate/ops/indepth_wing.py, the
Manor's estate/ops/indepth_manor.py and the Library's
estate/ops/indepth_library.py.
"""

from __future__ import annotations

from pathlib import Path

# The four rooms in the top bar's order.
ROOMS = ("manor", "wing", "library", "precinct")

# Per room: name, agent, who, role and the unit the picker chooses.
_ROOM = {
    "manor": ("the Manor", "alfred", "Alfred", "Butler", "turn"),
    "wing": ("the Wing", "fox", "Fox", "Engineer", "job"),
    "library": ("the Library", "oracle", "Donna", "Researcher", "night run"),
    "precinct": ("the Precinct", "gordon", "Gordon", "Inspector", "review"),
}

# The seven sections in page order: key and title.
SECTIONS = (
    ("vitals", "Vitals"),
    ("did", "What it did"),
    ("works", "How it works"),
    ("over_time", "Machinery over time"),
    ("learned", "What it learned"),
    ("handoffs", "Handoffs"),
    ("rules", "Rules in force"),
)


def _filled(home: Path | str, room: str, pick: str) -> dict | None:
    """What the room's own module read, or None for a room with no module."""
    if room == "precinct":
        from estate.ops import indepth_precinct

        return indepth_precinct.sections(home, pick=pick)
    if room == "wing":
        from estate.ops import indepth_wing

        return indepth_wing.sections(home, pick=pick)
    if room == "manor":
        from estate.ops import indepth_manor

        return indepth_manor.sections(home, pick=pick)
    if room == "library":
        from estate.ops import indepth_library

        return indepth_library.sections(home, pick=pick)
    return None


def payload(home: Path | str, room: str, pick: str = "") -> dict:
    """The in-depth page's frame for one room. Raises KeyError for an unknown room.

    `pick` is the id of the unit the page should describe; an empty or unknown
    one gives the latest. A section nothing fills keeps None and its line in
    `gaps`, followed by the lines the room's own module gives.
    """
    name, agent, who, role, unit = _ROOM[room]
    filled = _filled(home, room, pick) or {}
    values = filled.get("sections") or {}
    picker = filled.get("picker") or {"unit": unit, "options": [], "picked": None}
    gaps = [f"{title}: not recorded" for key, title in SECTIONS if values.get(key) is None]
    gaps += filled.get("gaps") or []
    nothing = f"How it works: no {unit} to pick"
    if not picker["options"] and nothing not in gaps:
        gaps.append(nothing)
    return {
        "room": room,
        "name": name,
        "agent": agent,
        "who": who,
        "role": role,
        "unit": unit,
        "rooms": [{"room": r, "name": _ROOM[r][0]} for r in ROOMS],
        "sections": [
            {"key": key, "n": n, "title": title, "value": values.get(key)}
            for n, (key, title) in enumerate(SECTIONS, start=1)
        ],
        "picker": picker,
        "gaps": gaps,
    }
