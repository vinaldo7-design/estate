"""Everyone waiting on you: the replies the owner owes, oldest first (decision 0061).

Three sources, read each time and kept nowhere:

  mail      the inbox sorter's "needs a reply" rows (inbox.db, decision 0007);
            with Gmail connected, each thread's From header, labels and dates,
            so a thread he has answered since drops out
  iMessage  chat.db, read-only (decision 0059)
  WhatsApp  ChatStorage.sqlite, read-only (decision 0060)

A chat is owed when its newest messages are from someone else, the newest is
older than WAIT_HOURS and younger than HORIZON_DAYS. "How long" counts from
the first message after the owner's last one. A group counts only when one of
those messages names him (a word of git's user.name); the text is read for
that test here and goes nowhere else. Short codes, WhatsApp channels and
broadcast lists are not people and never count.

The opposite, mail he sent that nobody answered, is a Gmail thread whose last
message (drafts aside) carries SENT and is 3 to 30 days old. Gmail is asked
for labels and dates only (`fields`), so it cannot say who the mail went to.

`/owed` in the dashboard chat is `reply()`. The scheduler's `replies_owed`
built-in nudges once per waiting chat thread from `chats()`, which is local
SQLite only; mail already nudges through `mail_needs_reply`.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parseaddr
from pathlib import Path

from estate.tools import imessage, whatsapp

WAIT_HOURS = 4          # a chat's newest message must be older than this
HORIZON_DAYS = 30       # and younger than this, so a dead thread drops out
SENT_MIN_DAYS, SENT_MAX_DAYS = 3, 30
SCAN = 200              # at most this many chats active in the horizon, per reader
MAX_MAIL = 25           # Gmail threads fetched, per list
NOT_PEOPLE = ("@newsletter", "@broadcast")    # WhatsApp channels and broadcast lists
OWED_FIELDS = "messages(labelIds,internalDate,payload/headers)"
SENT_FIELDS = "messages(labelIds,internalDate)"


@dataclass(frozen=True)
class Item:
    channel: str        # "mail", "iMessage" or "WhatsApp"
    thread: str         # the chat or thread id
    who: str
    since: datetime     # when the wait began
    open: str           # a link, or where to find it
    key: str            # one nudge per wait


def apple_time(value) -> datetime | None:
    """A macOS message date (seconds, or nanoseconds, since 2001) as UTC.
    None for a date that is missing or makes no sense."""
    try:
        v = float(value or 0)
        if not v:
            return None
        secs = v / 1_000_000_000 if v > 100_000_000_000 else v
        return datetime.fromtimestamp(imessage.APPLE_EPOCH + secs, UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def age(since: datetime, at: datetime) -> str:
    """"5 days", "3 hours", "under an hour"."""
    delta = at - since
    if delta.days >= 1:
        return f"{delta.days} day{'s' if delta.days != 1 else ''}"
    hours = int(delta.total_seconds() // 3600)
    return f"{hours} hour{'s' if hours != 1 else ''}" if hours >= 1 else "under an hour"


def _naming(owner: Iterable[str]):
    """A pattern for the owner's names as whole words, or None without one."""
    words = sorted({w.lower() for w in owner if len(w) >= 3 and w.isalpha()})
    return re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b", re.IGNORECASE) if words else None


def _waiting(dates: list, at: datetime) -> tuple[datetime, datetime] | None:
    """(first, newest) of the unanswered messages' times, when the thread is
    owed by the clock rules; else None."""
    times = [t for t in (apple_time(d) for d in dates) if t]
    if not times:
        return None
    newest = times[-1]
    if at - newest < timedelta(hours=WAIT_HOURS) or at - newest > timedelta(days=HORIZON_DAYS):
        return None
    return times[0], newest


def _horizon(at: datetime) -> float:
    """The horizon as seconds since 2001, macOS's clock."""
    return (at - timedelta(days=HORIZON_DAYS)).timestamp() - imessage.APPLE_EPOCH


def _person_handle(handle: str, names: dict[str, str]) -> bool:
    """An address, a phone number of 7 digits or more, or one the address
    book knows. An SMS short code ("62000", "AMAZON") is not a person."""
    h = (handle or "").strip()
    return "@" in h or sum(c.isdigit() for c in h) >= 7 or imessage._key(h) in names


def _cap_note(channel: str, n: int) -> list[str]:
    return [f"{channel}: only the {SCAN} chats most recently active were checked."] if n >= SCAN else []


# ---- chats ---------------------------------------------------------------------

