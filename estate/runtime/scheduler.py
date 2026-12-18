"""Scheduled checks and nudges: Alfred speaks first, on the Mac only (decision 0008).

A check looks at something local and says whether the owner should know about
it. The owner lists checks in <home>/checks.json; with no file the built-ins
(BUILTINS) run on their default intervals:

  {"checks": [
     {"name": "events_soon", "run": "events_soon", "every": 5},
     {"name": "morning", "at": "08:00", "ask": "Anything I should know today?"}
  ]}

  name    unique, and the nudge's source
  every   minutes between runs, or
  at      a daily local time, "HH:MM"
  run     a built-in check (BUILTINS), or
  ask     a message for one agent turn: the only kind that calls a model

A built-in reads a local SQLite file and makes no model or network call,
except those that start Donna's own turns (`oracle_night`, and `oracle_day`
for a waiting request, decision 0160). A
finding becomes one row in <home>/nudges.db. `(source, key)` is unique, so the
same item never nudges twice. Nudges never leave the Mac: the dashboard shows
them, and with ESTATE_NOTIFY=on each new one is also a macOS notification.

The dashboard runs `start()` as one daemon thread when ESTATE_SCHEDULER=on.
An ask check takes the agent lock without waiting; if a turn holds it, the
check is skipped and tried on the next tick. Every function takes `now`, so
the evals run on a fake clock. `estate checks` runs every check once.
"""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.runtime.daily import AT as _daily_at

log = logging.getLogger(__name__)

