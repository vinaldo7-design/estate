"""The morning brief and the evening wrap (decision 0122).

Two short pieces Alfred has ready each day, put together by code from what
is already on this Mac. No model call writes them, so they cost no tokens
and say nothing the stores do not hold.

    morning (08:00)   today's calendar, promises due, writes waiting for a
                      verdict, chats waiting on a reply, Fox's builds that
                      await a ship, and the Oracle's slot: the headlines
                      she filed overnight
    evening (22:00)   what shipped today, what is still waiting, the day's
                      tokens, and tomorrow's first event

The scheduler runs both as built-in checks (`morning_brief`, `evening_wrap`),
each once a day at its hour, and keeps the text as a nudge. A piece whose
hour passed more than LATE_HOURS ago is skipped for the day. On the phone the
next call opens with it: `to_say` hands the newest unsaid piece to the call's
greeting, once, while it is still fresh.

The Oracle's slot reads her `brief_items` rows for the day. Research stays
hers; nothing here searches or summarises.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

MORNING, EVENING = "morning_brief", "evening_wrap"
AT = {MORNING: "08:00", EVENING: "22:00"}     # local time
FRESH_HOURS = {MORNING: 6, EVENING: 5}        # how long after it is made a call still opens with it
LATE_HOURS = 3          # a piece is skipped when its hour passed this long ago
MAX_EVENTS = 4
MAX_NAMED = 3           # promises, chats and headlines named before "and N more"
SAID = "said:"          # the runs row that marks a piece as spoken


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _some(items: list[str]) -> str:
    """Up to MAX_NAMED items in one sentence part, then how many more."""
    named, more = items[:MAX_NAMED], len(items) - MAX_NAMED
    return "; ".join(named) + (f"; and {more} more" if more > 0 else "")


def _events(home: Path, day) -> list[tuple[datetime, str]]:
    """The local calendar's events that start on `day`, earliest first."""
    from estate.runtime.scheduler import _aware, _rows

    out = []
    for title, start in _rows(home / "state.db", "SELECT title, start FROM calendar_events"):
        when = _aware(start)
        if when and when.astimezone().date() == day:
            out.append((when.astimezone(), str(title)))
    return sorted(out)


def _promises(home: Path, today: str) -> list[str]:
    from estate.memory.promises import line
    from estate.runtime.scheduler import _rows

    return [line(owes, to, what) for owes, to, what in _rows(
        home / "state.db", "SELECT owes, owed_to, what FROM promises "
                           "WHERE status = 'open' AND due != '' AND due <= ? ORDER BY due, id", (today,))]


def _pending(home: Path) -> int:
    from estate.runtime.scheduler import _rows

    return len(_rows(home / "approvals.db", "SELECT id FROM requests WHERE status = 'pending'"))


def _jobs(home: Path, status: str, since: datetime | None = None) -> int:
    """Fox's jobs in `status`, and with `since`, only those that got there after it."""
    from estate.runtime.scheduler import _aware, _rows

    rows = _rows(home / "state.db", "SELECT updated_at FROM jobs WHERE status = ?", (status,))
    if since is None:
        return len(rows)
    return sum(1 for (moved,) in rows if (when := _aware(moved)) and when >= since)


def _waiting(at: datetime) -> list[str]:
    """Who waits on a reply in iMessage and WhatsApp. Empty when neither can be read."""
    from estate.runtime import owed

    try:
        items, _ = owed.chats(at)
    except Exception:
        return []
    return [f"{i.who} on {i.channel}, {owed.age(i.since, at)}" for i in items]


def oracle_slot(home: Path, day: str) -> str:
    """The Oracle's part of the morning: how many items she filed for `day`
    and her first headlines. Private items are counted, never named. Empty
    when she filed nothing."""
    from estate.runtime.scheduler import _rows

    rows = _rows(home / "oracle" / "oracle.db",
                 "SELECT headline, private FROM brief_items WHERE day = ? ORDER BY id", (day,))
    if not rows:
        return ""
    open_ones = [str(h).strip().rstrip(".") for h, private in rows if not private]
    said = f"Donna filed {_count(len(rows), 'item')} overnight"
    return f"{said}: {_some(open_ones)}." if open_ones else f"{said}, all private."