def imessage_owed(at: datetime, owner: Iterable[str] = ()) -> tuple[list[Item], list[str]]:
    """The iMessage threads waiting on the owner, and any note."""
    naming = _naming(owner)
    names = imessage.contact_names()
    out: list[Item] = []
    try:
        with closing(imessage._open(imessage.DB)) as conn:
            columns = {r["name"] for r in conn.execute("PRAGMA table_info(message)")}
            # a group event (a rename, someone leaving) is not a message
            plain = ("COALESCE(m.associated_message_type, 0) = 0"
                     + (" AND COALESCE(m.item_type, 0) = 0" if "item_type" in columns else ""))
            mine_sql = ("SELECT MAX(m.date) FROM chat_message_join j JOIN message m ON m.ROWID = j.message_id "
                        f"WHERE j.chat_id = ? AND m.is_from_me = 1 AND {plain}")
            theirs_sql = ("SELECT m.ROWID, m.text, m.attributedBody, m.date "
                          "FROM chat_message_join j JOIN message m ON m.ROWID = j.message_id "
                          f"WHERE j.chat_id = ? AND COALESCE(m.is_from_me, 0) = 0 AND {plain} "
                          "AND m.date > ? ORDER BY m.date, m.ROWID")
            # active within the horizon; newer macOS counts in nanoseconds
            chats = conn.execute(
                "SELECT c.ROWID AS id, c.display_name, MAX(m.date) AS last "
                "FROM chat c JOIN chat_message_join j ON j.chat_id = c.ROWID "
                "JOIN message m ON m.ROWID = j.message_id GROUP BY c.ROWID "
                "HAVING (CASE WHEN MAX(m.date) > 100000000000 THEN MAX(m.date) / 1000000000.0 "
                "ELSE MAX(m.date) END) > ? ORDER BY last DESC LIMIT ?",
                (_horizon(at), SCAN)).fetchall()
            for chat in chats:
                mine = conn.execute(mine_sql, (chat["id"],)).fetchone()[0]
                rows = conn.execute(theirs_sql, (chat["id"], mine if mine is not None else -1)).fetchall()
                wait = _waiting([r["date"] for r in rows], at)
                if wait is None:
                    continue
                handles = imessage._handles(conn, chat["id"])
                title = (chat["display_name"] or "").strip()
                if len(handles) > 1:
                    if naming is None or not any(
                            naming.search(r["text"] or imessage.decode_attributed_body(r["attributedBody"]))
                            for r in rows):
                        continue
                    who = f"{title or 'a group'} (group; you were named)"
                    where = f"Messages, the {title or 'group'} conversation"
                else:
                    handle = handles[0] if handles else ""
                    if not _person_handle(handle, names):
                        continue
                    who = imessage.label(handle, names)
                    link = imessage._handle(handle)
                    where = f"sms:{link}" if link else f"Messages, the conversation with {who}"
                out.append(Item("iMessage", str(chat["id"]), who, wait[0], where,
                                f"imessage:{chat['id']}:{rows[0]['ROWID']}"))
    except sqlite3.Error as exc:
        return [], [f"Not checked: iMessage ({type(exc).__name__})."]
    return out, _cap_note("iMessage", len(chats))


_WA_ME = ("SELECT MAX(ZMESSAGEDATE) FROM ZWAMESSAGE WHERE ZCHATSESSION = ? AND ZISFROMME = 1 "
          "AND COALESCE(ZMESSAGETYPE, 0) != ?")
_WA_THEIRS = ("SELECT Z_PK, ZTEXT, ZMESSAGEDATE FROM ZWAMESSAGE WHERE ZCHATSESSION = ? "
              "AND COALESCE(ZISFROMME, 0) = 0 AND COALESCE(ZMESSAGETYPE, 0) != ? "
              "AND ZMESSAGEDATE > ? ORDER BY ZMESSAGEDATE, Z_PK")


