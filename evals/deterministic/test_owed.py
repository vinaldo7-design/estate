"""DETERMINISTIC EVAL: everyone waiting on you (decision 0061).

The replies the owner owes, oldest first, across the inbox sorter's "needs a
reply" rows, iMessage and WhatsApp, and the mail he sent that nobody answered.
Every chat file is a fixture built here; Gmail is a fake service. conftest.py
points the readers' paths at a missing folder, so no real file is opened.
"""

import sqlite3
from datetime import UTC, datetime

from estate.runtime import owed, scheduler, selfmem
from estate.tools import gmail, imessage, whatsapp

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
OWNER = ("Vinay", "Nair")
MUM, SAM, BOSS, OLD = "+447700900123", "sam@example.com", "+15550001111", "+15550002222"


def ns(mo, d, h, mi=0, y=2026) -> int:
    """An iMessage date: nanoseconds since 2001-01-01 UTC."""
    return int((datetime(y, mo, d, h, mi, tzinfo=UTC).timestamp() - imessage.APPLE_EPOCH) * 1e9)


def secs(mo, d, h, mi=0) -> float:
    """A WhatsApp date: seconds since 2001-01-01 UTC."""
    return datetime(2026, mo, d, h, mi, tzinfo=UTC).timestamp() - imessage.APPLE_EPOCH


def typedstream(text: str) -> bytes:
    raw = text.encode("utf-8")
    return (b"\x04\x0bstreamtyped\x81\xe8\x03\x84\x01@\x84\x84\x84\x08NSString\x01\x94\x84\x01+"
            + bytes([len(raw)]) + raw + b"\x86")


CHAT_SCHEMA = """
CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT, service TEXT);
CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, guid TEXT, chat_identifier TEXT, display_name TEXT);
CREATE TABLE chat_handle_join (chat_id INTEGER, handle_id INTEGER);
CREATE TABLE message (ROWID INTEGER PRIMARY KEY, guid TEXT, text TEXT, attributedBody BLOB,
                      handle_id INTEGER, date INTEGER, is_from_me INTEGER,
                      cache_has_attachments INTEGER DEFAULT 0,
                      associated_message_type INTEGER DEFAULT 0, item_type INTEGER DEFAULT 0);
CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER);
"""
SHORT_CODE = "62000"


def add_imessage(conn, mid, chat, handle, date, me, text=None, body=None, kind=0, item=0):
    conn.execute("INSERT INTO message (ROWID, guid, text, attributedBody, handle_id, date, is_from_me, "
                 "associated_message_type, item_type) VALUES (?,?,?,?,?,?,?,?,?)",
                 (mid, f"g{mid}", text, body, handle, date, me, kind, item))
    conn.execute("INSERT INTO chat_message_join VALUES (?,?)", (chat, mid))


