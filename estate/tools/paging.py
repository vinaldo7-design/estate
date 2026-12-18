"""Paging for list-style tools: a small first answer, and a way to the rest (decision 0015).

Every token a tool returns is read again on each later call of the turn, so
a list tool answers small by default and says how to get more:

    [Items 1 to 9 of 40. 31 more: call it again with offset=9.]

`page()` takes the items one page holds (already cut to the tool's limit),
keeps whole items until BUDGET characters, and writes that footer when
anything is left: the items it had to drop for room, items past the limit,
or a `total` larger than what was shown. A page that is not the first and has
nothing after it says so, so the model stops asking.
"""

from __future__ import annotations

BUDGET = 2000
FOOTER = 120   # room kept for the footer line


def window(offset, limit, default: int, cap: int) -> tuple[int, int]:
    """(offset, limit) as whole numbers in range, whatever the model sent."""
    try:
        offset = max(int(offset or 0), 0)
    except (TypeError, ValueError):
        offset = 0
    try:
        limit = int(limit or default)
    except (TypeError, ValueError):
        limit = default
    return offset, max(1, min(limit, cap))


def fits(items: list[str], budget: int = BUDGET, head: str = "", sep: str = "\n") -> int:
    """How many whole items fit in `budget` after `head` (always at least one)."""
    n, size = 0, len(head)
    for item in items:
        if n and size + len(sep) + len(item) > budget - FOOTER:
            break
        n += 1
        size += len(sep) + len(item)
    return n


def page(items: list[str], offset: int, *, total: int | None = None, more: bool = False,
         head: str = "", sep: str = "\n", budget: int = BUDGET, source: str = "") -> str:
    """One page as text. `items` start at number offset + 1; `total` is how
    many exist when known; `more` says there are some past `items` when the
    total is not known. With a `source`, the items are someone else's words:
    they are spotlighted (decision 0018), the markers count against the
    budget, and the footer, the harness's own line, comes after the box."""
    if source:
        from estate.tools.registry import spotlight  # noqa: PLC0415

        budget -= len(spotlight(source, ""))
    shown = items[:fits(items, budget, head, sep)]
    end = offset + len(shown)
    body = sep.join(([head] if head else []) + shown)
    if source:
        body = spotlight(source, body)
    left = total - end if total is not None else None
    if len(shown) < len(items) or more or (left or 0) > 0:
        of = f" of {total}" if total is not None else ""
        count = f"{left} more" if left else "There are more"
        return body + f"\n[Items {offset + 1} to {end}{of}. {count}: call it again with offset={end}.]"
    if offset:
        return body + f"\n[Items {offset + 1} to {end}; that is the last.]"
    return body
