"""The phone door: chat, approvals and history, behind a per-phone key (decision 0009).

The dashboard's handler matches the /phone/ routes itself (its route guard
wants every path written out in dashboard.py); this module does the work:

  GET  /phone/ and its files            the app (static files, no data, no key)
  POST /phone/api/chat                  one turn, streamed like /api/chat/stream
  GET  /phone/api/approvals             the queued writes
  POST /phone/api/approvals/<id>/<verb> approve or decline one of them
  GET  /phone/api/history               the last 50 turns, text only
  GET  /phone/api/home                  what the home screen draws: the diary, today's
                                        tokens, Fox's job board (decision 0083); read only

The hands-free call (decision 0028) wraps the dashboard's own call code, so a
phone key never needs /api/:

  POST /phone/api/voice                 {audio}: base64 WAV to text, the same Parakeet
  POST /phone/api/voice/stream          {call, audio, silence_ms, busy}: one piece as he
                                        talks; the words so far and listen, hold or end (0049)
  POST /phone/api/chat {channel:"voice"} a call turn; still source "phone", never the Mac's trust
  POST /phone/api/voice/speak           {text}: the reply as WAV, or 409 when the voice is off
  POST /phone/api/call/narrate          {tool} or {approval}: the line Alfred says
  POST /phone/api/call/verdict          {id, text}: a spoken yes or no to a waiting write

Send to Alfred (decision 0063), for the two Apple Shortcuts:

  POST /phone/api/share                 {url} {text} {image} or {data}: 202 at once, and the
                                        shared content runs as a turn, marked third party
  POST /phone/api/ask                   {message}: one turn, the reply as JSON {reply}

The swipe trace (decision 0267), on until SWIPE_TRACE_UNTIL:

  POST /phone/api/swipe-trace           {events, cancel}: one swipe's event types, pointer
                                        types, x, y and lock, no text; to a file and the log

Every /phone/api/ call needs a key in the X-Alfred-Phone-Key header. A missing,
wrong or revoked key gets 401. A request that carries that header to any path
outside /phone/ gets 403, so a phone key never reaches the dashboard's /api/.

Keys: `estate phone add <name>` prints a new key once and keeps only its
SHA-256 in <home>/phones.json; `estate phone list`; `estate phone revoke <name>`.

The dashboard server still binds to 127.0.0.1. Reaching this door from outside
the Mac needs a tunnel that forwards only /phone/, which the owner sets up.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path

from estate.config import load_settings

_log = logging.getLogger(__name__)

# Decision 0270: nothing in the Estate configures logging, so Python drops every
# line under WARNING. The call timing lines get their own stderr handler, which
# the Studio keeps in ~/.estate/logs/supervisor.err.log.
_timing = logging.getLogger(__name__ + ".timing")
_timing.setLevel(logging.INFO)
if not _timing.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(message)s"))
    _timing.addHandler(_handler)

HEADER = "X-Alfred-Phone-Key"
PHONES = "phones.json"
HISTORY_TURNS = 50
VERBS = ("approve", "decline")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")

STATIC = Path(__file__).parent / "static"
APP = STATIC / "phone"
# What each app file name is read from. The design files are served under
# /phone/ too, so a tunnel that forwards only /phone/ still carries them.
FILES = {"index.html": APP / "index.html", "phone.js": APP / "phone.js",
         "phone.css": APP / "phone.css", "manifest.webmanifest": APP / "manifest.webmanifest",
         "icon.svg": APP / "icon.svg",
         # the Estate icon, locked in by Mr Nair on 2026-12-11; PNGs, as the SVG uses filters
         **{f"icon-{n}.png": APP / f"icon-{n}.png" for n in (32, 180, 192, 512)},
         "tokens.css": STATIC / "design" / "tokens.css", "type.css": STATIC / "design" / "type.css"}
# The faces the app uses, served under /phone/fonts/ (decision 0028).
# Decision 0083 added the round-3 faces (Michroma, Chakra Petch, Share Tech
# Mono, all SIL OFL 1.1, licences beside them in design/fonts/).
FONTS = ("barlow-condensed-600.woff2", "barlow-condensed-700.woff2", "ibm-plex-mono-400.woff2",
         "ibm-plex-mono-500.woff2", "ibm-plex-sans.woff2",
         "michroma-400.woff2", "chakra-petch-300.woff2", "chakra-petch-400.woff2",
         "chakra-petch-600.woff2", "share-tech-mono-400.woff2")
FILES.update({f"fonts/{name}": STATIC / "design" / "fonts" / name for name in FONTS})
# Decision 0083: the two cores' drawing code.
FILES["core.js"] = APP / "core.js"
# Decision 0121: Donna's page, in files of its own.
FILES["donna.js"] = APP / "donna.js"
FILES["donna.css"] = APP / "donna.css"
# Decision 0124: Gordon's page, and the plumbing the two pages share.
for _name in ("peers.js", "gordon.js", "gordon.css", "holo.js", "estate.js", "estate_chat.js",
              "builds.js", "builds.css"):
    FILES[_name] = APP / _name
# The dial's dim band. The house has no setting for quiet hours yet.
QUIET_HOURS = {"from": 23, "to": 7}
HOME_JOBS = 20          # the newest jobs the radar is given
GOOGLE_TTL = 300        # seconds a Google diary read is kept, so a poll every 30 s asks once in ten
GOOGLE_RETRY = 60       # seconds before a Google read that failed is asked again
_google: dict = {"at": 0.0, "home": "", "events": []}
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css",
         ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json", ".woff2": "font/woff2",
         ".png": "image/png"}

USAGE = """estate phone add <name>     make a key for one phone; it is printed once
estate phone list           the phones, when each was added, and which are revoked
estate phone revoke <name>  stop that phone's key working"""


