"""Write approvals: Alfred reads freely, and every write waits for the owner.

A tool call that writes (WRITES below) is not run. It is saved as a pending
request in <home>/approvals.db, and the model reads "Queued for the owner's
approval as request N" in place of the tool's result. The owner then gives one
verdict on the dashboard's Approvals page:

- approve runs the saved call once and stores its result
- decline stores a reason, and the call never runs
- edit runs the call with the arguments the owner changed

Each verdict is also written to the turn's corpus episode as a label
(estate/ops/corpus.py). A request takes one verdict; a second is refused.

`Gate` wraps the registry the way charter_guard.GuardedTools does, and the
charter guard wraps the gate, so a call a charter refuses is never queued. On
the plan route (ESTATE_PROVIDER=claude-plan) Claude Code calls the tools, so
`pre_tool_use` queues the call and denies it before it runs, and `compose`
chains it after the charter's hook. ESTATE_APPROVALS=0 leaves the registry as
it was. docs/decisions/0005-approval-queue-for-writes.md says why.

With ESTATE_LADDER on, `Gate.check` first asks the permission ladder
(estate/runtime/ladder.py, decision 0006) which rung the call's class is on:
off and read refuse, draft saves it unrun, ask queues it, earned runs it.
"""

from __future__ import annotations

import fnmatch
import importlib
import json
import logging
import re
import sqlite3
from collections.abc import Callable, Iterable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from estate.runtime import card_headline, redraft, send_it
from estate.runtime.card_headline import summary  # noqa: F401 -- the card's first line (0273)
from estate.runtime.merge_card import merge_sentence
from estate.runtime.reply_claims import claims_note  # noqa: F401 -- for callers

log = logging.getLogger(__name__)

FILE = "approvals.db"

# The tools that change something outside the turn. A tool missing from here
# is a read and runs at once, so a new tool that writes must be added.
WRITES = frozenset({
    "send_message",      # a draft in the outbox
    "draft_imessage",    # Messages opened with a reply filled in (decision 0059)
    "draft_whatsapp", "send_imessage",  # WhatsApp opened with a reply (0060); sent from his iMessage (0172)
    "create_event",      # an event on the calendar
    "save_note",         # a fact in personal memory
    "update_soul",       # a standing rule in the persona
    "create_skill",      # a SKILL.md file
    "edit_skill",        # named bullets of one (decision 0021)
    "create_reminder",   # Apple Reminders
    "create_note",       # Apple Notes
    "run_command",       # a command in a container
    "schedule_task",     # a recurring run (a stub today; a write when built)
    "move_to_trash",     # files renamed into ~/.Trash, one batch (decision 0064)
})
# Tools that read or write by one argument: tool -> (argument, values that write).
MIXED = {"manage_memory": ("action", ("update", "delete"))}

# Decision 0015, the Rule of Two. A turn that has read text someone else
# wrote (UNTRUSTED, named as in corpus.SOURCES) may have been told what to do
# by it, so from then on every tool that can carry data off the Mac or to a
# model (OUTBOUND, and the `extra` writes such as Shared Memory's remember)
# waits for the owner, whatever an allow rule or the Earned rung says.
UNTRUSTED = {"list_mail": "mail", "read_mail": "mail", "read_apple_mail": "mail",
             "list_imessages": "messages", "read_imessages": "messages",
             "list_whatsapp": "messages", "read_whatsapp": "messages",
             "search_web": "web", "get_weather": "weather", "read_page": "web", "github_read": "github",
             # a long result saved by any tool; the Apple calendar holds invites
             "read_result": "saved result", "read_apple_calendar": "calendar",
             # file names, chosen by whoever sent the file (decision 0064)
             "disk_report": "files",
             # Fox's report and the job board may quote mail or pages he read
             # in the logs (decision 0078)
             "forward": "fox", "builds": "fox"}
OUTBOUND = frozenset({
    "send_message",    # a message meant for someone else
    "draft_imessage",  # a reply meant for someone else, sent by the owner
    "draft_whatsapp", "send_imessage",  # the same in WhatsApp; sent from his own iMessage
    "create_event",    # Google Calendar, with attendees
    "save_note",       # Shared Memory, when connected
    "run_command",     # a container that can reach the network
    "schedule_task",   # a later run with the same reach
})
# Writes every later turn reads (the persona, skills, memory): an injected
# instruction saved here would outlive the tainted turn, so they ask too.
PERSISTENT = frozenset({"update_soul", "create_skill", "edit_skill", "manage_memory", "save_note"})
# Tools that open an address (estate/tools/read_page.py). An address that
# appeared in the owner's message, or in what a LINK_SOURCES tool returned
# earlier this turn, opens at once; any other is queued. The model reading
# someone's page could be told to compose an address that carries the owner's
# data off in its query string; an address copied from the page or a search
# result cannot hold more than its author already put there.
LINK_TOOLS = {"read_page": "url"}
LINK_SOURCES = frozenset({"search_web", "read_page"})
_URL = re.compile(r"https?://[^\s<>\"'`)\]]+")