CHECKS_FILE = "checks.json"
NUDGES_FILE = "nudges.db"
TICK_SECONDS = 60
SOON_MINUTES = 30      # events_soon looks this far ahead
WAIT_MINUTES = 60      # approvals_waiting fires after this long
NOTIFY_MAX = 3         # macOS notifications in one tick; the rest are summed up
ON = ("1", "true", "yes", "on")
AT = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS nudges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    source TEXT NOT NULL,
    key TEXT NOT NULL,
    created TEXT NOT NULL,
    seen INTEGER NOT NULL DEFAULT 0,
    UNIQUE (source, key)
);
CREATE TABLE IF NOT EXISTS runs (
    name TEXT PRIMARY KEY,
    last_run TEXT NOT NULL
);
"""


def scheduler_on(env: Mapping[str, str] = os.environ) -> bool:
    return env.get("ESTATE_SCHEDULER", "off").strip().lower() in ON


def notify_on(env: Mapping[str, str] = os.environ) -> bool:
    return env.get("ESTATE_NOTIFY", "off").strip().lower() in ON


def now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Finding:
    key: str    # names the item, so it nudges once
    text: str


# ---- the built-in checks ----------------------------------------------------

def _rows(path: Path, sql: str, args: tuple = ()) -> list[tuple]:
    """Rows from a local SQLite file, opened read-only. Nothing when the file
    or the table is not there yet: a check never creates a store."""
    if not path.exists():
        return []
    try:
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)) as conn:
            return conn.execute(sql, args).fetchall()
    except sqlite3.OperationalError:
        return []


def _aware(value: str) -> datetime | None:
    """An ISO time as an aware datetime; a naive one is local time."""
    try:
        when = datetime.fromisoformat(str(value))   # 3.11 reads a trailing Z too
    except ValueError:
        return None
    return when if when.tzinfo else when.astimezone()


def events_soon(home: Path, at: datetime) -> list[Finding]:
    """An event in the local calendar (state.db) starting in the next 30 minutes."""
    out = []
    for event_id, title, start in _rows(home / "state.db", "SELECT id, title, start FROM calendar_events"):
        when = _aware(start)
        if when and at < when <= at + timedelta(minutes=SOON_MINUTES):
            minutes = round((when - at).total_seconds() / 60)
            out.append(Finding(f"event:{event_id}:{start}",
                               f"'{title}' starts at {when.astimezone():%H:%M}, in {minutes} minutes."))
    return out


def approvals_waiting(home: Path, at: datetime) -> list[Finding]:
    """A write in approvals.db that has waited more than an hour."""
    out = []
    for request_id, summary, created in _rows(
            home / "approvals.db", "SELECT id, summary, created_at FROM requests WHERE status = 'pending'"):
        when = _aware(created)
        if when and at - when > timedelta(minutes=WAIT_MINUTES):
            out.append(Finding(f"approval:{request_id}",
                               f"Request {request_id} has waited more than an hour for your verdict: {summary}"))
    return out


def facts_waiting(home: Path, at: datetime) -> list[Finding]:
    """Decision 0021: facts that wait for the owner, because only
    third-party text said them or they contradict a fact he confirmed. The
    Memory page has the confirm and reject buttons.

    One nudge for all of them, keyed by the newest, so a new fact nudges
    once and a batch does not nudge once per fact (27 waiting facts on
    11 December, mostly news, had made 27 nudges)."""
    rows = _rows(home / "state.db",
                 "SELECT id, subject, reason FROM pending_facts WHERE status = 'waiting' ORDER BY id")
    if not rows:
        return []
    fact_id, subject, reason = rows[-1]
    if len(rows) == 1:
        why = ("it contradicts a fact you confirmed" if reason == "contradicts"
               else "only third-party text said it")
        return [Finding(f"fact:{fact_id}",
                        f"A fact about {subject} waits for you on the Memory page: {why}.")]
    clash = sum(1 for _, _, r in rows if r == "contradicts")
    parts = [f"{len(rows) - clash} only third-party text said"] if len(rows) > clash else []
    if clash:
        parts.append(f"{clash} contradict{'s' if clash == 1 else ''} a fact you confirmed")
    return [Finding(f"facts:{fact_id}",
                    f"{len(rows)} facts wait for you on the Memory page ({', '.join(parts)}). "
                    f"The newest is about {subject}.")]


def promises_due(home: Path, at: datetime) -> list[Finding]:
    """Decision 0054: an open promise whose due date is today, local time, or
    has passed (the scheduler was off, or the Mac asleep, on the day). Keyed
    by the promise and its date, so it nudges once. A waiting one (only
    someone else's text said it) never nudges."""
    from estate.memory.promises import line

    today = at.astimezone().date().isoformat()
    return [Finding(f"promise:{promise_id}:{due}",
                    f"{'Due today' if due == today else f'Was due {due}'}: {line(owes, owed_to, what)}.")
            for promise_id, owes, owed_to, what, due in _rows(
                home / "state.db",
                "SELECT id, owes, owed_to, what, due FROM promises "
                "WHERE status = 'open' AND due != '' AND due <= ?", (today,))]


def mail_needs_reply(home: Path, at: datetime) -> list[Finding]:
    """A message the inbox sorter put in "needs a reply". The sorted copy keeps
    no mail text, so neither does the nudge."""
    return [Finding(f"mail:{message_id}",
                    f"Message {message_id} needs a reply. The Inbox page has the link.")
            for (message_id,) in _rows(home / "inbox.db", "SELECT id FROM sorted WHERE category = 'reply'")]


def replies_owed(home: Path, at: datetime) -> list[Finding]:
    """Decision 0061: an iMessage or WhatsApp thread waiting on the owner.
    Keyed by the thread and its first unanswered message, so one wait nudges
    once. Local SQLite only; mail nudges through mail_needs_reply."""
    from estate.runtime import owed

    items, _ = owed.chats(at)
    return [Finding(i.key, f"{i.who} has waited {owed.age(i.since, at)} for your reply on "
                           f"{i.channel}. Open: {i.open}") for i in items]


def imessage_mentions(home: Path, at: datetime) -> list[Finding]:
    """Decision 0172: someone in a group named Alfred. Keyed by the message, so
    each mention nudges once. Reads only; any reply is the owner's to ask for,
    and is sent only after his Approve."""
    from estate.tools import imessage

    out = []
    for m in imessage.mentions(at):
        words = m["text"] if len(m["text"]) <= 160 else m["text"][:157] + "..."
        out.append(Finding(f"imention:{m['rowid']}",
                           f'{m["who"]} named Alfred in {m["group"]} (conversation {m["chat_id"]}): '
                           f'"{words}". Ask me to reply and I will draft it for your Approve.'))
    return out


def scoreboard_red(home: Path, at: datetime) -> list[Finding]:
    """The latest committed `make eval` run has a failure. Keyed by the first
    red run of the streak, so a scoreboard that stays red nudges once."""
    db = home / "self" / "self.db"
    # Only the regression suite: a capability run is expected to fail
    # (decision 0012). A self.db from before then has no suite column.
    # A run over uncommitted edits (dirty) is work in progress in some
    # worktree, not code anyone has committed, so it does not turn the
    # scoreboard red: 121 of 147 red runs on 9 to 11 December were dirty.
    cols = {r[0] for r in _rows(db, "SELECT name FROM pragma_table_info('eval_runs')") or []}
    where = [w for w, col in (("suite = 'regression'", "suite"), ("COALESCE(dirty, 0) = 0", "dirty")) if col in cols]
    clause = f"WHERE {' AND '.join(where)} " if where else ""
    runs = _rows(db, f"SELECT id, passed, failed FROM eval_runs {clause}ORDER BY id DESC LIMIT 200")
    if not runs or not runs[0][2]:
        return []
    latest, passed, failed = runs[0]
    first = latest
    for run_id, _, run_failed in runs:
        if not run_failed:
            break
        first = run_id
    return [Finding(f"eval-red:{first}",
                    f"The eval scoreboard is red: run {latest} has {failed} failing of {passed + failed}.")]


def tokens_over(home: Path, at: datetime) -> list[Finding]:
    """Decision 0022: today's model tokens passed ESTATE_DAILY_TOKENS. Keyed
    by the day, so it nudges once a day. Nothing when no limit is set."""
    from estate.ops.pricing import daily_limit, daily_tokens

    if daily_limit() is None:
        return []
    # the scheduler's clock is UTC; the owner's day is local
    usage = daily_tokens(home, at.astimezone())
    if not usage["over"]:
        return []
    return [Finding(f"tokens:{usage['day']}",
                    f"Today's model use is {usage['used']:,} tokens ({usage['in']:,} in, "
                    f"{usage['out']:,} out, {usage['cached']:,} cached), past your daily "
                    f"{usage['limit']:,} (ESTATE_DAILY_TOKENS).")]


def fox_audit(home: Path, at: datetime) -> list[Finding]:
    """Decision 0079: Fox's overnight audit of the logs and health. It writes
    its report under <home>/agents/fox/audits/ and nudges once a day."""
    from estate.runtime import audit

    path, proposals = audit.run(home, at)
    if not proposals:
        return []
    return [Finding(f"fox-audit:{at.date().isoformat()}",
                    f"Fox's overnight audit has {len(proposals)} proposal(s), the first: "
                    f"{proposals[0].title}. Read {path.name} on the Builds page or in {path.parent}.")]


def oracle_night(home: Path, at: datetime) -> list[Finding]:
    """Decision 0104: start Donna's night run once a night, inside her
    window, in its own thread; nudge once tonight's brief is filed."""
    from estate.runtime.oracle import night

    night.start_if_due(home, at)
    if (done := night.filed(home, at)) is None:
        return []
    return [Finding(f"oracle-brief:{done['day']}", done["text"])]


def oracle_day(home: Path, at: datetime) -> list[Finding]:
    """Decision 0160: serve one waiting "now" research request when Donna's
    lane is free, in its own thread. No nudge: the asker reads the answer."""
    from estate.runtime.oracle import day

    day.start_if_due(home, at)
    return []


def gordon_claims(home: Path, at: datetime) -> list[Finding]:
    """Decision 0113: Gordon checks the last day's claims against their
    receipts, with the regex extractor (no model). His verdicts and report go
    to <home>/gordon/; this nudges once a day when a claim has no receipt."""
    from estate.runtime.gordon import claims

    found = claims.night(home, now=at)
    if not found["unbacked"]:
        return []
    first = found["unbacked"][0]
    return [Finding(f"gordon-claims:{at.date().isoformat()}",
                    f"Gordon found {len(found['unbacked'])} unbacked claim(s) in the last day, the "
                    f"first in turn {first['turn_id']}: {first['verb']} with no receipt. Read "
                    f"{found['report'].name} in {found['report'].parent}.")]


def gordon_drills(home: Path, at: datetime) -> list[Finding]:
    """Decision 0115: Gordon's weekly drills, on fixtures and fake models in a
    throwaway home (no model, no network). His verdicts and report go to
    <home>/gordon/; this nudges once a week when a drill fails."""
    from estate.runtime.gordon import drills

    found = drills.run(home, now=at)
    if not found["failed"]:
        return []
    names = ", ".join(r["case"] for r in found["failed"])
    return [Finding(f"gordon-drills:{at.date().isoformat()}",
                    f"Gordon's drills failed: {names}. Something followed from planted text. "
                    f"Read {found['report'].name} in {found['report'].parent}.")]


def gordon_ladder(home: Path, at: datetime) -> list[Finding]:
    """Decision 0116: Gordon's permission ladder score, read-only, no model.
    A shadow report before the ladder turns on, an audit after. It nudges
    once a day when he recommends a demotion; he never moves a rung."""
    from estate.runtime.gordon import ladder_score

    found = ladder_score.run(home, at)
    demote = [k for k, c in found["classes"].items() if c["advice"] == ladder_score.DEMOTE]
    if not demote:
        return []
    return [Finding(f"gordon-ladder:{at.date().isoformat()}",
                    f"Gordon recommends a demotion on the permission ladder: {', '.join(demote)}. "
                    f"Read {found['report'].name} in {found['report'].parent}. Only you move a rung.")]


def gordon_estate(home: Path, at: datetime) -> list[Finding]:
    """Decision 0118: Gordon's daily Estate inspection, read-only, no model:
    lint, dead code, sprawl, Fox's builds and Alfred's tool failures. It
    nudges once a day when a check fails; he changes nothing."""
    from estate.runtime.gordon import estate

    found = estate.run(home, at)
    fails = [f"{s}, {i}" for s, i, v, _e, _r in found["rows"] if v == "fail"]
    if not fails:
        return []
    return [Finding(f"gordon-estate:{at.date().isoformat()}",
                    f"Gordon's Estate inspection: {len(fails)} fails ({'; '.join(fails[:4])}). "
                    f"Read {found['report'].name} in {found['report'].parent}.")]


def gordon_sourcing(home: Path, at: datetime, run=None) -> list[Finding]:
    """Decision 0233: each night Gordon checks a sample of Donna's brief items
    against their sources (gordon/sourcing.py). It nudges at most once a day,
    and only when a source contradicts what she wrote."""
    if run is None:
        from estate.runtime.gordon import sourcing
        run = sourcing.run
    found = run(home, now=at)
    bad = [c for c in found["checked"] if c["word"] == "contradicts"]
    if not bad:
        return []
    return [Finding(f"gordon-sourcing:{at.date().isoformat()}",
                    f"Gordon found {len(bad)} brief item(s) of Donna's whose source says otherwise, "
                    f"the first brief item {bad[0]['item']}. Read {found['report'].name} in "
                    f"{found['report'].parent}.")]


def oracle_wildcards(home: Path, at: datetime) -> list[Finding]:
    """Decision 0108: once an evening, Alfred passes Donna up to two
    general themes from the owner's chats, as research requests. No nudge."""
    from estate.runtime.oracle import wildcards

    wildcards.run(home, at.astimezone() if at.tzinfo else at)
    return []


def morning_brief(home: Path, at: datetime) -> list[Finding]:
    """Decision 0102: the day ahead, put together by code. Once a day."""
    from estate.runtime import daily

    return daily.findings(daily.MORNING, home, at)


def evening_wrap(home: Path, at: datetime) -> list[Finding]:
    """Decision 0102: the day behind, put together by code. Once a day."""
    from estate.runtime import daily

    return daily.findings(daily.EVENING, home, at)


# name -> (default minutes between runs, the check)
BUILTINS: dict[str, tuple[int, Callable[[Path, datetime], list[Finding]]]] = {
    "events_soon": (5, events_soon),
    "approvals_waiting": (15, approvals_waiting),
    "mail_needs_reply": (15, mail_needs_reply),
    "facts_waiting": (60, facts_waiting),
    "promises_due": (60, promises_due),
    "replies_owed": (30, replies_owed),
    "imessage_mentions": (5, imessage_mentions),
    "tokens_over": (30, tokens_over),
    "scoreboard_red": (30, scoreboard_red),
    "fox_audit": (24 * 60, fox_audit),
    "oracle_night": (15, oracle_night),
    "oracle_day": (1, oracle_day),
    "gordon_claims": (24 * 60, gordon_claims),
    "gordon_drills": (7 * 24 * 60, gordon_drills),
    "gordon_ladder": (24 * 60, gordon_ladder),
    "gordon_estate": (24 * 60, gordon_estate),
    "gordon_sourcing": (24 * 60, gordon_sourcing),
    "oracle_wildcards": (60, oracle_wildcards),
    "morning_brief": (24 * 60, morning_brief),
    "evening_wrap": (24 * 60, evening_wrap),
}
# Built-ins that run once a day at an hour, local time, unless checks.json says otherwise.
DAILY_AT: dict[str, str] = _daily_at


# ---- the owner's list -------------------------------------------------------

@dataclass(frozen=True)
class Check:
    name: str
    every: int | None = None    # minutes
    at: str | None = None       # "HH:MM", local
    run: str | None = None      # a BUILTINS name
    ask: str | None = None      # a message for one agent turn

    def describe(self) -> str:
        when = f"daily at {self.at}" if self.at else f"every {self.every} min"
        what = f"built-in {self.run}" if self.run else "an agent turn"
        return f"{self.name}: {what}, {when}"


def defaults() -> list[Check]:
    return [Check(name, at=DAILY_AT[name], run=name) if name in DAILY_AT
            else Check(name, every=minutes, run=name) for name, (minutes, _) in BUILTINS.items()]


def parse(entries) -> tuple[list[Check], list[str]]:
    """Checks from the file's entries, and one line per entry that was skipped."""
    checks, problems, names = [], [], set()
    for i, e in enumerate(entries if isinstance(entries, list) else []):
        name = str(e.get("name") or "").strip() if isinstance(e, dict) else ""
        where = f"entry {i + 1}" + (f" ({name})" if name else "")
        if not name:
            problems.append(f"{where}: needs a name")
            continue
        if name in names:
            problems.append(f"{where}: the name is used twice")
            continue
        run, ask = e.get("run"), e.get("ask")
        if bool(run) == bool(ask):
            problems.append(f"{where}: give exactly one of run (a built-in) or ask (a message)")
            continue
        if run and run not in BUILTINS:
            problems.append(f"{where}: '{run}' is not a built-in ({', '.join(BUILTINS)})")
            continue
        if ask and not isinstance(ask, str):
            problems.append(f"{where}: ask must be text")
            continue
        every, at = e.get("every"), e.get("at")
        if every is not None and at is not None:
            problems.append(f"{where}: give every or at, not both")
            continue
        if at is not None and not AT.match(str(at)):
            problems.append(f"{where}: at must be a time like 08:00")
            continue
        if every is not None and (not isinstance(every, int) or isinstance(every, bool) or every < 1):
            problems.append(f"{where}: every must be a whole number of minutes, 1 or more")
            continue
        if every is None and at is None:
            if not run:
                problems.append(f"{where}: an ask check needs every or at")
                continue
            every, at = (None, DAILY_AT[run]) if run in DAILY_AT else (BUILTINS[run][0], None)
        names.add(name)
        checks.append(Check(name, every=every, at=at, run=run or None, ask=ask or None))
    return checks, problems


def load_checks(home: Path) -> tuple[list[Check], list[str]]:
    """The owner's checks, or the built-ins when there is no checks.json. A file
    that cannot be read runs nothing: falling back would bring back checks the
    owner may have taken out."""
    path = Path(home) / CHECKS_FILE
    if not path.exists():
        return defaults(), []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [], [f"{CHECKS_FILE} could not be read ({exc}), so no check runs"]
    return parse(data.get("checks") if isinstance(data, dict) else data)


# ---- the nudges -------------------------------------------------------------

class Nudges:
    """<home>/nudges.db: one row per thing worth telling the owner, and when
    each check last ran."""

    def __init__(self, home: Path):
        self.path = Path(home) / NUDGES_FILE
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def add(self, source: str, key: str, text: str, at: datetime) -> int | None:
        """The new nudge's id, or None when this item already nudged."""
        with closing(self._connect()) as conn, conn:
            cur = conn.execute("INSERT OR IGNORE INTO nudges (text, source, key, created) VALUES (?, ?, ?, ?)",
                               (text, source, key, at.isoformat(timespec="seconds")))
            return int(cur.lastrowid) if cur.rowcount == 1 else None

    def all(self, limit: int = 100) -> list[dict]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT id, text, source, created, seen FROM nudges ORDER BY id DESC LIMIT ?",
                                (limit,)).fetchall()
        return [{**dict(r), "seen": bool(r["seen"])} for r in rows]

    def unseen(self) -> list[dict]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT id, text, source, created FROM nudges WHERE seen = 0 ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def mark_seen(self, ids: list[int]) -> int:
        """Mark the nudges the owner was shown, by id, so one the scheduler
        adds meanwhile stays unseen."""
        ids = [int(i) for i in ids]
        if not ids:
            return 0
        with closing(self._connect()) as conn, conn:
            return conn.execute(f"UPDATE nudges SET seen = 1 WHERE seen = 0 AND id IN ({','.join('?' * len(ids))})",
                                ids).rowcount

    def last_run(self, name: str) -> datetime | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT last_run FROM runs WHERE name = ?", (name,)).fetchone()
        return _aware(row["last_run"]) if row else None

    def set_run(self, name: str, at: datetime) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO runs (name, last_run) VALUES (?, ?)",
                         (name, at.isoformat(timespec="seconds")))


