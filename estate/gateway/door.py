"""The front door: what every channel's message passes through (decision 0017).

Every channel (terminal, voice, dashboard, phone, Discord, WhatsApp) reaches
`Alfred.respond(source=...)`, so the checks that must hold everywhere live here
and are called from there:

  admit(home, source, text)   one message's size, and a channel's rate per minute

and the dashboard's chat_stream, which the phone shares, uses

  ONCE.claim(session, text, key)   a repeated message is answered once
  LINE.place(session)              a second message waits its turn, told its place

and, for whose message it is: channel(source) gives its trust, person(conn,
channel, handle) reads the identity map that `estate pair` and "/pair <code>"
fill, and EVENTS names the stream events every channel sends.

The harness's own turns (a /workshop task, a scheduled check) are not a
channel's input and are not limited.
"""

from __future__ import annotations

import re
import secrets
import threading
import time
from collections import defaultdict
from contextlib import contextmanager

MAX_CHARS = 8000          # one message; longer text belongs in a file
PER_MINUTE = 20           # messages per channel per rolling minute
# The harness's own turns: a workshop task, a scheduled check, the morning
# brief. Not a channel's input, never limited.
INTERNAL = frozenset({"workshop", "scheduler", "brief"})

TOO_LONG = ("That message is {n:,} characters, over the {cap:,} one message may hold. "
            "Send it in shorter parts, or save the long text to a file and tell me where it is.")
TOO_FAST = ("That is more than {cap} messages in a minute from {source}. "
            "Wait a minute, then send it again.")