def links_in(text: Any) -> set[str]:
    """Every http(s) address in `text`, without trailing punctuation or #fragment."""
    return {normal_link(u) for u in _URL.findall(str(text or ""))}


def normal_link(url: Any) -> str:
    return str(url or "").strip().rstrip(".,;:!?").split("#", 1)[0]

QUEUED = ("Queued for the owner's approval as request {id}. It has not run. Tell the owner "
          "it waits for their Approve, Decline or Edit, a card in the phone app or the dashboard, "
          "and do not call it again.")
VERBS = {"approve": "approved", "decline": "declined", "edit": "edited"}
PENDING, RUNNING, CHECKING = "pending", "running", "checking"   # checking: Gordon's, not yet the owner's (0247)
HELD = "held"   # decision 0226: approved during a turn, runs when the turn ends
RAN_UNASKED = ("earned", "allowed")   # ran without a verdict, and recorded
SUMMARY_MAX, REASON_MAX = 160, 2000   # a message's card (SENDERS) is never cut (0237)
SENDERS = frozenset({"send_message", "draft_imessage", "draft_whatsapp", "send_imessage"})

SCHEMA = """CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tool TEXT NOT NULL,
    args TEXT NOT NULL,
    turn_id TEXT NOT NULL DEFAULT '',
    call_id TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    origin TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    decided_at TEXT,
    run_args TEXT,
    result TEXT,
    reason TEXT,
    labelled INTEGER NOT NULL DEFAULT 0,
    conversation TEXT NOT NULL DEFAULT ''
)"""

# Decision 0015: the owner's policy rules. `tool` is a glob over the tool's
# name; `pattern` is "" or "*" for any arguments, else field=glob clauses
# joined by ";", each matched case-blind against that argument's text.
ALLOW, ASK, DENY = "allow", "ask", "deny"
RULE_ACTIONS = (DENY, ASK, ALLOW)   # strongest first: when several match, deny wins
RULES_SCHEMA = """CREATE TABLE IF NOT EXISTS rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tool TEXT NOT NULL,
    pattern TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    created_at TEXT NOT NULL
)"""
DENIED = ("Refused by the owner's rule {id} ({tool} {pattern}: deny). It did not run. "
          "Tell the owner, and do not call it again.")
RULE_FIELD_MAX = 200


class Refused(ValueError):
    """A verdict the queue does not accept; the message says why."""


def clauses(pattern: str) -> list[tuple[str, str]]:
    """A rule's pattern as (field, glob) pairs; [] matches any arguments."""
    pattern = (pattern or "").strip()
    if pattern in ("", "*"):
        return []
    out = []
    for clause in pattern.split(";"):
        field, sep, glob = clause.partition("=")
        if not sep or not field.strip():
            raise Refused("A pattern is field=glob clauses joined by ';', such as "
                          "to=*@example.com, or * for any arguments.")
        out.append((field.strip(), glob.strip()))
    return out


def rule_matches(rule: dict, name: str, args: dict | None) -> bool:
    if not fnmatch.fnmatchcase(name, rule["tool"]):
        return False
    a = args if isinstance(args, dict) else {}
    try:
        wanted = clauses(rule["pattern"])
    except Refused:
        return False   # a hand-edited row that does not parse matches nothing
    for field, glob in wanted:
        if field not in a:
            return False
        # a list (attendees, say) matches when any of its items does
        values = a[field] if isinstance(a[field], list) else [a[field]]
        texts = [v if isinstance(v, str) else json.dumps(v, default=str) for v in values]
        if not any(fnmatch.fnmatchcase(t.lower(), glob.lower()) for t in texts):
            return False
    return True


def rule_for(rules: list[dict], name: str, args: dict | None) -> dict | None:
    """The rule that decides this call: the strongest that matches, or None."""
    hits = [r for r in rules if r.get("action") in RULE_ACTIONS and rule_matches(r, name, args)]
    return min(hits, key=lambda r: (RULE_ACTIONS.index(r["action"]), r["id"])) if hits else None