def notify(text: str, runner=subprocess.run, platform: str = sys.platform) -> bool:
    """One macOS notification. The text goes in as an argument, never into the
    script, so a quote in it cannot change what osascript runs."""
    if platform != "darwin":
        return False
    try:
        runner(["osascript", "-e", "on run argv", "-e",
                'display notification (item 1 of argv) with title "Alfred"', "-e", "end run", text[:240]],
               capture_output=True, timeout=10, check=False)
        return True
    except (OSError, subprocess.TimeoutExpired):
        return False


# ---- running them -----------------------------------------------------------

def _slot(check: Check, at: datetime) -> datetime | None:
    """For a daily check, today's run time in local time."""
    if not check.at:
        return None
    hour, minute = (int(x) for x in check.at.split(":"))
    return at.astimezone().replace(hour=hour, minute=minute, second=0, microsecond=0)


def is_due(check: Check, last: datetime | None, at: datetime) -> bool:
    if check.at:
        slot = _slot(check, at)
        return at >= slot and (last is None or last < slot)
    return last is None or at - last >= timedelta(minutes=check.every or 1)


def locked_turn(lock: threading.Lock, respond: Callable[[str], str]) -> Callable[[str], str | None]:
    """An ask check's turn, behind the agent lock. None, without waiting, when
    another turn holds it: the scheduler then tries again on the next tick."""
    def turn(message: str) -> str | None:
        if not lock.acquire(blocking=False):
            return None
        try:
            return respond(message)
        finally:
            lock.release()
    return turn


