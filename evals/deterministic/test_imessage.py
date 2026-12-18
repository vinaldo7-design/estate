"""DETERMINISTIC EVAL: the read-only iMessage reader (decision 0059).

Every test reads a fixture chat.db built here, in WAL mode, with both kinds of
row macOS writes: `message.text`, and an empty text with the words inside
`attributedBody`. evals/conftest.py points imessage.DB at a missing tmp folder
for every test, so the real ~/Library/Messages/chat.db is never opened.
"""

import os
import sqlite3
from datetime import UTC, datetime

import pytest

from estate.memory import consolidation
from estate.ops import corpus
from estate.runtime import approvals, ladder
from estate.tools import imessage
from estate.tools.errors import says_next
from estate.tools.registry import ToolRegistry

MUM = "+447700900123"
SAM = "sam@example.com"
BOSS = "+15550001111"


@pytest.fixture(autouse=True)
def _utc(monkeypatch):
    """Dates print in the Mac's own zone (decision 0230); these pin UTC."""
    monkeypatch.setattr(imessage, "TZ", UTC)


def apple_ns(y, mo, d, h, mi) -> int:
    """A date as macOS stores it: nanoseconds since 2001-01-01 UTC."""
    secs = datetime(y, mo, d, h, mi, tzinfo=UTC).timestamp() - imessage.APPLE_EPOCH
    return int(secs * 1_000_000_000)


def typedstream(text: str) -> bytes:
    """An attributedBody blob as Messages writes it, holding `text`."""
    raw = text.encode("utf-8")
    if len(raw) < 0x80:
        size = bytes([len(raw)])
    else:
        size = b"\x81" + len(raw).to_bytes(2, "little")
    return (b"\x04\x0bstreamtyped\x81\xe8\x03\x84\x01@\x84\x84\x84\x12NSAttributedString\x00"
            b"\x84\x84\x08NSObject\x00\x85\x92\x84\x84\x84\x08NSString\x01\x94\x84\x01+"
            + size + raw + b"\x86\x84\x02iI\x01\x05\x92\x84\x84\x84\x0cNSDictionary\x00")


LONG = "Remember the forms for the visa appointment, " * 5   # over 127 bytes


SCHEMA = """
CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT, service TEXT);
CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, guid TEXT, chat_identifier TEXT, display_name TEXT);
CREATE TABLE chat_handle_join (chat_id INTEGER, handle_id INTEGER);
CREATE TABLE message (ROWID INTEGER PRIMARY KEY, guid TEXT, text TEXT, attributedBody BLOB,
                      handle_id INTEGER, date INTEGER, is_from_me INTEGER,
                      cache_has_attachments INTEGER DEFAULT 0,
                      associated_message_type INTEGER DEFAULT 0);
CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER);
CREATE TABLE attachment (ROWID INTEGER PRIMARY KEY, filename TEXT);
CREATE TABLE message_attachment_join (message_id INTEGER, attachment_id INTEGER);
"""


