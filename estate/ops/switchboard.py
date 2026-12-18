"""The Settings page's data: models, who pays, what they may do, and the switches (decision 0093).

The Estate's Settings tab shows how the house is set up. Everything on it is
read here, from the code's own constants, the environment and the home, and
reading writes nothing:

    changes    the newest settings changes (settings-changes.jsonl)
    records    what the house keeps on disk, in bytes
    models     which model does which work, and the rule in the code that says so
    paid       the plan or the API, the daily limit, today's tokens, the builders
               at once and the supervisor's newest log line
    may        the permission ladder: each class of write and its rung
    voices     Fox's cloned voice; Alfred's has no name to show
    quiet      always None: the house has no quiet hours setting
    services   the helper services, the scheduler and the phone link
    phone      the phones that hold a live key, by name
    master     whether each agent is running a turn now

The rule for every panel: a source that is missing or cannot be read gives
None, never a made-up figure, and never an exception. Databases are opened
read-only (command._rows), so polling this page cannot create or change a
file under the home directory.

One thing is written, and only on the owner's own change: `note_change`
appends one line to settings-changes.jsonl when a dashboard write succeeded.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from estate import config, services
from estate.loop import plan_route
from estate.ops import command, corpus, phone, pricing, settings_api, upkeep
from estate.runtime import approvals, fox_voice, jobs, ladder, model_router, pool, scheduler, tree

CHANGES_FILE = "settings-changes.jsonl"
CHANGES_MAX = 5
WHAT_MAX = 200
TAIL_BYTES = 8192        # of a log, to find its newest line
PROBE_S = 0.3            # seconds to wait for one service to answer
# The log scripts/supervisor.py writes under the home (its `log` method).
SUPERVISOR_LOG = Path("logs") / "supervisor.jsonl"

RECORD_LABELS = {"memory": "Memory about you", "library": "Fox's reference room", "logbook": "Logbook",
                 "record": "Training record", "backups": "Backups"}

# Why each model does its work: the rule in the code that picks it, said plainly.
# estate/ops/settings_api.py settings_info: the provider's model, or its default.
WHY_CONVERSATION = "The model set for Alfred's provider answers his turns"
WHY_SMALL = "The small model runs the memory gate, the sorting and the triage"
# estate/runtime/model_router.py TABLE: the sizes, which answer only with routing on.
WHY_SIZE = {"quick": "Routing is on: a greeting, a thanks or a one-line fact goes here",
            "standard": "Routing is on: an everyday ask goes here",
            "deep": "Routing is on: design, debugging, research and long asks go here"}
SIZE_WORK = {"quick": "Quick messages", "standard": "Everyday messages", "deep": "Deep work"}
# estate/runtime/model_router.py call_model: a call turn that is not sized deep.
WHY_CALL = "A voice call is answered here unless the ask is sized deep"
# estate/runtime/jobs.py pick_model: the model a build starts on, by its brief.
BUILD_ROWS = (("Short mechanical build", jobs.SONNET,
               "A short brief for a typo, a rename or a lint fix starts here"),
              ("Any other build", jobs.OPUS,
               "Every other brief starts here; Fable only when a failed build steps up"))
# estate/runtime/tree.py SIZES: the model a slice starts on, by the size Fox gave it.
WHY_SLICE = {"tiny": "A tiny slice starts here", "small": "A small slice starts here",
             "large": "A large slice starts here"}
# estate/runtime/tree.py REVIEW_MODEL.
WHY_REVIEW = "Each slice is reviewed here before Fox commits it"


# ---------------------------------------------------------------------------
# Recent changes
# ---------------------------------------------------------------------------

def note_change(home: Path, what: str, by: str = "you") -> None:
    """Append one settings change to the home's list: the time, one line of
    what changed (cut to WHAT_MAX characters) and who made it. The home is
    made if it is not there. Never raises: a list that cannot be written
    must not fail the change it records."""
    try:
        home = Path(home)
        home.mkdir(parents=True, exist_ok=True)
        line = {"ts": datetime.now(UTC).isoformat(timespec="seconds"),
                "what": command._short(what, WHAT_MAX, one_line=True),
                "by": command._short(by, WHAT_MAX, one_line=True)}
        with (home / CHANGES_FILE).open("a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
    except Exception:
        pass


def _changes(home: Path) -> list[dict] | None:
    """The newest CHANGES_MAX changes, newest first; None with no file or no
    line that reads. A bad line is skipped."""
    path = home / CHANGES_FILE
    if not path.is_file():
        return None
    found = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and isinstance(row.get("what"), str) and row["what"] \
                and isinstance(row.get("ts"), str):
            found.append({"ts": row["ts"], "what": row["what"], "by": str(row.get("by") or "")})
    return found[-CHANGES_MAX:][::-1] or None


# ---------------------------------------------------------------------------
# Records: what is kept on disk
# ---------------------------------------------------------------------------

FOLDER_TTL = 60.0        # seconds one folder's summed size is reused: the page asks every 5 s
_FOLDER_SIZES: dict[str, tuple[float, int]] = {}


def _folder_bytes(folder: Path) -> int:
    """The sizes of the files under a folder, summed. A link is not followed.
    Walking a large folder is the slowest read on the page, so a sum is kept
    for FOLDER_TTL seconds."""
    key, at = str(folder), time.monotonic()
    kept = _FOLDER_SIZES.get(key)
    if kept is not None and at - kept[0] < FOLDER_TTL:
        return kept[1]
    size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file() and not p.is_symlink())
    _FOLDER_SIZES[key] = (at, size)
    return size


def _backup_folder() -> Path:
    """Where `estate backup` writes (estate/ops/upkeep.py `backup`)."""
    return Path.home() / upkeep.BACKUPS


def _near(folder: Path, home: Path) -> bool:
    """Whether `folder` is inside the home or sits beside it."""
    folder, home = folder.resolve(), home.resolve()
    return folder.parent == home.parent or home in folder.parents


def _records(home: Path) -> dict | None:
    """Each store that exists on disk with its size; None when none does."""
    sizes: dict[str, int] = {}
    state = home / "state.db"
    if state.is_file():
        wal = home / "state.db-wal"
        sizes["memory"] = state.stat().st_size + (wal.stat().st_size if wal.is_file() else 0)
    # corpus.FOLDER, not corpus.folder(): that one makes the folder.
    for key, folder in (("library", home / "self"), ("logbook", home / "traces"),
                        ("record", home / corpus.FOLDER)):
        if folder.is_dir():
            sizes[key] = _folder_bytes(folder)
    backups = _backup_folder()
    if _near(backups, home) and backups.is_dir():
        sizes["backups"] = _folder_bytes(backups)
    if not sizes:
        return None
    return {"total_bytes": sum(sizes.values()),
            "rows": [{"key": key, "label": RECORD_LABELS[key], "bytes": sizes[key]}
                     for key in RECORD_LABELS if key in sizes]}


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

def _model_row(agent: str, work: str, model: str, why: str) -> dict:
    return {"agent": agent, "work": work, "model": model, "why": why}


def _alfred_rows(info: dict | None) -> list[dict]:
    """Alfred's models: his own two from settings_info, then the routing
    table's sizes and the call model, each only while it answers a turn
    (model_router.decide and applies: a Claude route, routing not off, and no
    model pinned by hand)."""
    info = info or {}
    rows = [_model_row("alfred", work, info[key], why)
            for work, key, why in (("Conversation", "model", WHY_CONVERSATION),
                                   ("Small jobs", "small_model", WHY_SMALL))
            if isinstance(info.get(key), str) and info[key]]
    mode = model_router.mode()
    if info.get("provider") not in model_router.CLAUDE_PROVIDERS or model_router.manual():
        return rows
    if mode == "on":
        rows += [_model_row("alfred", SIZE_WORK[size], model_router.TABLE[size], WHY_SIZE[size])
                 for size in model_router.ORDER]
    call = model_router.call_model()
    if mode != "off" and call:
        rows.append(_model_row("alfred", "Voice calls", call, WHY_CALL))
    return rows


def _fox_rows() -> list[dict]:
    """Fox's models: a build by its brief (jobs.pick_model), a slice by its
    size (tree.SIZES) and the slice review (tree.REVIEW_MODEL)."""
    rows = [_model_row("fox", work, model, why) for work, model, why in BUILD_ROWS]
    rows += [_model_row("fox", f"{size.capitalize()} slice", model, WHY_SLICE[size])
             for size, model in tree.SIZES.items() if size in WHY_SLICE]
    rows.append(_model_row("fox", "Slice review", tree.REVIEW_MODEL, WHY_REVIEW))
    return rows


def _models(info: dict | None) -> dict | None:
    """Which model does which work, the routing mode and the retry ladder.
    The mode and the call model are the router's own reads of the process
    environment (model_router.mode, call_model)."""
    rows = command._safe(lambda: _alfred_rows(info), []) + command._safe(_fox_rows, [])
    if not rows:
        return None
    return {"routing": model_router.mode(), "rows": rows, "retry": list(tree.LADDER)}


# ---------------------------------------------------------------------------
# Paid by
# ---------------------------------------------------------------------------

def _tokens_today(home: Path, now: datetime, env: Mapping[str, str]) -> int | None:
    """Today's tokens as pricing.daily_tokens counts them against the limit
    (its `used`, the figure the phone and the token nudge read); None when
    the home has neither store it reads (the training record and state.db),
    so an empty home shows no figure, not a zero."""
    if not (home / corpus.FOLDER).is_dir() and not (home / "state.db").is_file():
        return None
    return int(pricing.daily_tokens(home, now.astimezone(), env)["used"])


def _supervisor(home: Path) -> dict | None:
    """The newest line the restart supervisor logged, as its time and event;
    None with no log or no line that reads."""
    path = home / SUPERVISOR_LOG
    if not path.is_file():
        return None
    with path.open("rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(f.tell() - TAIL_BYTES, 0))
        lines = f.read().decode("utf-8", "replace").splitlines()
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("event"):
            return {"ts": row.get("ts") or None, "event": str(row["event"])}
    return None


def _paid(home: Path, now: datetime, env: Mapping[str, str], info: dict | None) -> dict | None:
    """The route turns run on, the daily limit and today's tokens as Command
    reads them, and how many builders Fox runs at once. None when the provider
    cannot be read, since the route is then unknown."""
    provider = (info or {}).get("provider")
    if not provider:
        return None
    return {"route": plan_route.route_of(provider),
            "plan_available": bool(plan_route.available()),
            "limit": command._safe(lambda: pricing.daily_limit(env)),
            "tokens_today": command._safe(lambda: _tokens_today(home, now, env)),
            "builders": pool.WORKERS,
            "supervisor": command._safe(lambda: _supervisor(home))}


# ---------------------------------------------------------------------------
# What they may do: the permission ladder
# ---------------------------------------------------------------------------

def _args(raw) -> dict | None:
    try:
        found = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def _streaks(home: Path) -> dict[str, dict] | None:
    """ladder.streaks, read from approvals.db opened read-only: ladder's own
    reader opens the queue through approvals.Store, which makes the file. The
    rule is ladder's: each class's clean approvals since its last decline,
    edit or demotion, in the order the verdicts were given. None when the
    queue is there and cannot be read."""
    rows: list[tuple] = []
    if (home / approvals.FILE).is_file():
        read = command._rows(home / approvals.FILE,
                             "SELECT id, tool, args, status, decided_at, created_at FROM requests")
        if read is None:
            return None
        rows = [r for r in read if r[3] in ladder.VERDICTS]
    since = ladder.load(home)["since"]
    judged = sorted((ladder._when(decided or created), request_id, tool, args, status)
                    for request_id, tool, args, status, decided, created in rows)
    seen: dict[str, list] = {k: [0, None, None] for k in ladder.CLASSES}   # count, first, last
    for when, _, tool, args, status in judged:
        klass = ladder.klass_of(tool, _args(args))
        if klass not in seen:
            continue
        if since.get(klass) and when < ladder._when(since[klass]):
            continue
        if status != "approved":   # one decline or edit resets the count
            seen[klass] = [0, None, None]
            continue
        count, first, _ = seen[klass]
        seen[klass] = [count + 1, first or when, when]
    return {k: {"count": c, "days": round((last - first).total_seconds() / 86400, 1) if first else 0.0}
            for k, (c, first, last) in seen.items()}


def _may(home: Path, on: bool) -> dict | None:
    """ladder.panel's answer without its write: every class with its rung,
    its count and its whole days, and whether a promotion is proposed. None
    on a home with neither ladder.json nor approvals.db."""
    if not (home / ladder.FILE).is_file() and not (home / approvals.FILE).is_file():
        return None
    every = _streaks(home)
    if every is None:
        return None
    classes = []
    for klass, (label, covers, why) in ladder.CLASSES.items():
        s = every[klass]
        classes.append({"klass": klass, "label": label, "covers": covers, "capped": why,
                        "rung": ladder.rung(home, klass), "count": int(s["count"]),
                        # whole days, rounded down, so 13.9 never reads as the 14 a promotion needs
                        "days": int(s["days"]),
                        "proposed": ladder.proposed(home, klass, s)})
    return {"enabled": bool(on), "rungs": list(ladder.RUNGS), "after": ladder.PROMOTE_AFTER,
            "over_days": ladder.PROMOTE_DAYS, "classes": classes}


def _ladder_on() -> bool:
    """Whether the ladder is in force, as the Approvals page reads it."""
    settings = config.load_settings()
    return bool(settings.ladder and settings.approvals)


# ---------------------------------------------------------------------------
# Voices, services, phone
# ---------------------------------------------------------------------------

def _fox_voice(home: Path) -> dict | None:
    """Whether Fox's voice is ready and which variant was picked; None when
    his voice folder does not exist."""
    if not fox_voice.folder(home).is_dir():
        return None
    status = fox_voice.status(home)
    chosen = status.get("chosen")
    name = chosen.get("variant") if isinstance(chosen, dict) else None
    return {"ready": bool(status.get("ready")), "chosen": str(name) if name else None}


def _voices(home: Path) -> dict | None:
    """Alfred's voice has no name: the voice gateway reads a reference clip
    (ESTATE_VOICE_REF) and a speech model, and neither is a voice's name, so
    his part is None. None for the panel when Fox's is None too."""
    fox = command._safe(lambda: _fox_voice(home))
    if fox is None:
        return None
    return {"alfred": None, "fox": fox}