def build_chat_db(path):
    """Mum owes a reply (two unanswered after his), Sam is too fresh, a group
    that does not name him, a group that does (in attributedBody), the boss
    answered (then only a reaction and a group event), a thread from October,
    and a short code's login text."""
    conn = sqlite3.connect(path)
    conn.executescript(CHAT_SCHEMA)
    conn.executemany("INSERT INTO handle VALUES (?,?,?)",
                     [(1, MUM, "iMessage"), (2, SAM, "iMessage"), (3, BOSS, "SMS"), (4, OLD, "SMS"),
                      (5, SHORT_CODE, "SMS")])
    conn.executemany("INSERT INTO chat VALUES (?,?,?,?)",
                     [(1, "c1", MUM, ""), (2, "c2", SAM, ""), (3, "c3", "chat3", "Weekend plans"),
                      (4, "c4", "chat4", "Work"), (5, "c5", BOSS, ""), (6, "c6", OLD, ""),
                      (7, "c7", SHORT_CODE, "")])
    conn.executemany("INSERT INTO chat_handle_join VALUES (?,?)",
                     [(1, 1), (2, 2), (3, 2), (3, 3), (4, 2), (4, 3), (5, 3), (6, 4), (7, 5)])
    add_imessage(conn, 12, 5, 3, ns(12, 5, 12), 0, None, item=2)
    add_imessage(conn, 13, 7, 5, ns(12, 8, 8), 0, "Your code is 1234")
    add_imessage(conn, 1, 1, 1, ns(12, 8, 9), 0, "Did you land?")
    add_imessage(conn, 2, 1, 0, ns(12, 8, 9, 5), 1, "Yes")
    add_imessage(conn, 3, 1, 1, ns(12, 8, 10), 0, "Are you coming on Sunday?")
    add_imessage(conn, 4, 1, 1, ns(12, 8, 10, 30), 0, "Hello?")
    add_imessage(conn, 5, 2, 2, ns(12, 9, 10), 0, "Lunch today?")
    add_imessage(conn, 6, 3, 2, ns(12, 7, 12), 0, "Who is bringing food?")
    add_imessage(conn, 7, 4, 3, ns(12, 6, 9), 0, None, typedstream("vinay can you check the deck"))
    add_imessage(conn, 8, 5, 3, ns(12, 5, 9), 0, "Send the report")
    add_imessage(conn, 9, 5, 0, ns(12, 5, 10), 1, "Sent")
    add_imessage(conn, 10, 5, 3, ns(12, 5, 11), 0, 'Loved "Sent"', kind=2000)
    add_imessage(conn, 11, 6, 4, ns(10, 1, 9), 0, "Old news")
    conn.commit()
    conn.close()


WA_SCHEMA = """
CREATE TABLE ZWACHATSESSION (Z_PK INTEGER PRIMARY KEY, ZCONTACTJID VARCHAR, ZPARTNERNAME VARCHAR);
CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY, ZISFROMME INTEGER, ZMESSAGETYPE INTEGER,
    ZCHATSESSION INTEGER, ZGROUPMEMBER INTEGER, ZMESSAGEDATE TIMESTAMP, ZFROMJID VARCHAR,
    ZTEXT VARCHAR);
"""
AMMA, RAJ = "447700900123@s.whatsapp.net", "6591234567@s.whatsapp.net"


def build_chat_storage(path, schema=WA_SCHEMA):
    """Amma waits (then a system notice), a family group that does not name
    him, Raj answered, Status, and a work group that names him."""
    conn = sqlite3.connect(path)
    conn.executescript(schema)
    conn.executemany("INSERT INTO ZWACHATSESSION VALUES (?,?,?)",
                     [(1, AMMA, "Amma"), (2, "1203@g.us", "Family"), (3, RAJ, "Raj"),
                      (4, "status@broadcast", "Status"), (5, "1204@g.us", "Work"),
                      (6, "1205@newsletter", "Tech news")])
    rows = [(1, 0, 0, 1, secs(12, 7, 8), AMMA, "Call me when you can"),
            (2, 0, 6, 1, secs(12, 7, 9), AMMA, "Security code changed"),
            (3, 0, 0, 2, secs(12, 8, 8), "1203@g.us", "Sunday lunch?"),
            (4, 0, 0, 3, secs(12, 6, 8), RAJ, "Dinner?"),
            (5, 1, 0, 3, secs(12, 6, 9), None, "Yes"),
            (6, 0, 0, 4, secs(12, 8, 8), AMMA, "A status"),
            (7, 0, 0, 5, secs(12, 8, 7), "1204@g.us", "@Vinay please confirm the date"),
            (8, 0, 0, 6, secs(12, 8, 6), "1205@newsletter", "This week in tech")]
    if "ZFROMJID" not in schema:
        rows = []
    for pk, me, kind, chat, date, jid, text in rows:
        conn.execute("INSERT INTO ZWAMESSAGE (Z_PK, ZISFROMME, ZMESSAGETYPE, ZCHATSESSION, "
                     "ZMESSAGEDATE, ZFROMJID, ZTEXT) VALUES (?,?,?,?,?,?,?)",
                     (pk, me, kind, chat, date, jid, text))
    conn.commit()
    conn.close()