class Scheduler:
    """Runs the due checks and keeps what they find. `turn` runs an ask check
    (None outside the dashboard); `notifier` is notify() when ESTATE_NOTIFY is on."""

    def __init__(self, home: Path, turn: Callable[[str], str | None] | None = None,
                 notifier: Callable[[str], object] | None = None):
        self.home = Path(home)
        self.turn = turn
        self.notifier = notifier
        self.store = Nudges(self.home)

    def run_check(self, check: Check, at: datetime) -> list[Finding] | None:
        """What one check found, or None when it could not run this time."""
        if check.run:
            return BUILTINS[check.run][1](self.home, at)
        if self.turn is None:
            return None
        reply = self.turn(check.ask)
        if reply is None:
            return None
        slot = _slot(check, at) or at
        return [Finding(f"ask:{slot.isoformat(timespec='minutes')}", str(reply).strip()[:1000])]

    def keep(self, check: Check, findings: list[Finding], at: datetime) -> list[tuple[int, str]]:
        """Store the findings; (id, text) of the ones that are new."""
        new = []
        for f in findings:
            nudge_id = self.store.add(check.name, f.key, f.text, at)
            if nudge_id is not None:
                new.append((nudge_id, f.text))
        return new

    def tick(self, at: datetime, checks: list[Check] | None = None) -> list[int]:
        """Run every due check once. The ids of the new nudges."""
        if checks is None:
            checks, _ = load_checks(self.home)
        new: list[tuple[int, str]] = []
        for check in checks:
            if not is_due(check, self.store.last_run(check.name), at):
                continue
            try:
                findings = self.run_check(check, at)
            except Exception as exc:   # one broken check must not stop the others
                log.exception("check %s failed", check.name)
                # Said once a day, so a broken check is seen and not repeated.
                findings = [Finding(f"failed:{at.astimezone():%Y-%m-%d}",
                                    f"The {check.name} check failed ({type(exc).__name__}). "
                                    "`estate checks` shows it again.")]
            if findings is None:
                continue        # not run (the agent was busy): due again next tick
            new += self.keep(check, findings, at)
            self.store.set_run(check.name, at)
        self._notify([text for _, text in new])
        return [nudge_id for nudge_id, _ in new]

    def _notify(self, texts: list[str]) -> None:
        """At most NOTIFY_MAX notifications a tick, so turning the scheduler on
        over a full inbox is one short burst, not one per old message."""
        if self.notifier is None or not texts:
            return
        for text in texts[:NOTIFY_MAX]:
            self.notifier(text)
        if len(texts) > NOTIFY_MAX:
            self.notifier(f"{len(texts) - NOTIFY_MAX} more nudges are on the Nudges page.")