# ---- keys -------------------------------------------------------------------

def digest(key: str) -> str:
    """The stored form of a key. A plain SHA-256 is enough: the key is 256
    random bits, not a password a person chose (decision 0009)."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _file(home: Path) -> Path:
    return Path(home) / PHONES


def _load(home: Path) -> list[dict]:
    path = _file(home)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8") or "{}")
    return [p for p in data.get("phones", []) if isinstance(p, dict)]


def _save(home: Path, phones: list[dict]) -> None:
    path = _file(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"phones": phones}, indent=2) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def add(home: Path, name: str) -> str:
    """Make a key for one phone and return it. Only its hash is stored, so this
    is the one time it can be shown. A name in use is refused until revoked."""
    if not NAME.match(name or ""):
        raise ValueError("A phone's name is 1 to 40 letters, digits, '.', '_' or '-'.")
    phones = _load(home)
    if any(p.get("name") == name and not p.get("revoked") for p in phones):
        raise ValueError(f"There is already a phone called {name}. Revoke it first, or pick another name.")
    key = secrets.token_urlsafe(32)
    phones = [p for p in phones if p.get("name") != name]
    phones.append({"name": name, "hash": digest(key),
                   "added": datetime.now(UTC).isoformat(timespec="seconds"), "revoked": ""})
    _save(home, phones)
    return key


def listing(home: Path) -> list[dict]:
    """The phones, without their hashes."""
    return [{"name": p.get("name", ""), "added": p.get("added", ""), "revoked": p.get("revoked", "")}
            for p in _load(home)]


def revoke(home: Path, name: str) -> bool:
    """Stop one phone's key working. False when no live phone has that name."""
    phones = _load(home)
    hit = False
    for p in phones:
        if p.get("name") == name and not p.get("revoked"):
            p["revoked"] = datetime.now(UTC).isoformat(timespec="seconds")
            hit = True
    if hit:
        _save(home, phones)
    return hit


def check(home: Path, key: str | None) -> str | None:
    """The name of the live phone this key belongs to, or None. Every stored
    hash is compared, in constant time, without stopping at a match."""
    if not key:
        return None
    given = digest(key)
    found = None
    for p in _load(home):
        same = hmac.compare_digest(given.encode(), str(p.get("hash", "")).encode())
        if same and not p.get("revoked") and found is None:
            found = p.get("name") or "?"
    return found