def build_inbox(home):
    conn = sqlite3.connect(home / "inbox.db")
    conn.execute("CREATE TABLE sorted (id TEXT PRIMARY KEY, category TEXT NOT NULL, why TEXT NOT NULL, "
                 "link TEXT NOT NULL, sorted_at TEXT NOT NULL)")
    conn.executemany("INSERT INTO sorted VALUES (?,?,?,?,?)", [
        ("m1", "reply", "asks", gmail.LINK.format(id="t1"), "2026-12-08T00:00:00+00:00"),
        ("m2", "reply", "asks", gmail.LINK.format(id="t2"), "2026-12-08T00:00:00+00:00"),
        ("m3", "people", "a person's mail", gmail.LINK.format(id="t3"), "2026-12-01T00:00:00+00:00")])
    conn.commit()
    conn.close()


def ms(mo, d, h=9) -> str:
    return str(int(datetime(2026, mo, d, h, tzinfo=UTC).timestamp() * 1000))


def msg(labels, when, sender="Sam Patel <sam@example.com>"):
    return {"id": f"x{when}", "labelIds": labels, "internalDate": when, "snippet": "SECRET SNIPPET",
            "payload": {"headers": [{"name": "From", "value": sender}]}}


THREADS = {
    "t1": [msg(["INBOX"], ms(12, 4))],
    "t2": [msg(["INBOX"], ms(12, 3)), msg(["SENT"], ms(12, 5), "Me <me@example.com>")],
    "s1": [msg(["SENT"], ms(12, 4), "Me <me@example.com>")],                         # 5 days: awaiting
    "s2": [msg(["SENT"], ms(12, 8), "Me <me@example.com>")],                         # 1 day: too soon
    "s3": [msg(["SENT"], ms(10, 20), "Me <me@example.com>")],                        # 50 days: too old
    "s4": [msg(["SENT"], ms(12, 2), "Me <me@example.com>"), msg(["INBOX"], ms(12, 3))],  # answered
    "s5": [msg(["SENT"], ms(12, 3), "Me <me@example.com>"), msg(["DRAFT"], ms(12, 8))],  # a draft after
}


class FakeGmail:
    """users().threads().list/get, recording every call's arguments."""

    def __init__(self, threads=THREADS, sent=("s1", "s2", "s3", "s4", "s5"), broken=()):
        self.threads_by_id, self.sent, self.broken, self.calls = threads, sent, set(broken), []

    def users(self):
        return self

    def threads(self):
        return self

    def list(self, **kw):
        self.calls.append(("list", kw))
        return _Exec({"threads": [{"id": t} for t in self.sent]})

    def get(self, **kw):
        self.calls.append(("get", kw))
        if kw["id"] in self.broken:
            raise RuntimeError("boom")
        return _Exec({"id": kw["id"], "messages": self.threads_by_id[kw["id"]]})


class _Exec:
    def __init__(self, value):
        self.value = value

    def execute(self):
        return self.value


def _chats(tmp_path, monkeypatch, wa=True):
    build_chat_db(tmp_path / "chat.db")
    monkeypatch.setattr(imessage, "DB", tmp_path / "chat.db")
    if wa:
        build_chat_storage(tmp_path / "ChatStorage.sqlite")
        monkeypatch.setattr(whatsapp, "DB", tmp_path / "ChatStorage.sqlite")


# ---- chats ---------------------------------------------------------------------

def test_an_imessage_thread_is_owed_from_the_first_unanswered_message(tmp_path, monkeypatch):
    _chats(tmp_path, monkeypatch, wa=False)
    items, notes = owed.imessage_owed(NOW, OWNER)
    by_thread = {i.thread: i for i in items}
    # Sam too fresh; boss answered (a reaction and a group event are not
    # messages); October is past the horizon; a short code is not a person
    assert set(by_thread) == {"1", "4"}, by_thread
    mum = by_thread["1"]
    assert mum.channel == "iMessage" and mum.who == MUM
    assert mum.since == datetime(2026, 12, 8, 10, tzinfo=UTC)   # the first after his "Yes"
    assert mum.key == "imessage:1:3" and mum.open == f"sms:{MUM}"
    assert notes == []


