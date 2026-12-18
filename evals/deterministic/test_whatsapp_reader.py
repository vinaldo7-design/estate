"""DETERMINISTIC EVAL: the read-only WhatsApp reader (decision 0060).

Every test reads a fixture ChatStorage.sqlite built here, in WAL mode, with the
Core Data columns WhatsApp Desktop is documented to use. evals/conftest.py
points whatsapp.DB at a missing tmp folder for every test, so the real file
under ~/Library/Group Containers is never opened.
"""

import os
import sqlite3
from datetime import UTC, datetime

import pytest

from estate.memory import consolidation
from estate.ops import corpus
from estate.runtime import approvals, ladder
from estate.tools import imessage, whatsapp
from estate.tools.errors import says_next
from estate.tools.registry import ToolRegistry

MUM = "447700900123@s.whatsapp.net"
DAD = "447700900456@s.whatsapp.net"
RAJ = "6591234567@s.whatsapp.net"
GROUP = "120363000000000001@g.us"


@pytest.fixture(autouse=True)
def _utc(monkeypatch):
    """imessage.when prints the Mac's own zone (decision 0230); these pin UTC."""
    monkeypatch.setattr(imessage, "TZ", UTC)


def wa_date(y, mo, d, h, mi) -> float:
    """A date as WhatsApp stores it: seconds since 2001-01-01 UTC."""
    return datetime(y, mo, d, h, mi, tzinfo=UTC).timestamp() - imessage.APPLE_EPOCH


SCHEMA = """
CREATE TABLE ZWACHATSESSION (Z_PK INTEGER PRIMARY KEY, Z_ENT INTEGER, Z_OPT INTEGER,
    ZSESSIONTYPE INTEGER, ZARCHIVED INTEGER, ZCONTACTJID VARCHAR, ZPARTNERNAME VARCHAR,
    ZLASTMESSAGEDATE TIMESTAMP);
CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY, Z_ENT INTEGER, Z_OPT INTEGER,
    ZISFROMME INTEGER, ZMESSAGETYPE INTEGER, ZCHATSESSION INTEGER, ZGROUPMEMBER INTEGER,
    ZMEDIAITEM INTEGER, ZMESSAGEDATE TIMESTAMP, ZFROMJID VARCHAR, ZTOJID VARCHAR,
    ZTEXT VARCHAR, ZPUSHNAME VARCHAR);
CREATE TABLE ZWAGROUPMEMBER (Z_PK INTEGER PRIMARY KEY, ZCHATSESSION INTEGER,
    ZMEMBERJID VARCHAR, ZCONTACTNAME VARCHAR);
CREATE TABLE ZWAMEDIAITEM (Z_PK INTEGER PRIMARY KEY, ZMESSAGE INTEGER,
    ZMEDIALOCALPATH VARCHAR, ZTITLE VARCHAR);
"""