def is_write(name: str, args: dict | None, extra: Iterable[str] = ()) -> bool:
    """True when calling `name` with `args` would write."""
    if name in WRITES or name in extra:
        return True
    if name in MIXED:
        field, values = MIXED[name]
        return isinstance(args, dict) and args.get(field) in values
    return False


def _one_line(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _trash_summary(args: dict) -> str:
    """Decision 0064: the batch's count and total size, measured when it is queued."""
    from estate.config import load_settings  # noqa: PLC0415
    from estate.tools import disk  # noqa: PLC0415 -- the disk walk loads only for a move

    try:
        alfred_home = load_settings().home
    except Exception:  # noqa: BLE001 -- the summary must not break the queue
        alfred_home = None
    return disk.batch_summary(args, alfred_home)


# Decision 0067: a memory request shows the whole fact, never just its id,
# and what he said that led to it. These tools are not cut at SUMMARY_MAX.
MEMORY_TOOLS = frozenset({"save_note", "manage_memory", "update_soul"})
MEMORY_MAX = 900
SAID_MAX = 300


def _stored(home: Path | None, kind: str, ident) -> str | None:
    """The text of fact or episode `ident` in <home>/state.db, or None when
    it is gone or cannot be read. Read only."""
    if home is None:
        return None
    path = Path(home) / "state.db"
    if not path.exists():
        return None
    table, column = ("episodes", "summary") if kind == "episode" else ("facts", "content")
    try:
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)) as conn:
            row = conn.execute(f"SELECT {column} FROM {table} WHERE id = ?", (ident,)).fetchone()
    except (sqlite3.Error, ValueError):
        return None
    return str(row[0]) if row else None


def _memory_summary(a: dict, home: Path | None) -> str:
    """manage_memory as he would say it: forget or change, with the words."""
    action, kind = str(a.get("action", "")).lower(), str(a.get("kind") or "fact")
    ident = a.get("id", "?")
    if action == "delete":
        old = _stored(home, kind, ident)
        return (f'Forget {kind} {ident}: "{old}"' if old is not None
                else f"Forget {kind} {ident} (no longer in memory)")
    if action == "update":
        old = _stored(home, kind, ident)
        new = a.get("content", "")
        return (f'Change {kind} {ident} from "{old}" to "{new}"' if old is not None
                else f'Change {kind} {ident} (no longer in memory) to "{new}"')
    return (f"{action.title()} {kind} {ident}" + (f": {a['content']}" if a.get("content") else ""))


def _home() -> Path | None:
    from estate.config import load_settings  # noqa: PLC0415

    try:
        return load_settings().home
    except Exception:  # noqa: BLE001 -- the summary must not break the queue
        return None