def test_a_group_counts_only_when_it_names_the_owner(tmp_path, monkeypatch):
    _chats(tmp_path, monkeypatch, wa=False)
    items, _ = owed.imessage_owed(NOW, OWNER)
    [work] = [i for i in items if i.thread == "4"]
    assert "Work" in work.who and "named" in work.who and "Messages" in work.open
    assert "3" not in {i.thread for i in items}           # "Weekend plans" never names him
    # with no owner name, no group counts at all
    assert {i.thread for i in owed.imessage_owed(NOW, ())[0]} == {"1"}


def test_whatsapp_threads_skip_status_system_notices_channels_and_unnamed_groups(tmp_path, monkeypatch):
    _chats(tmp_path, monkeypatch)
    items, notes = owed.whatsapp_owed(NOW, OWNER)
    by_thread = {i.thread: i for i in items}
    assert set(by_thread) == {"1", "5"} and notes == []
    amma = by_thread["1"]
    assert amma.who == "Amma (+447700900123)" and amma.since == datetime(2026, 12, 7, 8, tzinfo=UTC)
    assert amma.open == "whatsapp://send?phone=447700900123" and amma.key == "whatsapp:1:1"
    assert "Work" in by_thread["5"].who


def test_unreadable_chats_are_named_in_one_note(tmp_path):
    items, notes = owed.chats(NOW, OWNER)
    assert items == []
    assert notes == [("Not checked: iMessage, WhatsApp (Alfred cannot read them here; "
                      "Full Disk Access).")]


def test_a_whatsapp_layout_alfred_does_not_know_is_a_note_not_a_crash(tmp_path, monkeypatch):
    schema = WA_SCHEMA.replace("ZFROMJID VARCHAR,", "")
    build_chat_storage(tmp_path / "ChatStorage.sqlite", schema=schema)
    monkeypatch.setattr(whatsapp, "DB", tmp_path / "ChatStorage.sqlite")
    items, notes = owed.whatsapp_owed(NOW, OWNER)
    assert items == [] and "ZWAMESSAGE.ZFROMJID" in notes[0]


def test_chat_files_are_opened_read_only(tmp_path, monkeypatch):
    _chats(tmp_path, monkeypatch)
    seen, real = [], sqlite3.connect

    def spy(target, *a, **kw):
        seen.append(str(target))
        return real(target, *a, **kw)

    monkeypatch.setattr(sqlite3, "connect", spy)
    owed.chats(NOW, OWNER)
    chat_files = [s for s in seen if "chat.db" in s or "ChatStorage" in s]
    assert chat_files and all(s.endswith("?mode=ro") for s in chat_files), seen


# ---- mail ----------------------------------------------------------------------

def test_mail_owed_names_the_sender_and_drops_answered_threads(tmp_path):
    build_inbox(tmp_path)
    fake = FakeGmail()
    items, notes = owed.mail_owed(tmp_path, fake, NOW)
    assert [(i.thread, i.who, i.since) for i in items] == [
        ("t1", "Sam Patel", datetime(2026, 12, 4, 9, tzinfo=UTC))]   # t2 he answered; m3 is not "reply"
    assert items[0].open == gmail.LINK.format(id="t1") and items[0].key == "mail:m1"
    gets = [kw for name, kw in fake.calls if name == "get"]
    assert gets and all(kw["metadataHeaders"] == ["From"] and kw["format"] == "metadata"
                        and kw["fields"] == "messages(labelIds,internalDate,payload/headers)" for kw in gets)
    assert notes == []


def test_mail_owed_without_gmail_uses_the_sorted_time(tmp_path):
    build_inbox(tmp_path)
    items, notes = owed.mail_owed(tmp_path, None, NOW)
    assert [(i.thread, i.who) for i in items] == [("t1", "a sender"), ("t2", "a sender")]
    assert items[0].since == datetime(2026, 12, 8, tzinfo=UTC)
    assert "when Alfred sorted it" in notes[0]