def cli_main(args: list[str]) -> int:
    settings = load_settings()
    settings.ensure_home()
    home = settings.home
    if len(args) == 2 and args[0] == "add":
        try:
            key = add(home, args[1])
        except ValueError as exc:
            print(exc)
            return 1
        print(f"Key for {args[1]} (shown once, only its hash is kept in {_file(home)}):\n\n  {key}\n")
        print("Open /phone/ on the phone and paste it in.")
        return 0
    if args == ["list"]:
        phones = listing(home)
        if not phones:
            print("No phones. Add one with: estate phone add <name>")
        for p in phones:
            state = f"revoked {p['revoked']}" if p["revoked"] else "live"
            print(f"{p['name']:<20} added {p['added']}  {state}")
        return 0
    if len(args) == 2 and args[0] == "revoke":
        if revoke(home, args[1]):
            print(f"Revoked {args[1]}. Its key no longer works.")
            return 0
        print(f"No live phone called {args[1]}.")
        return 1
    print(USAGE)
    return 1


# ---- what the routes answer ---------------------------------------------------

def app_file(name: str) -> tuple[bytes, str]:
    """One of the app's own files, by name, and its content type."""
    target = FILES[name]
    return target.read_bytes(), TYPES[target.suffix]


def refusal(key: str | None, ctype: str | None = None, post: bool = False) -> tuple[int, str] | None:
    """Why a /phone/api/ call is refused, as (status, text), or None to let it
    through. The key first, so an unknown path without a key is a 401 too."""
    if check(load_settings().home, key) is None:
        return 401, "This phone's key is missing, wrong or revoked."
    if post and (ctype or "").split(";", 1)[0].strip().lower() != "application/json":
        return 415, "The phone door takes only Content-Type application/json."
    return None


def read_json(raw: bytes) -> dict:
    """A POST body as a JSON object. Raises ValueError (not JSON) or
    TypeError (JSON, but not an object) for anything else."""
    payload = json.loads(raw or b"{}")
    if not isinstance(payload, dict):
        raise TypeError("the body must be a JSON object")
    return payload


def history(home: Path | None = None, turns: int = HISTORY_TURNS) -> dict:
    """The last `turns` turns of chat, across threads: role, text and time.
    A turn is one owner message and what followed it. The tool note an
    assistant row ends with is taken off; no meta is sent."""
    from estate.db import connect
    from estate.memory import tool_note

    conn = connect(home or load_settings().home)
    rows = conn.execute(
        # With no owner message at all, MIN is NULL and nothing matches: no
        # turns, rather than every row in the log.
        # Decision 0121: his talks with Donna and Gordon are on their own pages.
        "SELECT role, content, created_at FROM chat_log WHERE COALESCE(source, '') NOT IN ('oracle', 'gordon') "
        "AND id >= (SELECT MIN(id) FROM (SELECT id FROM chat_log WHERE role='user' "
        "AND COALESCE(source, '') NOT IN ('oracle', 'gordon') ORDER BY id DESC LIMIT ?)) ORDER BY id",
        (turns,)).fetchall()
    return {"turns": [{"role": r["role"],
                       "text": tool_note.strip(r["content"]) if r["role"] == "assistant" else r["content"],
                       "at": r["created_at"]} for r in rows]}


PEER_ROWS = 40


def peer_history(who: str, home: Path | None = None) -> dict:
    """GET /phone/api/donna/chat: his talk with one agent, oldest first, and
    no one else's (decision 0121)."""
    from estate.db import connect

    conn = connect(home or load_settings().home)
    rows = conn.execute("SELECT role, content, created_at FROM chat_log WHERE source = ? ORDER BY id DESC LIMIT ?",
                        (who, PEER_ROWS)).fetchall()
    return {"turns": [{"role": r["role"], "text": r["content"], "at": r["created_at"]} for r in reversed(rows)]}