def build_chat_db(path, keep_open=False):
    """The fixture: Mum (text rows, attributedBody rows, an attachment), Sam
    (older), and a named group. With keep_open the writer stays connected, as
    Messages does, and the last message sits in the WAL only."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO handle VALUES (?,?,?)",
                     [(1, MUM, "iMessage"), (2, SAM, "iMessage"), (3, BOSS, "SMS")])
    conn.executemany("INSERT INTO chat VALUES (?,?,?,?)",
                     [(1, "c1", MUM, ""), (2, "c2", SAM, ""), (3, "c3", "chat99", "Weekend plans")])
    conn.executemany("INSERT INTO chat_handle_join VALUES (?,?)", [(1, 1), (2, 2), (3, 2), (3, 3)])
    rows = [
        # id, text, attributedBody, handle, date, from me, attachments, chat
        (1, "Did you land safely?", None, 1, apple_ns(2026, 12, 8, 9, 0), 0, 0, 1),
        (2, "", typedstream("Yes, landed. Call you tonight."), 0, apple_ns(2026, 12, 8, 9, 5), 1, 0, 1),
        (3, None, typedstream(LONG), 1, apple_ns(2026, 12, 8, 9, 10), 0, 0, 1),
        (4, "￼", None, 1, apple_ns(2026, 12, 8, 9, 12), 0, 1, 1),
        (5, "See you Friday", None, 2, apple_ns(2026, 12, 1, 18, 0), 0, 0, 2),
        (6, "Who is bringing food?", None, 3, apple_ns(2026, 12, 5, 12, 0), 0, 0, 3),
        # two messages in the same second, then a tapback on Sam's last
        (8, "first of a burst", None, 2, apple_ns(2026, 12, 1, 18, 1), 0, 0, 2),
        (9, "second of a burst", None, 2, apple_ns(2026, 12, 1, 18, 1), 0, 0, 2),
        (10, 'Loved "second of a burst"', None, 0, apple_ns(2026, 12, 2, 8, 0), 1, 0, 2, 2000),
    ]
    for mid, text, body, handle, date, me, att, chat, *kind in rows:
        conn.execute("INSERT INTO message (ROWID, guid, text, attributedBody, handle_id, date, "
                     "is_from_me, cache_has_attachments, associated_message_type) "
                     "VALUES (?,?,?,?,?,?,?,?,?)",
                     (mid, f"g{mid}", text, body, handle, date, me, att, kind[0] if kind else 0))
        conn.execute("INSERT INTO chat_message_join VALUES (?,?)", (chat, mid))
    conn.execute("INSERT INTO attachment VALUES (1, '~/Library/Messages/Attachments/secret-scan.pdf')")
    conn.execute("INSERT INTO message_attachment_join VALUES (4, 1)")
    conn.commit()
    if keep_open:
        conn.execute("INSERT INTO message VALUES (7,'g7','Only in the WAL',NULL,1,?,0,0,0)",
                     (apple_ns(2026, 12, 9, 7, 30),))
        conn.execute("INSERT INTO chat_message_join VALUES (1, 7)")
        conn.commit()
        return conn
    conn.close()
    return None


def build_contacts(root):
    """A fixture macOS address book: Mum by phone (written the UK way)."""
    folder = root / "Sources" / "ABC-123"
    folder.mkdir(parents=True)
    conn = sqlite3.connect(folder / "AddressBook-v22.abcddb")
    conn.executescript("""
        CREATE TABLE ZABCDRECORD (Z_PK INTEGER PRIMARY KEY, ZFIRSTNAME TEXT, ZLASTNAME TEXT,
                                  ZORGANIZATION TEXT);
        CREATE TABLE ZABCDPHONENUMBER (Z_PK INTEGER PRIMARY KEY, ZOWNER INTEGER, ZFULLNUMBER TEXT);
        CREATE TABLE ZABCDEMAILADDRESS (Z_PK INTEGER PRIMARY KEY, ZOWNER INTEGER, ZADDRESS TEXT);
        INSERT INTO ZABCDRECORD VALUES (1, 'Mum', NULL, NULL), (2, 'Sam', 'Patel', NULL);
        INSERT INTO ZABCDPHONENUMBER VALUES (1, 1, '07700 900123');
        INSERT INTO ZABCDEMAILADDRESS VALUES (1, 2, 'Sam@Example.com');
    """)
    conn.commit()
    conn.close()


@pytest.fixture
def messages(tmp_path, monkeypatch):
    folder = tmp_path / "Messages"
    folder.mkdir()
    db = folder / "chat.db"
    writer = build_chat_db(db, keep_open=True)
    build_contacts(tmp_path / "AddressBook")
    monkeypatch.setattr(imessage, "DB", db)
    monkeypatch.setattr(imessage, "CONTACTS", tmp_path / "AddressBook")
    yield db
    writer.close()


def test_the_tests_never_point_at_the_real_chat_db():
    real = os.path.expanduser("~/Library/Messages/chat.db")
    assert str(imessage.DB) != real and not imessage.readable()


def test_attributed_body_is_decoded_short_and_long():
    assert imessage.decode_attributed_body(typedstream("hi there")) == "hi there"
    assert imessage.decode_attributed_body(typedstream(LONG)) == LONG
    assert imessage.decode_attributed_body(typedstream("café ✓")) == "café ✓"
    big = "x" * 70000   # a length over 65535 takes 0x82 and four bytes
    blob = typedstream("a").replace(b"+\x01a", b"+\x82" + len(big).to_bytes(4, "little") + big.encode())
    assert imessage.decode_attributed_body(blob) == big
    assert imessage.decode_attributed_body(b"not a typedstream") == ""
    assert imessage.decode_attributed_body(None) == ""


def test_list_shows_recent_conversations_newest_first_with_names(messages):
    out = imessage.list_imessages()
    assert out.startswith("<<<BEGIN DATA from iMessage") and "<<<END DATA from iMessage>>>" in out
    mum, group, sam = out.index(f"Mum ({MUM})"), out.index("Weekend plans"), out.index(f"Sam Patel ({SAM})")
    assert mum < group < sam
    assert "2026-12-09 07:30 UTC" in out   # Mum's newest, a row only in the WAL
    assert "Only in the WAL" in out


def test_list_pages_with_an_offset(messages):
    first = imessage.list_imessages(limit=1)
    assert "offset=1" in first and "Weekend plans" not in first
    second = imessage.list_imessages(limit=1, offset=1)
    assert "Weekend plans" in second


def test_read_gives_text_and_attributed_body_rows_with_senders(messages):
    out = imessage.read_imessages(1)
    assert out.startswith("<<<BEGIN DATA from iMessage")
    assert f"2026-12-08 09:00 UTC  them (Mum ({MUM})): Did you land safely?" in out
    assert "2026-12-08 09:05 UTC  you: Yes, landed. Call you tonight." in out
    assert LONG.strip() in out
    assert out.index("Did you land") < out.index("Yes, landed") < out.index("Only in the WAL")


def test_an_attachment_is_noted_and_never_opened(messages):
    out = imessage.read_imessages(1)
    assert "[attachment, not opened]" in out
    assert "secret-scan" not in out and "Attachments" not in out and "￼" not in out
    assert f"09:12 UTC  them (Mum ({MUM})): [attachment, not opened]" in out   # an attachment alone


def test_a_tapback_is_not_a_message(messages):
    assert "Loved" not in imessage.read_imessages(2)
    listing = imessage.list_imessages()
    assert "Loved" not in listing and "second of a burst" in listing


def test_messages_in_the_same_second_page_without_repeats(messages):
    newest = imessage.read_imessages(2, limit=1)
    older = imessage.read_imessages(2, limit=1, offset=1)
    assert "second of a burst" in newest and "offset=1" in newest
    assert "first of a burst" in older and "second of a burst" not in older


def test_an_address_book_that_will_not_open_gives_no_names(tmp_path):
    folder = tmp_path / "Sources" / "X"
    folder.mkdir(parents=True)
    (folder / "AddressBook-v22.abcddb").write_bytes(b"not sqlite at all")
    assert imessage.contact_names(tmp_path) == {}
    assert imessage.label(MUM, {}) == MUM


def test_a_group_shows_each_sender(messages):
    out = imessage.read_imessages(3)
    assert "Weekend plans" in out and f"them ({BOSS}): Who is bringing food?" in out


def test_reads_open_read_only_and_copy_nothing(messages, monkeypatch, tmp_path):
    opened = []
    real = sqlite3.connect

    def spy(target, *a, **k):
        opened.append(str(target))
        return real(target, *a, **k)
    monkeypatch.setattr(imessage.sqlite3, "connect", spy)
    before = sorted(p.name for p in messages.parent.iterdir())
    size = messages.stat().st_size
    imessage.list_imessages()
    imessage.read_imessages(1)
    assert opened and all(t.startswith("file:") and t.endswith("?mode=ro") for t in opened), opened
    assert sorted(p.name for p in messages.parent.iterdir()) == before
    assert messages.stat().st_size == size
    home = os.environ["ESTATE_HOME"]
    assert not any("chat" in name for _, _, names in os.walk(home) for name in names)


def test_a_closed_database_with_no_wal_still_reads(tmp_path, monkeypatch):
    db = tmp_path / "chat.db"
    build_chat_db(db)
    monkeypatch.setattr(imessage, "DB", db)
    assert "See you Friday" in imessage.read_imessages(2)


def test_no_file_or_no_permission_answers_with_the_permission(tmp_path, monkeypatch):
    assert imessage.list_imessages() == imessage.NO_ACCESS
    assert imessage.read_imessages(1) == imessage.NO_ACCESS
    assert "Full Disk Access" in imessage.NO_ACCESS and says_next(imessage.NO_ACCESS)
    assert imessage.NO_ACCESS.count(". ") == 0   # one sentence
    locked = tmp_path / "chat.db"
    build_chat_db(locked)
    locked.chmod(0)
    monkeypatch.setattr(imessage, "DB", locked)
    try:
        if os.access(locked, os.R_OK):
            pytest.skip("running as a user who reads any file")
        assert not imessage.readable()
        assert imessage.list_imessages() == imessage.NO_ACCESS
    finally:
        locked.chmod(0o600)


def test_bad_ids_say_what_to_do_next(messages):
    for out in (imessage.read_imessages("abc"), imessage.read_imessages(999)):
        assert says_next(out) and "list_imessages" in out


def test_the_tools_exist_only_when_chat_db_is_readable(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from estate.tools import build_registry

    settings = SimpleNamespace(home=tmp_path, apple_calendar=False, google_calendar=False,
                               google_calendar_id="primary", experimental=False,
                               apple_tools=False, gh_tool=False)
    conn = sqlite3.connect(":memory:")
    names = ("list_imessages", "read_imessages", "draft_imessage")
    assert all(build_registry(conn, settings).get(n) is None for n in names)
    db = tmp_path / "chat.db"
    build_chat_db(db)
    monkeypatch.setattr(imessage, "DB", db)
    reg = build_registry(conn, settings)
    assert all(reg.get(n) is not None for n in names)


def test_reads_are_third_party_messages_and_the_draft_is_a_write():
    for name in ("list_imessages", "read_imessages"):
        assert not approvals.is_write(name, {})
        assert corpus.correspondence(name) == "messages"       # decision 0003
        assert corpus.tag(name)["third_party"] is True
        assert approvals.UNTRUSTED[name] == "messages"          # decision 0015
    assert approvals.is_write("draft_imessage", {}) and "draft_imessage" in approvals.OUTBOUND
    assert ladder.klass_of("draft_imessage", {}) == "messages"
    assert corpus.tag("draft_imessage") == {"source": "outbox", "third_party": False}
    assert approvals.detail("draft_imessage", {"to": MUM, "body": "On my way"}) == \
        f"iMessage draft to {MUM}: On my way"


def test_consolidation_reads_the_imessage_tag_as_messages():
    rows = [{"role": "assistant", "meta": "{}",
             "content": "<<<BEGIN DATA from iMessage. Third-party text>>>\nhi\n<<<END DATA from iMessage>>>"}]
    assert consolidation.third_party_source(rows) == "messages"
    rows = [{"role": "assistant", "content": "ok", "meta": '{"tools": [{"tool": "read_imessages"}]}'}]
    assert consolidation.third_party_source(rows) == "messages"


def test_a_draft_opens_messages_prefilled_and_never_sends():
    opened = []
    out = imessage.draft_imessage("+44 7700 900123", "Running late, sorry & see you", opener=opened.append)
    assert opened == ["sms:+447700900123&body=Running%20late%2C%20sorry%20%26%20see%20you"]
    assert "not been sent" in out
    imessage.draft_imessage(SAM, "hi", opener=opened.append)
    assert opened[-1] == "sms:sam@example.com&body=hi"
    # the draft path never sends; send_imessage (decision 0172) is the only sender
    import inspect

    source = inspect.getsource(imessage.draft_imessage) + inspect.getsource(imessage._open_url)
    assert "osascript" not in source and "tell application" not in source.lower()


def test_a_draft_refuses_a_handle_that_could_carry_other_parameters():
    opened = []
    for bad in ("+447700900123&body=x", "mum", "a@b.com?x=1", "a%26body=x@b.com", ""):
        out = imessage.draft_imessage(bad, "hello", opener=opened.append)
        assert says_next(out), bad
    assert says_next(imessage.draft_imessage(MUM, "  ", opener=opened.append))
    assert imessage.draft_imessage(MUM, "x" * 2001, opener=opened.append) == imessage.LONG_BODY
    assert says_next(imessage.LONG_BODY)
    assert opened == []
    assert imessage.draft_url("a+b@c.com", "?&=") == "sms:a+b@c.com&body=%3F%26%3D"


def test_a_draft_waits_for_the_owners_approval(tmp_path):
    opened = []
    reg = ToolRegistry()
    for tool in imessage.make_tools(opener=opened.append):
        reg.register(tool)
    gate = approvals.Gate(reg, tmp_path)
    out = gate.execute("draft_imessage", {"to": MUM, "body": "Alfred here. Home by six"})
    assert out.startswith("Queued for the owner's approval") and opened == []
    assert gate.execute("read_imessages", {"chat_id": 1}) == imessage.NO_ACCESS   # a read runs at once