def whatsapp_owed(at: datetime, owner: Iterable[str] = ()) -> tuple[list[Item], list[str]]:
    """The WhatsApp chats waiting on the owner, and any note. Status, system
    notices, channels and broadcast lists never count."""
    naming = _naming(owner)
    names = imessage.contact_names()
    out: list[Item] = []
    try:
        with closing(whatsapp._open(whatsapp.DB)) as conn:
            whatsapp._check(conn)
            chats = conn.execute(
                "SELECT s.Z_PK, s.ZCONTACTJID, s.ZPARTNERNAME, MAX(m.ZMESSAGEDATE) AS last "
                "FROM ZWACHATSESSION s JOIN ZWAMESSAGE m ON m.ZCHATSESSION = s.Z_PK "
                "WHERE COALESCE(s.ZCONTACTJID, '') != ? AND COALESCE(m.ZMESSAGETYPE, 0) != ? "
                "GROUP BY s.Z_PK HAVING MAX(m.ZMESSAGEDATE) > ? ORDER BY last DESC LIMIT ?",
                (whatsapp.STATUS, whatsapp.SYSTEM_TYPE, _horizon(at), SCAN)).fetchall()
            for chat in chats:
                jid = chat["ZCONTACTJID"] or ""
                if jid.endswith(NOT_PEOPLE):
                    continue
                mine = conn.execute(_WA_ME, (chat["Z_PK"], whatsapp.SYSTEM_TYPE)).fetchone()[0]
                rows = conn.execute(_WA_THEIRS, (chat["Z_PK"], whatsapp.SYSTEM_TYPE,
                                                 mine if mine is not None else -1e12)).fetchall()
                wait = _waiting([r["ZMESSAGEDATE"] for r in rows], at)
                if wait is None:
                    continue
                if whatsapp._is_group(jid):
                    if naming is None or not any(naming.search(r["ZTEXT"] or "") for r in rows):
                        continue
                    title = chat["ZPARTNERNAME"] or "a group"
                    who, where = f"{title} (group; you were named)", f"WhatsApp, the {title} chat"
                else:
                    who = whatsapp._with(chat, names)
                    phone = whatsapp.phone_of(jid)
                    where = (f"whatsapp://send?phone={phone[1:]}" if phone
                             else f"WhatsApp, the chat with {who}")
                out.append(Item("WhatsApp", str(chat["Z_PK"]), who, wait[0], where,
                                f"whatsapp:{chat['Z_PK']}:{rows[0]['Z_PK']}"))
    except whatsapp._Layout as missing:
        return [], [f"Not checked: WhatsApp (its chat file has a layout Alfred does not know: no {missing})."]
    except sqlite3.Error as exc:
        return [], [f"Not checked: WhatsApp ({type(exc).__name__})."]
    return out, _cap_note("WhatsApp", len(chats))


def chats(at: datetime, owner: Iterable[str] | None = None) -> tuple[list[Item], list[str]]:
    """Both chat readers, when their files can be read. Local SQLite only:
    the scheduler's built-in calls this."""
    if owner is None:
        from estate.runtime import selfmem
        owner = selfmem._git_owner()
    items: list[Item] = []
    notes: list[str] = []
    missing = []
    for name, module, read in (("iMessage", imessage, imessage_owed), ("WhatsApp", whatsapp, whatsapp_owed)):
        if not module.readable():
            missing.append(name)
            continue
        found, said = read(at, owner)
        items += found
        notes += said
    if missing:
        them = "them" if len(missing) > 1 else "it"
        notes.insert(0, f"Not checked: {', '.join(missing)} (Alfred cannot read {them} here; "
                        "Full Disk Access).")
    return items, notes


# ---- mail ----------------------------------------------------------------------

def _ms(value) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(value) / 1000, UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _aware(value) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return when if when.tzinfo else when.astimezone()


def _sent(messages: list[dict]) -> list[dict]:
    """The thread's messages, drafts left out."""
    return [m for m in messages if "DRAFT" not in (m.get("labelIds") or [])]


def _thread_of(link: str) -> str:
    return link.rsplit("/", 1)[-1] if "#all/" in link else ""


def mail_owed(home: Path, service=None, at: datetime | None = None) -> tuple[list[Item], list[str]]:
    """The inbox sorter's "needs a reply" rows sorted in the horizon, newest
    first. With `service`, each thread's From header, labels and dates
    (at most MAX_MAIL threads): answered threads drop out, the sender is
    named and the wait counts from the first message after his last one."""
    at = at or datetime.now(UTC)
    path = Path(home) / "inbox.db"
    if not path.is_file():
        return [], []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as conn:
            rows = conn.execute("SELECT id, link, sorted_at FROM sorted WHERE category = 'reply' "
                                "ORDER BY sorted_at DESC, id").fetchall()
    except sqlite3.Error:
        return [], []
    out: list[Item] = []
    asked = failed = 0
    cut = False
    for message_id, link, sorted_at in rows:
        since = _aware(sorted_at)
        if since is None or at - since > timedelta(days=HORIZON_DAYS):
            continue
        thread, who = _thread_of(link) or str(message_id), "a sender"
        if service is not None and _thread_of(link):
            if asked >= MAX_MAIL:
                cut = True
                break
            asked += 1
            try:
                found = service.users().threads().get(userId="me", id=thread, format="metadata",
                                                      metadataHeaders=["From"], fields=OWED_FIELDS).execute()
                messages = _sent(found.get("messages") or [])
                if messages and "SENT" in (messages[-1].get("labelIds") or []):
                    continue    # he has answered since it was sorted
                mine = [i for i, m in enumerate(messages) if "SENT" in (m.get("labelIds") or [])]
                after = messages[mine[-1] + 1:] if mine else messages
                if after:
                    first = after[0]
                    since = _ms(first.get("internalDate")) or since
                    sender = next((h.get("value", "") for h in (first.get("payload") or {}).get("headers") or []
                                   if str(h.get("name", "")).lower() == "from"), "")
                    name, address = parseaddr(sender)
                    who = name or address or who
            except Exception:
                failed += 1     # this row keeps what inbox.db says
        out.append(Item("mail", thread, who, since, link, f"mail:{message_id}"))
    out.sort(key=lambda i: (i.since, i.thread))
    notes = []
    if service is None and out:
        notes.append("Mail times are when Alfred sorted it, and answered mail still shows, "
                     "because Gmail is not connected.")
    if failed:
        notes.append(f"{failed} needs-a-reply thread{'s' if failed != 1 else ''} could not be "
                     "checked in Gmail; their times are when Alfred sorted them.")
    if cut:
        notes.append(f"Only the {MAX_MAIL} newest needs-a-reply mails were checked.")
    return out, notes