def approvals_listing() -> dict:
    """The queued writes, newest first, and whether approvals are on."""
    from estate.runtime import approvals

    settings = load_settings()
    from estate.runtime import gate_card

    listing = approvals.listing(settings.home, limit=50)
    gate_card.annotate(settings.home, listing.get("requests") or [])   # decision 0213
    from estate.runtime import build_notes  # noqa: PLC0415
    build_notes.annotate(settings.home, listing.get("requests") or [])   # decision 0232
    return {**listing, "enabled": settings.approvals}


# ---- the home screen's data (decision 0083) ------------------------------------

def _local_events(conn, now: datetime) -> list[dict]:
    """The local calendar's events that start in the day before `now` or the
    24 hours after it. The app keeps those that touch its next 24 hours."""
    import sqlite3
    from datetime import timedelta

    lo, hi = (now - timedelta(days=1)).isoformat()[:16], (now + timedelta(hours=24)).isoformat()[:16]
    try:
        rows = conn.execute('SELECT title, start, "end" FROM calendar_events WHERE start >= ? AND start <= ? '
                            "ORDER BY start", (lo, hi)).fetchall()
    except sqlite3.OperationalError:   # no calendar yet
        return []
    return [{"title": str(r[0] or ""), "start": str(r[1] or ""), "end": str(r[2] or "")} for r in rows]


def _google_events(home: Path, now: datetime) -> list[dict]:
    """Google's events for today and tomorrow, when Google is signed in, read
    through the calendar tool's own reader and kept for GOOGLE_TTL seconds.
    That reader gives a start and no end, so `end` is empty and the dial draws
    a short mark. An all-day event has no time, so it has no place on the dial.

    This is the one part of the home screen that leaves the Mac: a call to
    Google with the owner's own sign-in, which may refresh and rewrite its
    token file, as `list_events` does. A read that failed is asked again
    after GOOGLE_RETRY seconds, not after GOOGLE_TTL."""
    import time
    from datetime import timedelta

    from estate.tools import google_calendar

    if not google_calendar.is_connected(home):
        return []
    if _google["home"] == str(home) and time.monotonic() - _google["at"] < GOOGLE_TTL:
        return list(_google["events"])
    events = []
    try:
        text = google_calendar.list_google_events(home, now.date().isoformat(),
                                                  (now + timedelta(days=1)).date().isoformat(), limit=40)
    except Exception:   # the dial still draws the local calendar
        text = ""
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(" | ")]
        at = next((i for i, p in enumerate(parts) if i and re.match(r"\d{4}-\d\d-\d\dT", p)), 0)
        if at:
            events.append({"title": " | ".join(parts[:at]), "start": parts[at], "end": ""})
    failed = not text or text.startswith("Google Calendar unavailable")
    _google.update(at=time.monotonic() - (GOOGLE_TTL - GOOGLE_RETRY if failed else 0), home=str(home), events=events)
    return list(events)


def _job_board(conn) -> list[dict]:
    """Fox's newest jobs, one per radar dot. `card` is the merge card's
    approval id, so the app can approve it through the approvals route."""
    import sqlite3

    names = ("id", "brief", "status", "model", "steps", "pr", "card", "updated_at")
    try:
        rows = conn.execute(f"SELECT {', '.join(names)} FROM jobs WHERE agent = 'fox' "
                            "ORDER BY id DESC LIMIT ?", (HOME_JOBS,)).fetchall()
    except sqlite3.OperationalError:   # no job board until his first job
        return []
    return [{**dict(zip(names, r)), "brief": " ".join(str(r[1] or "").split())[:140]} for r in rows]


def _tokens(home: Path) -> dict | None:
    """Today's tokens against ESTATE_DAILY_TOKENS, or None when no limit is
    set: then the app draws no arc and shows no share."""
    from estate.ops import pricing

    try:
        usage = pricing.daily_tokens(home)
    except Exception:   # a bad line in the record must not take the header down
        return None
    if not usage.get("limit"):
        return None
    return {"used": int(usage.get("used") or 0), "limit": int(usage["limit"])}