def test_a_thread_gmail_will_not_give_keeps_its_row_and_says_so(tmp_path):
    build_inbox(tmp_path)
    items, notes = owed.mail_owed(tmp_path, FakeGmail(broken={"t1"}), NOW)
    assert [(i.thread, i.who) for i in items] == [("t1", "a sender")]
    assert notes == [("1 needs-a-reply thread could not be checked in Gmail; their times are when "
                      "Alfred sorted them.")]


def test_a_sent_thread_gmail_will_not_give_is_counted_in_a_note():
    items, notes = owed.mail_awaiting(FakeGmail(broken={"s1"}), NOW)
    assert [i.thread for i in items] == ["s5"] and notes == ["1 sent thread could not be checked in Gmail."]


def test_old_answered_rows_never_hide_new_owed_mail(tmp_path):
    """inbox.db's reply rows are never cleared, so the newest are checked
    first and the Gmail lookups stop at MAX_MAIL."""
    conn = sqlite3.connect(tmp_path / "inbox.db")
    conn.execute("CREATE TABLE sorted (id TEXT PRIMARY KEY, category TEXT NOT NULL, why TEXT NOT NULL, "
                 "link TEXT NOT NULL, sorted_at TEXT NOT NULL)")
    threads = {}
    for n in range(owed.MAX_MAIL + 1):
        conn.execute("INSERT INTO sorted VALUES (?,?,?,?,?)", (f"old{n}", "reply", "asks",
                     gmail.LINK.format(id=f"a{n}"), f"2026-12-01T00:{n:02d}:00+00:00"))
        threads[f"a{n}"] = [msg(["INBOX"], ms(11, 30)), msg(["SENT"], ms(12, 1, 12))]
    conn.execute("INSERT INTO sorted VALUES (?,?,?,?,?)", ("new", "reply", "asks",
                 gmail.LINK.format(id="fresh"), "2026-12-08T00:00:00+00:00"))
    conn.execute("INSERT INTO sorted VALUES (?,?,?,?,?)", ("ancient", "reply", "asks",
                 gmail.LINK.format(id="gone"), "2026-09-01T00:00:00+00:00"))
    conn.commit()
    conn.close()
    threads["fresh"] = [msg(["INBOX"], ms(12, 7))]
    fake = FakeGmail(threads=threads)
    items, notes = owed.mail_owed(tmp_path, fake, NOW)
    assert [i.thread for i in items] == ["fresh"]
    assert len([c for c in fake.calls if c[0] == "get"]) == owed.MAX_MAIL
    assert notes == [f"Only the {owed.MAX_MAIL} newest needs-a-reply mails were checked."]


def test_sent_mail_awaits_an_answer_from_3_to_30_days_reading_labels_and_dates_only(tmp_path):
    fake = FakeGmail()
    items, _ = owed.mail_awaiting(fake, NOW)
    assert sorted(i.thread for i in items) == ["s1", "s5"]     # s5: the draft after it is skipped
    s1 = next(i for i in items if i.thread == "s1")
    assert s1.since == datetime(2026, 12, 4, 9, tzinfo=UTC) and s1.open == gmail.LINK.format(id="s1")
    [(_, listed)] = [c for c in fake.calls if c[0] == "list"]
    assert listed["q"] == "in:sent newer_than:30d older_than:3d"
    gets = [kw for name, kw in fake.calls if name == "get"]
    assert gets and all(kw["format"] == "minimal" and "metadataHeaders" not in kw
                        and kw["fields"] == "messages(labelIds,internalDate)" for kw in gets)


def test_a_date_that_makes_no_sense_is_skipped_not_a_crash():
    assert owed.apple_time(1e30) is None and owed.apple_time("x") is None and owed.apple_time(0) is None


# ---- the /owed reply -----------------------------------------------------------