class Window:
    """At most `limit` events in a rolling window of `seconds`."""

    def __init__(self, limit: int, seconds: float) -> None:
        self.limit = limit
        self.seconds = seconds
        self._at: list[float] = []

    def allow(self, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        self._at = [t for t in self._at if now - t < self.seconds]
        if len(self._at) >= self.limit:
            return False
        self._at.append(now)
        return True


_windows: dict[tuple[str, str], Window] = {}
_lock = threading.Lock()


def admit(home, source: str, text: str, *, internal: bool = False,
          now: float | None = None) -> str:
    """The sentence that refuses this message, or "" to let it in. A message
    over the size cap is refused without counting against the rate."""
    if internal or source in INTERNAL:
        return ""
    if len(text) > MAX_CHARS:
        return TOO_LONG.format(n=len(text), cap=MAX_CHARS)
    with _lock:
        window = _windows.setdefault((str(home), source), Window(PER_MINUTE, 60))
        allowed = window.allow(now)
    return "" if allowed else TOO_FAST.format(cap=PER_MINUTE, source=source)


# ---- whose message: the channel and its trust -----------------------------------

# Who can be typing on each channel. The Mac's own doors are the owner at his
# desk; the phone door needs a key only he was given (decision 0009); a
# channel anyone can message (Discord, WhatsApp, an unknown source) is external.
TRUST = {"dashboard": "owner-mac", "cli": "owner-mac", "voice": "owner-mac",
         **dict.fromkeys(INTERNAL, "owner-mac"), "phone": "owner-phone"}
TRUSTS = ("owner-mac", "owner-phone", "external")


def channel(source: str) -> dict:
    """The `channel` event every turn records: where it came from, and trust."""
    return {"channel": source or "unknown", "trust": TRUST.get(source, "external")}


# ---- one person across channels: the identity map ---------------------------------

OWNER = "owner"
PAIR_SECONDS = 600
PAIR = re.compile(r"^/pair\s+(\d{6})$")
PAIRED = "Paired. Messages from here are now yours, the same person as on the Mac."
NOT_PAIRED = ("That pairing code is wrong or has expired. Run `estate pair` on the Mac for a "
              "new one, then send /pair and the code from here within 10 minutes.")


def new_code(conn, person: str = OWNER, now: float | None = None) -> str:
    """A six-digit code, good once for PAIR_SECONDS, that links whoever sends
    it to `person`. Expired codes are dropped as a new one is made."""
    now = time.time() if now is None else now
    code = f"{secrets.randbelow(10**6):06d}"
    conn.execute("DELETE FROM pairing_codes WHERE expires < ?", (now,))
    conn.execute("INSERT OR REPLACE INTO pairing_codes (code, person, expires) VALUES (?, ?, ?)",
                 (code, person, now + PAIR_SECONDS))
    conn.commit()
    return code


MAX_MISSES = 5     # wrong codes before every live code is dropped
_misses: dict[str, int] = defaultdict(int)


def redeem(conn, code: str, channel_name: str, handle: str, now: float | None = None) -> str | None:
    """Link (channel, handle) to the code's person and spend the code. The
    person, or None for a wrong, used or expired code or no handle. The code
    is spent by its DELETE, so two senders racing with one code cannot both
    win. After MAX_MISSES wrong codes every live code is dropped, so guessing
    ends long before the million codes are tried (the owner runs
    `estate pair` again)."""
    now = time.time() if now is None else now
    if not handle:
        return None
    row = conn.execute("SELECT person FROM pairing_codes WHERE code = ? AND expires >= ?",
                       (code, now)).fetchone()
    spent = row is not None and conn.execute(
        "DELETE FROM pairing_codes WHERE code = ? AND expires >= ?", (code, now)).rowcount == 1
    if not spent:
        where = str(conn.execute("PRAGMA database_list").fetchone()[2])   # one count per state.db
        with _lock:
            _misses[where] += 1
            locked = _misses[where] >= MAX_MISSES
            if locked:
                _misses[where] = 0
        if locked:
            conn.execute("DELETE FROM pairing_codes")
        conn.commit()
        return None
    conn.execute("INSERT OR REPLACE INTO identities (channel, handle, person) VALUES (?, ?, ?)",
                 (channel_name, handle, row[0]))
    conn.commit()
    return row[0]


def person(conn, channel_name: str, handle: str = "") -> str:
    """Who is behind this message: the owner on the Mac's own doors, the
    paired person for a known (channel, handle), else "" (nobody known)."""
    if TRUST.get(channel_name) == "owner-mac":
        return OWNER
    if not handle:
        return ""
    row = conn.execute("SELECT person FROM identities WHERE channel = ? AND handle = ?",
                       (channel_name, handle)).fetchone()
    return row[0] if row else ""


def cli_main(args: list[str]) -> int:
    """`estate pair`: print a code to send from the phone or a chat account."""
    from contextlib import closing

    from estate.config import load_settings
    from estate.db import connect

    if args:
        print("usage: estate pair   (prints a code; send /pair <code> from the other channel)")
        return 1
    settings = load_settings()
    settings.ensure_home()
    with closing(connect(settings.home)) as conn:
        code = new_code(conn)
    print(f"Pairing code {code}, good once for 10 minutes. From the phone or chat account, "
          f"send: /pair {code}")
    return 0


# ---- one event schema for every channel ------------------------------------------

# The harness's event kind -> the name every channel sees. The dashboard and
# phone streams send `envelope(kind, ev)`, and the terminal is driven by the
# same kinds (estate/gateway/cli.py run_turn), so a client written for one
# channel reads the others. Kinds not named here are the dashboard's detail
# (gate, llm, route ...) and keep only their `kind`.
EVENTS = {
    "turn_start": "turn.start",            # a turn begins: its channel and trust
    "queued": "turn.queued",               # it waits behind another turn, with its place
    "text": "item.delta",                  # reply text as it streams
    "tool_start": "tool.start",            # a tool is about to run
    "approval_queued": "approval.request",  # a write waits for the owner
    "done": "turn.end",                    # the turn's final answer
}


def envelope(kind: str, ev: dict) -> dict:
    """One event as a channel sends it: its shared name, if it has one, then
    the harness's own kind and payload."""
    named = {"event": EVENTS[kind]} if kind in EVENTS else {}
    return {**named, "kind": kind, **ev}


# ---- one turn per message, one turn at a time -----------------------------------

SAME_TEXT_SECONDS = 10     # the same words again this soon are a double send
KEY_SECONDS = 3600         # how long an idempotency key is remembered


class Once:
    """A message answered once. The same idempotency key in a session, or the
    same text within SAME_TEXT_SECONDS when no key is given, is a repeat: its
    sender waits for the first copy's answer and gets that, and nothing runs
    twice."""

    def __init__(self) -> None:
        self._seen: dict[tuple, dict] = {}
        self._lock = threading.Lock()

    def claim(self, session: str, text: str, key: str = "",
              now: float | None = None) -> tuple[bool, dict]:
        """(True, entry) for the first copy, which must call `finish`;
        (False, entry) for a repeat, which waits on entry["ready"]."""
        now = time.time() if now is None else now
        with self._lock:
            self._seen = {k: v for k, v in self._seen.items()
                          if now - v["at"] < (KEY_SECONDS if k[1] == "key" else SAME_TEXT_SECONDS)}
            slot = (session, "key", key) if key else (session, "text", text)
            if slot in self._seen:
                return False, self._seen[slot]
            entry = {"at": now, "ready": threading.Event(), "done": None}
            self._seen[slot] = entry
            return True, entry

    def find(self, key: str) -> dict | None:
        """The entry a key claimed, or None: never claims. A browser whose
        stream stalled asks with this for the answer. Any session: the turn
        may have opened the session the key was claimed under."""
        with self._lock:
            for (_session, kind, seen), entry in self._seen.items():
                if key and kind == "key" and seen == key and time.time() - entry["at"] < KEY_SECONDS:
                    return entry
            return None

    @staticmethod
    def finish(entry: dict, done: dict | None) -> None:
        entry["done"] = done
        entry["ready"].set()

    def discard(self, session: str, text: str, key: str = "") -> None:
        """Forget a first copy that failed or was refused, so a retry with the
        same key runs rather than getting that answer for an hour."""
        with self._lock:
            self._seen.pop((session, "key", key) if key else (session, "text", text), None)

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()


class Line:
    """The turns waiting in each session. `place` yields how many are ahead
    (the running turn counts), so 0 means this one runs now."""

    def __init__(self) -> None:
        self._count: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()

    @contextmanager
    def place(self, session: str):
        with self._lock:
            ahead = self._count[session]
            self._count[session] += 1
        try:
            yield ahead
        finally:
            with self._lock:
                self._count[session] -= 1

    def clear(self) -> None:
        with self._lock:
            self._count.clear()


ONCE = Once()
LINE = Line()


def answered(done: dict | None) -> bool:
    """Whether a turn's final payload is a real answer: not missing, not an
    error, not the door's own size or rate refusal."""
    if not done or done.get("error"):
        return False
    reply = str(done.get("reply") or "")
    return not reply.startswith(("That message is ", "That is more than "))


def queued_note(ahead: int) -> str:
    return (f"Queued: {ahead} turn{'s' if ahead != 1 else ''} ahead of this one in this "
            "chat. It runs when they finish.")


def reset() -> None:
    """Forget every window, repeat and place (a fresh process; each eval)."""
    with _lock:
        _windows.clear()
        _misses.clear()
    ONCE.clear()
    LINE.clear()