def _builders() -> dict | None:
    """How many of Fox's parallel writers have a worktree now, out of
    pool.WORKERS. None when the workshop copy is not set."""
    from estate.runtime import pool, workshop

    raw = (os.environ.get(workshop.ENV) or "").strip()
    if not raw:
        return None
    repo = Path(raw).expanduser()
    root = pool.Pool(repo).root
    busy = sum(1 for p in root.iterdir() if p.is_dir()) if root.is_dir() else 0
    return {"busy": min(busy, pool.WORKERS), "max": pool.WORKERS}


def _suite(home: Path) -> dict | None:
    """The latest eval run's counts from <home>/self/scoreboard.json, or None."""
    path = Path(home) / "self" / "scoreboard.json"
    try:
        run = (json.loads(path.read_text(encoding="utf-8")) or {}).get("run")
    except (OSError, ValueError):
        return None
    if not isinstance(run, dict) or run.get("passed") is None:
        return None
    return {"passed": int(run.get("passed") or 0), "failed": int(run.get("failed") or 0)}


def _or(default, read):
    """One source for the home screen. A source that fails is left out, so a
    bad file or a slow service never takes the whole screen down."""
    try:
        return read()
    except Exception:
        return default


def _gordon_steps(home: Path, job_id) -> list[dict]:
    """The newest steps of Gordon's check of a job (check_run.py), oldest first."""
    from estate.runtime import check_run  # noqa: PLC0415

    return [{"at": r.get("at"), "round": r.get("round"), "said": r.get("said"), "ok": r.get("ok")}
            for r in check_run.steps(home, int(job_id))[-PHONE_GORDON_STEPS:]]


PHONE_GORDON_STEPS = 12


def home(home: Path | None = None, now: datetime | None = None) -> dict:
    """GET /phone/api/home: what the home screen draws, for both agents. It
    reads, and changes nothing in the house's own data: state.db is opened
    read-only. Alfred: the diary around the next 24 hours, the quiet hours and
    today's tokens. Fox: the job board, the builders busy and the latest suite
    count. A value with no source, or whose source failed, is None or empty,
    and the app hides its mark. The Google diary is the one read that leaves
    the Mac (`_google_events`)."""
    import sqlite3

    home = Path(home or load_settings().home)
    now = now or datetime.now()
    events, board, db_path = [], [], home / "state.db"
    if db_path.is_file():
        try:
            conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
            try:
                events, board = _local_events(conn, now), _job_board(conn)
            finally:
                conn.close()
        except sqlite3.Error:   # a database that cannot be read draws an empty home, not a 500
            events, board = [], []
    events += _or([], lambda: _google_events(home, now))
    for job in board:   # decision 0247: Gordon's check, step by step, on the job's card
        job["gordon"] = _or([], lambda job=job: _gordon_steps(home, job["id"]))
    return {"alfred": {"events": events, "quiet": dict(QUIET_HOURS), "tokens": _tokens(home)},
            "fox": {"jobs": board, "builders": _or(None, _builders), "suite": _or(None, lambda: _suite(home))}}


# Decision 0156: a typed slash command runs from the phone as on the Mac,
# except these, which wait on something only the Mac's screen shows.
MAC_ONLY = {"connect": ("Signing in opens a browser window on the Studio and waits there, so "
                        "type `/connect {arg}` in the dashboard on the Studio.")}
NOT_HERE = "Commands run from the typed chat. Siri, a call and the share sheet send plain messages only."