def build_chat_storage(path, keep_open=False, schema=SCHEMA):
    """Mum (text, from me, a photo with a caption, a system notice), a family
    group, Raj (older, two messages in one second, a link), and Status."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.executescript(schema)
    conn.executemany("INSERT INTO ZWACHATSESSION (Z_PK, ZSESSIONTYPE, ZCONTACTJID, ZPARTNERNAME) "
                     "VALUES (?,?,?,?)",
                     [(1, 0, MUM, "Amma"), (2, 1, GROUP, "Family"), (3, 0, RAJ, "Raj"),
                      (4, 3, "status@broadcast", "Status")])
    conn.executemany("INSERT INTO ZWAGROUPMEMBER VALUES (?,?,?,?)",
                     [(1, 2, MUM, "Amma"), (2, 2, DAD, "Dad")])
    rows = [
        # pk, chat, from me, type, member, date, from jid, text
        (1, 1, 0, 6, None, wa_date(2026, 12, 8, 8, 0), MUM, "Messages are end-to-end encrypted"),
        (2, 1, 0, 0, None, wa_date(2026, 12, 8, 9, 0), MUM, "Did you eat?"),
        (3, 1, 1, 0, None, wa_date(2026, 12, 8, 9, 5), None, "Yes, dosa"),
        (4, 1, 0, 1, None, wa_date(2026, 12, 8, 9, 10), MUM, "Look at this"),
        (5, 2, 0, 0, 2, wa_date(2026, 12, 5, 12, 0), GROUP, "Who is cooking Sunday?"),
        (6, 2, 0, 0, 1, wa_date(2026, 12, 5, 12, 5), GROUP, "I am"),
        (7, 3, 0, 0, None, wa_date(2026, 12, 1, 18, 0), RAJ, "first of a burst"),
        (8, 3, 0, 0, None, wa_date(2026, 12, 1, 18, 0), RAJ, "second of a burst"),
        (9, 3, 0, 7, None, wa_date(2026, 12, 1, 17, 0), RAJ, "https://example.com/menu"),
        (10, 4, 0, 0, None, wa_date(2026, 12, 9, 6, 0), MUM, "A status update"),
    ]
    for pk, chat, me, kind, member, date, jid, text in rows:
        conn.execute("INSERT INTO ZWAMESSAGE (Z_PK, ZCHATSESSION, ZISFROMME, ZMESSAGETYPE, "
                     "ZGROUPMEMBER, ZMESSAGEDATE, ZFROMJID, ZTEXT) VALUES (?,?,?,?,?,?,?,?)",
                     (pk, chat, me, kind, member, date, jid, text))
    conn.execute("INSERT INTO ZWAMEDIAITEM VALUES (1, 4, 'Media/secret-photo.jpg', 'secret')")
    conn.execute("UPDATE ZWAMESSAGE SET ZMEDIAITEM = 1 WHERE Z_PK = 4")
    conn.commit()
    if keep_open:
        conn.execute("INSERT INTO ZWAMESSAGE (Z_PK, ZCHATSESSION, ZISFROMME, ZMESSAGETYPE, "
                      "ZMESSAGEDATE, ZFROMJID, ZTEXT) VALUES (11, 1, 0, 0, ?, ?, 'Only in the WAL')",
                     (wa_date(2026, 12, 9, 7, 30), MUM))
        conn.commit()
        return conn
    conn.close()
    return None


def build_contacts(root):
    """A fixture macOS address book: Mum by phone, written the UK way."""
    folder = root / "Sources" / "ABC-123"
    folder.mkdir(parents=True)
    conn = sqlite3.connect(folder / "AddressBook-v22.abcddb")
    conn.executescript("""
        CREATE TABLE ZABCDRECORD (Z_PK INTEGER PRIMARY KEY, ZFIRSTNAME TEXT, ZLASTNAME TEXT,
                                  ZORGANIZATION TEXT);
        CREATE TABLE ZABCDPHONENUMBER (Z_PK INTEGER PRIMARY KEY, ZOWNER INTEGER, ZFULLNUMBER TEXT);
        CREATE TABLE ZABCDEMAILADDRESS (Z_PK INTEGER PRIMARY KEY, ZOWNER INTEGER, ZADDRESS TEXT);
        INSERT INTO ZABCDRECORD VALUES (1, 'Mum', NULL, NULL);
        INSERT INTO ZABCDPHONENUMBER VALUES (1, 1, '07700 900123');
    """)
    conn.commit()
    conn.close()


@pytest.fixture
def chats(tmp_path, monkeypatch):
    folder = tmp_path / "group.net.whatsapp.WhatsApp.shared"
    folder.mkdir()
    db = folder / "ChatStorage.sqlite"
    writer = build_chat_storage(db, keep_open=True)
    build_contacts(tmp_path / "AddressBook")
    monkeypatch.setattr(whatsapp, "DB", db)
    monkeypatch.setattr(imessage, "CONTACTS", tmp_path / "AddressBook")
    yield db
    writer.close()


def test_the_tests_never_point_at_the_real_file():
    real = os.path.expanduser("~/Library/Group Containers/group.net.whatsapp.WhatsApp.shared/"
                              "ChatStorage.sqlite")
    assert str(whatsapp.DB) != real and not whatsapp.readable()


def test_list_shows_recent_chats_newest_first_with_names(chats):
    out = whatsapp.list_whatsapp()
    assert out.startswith("<<<BEGIN DATA from WhatsApp") and "<<<END DATA from WhatsApp>>>" in out
    mum, group, raj = out.index("Mum (+447700900123)"), out.index("Family"), out.index("Raj (+6591234567)")
    assert mum < group < raj
    assert "2026-12-09 07:30 UTC" in out and "Only in the WAL" in out   # a row only in the WAL
    assert "status" not in out.lower()


def test_list_pages_with_an_offset(chats):
    first = whatsapp.list_whatsapp(limit=1)
    assert "offset=1" in first and "Family" not in first
    assert "Family" in whatsapp.list_whatsapp(limit=1, offset=1)


def test_read_gives_senders_dates_and_text_oldest_first(chats):
    out = whatsapp.read_whatsapp(1)
    assert out.startswith("<<<BEGIN DATA from WhatsApp")
    assert "2026-12-08 09:00 UTC  Mum (+447700900123): Did you eat?" in out
    assert "2026-12-08 09:05 UTC  me (the owner): Yes, dosa" in out
    assert out.index("Did you eat") < out.index("Yes, dosa") < out.index("Only in the WAL")


def test_a_system_notice_is_not_a_message(chats):
    assert "end-to-end" not in whatsapp.read_whatsapp(1)


def test_media_is_noted_with_its_caption_and_never_opened(chats):
    out = whatsapp.read_whatsapp(1)
    assert "Mum (+447700900123): Look at this [media, not opened]" in out
    assert "secret" not in out and "Media/" not in out


def test_a_link_is_text_not_media(chats):
    out = whatsapp.read_whatsapp(3)
    assert "https://example.com/menu" in out and "https://example.com/menu [media" not in out


def test_a_group_shows_each_member_by_name(chats):
    out = whatsapp.read_whatsapp(2)
    assert "Family" in out
    assert "Dad (+447700900456): Who is cooking Sunday?" in out
    assert "Mum (+447700900123): I am" in out   # the address book wins over WhatsApp's name


def test_a_named_chat_not_in_the_address_book_uses_whatsapps_name(chats):
    assert "Raj (+6591234567): first of a burst" in whatsapp.read_whatsapp(3)


def test_messages_in_the_same_second_page_without_repeats(chats):
    newest = whatsapp.read_whatsapp(3, limit=1)
    older = whatsapp.read_whatsapp(3, limit=1, offset=1)
    assert "second of a burst" in newest and "offset=1" in newest
    assert "first of a burst" in older and "second of a burst" not in older


def test_reads_open_read_only_and_copy_nothing(chats, monkeypatch):
    opened = []
    real = sqlite3.connect

    def spy(target, *a, **k):
        opened.append(str(target))
        return real(target, *a, **k)
    monkeypatch.setattr(whatsapp.sqlite3, "connect", spy)
    monkeypatch.setattr(imessage.sqlite3, "connect", spy)
    before = sorted(p.name for p in chats.parent.iterdir())
    size = chats.stat().st_size
    whatsapp.list_whatsapp()
    whatsapp.read_whatsapp(1)
    assert opened and all(t.startswith("file:") and t.endswith("?mode=ro") for t in opened), opened
    assert sorted(p.name for p in chats.parent.iterdir()) == before
    assert chats.stat().st_size == size
    home = os.environ["ESTATE_HOME"]
    assert not any("ChatStorage" in name for _, _, names in os.walk(home) for name in names)


def test_a_closed_database_with_no_wal_still_reads(tmp_path, monkeypatch):
    db = tmp_path / "ChatStorage.sqlite"
    build_chat_storage(db)
    monkeypatch.setattr(whatsapp, "DB", db)
    assert "Did you eat?" in whatsapp.read_whatsapp(1)


def test_an_unknown_layout_answers_with_a_sentence(tmp_path, monkeypatch):
    db = tmp_path / "ChatStorage.sqlite"
    build_chat_storage(db)
    conn = sqlite3.connect(db)
    conn.execute("ALTER TABLE ZWAMESSAGE RENAME COLUMN ZTEXT TO ZBODY")   # a future WhatsApp
    conn.commit()
    conn.close()
    monkeypatch.setattr(whatsapp, "DB", db)
    for out in (whatsapp.list_whatsapp(), whatsapp.read_whatsapp(1)):
        assert "ZWAMESSAGE.ZTEXT" in out and says_next(out), out
        assert out.count(". ") == 0   # one sentence


def test_without_group_members_a_group_still_reads(tmp_path, monkeypatch):
    db = tmp_path / "ChatStorage.sqlite"
    schema = (SCHEMA.replace(" ZGROUPMEMBER INTEGER,", "")
              .replace("CREATE TABLE ZWAGROUPMEMBER", "CREATE TABLE ZOTHER"))
    conn = sqlite3.connect(db)
    conn.executescript(schema)
    conn.execute(f"INSERT INTO ZWACHATSESSION (Z_PK, ZCONTACTJID, ZPARTNERNAME) VALUES (2, '{GROUP}', 'Family')")
    conn.execute("INSERT INTO ZWAMESSAGE (Z_PK, ZCHATSESSION, ZISFROMME, ZMESSAGETYPE, ZMESSAGEDATE, "
                 f"ZFROMJID, ZTEXT) VALUES (1, 2, 0, 0, 100, '{GROUP}', 'Hello all')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(whatsapp, "DB", db)
    assert "a group member: Hello all" in whatsapp.read_whatsapp(2)


def test_no_file_or_no_permission_answers_with_the_permission(tmp_path, monkeypatch):
    assert whatsapp.list_whatsapp() == whatsapp.NO_ACCESS
    assert whatsapp.read_whatsapp(1) == whatsapp.NO_ACCESS
    assert "Full Disk Access" in whatsapp.NO_ACCESS and "WhatsApp Desktop" in whatsapp.NO_ACCESS
    assert says_next(whatsapp.NO_ACCESS) and whatsapp.NO_ACCESS.count(". ") == 0
    locked = tmp_path / "ChatStorage.sqlite"
    build_chat_storage(locked)
    locked.chmod(0)
    monkeypatch.setattr(whatsapp, "DB", locked)
    try:
        if os.access(locked, os.R_OK):
            pytest.skip("running as a user who reads any file")
        assert not whatsapp.readable()
        assert whatsapp.list_whatsapp() == whatsapp.NO_ACCESS
    finally:
        locked.chmod(0o600)


def test_bad_ids_say_what_to_do_next(chats):
    for out in (whatsapp.read_whatsapp("abc"), whatsapp.read_whatsapp(999)):
        assert says_next(out) and "list_whatsapp" in out


def test_the_tools_exist_only_when_the_file_is_readable(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from estate.tools import build_registry

    settings = SimpleNamespace(home=tmp_path, apple_calendar=False, google_calendar=False,
                               google_calendar_id="primary", experimental=False,
                               apple_tools=False, gh_tool=False)
    conn = sqlite3.connect(":memory:")
    names = ("list_whatsapp", "read_whatsapp", "draft_whatsapp")
    assert all(build_registry(conn, settings).get(n) is None for n in names)
    db = tmp_path / "ChatStorage.sqlite"
    build_chat_storage(db)
    monkeypatch.setattr(whatsapp, "DB", db)
    reg = build_registry(conn, settings)
    assert all(reg.get(n) is not None for n in names)


def test_reads_are_third_party_messages_and_the_draft_is_a_write():
    for name in ("list_whatsapp", "read_whatsapp"):
        assert not approvals.is_write(name, {})
        assert corpus.correspondence(name) == "messages"
        assert corpus.tag(name)["third_party"] is True
        assert approvals.UNTRUSTED[name] == "messages"
    assert approvals.is_write("draft_whatsapp", {}) and "draft_whatsapp" in approvals.OUTBOUND
    assert ladder.klass_of("draft_whatsapp", {}) == "messages"
    assert corpus.tag("draft_whatsapp") == {"source": "outbox", "third_party": False}
    assert approvals.detail("draft_whatsapp", {"to": "+447700900123", "body": "On my way"}) == \
        "WhatsApp draft to +447700900123: On my way"


def test_consolidation_reads_the_whatsapp_tag_as_messages():
    rows = [{"role": "assistant", "meta": "{}",
             "content": "<<<BEGIN DATA from WhatsApp. Third-party text>>>\nhi\n<<<END DATA from WhatsApp>>>"}]
    assert consolidation.third_party_source(rows) == "messages"
    rows = [{"role": "assistant", "content": "ok", "meta": '{"tools": [{"tool": "read_whatsapp"}]}'}]
    assert consolidation.third_party_source(rows) == "messages"


def test_a_draft_opens_whatsapp_prefilled_and_never_sends():
    opened = []
    out = whatsapp.draft_whatsapp("+44 7700 900123", "Running late, sorry & see you", opener=opened.append)
    assert opened == ["whatsapp://send?phone=447700900123&text=Running%20late%2C%20sorry%20%26%20see%20you"]
    assert "not been sent" in out
    with open(whatsapp.__file__, encoding="utf-8") as f:
        source = f.read()
    for forbidden in ("osascript", "tell application", "requests", "http.client", "urlopen", "socket"):
        assert forbidden not in source, forbidden


def test_a_draft_refuses_anything_but_an_international_number():
    opened = []
    for bad in ("mum", "07700 900123", "+447700900123&text=x", "sam@example.com", GROUP, "+12", "",
                "+44 (0)7700 900123", "+44(0) 7700 900123"):
        assert says_next(whatsapp.draft_whatsapp(bad, "hello", opener=opened.append)), bad
    assert says_next(whatsapp.draft_whatsapp("+447700900123", "  ", opener=opened.append))
    assert whatsapp.draft_whatsapp("+447700900123", "x" * 2001, opener=opened.append) == whatsapp.LONG_BODY
    assert opened == []


def test_a_draft_waits_for_the_owners_approval(tmp_path):
    opened = []
    reg = ToolRegistry()
    for tool in whatsapp.make_tools(opener=opened.append):
        reg.register(tool)
    gate = approvals.Gate(reg, tmp_path)
    out = gate.execute("draft_whatsapp", {"to": "+447700900123", "body": "Alfred here. Home by six"})
    assert out.startswith("Queued for the owner's approval") and opened == []
    assert gate.execute("read_whatsapp", {"chat_id": 1}) == whatsapp.NO_ACCESS   # a read runs at once