def detail(name: str, args: dict | None, said: str = "", home: Path | None = None) -> str:
    """The detail line the queue stores; the spoken ask reads it. `said` is his
    message behind a memory write (0067); `home` finds the fact it names."""
    a = args if isinstance(args, dict) else {}
    lines = {
        "send_message": lambda: f"Message to {a.get('to', '?')}: {a.get('body', '')}",
        "draft_imessage": lambda: f"iMessage draft to {a.get('to', '?')}: {a.get('body', '')}",
        "draft_whatsapp": lambda: f"WhatsApp draft to {a.get('to', '?')}: {a.get('body', '')}",
        "send_imessage": lambda: importlib.import_module("estate.tools.imessage").card(a),
        "create_event": lambda: f"Event '{a.get('title', '?')}' at {a.get('start', '?')}",
        "save_note": lambda: f"New fact ({a.get('subject', '?')}): \"{a.get('content', '')}\"",
        "update_soul": lambda: f"New standing rule: \"{a.get('rule', '')}\"",
        "create_skill": lambda: f"New skill '{a.get('name', '?')}': {a.get('description', '')}",
        "edit_skill": lambda: f"Edit skill '{a.get('name', '?')}': {len(a.get('edits') or [])} named bullet(s)",
        "manage_memory": lambda: _memory_summary(a, home if home is not None else _home()),
        "move_to_trash": lambda: _trash_summary(a),
        "merge_pr": lambda: merge_sentence(a),
        **dict.fromkeys(("create_reminder", "create_note"), lambda: importlib.import_module("estate.tools.apple").card(name, a)),
    }
    text = lines[name]() if name in lines else f"{name} {json.dumps(a, sort_keys=True, default=str)}"
    text = _one_line(text)
    if name in MEMORY_TOOLS:
        quote = _one_line(said)
        if quote:
            quote = quote if len(quote) <= SAID_MAX else quote[:SAID_MAX - 3] + "..."
            text += f' You said: "{quote}"'
        return text if len(text) <= MEMORY_MAX else text[:MEMORY_MAX - 3] + "..."
    whole = name in SENDERS   # a message's card shows the whole body, from any sender (0230, 0237)
    return text if whole or len(text) <= SUMMARY_MAX else text[:SUMMARY_MAX - 3] + "..."


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    """The queue: one row per write that waited, in <home>/approvals.db."""

    def __init__(self, home: Path):
        self.path = Path(home) / FILE
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.execute(SCHEMA)
            conn.execute(RULES_SCHEMA)
            redraft.add_columns(conn)   # decisions 0015 and 0250: taint, conversation

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        out = dict(row)
        for key in ("args", "run_args"):
            out[key] = json.loads(out[key]) if out.get(key) else None
        out["labelled"] = bool(out["labelled"])
        if out.get("tool") == "merge_pr" and isinstance(out.get("args"), dict):   # merge_card.py
            out["summary"] = merge_sentence(out["args"])
        return out

    def queue(self, tool: str, args: dict, turn_id: str = "", call_id: str = "",
              origin: str = "", status: str = PENDING, taint: str = "", said: str = "",
              conversation: str = "") -> int:
        """`origin` is the turn's memory.origin when it queued the call ("mail"
        once it read someone else's mail, decision 0003), so an approved fact
        keeps its provenance. The permission ladder (decision 0006) also
        stores a `draft` and an `earned` run here, so the page shows them.
        `taint` names the untrusted sources the turn had read (decision 0015)."""
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                "INSERT INTO requests (tool, args, turn_id, call_id, summary, origin, created_at, "
                "status, taint, conversation) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (tool, json.dumps(args or {}, default=str), turn_id or "", call_id or "",
                 detail(tool, args, said, self.path.parent), origin or "", _now(), status,
                 taint or "", conversation or ""))
            return int(cur.lastrowid)

    def get(self, request_id: int) -> dict | None:
        with closing(self._connect()) as conn:
            return self._row(conn.execute("SELECT * FROM requests WHERE id = ?",
                                          (request_id,)).fetchone())

    def all(self, limit: int = 200) -> list[dict]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM requests ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [self._row(r) for r in rows]

    def for_turn(self, turn_id: str) -> list[dict]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM requests WHERE turn_id = ? ORDER BY id",
                                (turn_id,)).fetchall()
        return [self._row(r) for r in rows]

    def pending(self) -> int:
        with closing(self._connect()) as conn:
            return conn.execute("SELECT COUNT(*) FROM requests WHERE status = ?",
                                (PENDING,)).fetchone()[0]

    def claim(self, request_id: int) -> bool:
        """Move a pending request to running. One conditional UPDATE, so of
        two verdicts arriving together exactly one wins."""
        with closing(self._connect()) as conn, conn:
            cur = conn.execute("UPDATE requests SET status = ?, decided_at = ? "
                               "WHERE id = ? AND status = ?", (RUNNING, _now(), request_id, PENDING))
            return cur.rowcount == 1

    def hold(self, request_id: int, run_args: dict | None, reason: str) -> bool:
        """Move a pending request to held, with the arguments it will run on.
        One conditional UPDATE, like claim, so it takes one verdict."""
        with closing(self._connect()) as conn, conn:
            cur = conn.execute("UPDATE requests SET status = ?, decided_at = ?, run_args = ?, reason = ? "
                               "WHERE id = ? AND status = ?",
                               (HELD, _now(), json.dumps(run_args, default=str), reason or None,
                                request_id, PENDING))
            return cur.rowcount == 1

    def claim_held(self, request_id: int) -> bool:
        """Move a held request to running, so it runs exactly once."""
        with closing(self._connect()) as conn, conn:
            cur = conn.execute("UPDATE requests SET status = ? WHERE id = ? AND status = ?",
                               (RUNNING, request_id, HELD))
            return cur.rowcount == 1

    def held_ids(self) -> list[int]:
        with closing(self._connect()) as conn:
            return [r[0] for r in conn.execute("SELECT id FROM requests WHERE status = ? ORDER BY id",
                                               (HELD,)).fetchall()]

    def finish(self, request_id: int, status: str, *, run_args: dict | None = None,
               result: str | None = None, reason: str | None = None) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("UPDATE requests SET status = ?, run_args = ?, result = ?, reason = ? "
                         "WHERE id = ?",
                         (status, json.dumps(run_args, default=str) if run_args is not None else None,
                          result, reason, request_id))

    def mark_labelled(self, request_id: int) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("UPDATE requests SET labelled = 1 WHERE id = ?", (request_id,))

    # ---- the owner's rules (decision 0015) ----

    def rules(self) -> list[dict]:
        with closing(self._connect()) as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM rules ORDER BY id").fetchall()]

    def add_rule(self, tool: str, pattern: str, action: str) -> int:
        tool, pattern, action = str(tool or "").strip(), str(pattern or "").strip(), str(action or "")
        if action not in RULE_ACTIONS:
            raise Refused(f"'{action}' is not a rule's action. Use allow, ask or deny.")
        if not tool or len(tool) > RULE_FIELD_MAX or len(pattern) > RULE_FIELD_MAX:
            raise Refused(f"A rule needs a tool name or glob, and both fields are at most "
                          f"{RULE_FIELD_MAX} characters.")
        clauses(pattern)   # raises with the reason when it does not parse
        if action == ALLOW and "merge" in tool and fnmatch.fnmatchcase("merge_pr", tool):
            # a merge waits for Mr Nair's own mr, every time (decision 0076)
            raise Refused("A merge is never approved by a rule. Each one waits for your ship.")
        with closing(self._connect()) as conn, conn:
            cur = conn.execute("INSERT INTO rules (tool, pattern, action, created_at) VALUES (?, ?, ?, ?)",
                               (tool, pattern, action, _now()))
            return int(cur.lastrowid)

    def remove_rule(self, rule_id: int) -> bool:
        with closing(self._connect()) as conn, conn:
            return conn.execute("DELETE FROM rules WHERE id = ?", (int(rule_id),)).rowcount == 1