def chat(payload: dict, emit, handle: str = "", commands: bool = False) -> None:
    """One turn from the phone, streamed through emit like the Mac's chat.

    `to` (optional): "all" says "All four" is picked. A greeting sent that way
    (or one that names the team: "hello team") is answered by Alfred, Fox,
    Donna and Gordon in turn, one `done` event each with its `agent` and, but
    for the last, `more: true` (decision 0216). Anything else goes to Alfred.

    `commands=True` is the phone app's typed chat: a slash command runs as it
    does in the dashboard (decision 0156), bar MAC_ONLY. Anywhere else (Siri's
    ask, a call) a slash command is refused, as before (decision 0009), so a
    dictated or shared "/" never runs one. "/pair <code>" is the exception
    everywhere: it links this phone (`handle`, its name) to the owner
    (decision 0017).

    On a call the app sends channel "voice", but the turn still runs as source
    "phone": door.TRUST gives "voice" the Mac's trust (owner-mac), and a phone
    key must never claim that (decision 0028). The turn is marked spoken, so
    the prompt asks for a reply made to be heard (decision 0032); the spoken
    cut (style.SHORT["voice"]) stays the safety net. A typed turn's reply is
    never cut (decision 0237)."""
    from estate.gateway import door
    from estate.loop.agent import error_text
    from estate.ops import dashboard

    source = "phone"
    message = str(payload.get("message") or "").strip()
    if not message:
        emit("done", {"error": "empty message"})
    elif (message.startswith("/") and not door.PAIR.match(message)
          and (not commands or payload.get("channel") == "voice")):
        emit("done", {"reply": NOT_HERE, "tools": [], "iterations": 0})
    elif commands and (cmd := _mac_only(message)):
        emit("done", {"reply": cmd, "tools": [], "iterations": 0})
    else:
        _talk_model(payload)
        try:
            dashboard.chat_stream(message, emit, source=source,
                                  key=str(payload.get("idempotency_key") or ""), handle=handle,
                                  spoken=payload.get("channel") == "voice",
                                  **({"agent": str(payload["agent"])} if payload.get("agent") else {}),
                                  **({"to": str(payload["to"])} if payload.get("to") else {}))
        except Exception as exc:  # surface as a terminal event, don't 500
            emit("done", {"error": error_text(exc)})


def _talk_model(payload: dict) -> None:
    """The model chip's pick (decision 0161), kept as the desktop's switcher keeps it
    (talk_models.save, decision 0158) for the agent the message goes to. Only the
    build ladder's models, or "" for Auto; Fable is never taken."""
    from estate.runtime import agents, talk_models, tree

    model = payload.get("model")
    if not isinstance(model, str) or (model and model not in tree.LADDER):
        return
    agent = str(payload.get("agent") or agents.ALFRED)
    try:
        talk_models.save(load_settings().home, agent, model)
    except (ValueError, OSError):
        pass    # an agent or model it does not know: the turn runs on the default


# ---- send to Alfred (decision 0063) ------------------------------------------

def _background(fn) -> None:
    """Run `fn` on its own thread, so the share sheet is answered at once."""
    import threading

    threading.Thread(target=fn, name="phone-share", daemon=True).start()


START = _background   # the evals swap this for a call that runs at once


def share(payload: dict, handle: str = "") -> tuple[int, dict]:
    """POST /phone/api/share: build the turn's message from what was shared
    (estate/gateway/share.py) and start it in the background. 202 when it has
    started; 400 or 413, and no turn, when the share was refused."""
    from estate.gateway import share as shared
    from estate.ops import dashboard
    from estate.runtime import agents

    try:
        message = shared.message(payload, load_settings().home)
    except shared.Refused as exc:
        return exc.status, {"ok": False, "error": str(exc)}
    # Decision 0074: shared words are someone else's, so only the Shortcut's
    # own `agent` field sends them to Fox, never their first word.
    to = agents.FOX if payload.get("agent") == agents.FOX else agents.ALFRED

    def run():
        try:
            dashboard.chat_stream(message, lambda kind, ev: None, source="phone", handle=handle,
                                  **({"agent": to} if to == agents.FOX else {}))
        except Exception:   # the share sheet has gone; the trace has the error
            import logging

            logging.getLogger(__name__).exception("a shared turn failed")
    START(run)
    who = "Fox" if to == agents.FOX else "Alfred"
    return 202, {"ok": True, "said": f"{who} has it. His answer is in the chat."}


def _mac_only(message: str) -> str:
    """The reply for a command that only the Mac can run, or ""."""
    from estate.ops import commands  # noqa: PLC0415

    parsed = commands.parse(message)
    if parsed is None or parsed[0] not in MAC_ONLY:
        return ""
    return MAC_ONLY[parsed[0]].format(arg=parsed[1] or "<name>")