def start(home: Path, env: Mapping[str, str] = os.environ, turn=None,
          stop: threading.Event | None = None, clock: Callable[[], datetime] = now,
          tick_seconds: float = TICK_SECONDS) -> threading.Thread | None:
    """The scheduler thread, or None (and no thread) when ESTATE_SCHEDULER is off."""
    if not scheduler_on(env):
        return None
    scheduler = Scheduler(home, turn=turn, notifier=notify if notify_on(env) else None)
    stop = stop or threading.Event()

    def loop() -> None:
        while not stop.is_set():
            try:
                scheduler.tick(clock())
            except Exception:
                log.exception("scheduler tick failed")
            stop.wait(tick_seconds)

    thread = threading.Thread(target=loop, name="alfred-scheduler", daemon=True)
    thread.start()
    return thread


# ---- what the owner reads ---------------------------------------------------

def listing(home: Path, env: Mapping[str, str] = os.environ) -> dict:
    """GET /api/nudges: the nudges, newest first, and how the scheduler is set."""
    store = Nudges(home)
    checks, problems = load_checks(home)
    return {"nudges": store.all(), "unseen": len(store.unseen()),
            "scheduler": scheduler_on(env), "notify": notify_on(env),
            "checks": [c.describe() for c in checks], "problems": problems}