# ---- in front of the tools ---------------------------------------------------

class Gate:
    """The registry as the loop sees it, with the approval queue in front of
    `execute`. Reads pass straight through; writes are queued."""

    def __init__(self, registry, home: Path, turn_id: str = "", extra: Iterable[str] = (),
                 notify=None, origin: Callable[[], str] = lambda: "", ladder: bool = False,
                 untrusted: Iterable[str] = (), outbound: Iterable[str] = (),
                 user_message: str = "", conversation: str = "", shown: str = "", asked: str = ""):
        self._registry = registry
        self.conversation = conversation   # decision 0250: a redraft replaces only within it
        self.shown, self.asked = shown, asked   # 0263: the reply he saw, and his message before it
        self.home = Path(home)
        self.turn_id = turn_id
        self.extra = frozenset(e for e in extra if e)
        self.queued: list[int] = []
        self.signer = "alfred"   # who signs send_imessage; a texting hook sets Fox or Donna (0230)
        self.consent_used = False   # his "send it" sends one card, once (decision 0263)
        self._notify = notify or (lambda kind, ev: None)
        self._origin = origin   # read when a call is queued, not when the gate is built
        self.ladder = ladder    # ESTATE_LADDER; off, every write is ask (decision 0006)
        self.tainted: list[str] = []   # untrusted sources this turn has read (decision 0015)
        # app.py adds this turn's MCP tools to both, and list_events with Google Calendar.
        self._untrusted = {**UNTRUSTED, **{n: "calendar" if n == "list_events" else "mcp"
                                           for n in untrusted if n}}
        self._outbound = frozenset(OUTBOUND | {n for n in outbound if n} | self.extra)
        # addresses LINK_TOOLS may open without asking this turn
        self.links: set[str] = links_in(user_message)
        self.user_message = user_message   # quoted on a memory request (decision 0067)
        # Decision 0063: a share from his phone holds someone else's text from the first step.
        from estate.gateway import share  # noqa: PLC0415
        if share.is_shared(user_message):
            self.tainted.append("shared")
            self._notify("taint", {"source": "shared", "tool": ""})

    def _taint(self, name: str) -> None:
        source = self._untrusted.get(name)
        if source and source not in self.tainted:
            self.tainted.append(source)
            self._notify("taint", {"source": source, "tool": name})

    def guarded(self, name: str, args: dict | None) -> bool:
        """True when a tainted turn must ask first: the call can leave the Mac, or persists."""
        return name in self._outbound or (name in PERSISTENT and is_write(name, args, self.extra))

    def _rules(self) -> list[dict]:
        try:
            return Store(self.home).rules()
        except sqlite3.Error:   # an unreadable file: no rule allows, and writes still ask
            log.exception("approvals: the rules could not be read")
            return []

    def __getattr__(self, name: str) -> Any:   # schemas, get, register, _tools ...
        return getattr(self._registry, name)

    def check(self, name: str, args: dict, call_id: str = "") -> tuple[str, str]:
        """What happens to one call: ("run", "") runs it, ("earned", "") or
        ("allowed", "") runs it and records it, ("stop", text) hands the model `text`.
        Ladder off and no rule, a write is queued (0005). The order is 0015's."""
        action, text = self._decide(name, args, call_id)
        if action != "stop":
            self._taint(name)   # it runs, so from here the turn has read it
        return action, text

    def _decide(self, name: str, args: dict, call_id: str) -> tuple[str, str]:
        write = is_write(name, args, self.extra)
        rule = rule_for(self._rules(), name, args)
        if rule and rule["action"] == DENY:
            return "stop", DENIED.format(id=rule["id"], tool=rule["tool"], pattern=rule["pattern"] or "*")
        klass, rung = None, None
        if self.ladder:
            from estate.runtime import ladder  # noqa: PLC0415 -- ladder imports this module
            klass, rung = ladder.place(self.home, name, args, self.extra)
            label = ladder.CLASSES[klass][0] if klass else ""
            if rung == ladder.OFF:
                return "stop", ladder.OFF_TEXT.format(label=label)
        said = send_it.said(self, name, args)   # 0263: his words that named a group still count
        if refused := importlib.import_module("estate.tools.imessage").text_refusal(name, args, self.signer, said=said):
            return "stop", refused   # every text checked and signed, rule or rung (0235)
        if write and self.ladder and klass:
            if rung == ladder.READ:
                return "stop", ladder.READ_TEXT.format(label=label)
            if rung == ladder.DRAFT:
                return "stop", self.queue(name, args, call_id, status="draft")
        if name == "send_imessage" and (sent := send_it.send(self, args)):   # 0263: his "send it"
            return "stop", sent
        # Else send_imessage waits (0230). Rule of Two before `not write`: a sending MCP tool reads.
        if name == "send_imessage" or (self.tainted and self.guarded(name, args)):
            return "stop", self.queue(name, args, call_id)
        if (name in LINK_TOOLS and not (rule and rule["action"] == ALLOW)
                and normal_link((args or {}).get(LINK_TOOLS[name])) not in self.links):
            return "stop", self.queue(name, args, call_id)
        if not write:
            if rule and rule["action"] == ASK:
                return "stop", self.queue(name, args, call_id)
            return "run", ""
        if rule and rule["action"] == ASK:
            return "stop", self.queue(name, args, call_id)
        if rule and rule["action"] == ALLOW:
            return "allowed", ""
        if self.ladder and klass and rung == ladder.EARNED:
            return "earned", ""
        return "stop", self.queue(name, args, call_id)

    def execute(self, name: str, args: dict[str, Any], notify=None) -> str:
        action, text = self.check(name, args)
        if action == "stop":
            return text
        result = self._registry.execute(name, args, notify=notify)
        if name in LINK_SOURCES:
            self.links |= links_in(result)
        if action in RAN_UNASKED:
            try:
                self.record_earned(name, args, result=str(result), status=action)
            except Exception:   # the write happened; a failed record must not hide it
                log.exception("approvals: %s ran as %s but was not recorded", name, action)
        return result

    def record_earned(self, name: str, args: dict, call_id: str = "", result: str | None = None,
                      status: str = "earned") -> int:
        """An Earned call (or one an allow rule let through) ran without
        asking; keep it on the Approvals page."""
        store = Store(self.home)
        request_id = store.queue(name, args, self.turn_id, call_id, origin=self._origin() or "",
                                 status=status)
        store.finish(request_id, status, run_args=args, result=result)
        return request_id

    def queue(self, name: str, args: dict, call_id: str = "", status: str = PENDING) -> str:
        """Save the call as pending (or a ladder draft); return what the model reads."""
        store = Store(self.home)
        request_id = store.queue(name, args, self.turn_id, call_id,
                                 origin=self._origin() or "", status=status,
                                 taint=",".join(self.tainted), said=self.user_message,
                                 conversation=self.conversation)
        if status == "draft":
            from estate.runtime import ladder  # noqa: PLC0415
            return ladder.DRAFT_TEXT.format(id=request_id)
        self.queued.append(request_id)
        payload, note = redraft.on_queue(store, request_id, name, args, status == PENDING,
                                         self.conversation)   # 0250
        self._notify("approval_queued", payload)
        return QUEUED.format(id=request_id) + note + card_headline.card_skill(len(self.queued))