def ask(payload: dict, handle: str = "") -> dict:
    """POST /phone/api/ask {message}: one turn through chat(), its reply as
    JSON, for the Siri Shortcut that cannot read an event stream."""
    done: dict = {}

    def emit(kind, ev):
        if kind == "done":
            done.update(ev)
    chat({"message": payload.get("message")}, emit, handle=handle)
    if done.get("error"):
        return {"ok": False, "error": str(done["error"])}
    return {"ok": True, "reply": str(done.get("reply") or "")}


# ---- the swipe trace (decision 0267): what the phone really sends on a swipe ----

SWIPE_TRACE_UNTIL = "2026-12-17T00:00:00Z"   # phone.js's PH_SWIPE_TRACE_UNTIL says the same
SWIPE_TRACE = "phone-swipe-trace.jsonl"
SWIPE_TRACE_MAX = 120          # events in one batch
SWIPE_TRACE_BYTES = 1_000_000  # the file stops growing here
_TRACE_TYPES = {"pointerdown", "pointermove", "pointerup", "pointercancel",
                "touchstart", "touchmove", "touchend", "touchcancel"}
_TRACE_POINTERS = {"touch", "mouse", "pen", ""}


def _trace_event(ev) -> dict | None:
    """One event, only its known fields and known values; anything else is dropped."""
    if not isinstance(ev, dict) or ev.get("t") not in _TRACE_TYPES:
        return None

    def num(key):
        try:
            return max(-100_000, min(100_000, int(ev.get(key) or 0)))
        except (TypeError, ValueError):
            return 0
    return {"t": ev["t"], "p": ev.get("p") if ev.get("p") in _TRACE_POINTERS else "",
            "x": num("x"), "y": num("y"), "lock": ev.get("lock") if ev.get("lock") in ("x", "y") else None,
            "prevented": ev.get("prevented") is True, "ms": num("ms")}


def swipe_trace(home: Path, payload: dict, now: datetime | None = None) -> tuple[int, dict]:
    """POST /phone/api/swipe-trace {events, cancel}: one swipe's events, kept to
    the fields above, appended to <home>/phone-swipe-trace.jsonl and the
    dashboard log. Refused once SWIPE_TRACE_UNTIL has passed."""
    now = now or datetime.now(UTC)
    if now >= datetime.fromisoformat(SWIPE_TRACE_UNTIL):
        return 410, {"ok": False, "error": "The swipe trace has ended."}
    raw = payload.get("events") if isinstance(payload, dict) else None
    events = [e for e in (_trace_event(ev) for ev in (raw or [])[:SWIPE_TRACE_MAX]) if e]
    if not events:
        return 400, {"ok": False, "error": "No swipe events."}
    row = {"at": now.isoformat(timespec="seconds"), "cancel": payload.get("cancel") is True, "events": events}
    path = Path(home) / SWIPE_TRACE
    if not path.exists() or path.stat().st_size < SWIPE_TRACE_BYTES:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
    _log.info("phone swipe trace: %s", " ".join(f"{e['t']}/{e['p']}/{e['lock'] or '-'}"
                                              f"{'/prevented' if e['prevented'] else ''}" for e in events))
    return 200, {"ok": True, "kept": len(events)}


# ---- the call (decision 0028): the dashboard's own call code, behind the key ----

def voice(payload: dict) -> dict:
    """POST /phone/api/voice {audio}: base64 WAV to {text} or {error}, through
    the same local Parakeet as /api/voice. Audio that is not base64 is none."""
    import base64
    import binascii

    from estate.ops import dashboard

    try:
        raw = base64.b64decode(str(payload.get("audio") or ""), validate=True)
    except (binascii.Error, ValueError):
        raw = b""
    return dashboard.transcribe_audio(raw)