def morning(home: Path, at: datetime) -> str:
    home, local = Path(home), at.astimezone()
    today = local.date()
    parts = [f"Your morning brief for {local:%A}."]
    events = _events(home, today)
    if events:
        named = [f"{when:%H:%M} {title}" for when, title in events[:MAX_EVENTS]]
        more = len(events) - MAX_EVENTS
        parts.append(f"{_count(len(events), 'event')} today: " + "; ".join(named)
                     + (f"; and {more} more." if more > 0 else "."))
    else:
        parts.append("Nothing is on your calendar today.")
    if due := _promises(home, today.isoformat()):
        parts.append(f"{_count(len(due), 'promise')} due: {_some(due)}.")
    if n := _pending(home):
        parts.append(f"{_count(n, 'write waits', 'writes wait')} for your verdict.")
    if waiting := _waiting(at):
        parts.append(f"{_count(len(waiting), 'chat waits', 'chats wait')} on your reply: {_some(waiting)}.")
    if n := _jobs(home, "awaiting_mr"):
        parts.append(f"{_count(n, 'build of Fox awaits', 'builds of Fox await')} your ship.")
    if slot := oracle_slot(home, today.isoformat()):
        parts.append(slot)
    return " ".join(parts)


def evening(home: Path, at: datetime) -> str:
    from estate.ops.pricing import daily_tokens

    home, local = Path(home), at.astimezone()
    today = local.date()
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    parts = ["Your evening wrap."]
    live = _jobs(home, "live", start)
    if live:
        parts.append(f"{_count(live, 'build')} of Fox went live today.")
    if n := _jobs(home, "awaiting_mr"):
        parts.append(f"{_count(n, 'build awaits', 'builds await')} your ship.")
    if n := _pending(home):
        parts.append(f"{_count(n, 'write still waits', 'writes still wait')} for your verdict.")
    if due := _promises(home, today.isoformat()):
        parts.append(f"{_count(len(due), 'promise is', 'promises are')} still open: {_some(due)}.")
    # The whole house, from the ledger: Alfred's own turns alone (the training
    # record) said 69,344 tokens on a day Fox's builds had read 134.7 million.
    used, fox = 0, 0
    try:
        from estate.runtime import job_spend

        spent = job_spend.today(home, local)
        used = spent["in"] + spent["out"]
        fox = sum(spent["agents"].get("fox", {}).get(k, 0) for k in ("in", "out"))
    except Exception:
        used = 0
    if not used:
        try:
            used = daily_tokens(home, local)["used"]
        except Exception:
            used = 0
    if used:
        said = (f"Today used {used / 1_000_000:.1f} million tokens"
                if used >= 100_000 else f"Today used {used:,} tokens")
        if fox >= 100_000 and fox * 2 >= used:
            said += f", {fox / 1_000_000:.1f} million of it Fox's builds"
        parts.append(said + ".")
    tomorrow = _events(home, today + timedelta(days=1))
    parts.append(f"Tomorrow starts with {tomorrow[0][1]} at {tomorrow[0][0]:%H:%M}." if tomorrow
                 else "Nothing is on your calendar tomorrow.")
    if len(parts) == 2:
        parts.insert(1, "A quiet day: nothing shipped and nothing waits.")
    return " ".join(parts)


PIECES: dict[str, Callable[[Path, datetime], str]] = {MORNING: morning, EVENING: evening}


COMMANDS = {"brief": MORNING, "wrap": EVENING}     # typed in chat as /brief and /wrap


def reply(command: str, home: Path, at: datetime | None = None) -> str:
    """`/brief` or `/wrap` typed in chat: the same piece, made now from the
    stores, at any hour. No model is asked and nothing is stored or marked."""
    return PIECES[COMMANDS[command]](Path(home), at or datetime.now().astimezone())


def findings(name: str, home: Path, at: datetime) -> list:
    """The scheduler's built-in: today's piece, keyed by the day so it is kept once."""
    from estate.runtime.scheduler import Finding

    hour, minute = (int(x) for x in AT[name].split(":"))
    slot = at.astimezone().replace(hour=hour, minute=minute, second=0, microsecond=0)
    if at - slot > timedelta(hours=LATE_HOURS):
        return []       # the Mac was off at the hour: a morning brief at 3pm helps nobody
    return [Finding(f"{name}:{at.astimezone():%Y-%m-%d}", PIECES[name](Path(home), at))]


def to_say(home: Path, at: datetime) -> str:
    """The newest piece no call has opened with yet, if it is still fresh,
    and marks it said. Empty otherwise. One read of nudges.db."""
    from estate.runtime.scheduler import NUDGES_FILE, Nudges, _aware, _rows

    home = Path(home)
    if not (home / NUDGES_FILE).exists():
        return ""
    rows = _rows(home / NUDGES_FILE, "SELECT text, source, created FROM nudges "
                                     "WHERE source IN (?, ?) ORDER BY id DESC LIMIT 1", (MORNING, EVENING))
    if not rows:
        return ""
    text, source, created = rows[0]
    made = _aware(created)
    if made is None or not (timedelta(0) <= at - made <= timedelta(hours=FRESH_HOURS[source])):
        return ""
    store = Nudges(home)
    said = store.last_run(SAID + source)
    if said is not None and said >= made:
        return ""
    store.set_run(SAID + source, at)
    return str(text)