def _services(home: Path, env: Mapping[str, str]) -> dict:
    """The helper services in services.toml and whether each answers, then
    the scheduler and, when a phones file exists, the phone link."""
    rows = [{"key": name, "label": name.capitalize(),
             "on": bool(services.is_up(listed.url, timeout=PROBE_S)) if listed.url else None}
            for name, listed in services.load().items()]
    rows.append({"key": "scheduler", "label": "Scheduler", "on": bool(scheduler.scheduler_on(env))})
    linked = command._phone(home)
    if linked is not None:
        rows.append({"key": "phone", "label": "Phone link", "on": linked})
    return {"running": sum(1 for r in rows if r["on"] is True), "rows": rows}


def _phone(home: Path) -> dict | None:
    """The phones that hold a live key, by name and the day each was added;
    None with no phones file. Never a key or its digest: phone.listing leaves
    them out."""
    if not (home / phone.PHONES).is_file():
        return None
    live = [p for p in phone.listing(home) if not p.get("revoked")]
    return {"linked": bool(live),
            "keys": [{"name": str(p.get("name") or ""), "added": p.get("added") or None}
                     for p in live]}


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------

def payload(home: Path, *, fox_busy: bool = False, alfred_busy: bool = False,
            now: datetime | None = None, env: Mapping[str, str] = os.environ,
            repo: Path | None = None) -> dict:
    """GET /api/switchboard: everything the Settings page draws. `fox_busy`
    and `alfred_busy` are whether each agent's lane is held, which only the
    server knows; `env` is where the daily limit and the scheduler switch are
    read. `repo` is taken as the other Estate pages take it; no panel here
    reads the repository."""
    home = Path(home)
    now = now or datetime.now(UTC)
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    safe = command._safe
    info = safe(settings_api.settings_info)
    info = info if isinstance(info, dict) else None
    return {
        "now": now.isoformat(timespec="seconds"),
        "changes": safe(lambda: _changes(home)),
        "records": safe(lambda: _records(home)),
        "models": safe(lambda: _models(info)),
        "paid": safe(lambda: _paid(home, now, env, info)),
        "may": safe(lambda: _may(home, _ladder_on())),
        "voices": safe(lambda: _voices(home)),
        # The house has no quiet hours setting (decision 0093): phone.QUIET_HOURS
        # is a fixed band for the phone's dial, so nothing is shown.
        "quiet": None,
        "services": safe(lambda: _services(home, env)),
        "phone": safe(lambda: _phone(home)),
        "master": {"alfred": {"running": bool(alfred_busy)}, "fox": {"running": bool(fox_busy)}},
    }