def pre_tool_use(gate: Gate, name_of=lambda name: name):
    """The queue as a PreToolUse hook, for the plan route: a write is queued
    and denied before it runs, and Claude Code hands the model the same text
    `Gate.execute` returns. `name_of` turns mcp__alfred__<tool> into <tool>."""
    async def hook(input_data: dict, tool_use_id: str | None, context) -> dict:
        name = name_of(input_data.get("tool_name", ""))
        args = input_data.get("tool_input") or {}
        action, text = gate.check(name, args, tool_use_id or "")
        # An earned or allowed call is recorded by Gate.execute, which the
        # plan route's MCP handler calls through the same chain, with the
        # real result. Recording here too wrote it twice (decision 0015).
        if action != "stop":
            return {}
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                       "permissionDecision": "deny",
                                       "permissionDecisionReason": text}}
    return hook


def compose(*hooks):
    """Several PreToolUse hooks as one: each runs in order, and the first that
    answers (a deny) is the answer. None when there is no hook at all."""
    hooks = tuple(h for h in hooks if h is not None)
    if len(hooks) <= 1:
        return hooks[0] if hooks else None

    async def hook(input_data: dict, tool_use_id: str | None, context) -> dict:
        for each in hooks:
            out = await each(input_data, tool_use_id, context)
            if out:
                return out
        return {}
    return hook