def mail_awaiting(service, at: datetime) -> tuple[list[Item], list[str]]:
    """Gmail threads whose last message is his, sent 3 to 30 days ago. Gmail
    is asked for labels and dates only (`fields`); nothing else is read."""
    from estate.tools import gmail

    try:
        listed = service.users().threads().list(
            userId="me", q=f"in:sent newer_than:{SENT_MAX_DAYS}d older_than:{SENT_MIN_DAYS}d",
            maxResults=MAX_MAIL).execute()
    except Exception as exc:
        return [], [f"Mail you sent was not checked (Gmail: {type(exc).__name__})."]
    out, failed = [], 0
    for ref in listed.get("threads") or []:
        try:
            found = service.users().threads().get(userId="me", id=ref["id"], format="minimal",
                                                  fields=SENT_FIELDS).execute()
        except Exception:
            failed += 1
            found = {}
        messages = _sent(found.get("messages") or [])
        if not messages or "SENT" not in (messages[-1].get("labelIds") or []):
            continue
        sent = _ms(messages[-1].get("internalDate"))
        if sent is None or not (timedelta(days=SENT_MIN_DAYS) <= at - sent <= timedelta(days=SENT_MAX_DAYS)):
            continue
        out.append(Item("mail", ref["id"], "your mail", sent, gmail.LINK.format(id=ref["id"]),
                        f"sent:{ref['id']}"))
    notes = [f"{failed} sent thread{'s' if failed != 1 else ''} could not be checked in Gmail."] if failed else []
    return out, notes


# ---- the /owed reply -----------------------------------------------------------

def reply(home: Path, at: datetime | None = None, service=None,
          owner: Iterable[str] | None = None) -> str:
    """The /owed reply: who is waiting on him, oldest first, then the mail he
    sent with no answer. Reads only; nothing is stored or sent."""
    at = at or datetime.now(UTC)
    notes: list[str] = []
    if service is None:
        from estate.tools import gmail

        service, why = gmail.service_for(home)
        if service is None:
            notes.append("Mail you sent was not checked: " + (
                "Gmail support is not installed (pip install -e '.[gmail]')." if why == gmail.INSTALL_HINT
                else "Gmail is not connected (`/connect gmail`)."))
    owe, said = mail_owed(home, service, at)
    notes += said
    found, said = chats(at, owner)
    owe = sorted(owe + found, key=lambda i: i.since)
    notes = said + notes
    awaiting: list[Item] = []
    if service is not None:
        awaiting, said = mail_awaiting(service, at)
        awaiting.sort(key=lambda i: i.since)
        notes += said
    if owe:
        lines = [f"{len(owe)} repl{'y' if len(owe) == 1 else 'ies'} you owe, oldest first:"]
        lines += [f"{n}. {i.who}, {i.channel}: waiting {age(i.since, at)}. Open: {i.open}"
                  for n, i in enumerate(owe, 1)]
    else:
        lines = ["Nobody is waiting on you."]
    if awaiting:
        lines.append(f"Mail you sent with no answer yet ({SENT_MIN_DAYS} to {SENT_MAX_DAYS} days):")
        lines += [f"{n}. {i.who}, sent {age(i.since, at)} ago. Open: {i.open}"
                  for n, i in enumerate(awaiting, 1)]
    return "\n".join(lines + notes)