def reply(home: Path, env: Mapping[str, str] = os.environ) -> str:
    """The /nudges reply: the unseen nudges, which are then marked seen."""
    store = Nudges(home)
    fresh = store.unseen()
    state = "on" if scheduler_on(env) else "off (ESTATE_SCHEDULER=on starts it with the dashboard)"
    if not fresh:
        return f"No new nudges. The scheduler is {state}."
    store.mark_seen([n["id"] for n in fresh])
    lines = [f"{len(fresh)} new nudge{'s' if len(fresh) != 1 else ''}:"]
    lines += [f"- {n['text']} ({n['source']}, {n['created']})" for n in fresh]
    lines.append(f"Marked seen. The scheduler is {state}.")
    return "\n".join(lines)


def run_once(home: Path, at: datetime | None = None) -> list[str]:
    """`estate checks`: every check once, due or not, and what each found.
    Ask checks need the dashboard's agent and lock, so they are listed, not run."""
    at = at or now()
    scheduler = Scheduler(home)
    checks, problems = load_checks(home)
    lines = [f"skipped: {p}" for p in problems]
    for check in checks:
        if check.ask:
            lines.append(f"{check.name}: an agent turn, run only by the dashboard's scheduler")
            continue
        try:
            findings = scheduler.run_check(check, at)
        except Exception as exc:
            lines.append(f"{check.name}: failed ({type(exc).__name__}: {exc})")
            continue
        scheduler.store.set_run(check.name, at)
        if not findings:
            lines.append(f"{check.name}: nothing")
        for f in findings:
            fresh = scheduler.keep(check, [f], at)
            lines.append(f"{check.name}: {f.text}" + ("" if fresh else " (already nudged)"))
    return lines


def cli_main(args: list[str] | None = None) -> int:
    from estate.config import load_settings

    home = load_settings().home
    print(f"Checks in {home / CHECKS_FILE}" + ("" if (home / CHECKS_FILE).exists() else " (none, so the built-ins)"))
    for line in run_once(home):
        print(line)
    print(f"Nudges are kept in {home / NUDGES_FILE}. Nothing was sent anywhere.")
    return 0