def test_the_reply_lists_oldest_first_with_who_how_long_and_how_to_open(tmp_path, monkeypatch):
    _chats(tmp_path, monkeypatch)
    build_inbox(tmp_path)
    text = owed.reply(tmp_path, NOW, service=FakeGmail(), owner=OWNER)
    owe, _, sent = text.partition("you sent")
    order = [owe.index(x) for x in ("Sam Patel", "Work", "Amma", f"sms:{MUM}")]
    assert order == sorted(order), text                  # 12-04, 12-06, 12-07, 12-08
    assert "5 days" in owe and "Open: " + gmail.LINK.format(id="t1") in owe
    assert f"Open: sms:{MUM}" in owe and "1 day" in owe
    assert gmail.LINK.format(id="s1") in sent and gmail.LINK.format(id="s5") in sent
    for secret in ("SECRET", "Are you coming", "Call me", "check the deck", "Hello?"):
        assert secret not in text


def test_nobody_waiting_says_so_and_names_what_was_not_checked(tmp_path):
    text = owed.reply(tmp_path, NOW, owner=OWNER)
    assert text.startswith("Nobody is waiting on you.")
    assert "Full Disk Access" in text and "Gmail" in text


def test_gmail_not_installed_says_so_rather_than_not_connected(tmp_path, monkeypatch):
    monkeypatch.setattr(gmail, "service_for", lambda home: (None, gmail.INSTALL_HINT))
    text = owed.reply(tmp_path, NOW, owner=OWNER)
    assert "Gmail support is not installed" in text and "not connected" not in text


def test_owed_stores_nothing(tmp_path, monkeypatch):
    _chats(tmp_path, monkeypatch)
    build_inbox(tmp_path)
    before = sorted(p.name for p in tmp_path.iterdir())
    owed.reply(tmp_path, NOW, service=FakeGmail(), owner=OWNER)
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_the_chat_command_replies(tmp_path, monkeypatch):
    from estate.ops import commands, dashboard

    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    events = []
    dashboard._run_command(commands.parse("/owed"), lambda kind, ev: events.append((kind, ev)))
    kind, ev = events[-1]
    assert kind == "done" and ev["reply"].startswith("Nobody is waiting on you.")


# ---- the nudge -----------------------------------------------------------------

def test_replies_owed_nudges_once_per_thread_and_again_for_a_new_wait(tmp_path, monkeypatch):
    _chats(tmp_path, monkeypatch)
    monkeypatch.setattr(selfmem, "_git_owner", lambda: OWNER)
    assert "replies_owed" in scheduler.BUILTINS
    s = scheduler.Scheduler(tmp_path)
    check = scheduler.Check("replies_owed", every=30, run="replies_owed")
    first = s.tick(NOW, [check])
    assert len(first) == 4
    texts = [n["text"] for n in s.store.all()]
    assert any(MUM in t and "iMessage" in t and "sms:" in t for t in texts), texts
    assert not any("Are you coming" in t or "Call me" in t for t in texts)
    assert s.tick(datetime(2026, 12, 9, 13, tzinfo=UTC), [check]) == []    # same waits: quiet
    conn = sqlite3.connect(tmp_path / "chat.db")
    add_imessage(conn, 20, 1, 0, ns(12, 9, 11), 1, "Yes, Sunday")
    add_imessage(conn, 21, 1, 1, ns(12, 9, 11, 30), 0, "Lovely")
    conn.commit()
    conn.close()
    later = datetime(2026, 12, 9, 18, tzinfo=UTC)
    # a new wait for Mum, and Sam's lunch message is now past WAIT_HOURS too
    assert len(s.tick(later, [check])) == 2
    keys = {f.key for f in scheduler.replies_owed(tmp_path, later)}
    assert {"imessage:1:21", "imessage:2:5"} <= keys and "imessage:1:3" not in keys


def test_replies_owed_is_local_only(tmp_path, monkeypatch):
    def no_network(*a, **kw):
        raise AssertionError("the built-in must not call Gmail")

    monkeypatch.setattr(gmail, "service_for", no_network)
    monkeypatch.setattr(selfmem, "_git_owner", lambda: OWNER)
    build_inbox(tmp_path)
    assert scheduler.replies_owed(tmp_path, NOW) == []      # no chat files: nothing, no crash
