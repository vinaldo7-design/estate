"""The permission ladder: each class of write sits on one rung.

  off     refused (and the class's known reads too)
  read    the write is refused; reads run
  draft   saved for the owner to send himself; it never runs
  ask     the approval queue (estate/runtime/approvals.py), the default
  earned  runs without asking, and is recorded

The rungs live in <home>/ladder.json. ESTATE_LADDER is off by default, and
off the gate never reads this file, so every class behaves as ask.

Promotion to earned is only proposed: 20 approvals in a class, spanning at
least 14 days, with no decline or edit since (and no demotion). Only the
owner's click moves it. Capped classes, which send outside the Mac, delete or
spend money, never reach earned. docs/decisions/0006-permission-ladder.md
says why.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from estate.runtime import approvals, redraft

FILE = "ladder.json"
OFF, READ, DRAFT, ASK, EARNED = "off", "read", "draft", "ask", "earned"
RUNGS = (OFF, READ, DRAFT, ASK, EARNED)   # lowest first
PROMOTE_AFTER = 20
PROMOTE_DAYS = 14
PROPOSAL = "Let Alfred do this without asking?"

# class -> (label, what it covers, why it is capped or "")
CLASSES = {
    "messages": ("Messages", "send_message, draft_imessage, send_imessage, draft_whatsapp", "sends outside the Mac"),
    "calendar": ("Calendar", "create_event", ""),
    "notes": ("Notes", "save_note", ""),
    "memory": ("Memory", "manage_memory update", ""),
    "forget": ("Forgetting", "manage_memory delete", "deletes"),
    "persona": ("Standing rules", "update_soul", ""),
    "skills": ("Skills", "create_skill, edit_skill", ""),
    "apple": ("Reminders and Apple Notes", "create_reminder, create_note", ""),
    "delegate": ("Delegated coding", "delegate_task", "spends money on model calls"),
    "commands": ("Commands", "run_command", "can reach the network from its container"),
    "schedule": ("Scheduled runs", "schedule_task", "spends money on model calls"),
    "files": ("Moving files to the Bin", "move_to_trash", "moves the owner's own files"),
    "other": ("Other writes", "any other write, Shared Memory's remember included",
              "is unknown, so it may send outside the Mac"),
}
TOOL_CLASS = {
    "send_message": "messages", "draft_imessage": "messages", "draft_whatsapp": "messages",
    "send_imessage": "messages",
    "create_event": "calendar", "save_note": "notes",
    "update_soul": "persona", "create_skill": "skills", "edit_skill": "skills",
    "create_reminder": "apple",
    "create_note": "apple", "delegate_task": "delegate", "run_command": "commands",
    "schedule_task": "schedule", "move_to_trash": "files",
}
MEMORY_ACTIONS = {"search": "memory", "update": "memory", "delete": "forget"}
# Reads that belong to a class: refused only on its Off rung.
READS = {"list_events": "calendar"}
VERDICTS = ("approved", "declined", "edited")

OFF_TEXT = ("Refused: the owner has turned {label} off on the permission ladder. It did not "
            "run. Tell the owner, and do not call it again.")
READ_TEXT = ("Refused: {label} is on the Read rung of the permission ladder, so Alfred may read "
             "but not write. It did not run. Tell the owner, and do not call it again.")
DRAFT_TEXT = ("Saved as draft {id} for the owner to send or do himself. It has not run and will "
              "not run. Tell the owner the draft is on the Approvals page, and do not call it again.")


def capped(klass: str) -> bool:
    return bool(CLASSES.get(klass, ("", "", "unknown"))[2])


def klass_of(name: str, args: dict | None, extra: Iterable[str] = ()) -> str | None:
    """The class a call belongs to, or None for a read with no class."""
    if name == "manage_memory":
        return MEMORY_ACTIONS.get((args or {}).get("action") if isinstance(args, dict) else None)
    if name in TOOL_CLASS:
        return TOOL_CLASS[name]
    if name in READS:
        return READS[name]
    return "other" if approvals.is_write(name, args, extra) else None


# ---- the file ---------------------------------------------------------------

def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def load(home: Path) -> dict:
    """{"rungs": {class: rung}, "since": {class: when its count restarts}}."""
    try:
        data = json.loads((Path(home) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    return {"rungs": dict(data.get("rungs") or {}), "since": dict(data.get("since") or {})}


def _save(home: Path, data: dict) -> None:
    path = Path(home) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def rung(home: Path, klass: str) -> str:
    """The class's rung. Ask when unset or unreadable; a capped class that
    reads earned (a hand-edited file) is ask too."""
    value = load(home)["rungs"].get(klass, ASK)
    if value not in RUNGS or (value == EARNED and capped(klass)):
        return ASK
    return value


def place(home: Path, name: str, args: dict | None, extra: Iterable[str] = ()) -> tuple[str | None, str | None]:
    """(class, rung) for one call, or (None, None) when it has no class."""
    klass = klass_of(name, args, extra)
    return (klass, rung(home, klass)) if klass else (None, None)


# ---- the record -------------------------------------------------------------

def _when(text: str) -> datetime:
    when = datetime.fromisoformat(text)
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def streaks(home: Path) -> dict[str, dict]:
    """Every class's clean approvals since its last decline, edit or
    demotion, read in one pass from the approval queue's own rows, in the
    order the verdicts were given (not the order the requests were made)."""
    since = load(home)["since"]
    # Decision 0250: a card withdrawn by a redraft is not the owner's verdict.
    rows = [r for r in approvals.Store(home).all(limit=1_000_000)
            if r["status"] in VERDICTS and not redraft.withdrawn(r)]
    rows.sort(key=lambda r: (_when(r["decided_at"] or r["created_at"]), r["id"]))
    seen: dict[str, list] = {k: [0, None, None] for k in CLASSES}   # count, first, last
    for row in rows:
        klass = klass_of(row["tool"], row["args"])
        if klass not in seen:
            continue
        when = _when(row["decided_at"] or row["created_at"])
        if since.get(klass) and when < _when(since[klass]):
            continue
        if row["status"] != "approved":   # one decline or edit resets the count
            seen[klass] = [0, None, None]
            continue
        count, first, _ = seen[klass]
        seen[klass] = [count + 1, first or when, when]
    return {k: {"count": c, "days": round((last - first).total_seconds() / 86400, 1) if first else 0.0}
            for k, (c, first, last) in seen.items()}


def streak(home: Path, klass: str) -> dict:
    return streaks(home).get(klass, {"count": 0, "days": 0.0})


def proposed(home: Path, klass: str, s: dict | None = None) -> bool:
    """True when the Approvals page should ask the owner to promote it."""
    if capped(klass) or rung(home, klass) != ASK:
        return False
    s = s or streak(home, klass)
    return s["count"] >= PROMOTE_AFTER and s["days"] >= PROMOTE_DAYS


def set_rung(home: Path, klass: str, to: str) -> str:
    """The owner moves a class. Earned only from ask, only once proposed,
    never for a capped class. A demotion starts the count again."""
    if klass not in CLASSES:
        raise approvals.Refused(f"There is no class '{klass}'.")
    if to not in RUNGS:
        raise approvals.Refused(f"'{to}' is not a rung. Use one of: {', '.join(RUNGS)}.")
    label, _, why = CLASSES[klass]
    current = rung(home, klass)
    if to == EARNED:
        if why:
            raise approvals.Refused(f"{label} is capped: it {why}, so it always asks first.")
        if not proposed(home, klass):
            s = streak(home, klass)
            raise approvals.Refused(
                f"{label} has {s['count']} clean approvals over {s['days']} days on Ask. It needs "
                f"{PROMOTE_AFTER} over {PROMOTE_DAYS} days before it can run without asking.")
    data = load(home)
    data["rungs"][klass] = to
    if RUNGS.index(to) < RUNGS.index(current):
        data["since"][klass] = _now()
    _save(home, data)
    return to


def panel(home: Path, on: bool) -> dict:
    """The Approvals page's ladder panel: each class, its rung and its count."""
    classes, every = [], streaks(home)
    for klass, (label, covers, why) in CLASSES.items():
        s = every[klass]
        classes.append({"klass": klass, "label": label, "covers": covers, "capped": why,
                        "rung": rung(home, klass), "count": s["count"], "days": s["days"],
                        "proposed": proposed(home, klass, s)})
    return {"enabled": on, "rungs": list(RUNGS), "classes": classes, "proposal": PROPOSAL,
            "after": PROMOTE_AFTER, "over_days": PROMOTE_DAYS}