def voice_stream(payload: dict) -> dict:
    """POST /phone/api/voice/stream {call, audio, silence_ms, busy}: one piece
    of the owner's turn as he talks, through the dashboard's own voice_stream:
    the running Parakeet transcript and Smart Turn's "listen", "hold" or "end"
    (decisions 0048, 0049). Traced as the phone's."""
    from estate.ops import dashboard

    return dashboard.voice_stream(payload, door="phone")


def speak(payload: dict) -> tuple[int, object, str]:
    """POST /phone/api/voice/speak {text}: (status, WAV bytes or an error dict,
    content type) from the dashboard's speak_reply. A 409 means the voice is
    off, and the app shows the reply as text and says so (decision 0053)."""
    from estate.ops import dashboard

    # Decision 0250: the call's timing, logged so a slow line shows where it
    # waited. {played_ms} alone is the phone saying a line started playing.
    if "played_ms" in payload and not payload.get("text"):
        _timing.info("call timing: played %s ms after turn end", _ms(payload.get("played_ms")))
        return 200, b'{"ok": true}', "application/json"   # bytes: the route sends a 200 body as is
    voice = str(payload.get("voice") or "")   # decision 0074: whose voice
    text = str(payload.get("text") or "")
    start = time.monotonic()
    status, body, ctype = dashboard.speak_reply(text, **({"voice": voice} if voice else {}))
    _timing.info("call timing: tts asked %s ms after turn end, took %d ms, status %d, %d chars",
                 _ms(payload.get("since_turn_end_ms")), round((time.monotonic() - start) * 1000),
                 status, len(text))
    return status, body, ctype


def _ms(value: object) -> str:
    """A client's millisecond count, as a number or a dash, never its raw text."""
    return str(int(value)) if isinstance(value, int | float) and not isinstance(value, bool) else "-"


def narrate(payload: dict) -> dict:
    """POST /phone/api/call/narrate {tool} or {approval}: the line Alfred says
    as a tool starts, or how he asks for a yes, from estate/gateway/call.py."""
    from estate.gateway import call

    ask = payload.get("approval")
    return {"line": call.ask_line(ask, bool(payload.get("fresh"))) if isinstance(ask, dict) else call.narrate(str(payload.get("tool") or ""))}


def greeting(payload: dict) -> dict:
    """POST /phone/api/call/greeting {hour, last}: the line he answers a call
    with, for the phone's own hour, never the last one it heard. A call with
    Alfred that follows a fresh morning brief or evening wrap opens with it,
    once (decision 0122)."""
    from estate.gateway import call

    agent = str(payload.get("agent") or "alfred")
    line = call.greeting(payload.get("hour"), str(payload.get("last") or ""), agent=agent)
    if agent != "alfred":
        return {"line": line}
    try:
        from estate.runtime import daily, scheduler

        piece = daily.to_say(load_settings().home, scheduler.now())
    except Exception:
        piece = ""      # the greeting is never held up by the brief
    return {"line": f"{line} {piece}" if piece else line, **({"brief": True} if piece else {})}


def call_verdict(payload: dict) -> dict:
    """POST /phone/api/call/verdict {id, text}: a spoken yes or no to waiting
    write `id`, through the dashboard's call_verdict and so its approval_verdict."""
    from estate.ops import dashboard

    return dashboard.call_verdict(payload)


def verdict(path: str, payload: dict) -> tuple[int, dict]:
    """POST /phone/api/approvals/<id>/<approve|decline> {reason?}. Edit is
    left to the Mac, and so are any arguments the body carries."""
    from estate.ops import dashboard

    parts = path.split("?", 1)[0].strip("/").split("/")   # phone, api, approvals, id, verb
    if len(parts) != 5 or not parts[3].isdigit() or parts[4] not in VERBS:
        return 404, {"ok": False, "error": "Use /phone/api/approvals/<id>/approve or decline."}
    reason = payload.get("reason")
    body = {"reason": reason if isinstance(reason, str) else ""}
    if payload.get("override") is True:     # decision 0213: Approve anyway, on a card Gordon blocked
        body["override"] = True
    try:
        return 200, dashboard.approval_verdict(int(parts[3]), parts[4], body)
    except Exception as exc:  # surface, don't 500
        return 200, {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
