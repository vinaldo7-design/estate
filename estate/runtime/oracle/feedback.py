"""Thumbs on Donna's brief items, and what she learns from them (decision 0119).

Mr Nair marks an item up or down: by number in a message to her ("Donna,
more like 3", "less like 12"), or from her page once it is built. A thumb
is a row in her own store. Two things read it, both by code:

    taste_note   the editor's message gains the headlines he liked and the
                 ones he did not, so tomorrow's scoring leans his way
    caps         a desk whose thumbs are three or more down on balance
                 gets fewer places in the brief; three or more up, more

The numbers are the brief's own: items in desk order, as the markdown shows
them. Gordon reads the same rows for his hit rate per desk.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from estate.runtime.oracle import editor, store

UP, DOWN = "up", "down"
DAYS = 60              # thumbs older than this no longer steer her
LISTED = 10            # headlines of each kind the editor is shown
LEAN = 3               # net thumbs that move a desk's places
STEP = 2               # by this many places

SCHEMA = """
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    desk TEXT NOT NULL,
    headline TEXT NOT NULL,
    verdict TEXT NOT NULL,             -- up or down
    created_at TEXT NOT NULL
);
"""


def _connect(home: Path):
    conn = store.connect(home)
    conn.executescript(SCHEMA)
    return conn


def numbered(home: Path) -> list[dict]:
    """The newest brief's items in the order its markdown numbers them: by
    desk, in the brief's desk order, then as filed."""
    from estate.runtime.oracle import desk as one  # noqa: PLC0415

    if not (store.folder(home) / store.DB).is_file():
        return []
    newest = store.rows(home, "SELECT day FROM brief_items ORDER BY id DESC LIMIT 1")
    if not newest:
        return []
    rows = store.rows(home, "SELECT id, day, desk, headline, private FROM brief_items WHERE day = ? ORDER BY id",
                      (newest[0]["day"],))
    order = list(one.DESK_TITLES)
    rows.sort(key=lambda r: (order.index(r["desk"]) if r["desk"] in order else 99, r["id"]))
    return [{**r, "number": n} for n, r in enumerate(rows, 1)]


def thumb(home: Path, number: int, up: bool) -> dict:
    """Mark item `number` of the newest brief. A second thumb on the same
    item replaces the first. Raises ValueError for a number not in the brief."""
    items = {r["number"]: r for r in numbered(home)}
    if number not in items:
        raise ValueError(f"The newest brief has items 1 to {len(items)}." if items else "There is no brief yet.")
    it = items[number]
    with closing(_connect(home)) as conn, conn:
        conn.execute("DELETE FROM feedback WHERE item_id = ?", (it["id"],))
        conn.execute("INSERT INTO feedback (item_id, day, desk, headline, verdict, created_at) "
                     "VALUES (?, ?, ?, ?, ?, ?)",
                     (it["id"], it["day"], it["desk"], it["headline"], UP if up else DOWN, store.now()))
        # the ledger carries the same thumb: Gordon's hit rate per desk reads it there
        conn.execute("UPDATE ledger SET thumb = ? WHERE item_id = ?", (UP if up else DOWN, it["id"]))
    return {**it, "verdict": UP if up else DOWN}


def clear(home: Path, item_id: int) -> None:
    """Take a thumb back: the item steers nothing."""
    with closing(_connect(home)) as conn, conn:
        conn.execute("DELETE FROM feedback WHERE item_id = ?", (item_id,))
        conn.execute("UPDATE ledger SET thumb = '' WHERE item_id = ?", (item_id,))


def recent(home: Path, now: datetime | None = None) -> list[dict]:
    if not (store.folder(home) / store.DB).is_file():
        return []
    with closing(_connect(home)) as conn:
        rows = conn.execute("SELECT desk, headline, verdict, day FROM feedback WHERE day >= ? ORDER BY id DESC",
                            (since(now),)).fetchall()
    return [dict(r) for r in rows]


def taste_note(home: Path, now: datetime | None = None) -> str:
    """For the editor: what he marked up and down lately. "" with no thumbs."""
    rows = recent(home, now)
    liked = [r["headline"] for r in rows if r["verdict"] == UP][:LISTED]
    not_liked = [r["headline"] for r in rows if r["verdict"] == DOWN][:LISTED]
    if not liked and not not_liked:
        return ""
    out = "## His thumbs\n\nScore findings like the first list higher and like the second lower.\n"
    if liked:
        out += "\nHe wanted more like:\n" + "\n".join(f"- {h}" for h in liked) + "\n"
    if not_liked:
        out += "\nHe wanted less like:\n" + "\n".join(f"- {h}" for h in not_liked) + "\n"
    return out


def since(now: datetime | None = None) -> str:
    """The first day whose thumbs still steer her."""
    return ((now or datetime.now()) - timedelta(days=DAYS)).date().isoformat()


def _places(net: int) -> int:
    """Places a desk gains or loses in the brief for a balance of thumbs."""
    if net >= LEAN:
        return STEP
    if net <= -LEAN:
        return max(1, editor.PER_DESK - STEP) - editor.PER_DESK
    return 0


def steer(rows: list[dict]) -> list[dict]:
    """What his thumbs have done, a desk a row: how many up and down, and
    the places the desk gained or lost in the brief (0 until the balance
    reaches LEAN). `rows` are thumbs, each with a desk and a verdict."""
    count: dict[str, list[int]] = {}
    for r in rows:
        both = count.setdefault(r["desk"], [0, 0])
        both[0 if r["verdict"] == UP else 1] += 1
    return [{"desk": desk, "up": up, "down": down, "places": _places(up - down)}
            for desk, (up, down) in count.items()]


def caps(home: Path, now: datetime | None = None) -> dict[str, int]:
    """Places per desk in the brief, moved by his thumbs: only the desks
    whose balance reaches LEAN either way are listed."""
    return {s["desk"]: editor.PER_DESK + s["places"] for s in steer(recent(home, now)) if s["places"]}