def waiting_note(home: Path, turn_id: str, reply: str) -> str:
    """The line the owner reads under a reply that queued something, for each
    request the reply does not already name. Empty when nothing was queued."""
    lines = [f"Waiting for your approval: request {r['id']}, {r['summary']}"
             if r["status"] == PENDING else f"Drafted for you to send yourself: draft {r['id']}, {r['summary']}"
             for r in Store(home).for_turn(turn_id)
             if r["status"] in (PENDING, "draft") and f"request {r['id']}" not in reply
             and f"draft {r['id']}" not in reply]
    return ("\n\n" + "\n".join(lines)) if lines else ""


# ---- the owner's verdict -----------------------------------------------------

def runner(tools, memory=None) -> Callable[[str, dict, str], str]:
    """The `run` decide() takes, for an agent: the call runs on `tools` (the
    registry, with no gate in front) with memory.origin set to the request's
    stored origin, then put back, so a fact approved from a turn that read
    someone else's mail is still marked as theirs (decision 0003)."""
    def run(tool: str, args: dict, origin: str) -> str:
        if memory is None:
            return tools.execute(tool, args)
        before = memory.origin
        memory.origin = origin or ""
        try:
            return tools.execute(tool, args)
        finally:
            memory.origin = before
    return run


def decide(home: Path, request_id: int, verb: str, run: Callable[[str, dict, str], str], *,
           args: dict | None = None, reason: str = "") -> dict:
    """Give one verdict on a request and return the request as stored.

    `run(tool, args, origin)` runs a call on the registry without the gate;
    `origin` is the request's stored provenance, for the caller to restore
    while it runs. A request takes one verdict: anything not pending is
    refused, and nothing runs. A request whose run was cut short (the process
    died) stays `running` and is shown so; it is never run a second time."""
    verdict = _checked(verb, args, reason)
    store = Store(home)
    row = _row_or_refuse(store, request_id)
    if why := redraft.out_of_order(store, row, verdict):   # parts go out in order
        raise Refused(why)
    if row["status"] != PENDING or not store.claim(row["id"]):
        _refuse_second(store, row["id"])
    if verdict == "declined":
        store.finish(row["id"], "declined", reason=reason.strip())
        if _label(home, row, verdict, None, reason.strip()):
            store.mark_labelled(row["id"])
        return store.get(row["id"])
    return _run(home, store, row, args if verdict == "edited" else row["args"], run, reason.strip())


def hold(home: Path, request_id: int, verb: str, *, args: dict | None = None,
         reason: str = "") -> dict:
    """Decision 0226: record an approve or edit given while a turn runs, and
    run nothing yet. The request moves from pending to held with the
    arguments it will run on; `run_held` runs it once the lane frees. A
    second verdict is refused, as with `decide`."""
    verdict = _checked(verb, args, reason)
    if verdict == "declined":
        raise Refused("A decline is recorded at once; only an approval is held.")
    store = Store(home)
    row = _row_or_refuse(store, request_id)
    if why := redraft.out_of_order(store, row, verdict):   # parts go out in order
        raise Refused(why)
    run_args = args if verdict == "edited" else row["args"]
    if row["status"] != PENDING or not store.hold(row["id"], run_args, reason.strip()):
        _refuse_second(store, row["id"])
    return store.get(row["id"])


def run_held(home: Path, request_id: int, run: Callable[[str, dict, str], str]) -> dict | None:
    """Run a held request once and return it as stored, or None when it is
    not held (already run, or never held). Called with the lane free."""
    store = Store(home)
    row = store.get(int(request_id))
    if row is None or row["status"] != HELD or not store.claim_held(row["id"]):
        return None
    run_args = row["run_args"] if row["run_args"] is not None else row["args"]
    return _run(home, store, row, run_args, run, row["reason"] or "")


def _checked(verb: str, args: dict | None, reason: str) -> str:
    """The stored verdict for `verb`, or Refused with why it cannot be given."""
    verdict = VERBS.get(verb)
    if verdict is None:
        raise Refused(f"'{verb}' is not a verdict. Use approve, decline or edit.")
    if not isinstance(reason, str) or len(reason) > REASON_MAX:
        raise Refused(f"A reason is text of at most {REASON_MAX} characters.")
    if verdict == "edited" and not isinstance(args, dict):
        raise Refused("An edit needs the new arguments, as a JSON object.")
    return verdict


def _row_or_refuse(store: Store, request_id: int) -> dict:
    row = store.get(int(request_id))
    if row is None:
        raise Refused(f"There is no request {request_id}.")
    return row


def _refuse_second(store: Store, request_id: int) -> None:
    current = store.get(request_id)["status"]
    raise Refused(f"Request {request_id} was already {current}. A request takes one verdict.")


def _run(home: Path, store: Store, row: dict, run_args: dict, run, reason: str) -> dict:
    """Run a claimed request on `run_args`, store the result and label the turn.
    An edit that changed nothing is recorded as an approval."""
    verdict = "approved" if run_args == row["args"] else "edited"
    try:
        result = run(row["tool"], run_args, row["origin"])
    except Exception as exc:   # stored as the result, never re-run
        result = f"Error running {row['tool']}: {exc}"
    store.finish(row["id"], verdict, run_args=run_args, result=str(result), reason=reason or None)
    if _label(home, row, verdict, run_args, reason):
        store.mark_labelled(row["id"])
    return store.get(row["id"])


def _target(episode: dict, row: dict) -> str:
    """The episode's tool call this request came from, or the reply."""
    from estate.ops import corpus  # noqa: PLC0415 -- the ops stack loads only when asked

    calls = episode.get("tool_calls") or []
    if row["call_id"] and any(c.get("call_id") == row["call_id"] for c in calls):
        return row["call_id"]
    marker = f"request {row['id']}."
    for call in calls:
        if call.get("call_id") and marker in str(call.get("output") or ""):
            return call["call_id"]
    return corpus.REPLY


def _label(home: Path, row: dict, verdict: str, run_args: dict | None, reason: str) -> bool:
    """Write the verdict to the turn's episode. False when the turn was not
    recorded (or the label is refused): the request still holds the verdict."""
    from estate.ops import corpus  # noqa: PLC0415

    try:
        episode = corpus.find(home, row["turn_id"]) if row["turn_id"] else None
        if episode is None:
            return False
        extra: dict = {}
        if verdict == "edited":
            extra = {"before": json.dumps(row["args"], sort_keys=True, default=str),
                     "after": json.dumps(run_args, sort_keys=True, default=str)}
        note = reason or f"request {row['id']}: {row['summary']}"
        corpus.label(home, row["turn_id"], verdict, target=_target(episode, row),
                     note=note[:corpus.NOTE_MAX], **extra)
        return True
    except Exception:   # a verdict is never lost to a label that failed
        log.exception("approval %s: the corpus label was not written", row["id"])
        return False


def listing(home: Path, limit: int = 200) -> dict:
    """GET /api/approvals: the requests, newest first, and how many wait."""
    store = Store(home)
    card_headline.annotate(rows := store.all(limit))   # 0273: who asked, what approving does
    # Decision 0021: a waiting skill edit shows the diff it would make
    for row in rows:
        if row.get("tool") == "edit_skill" and row.get("status") == PENDING:
            from estate.tools.memory_admin import skill_diff  # noqa: PLC0415
            row["diff"] = skill_diff(home, row.get("args") or {})
    return {"requests": rows, "pending": store.pending()}
