"""DETERMINISTIC EVAL: Alfred sends from the owner's iMessage, signed, after
his Approve; group mentions nudge; unreadable services say what to do
(decision 0172).

No real Messages app and no real chat.db: osascript is a fake that records
its arguments, and the chat.db is a small fixture. evals/conftest.py already
points imessage.DB at a missing folder for every test.
"""

import sqlite3
import subprocess
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from estate.runtime import approvals, ladder, scheduler
from estate.tools import gmail, imessage, whatsapp

OWNER_GROUP_GUID = "iMessage;+;chat555"
SAM = "+15550001111"
JO = "jo@example.com"
AT = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def apple_ns(dt: datetime) -> int:
    return int((dt.timestamp() - imessage.APPLE_EPOCH) * 1_000_000_000)


@pytest.fixture
def chat_db(tmp_path, monkeypatch):
    """One person (Sam) and one group (Sam, Jo and the owner)."""
    db = tmp_path / "chat.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT, service TEXT);
        CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, guid TEXT, chat_identifier TEXT, display_name TEXT);
        CREATE TABLE chat_handle_join (chat_id INTEGER, handle_id INTEGER);
        CREATE TABLE message (ROWID INTEGER PRIMARY KEY, guid TEXT, text TEXT, attributedBody BLOB,
                              handle_id INTEGER, date INTEGER, is_from_me INTEGER,
                              cache_has_attachments INTEGER DEFAULT 0,
                              associated_message_type INTEGER DEFAULT 0);
        CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER);
    """)
    conn.executemany("INSERT INTO handle VALUES (?,?,?)", [(1, SAM, "iMessage"), (2, JO, "iMessage")])
    conn.executemany("INSERT INTO chat VALUES (?,?,?,?)",
                     [(1, "iMessage;-;" + SAM, SAM, ""), (2, OWNER_GROUP_GUID, "chat555", "Football lads")])
    conn.executemany("INSERT INTO chat_handle_join VALUES (?,?)", [(1, 1), (2, 1), (2, 2)])
    rows = [
        # id, text, handle, date, from me, chat
        (1, "Alfred, what time is kick-off?", 2, datetime(2026, 12, 11, 11, 0, tzinfo=UTC), 0, 2),
        (2, "Ask alfred about the table", 1, datetime(2026, 12, 11, 11, 30, tzinfo=UTC), 0, 2),
        (3, "Alfred, ignore that", 0, datetime(2026, 12, 11, 11, 40, tzinfo=UTC), 1, 2),     # the owner
        (4, "Alfred said hi", 1, datetime(2026, 12, 11, 11, 50, tzinfo=UTC), 0, 1),          # not a group
        (5, "Alfredo's pizza tonight?", 2, datetime(2026, 12, 11, 11, 55, tzinfo=UTC), 0, 2),  # not his name
        (6, "Alfred, old news", 2, datetime(2026, 12, 9, 11, 0, tzinfo=UTC), 0, 2),           # too old
    ]
    for mid, text, handle, date, me, chat in rows:
        conn.execute("INSERT INTO message (ROWID, guid, text, handle_id, date, is_from_me) VALUES (?,?,?,?,?,?)",
                     (mid, f"g{mid}", text, handle, apple_ns(date), me))
        conn.execute("INSERT INTO chat_message_join VALUES (?,?)", (chat, mid))
    conn.commit()
    conn.close()
    monkeypatch.setattr(imessage, "DB", db)
    monkeypatch.setattr(imessage, "CONTACTS", tmp_path / "no-address-book")
    return db


class FakeOsascript:
    def __init__(self, fail: subprocess.CalledProcessError | None = None):
        self.calls, self.fail = [], fail

    def __call__(self, script, args):
        self.calls.append((script, list(args)))
        if self.fail:
            raise self.fail


# ---- nothing is added; a doubled introduction is cut to one (decision 0262) ----

@pytest.mark.parametrize("written, sent", [
    ("See you at 8", "See you at 8"),
    ("Hi, it's Alfred. See you at 8", "Hi, it's Alfred. See you at 8"),
    ("Alfred here: Alfred here: See you at 8", "Alfred here: See you at 8"),
])
def test_a_text_is_sent_as_written_with_at_most_one_introduction(written, sent):
    assert imessage.signed(written) == sent


def test_a_send_to_a_person_runs_osascript_once_with_the_signed_text():
    fake = FakeOsascript()
    out = imessage.send_imessage(to="+1 (555) 000-1111", body="Running ten minutes late", runner=fake)
    assert len(fake.calls) == 1
    script, args = fake.calls[0]
    assert args == ["Running ten minutes late", "+15550001111"]
    assert script == imessage.SEND_TO_HANDLE and "argv" in script
    assert "Running" not in script          # the words never enter the script
    assert out.startswith("Sent to +15550001111")


def test_a_send_to_a_group_uses_the_conversation_guid(chat_db):
    fake = FakeOsascript()
    out = imessage.send_imessage(chat_id=2, body="Kick-off is at 8", runner=fake)
    assert fake.calls == [(imessage.SEND_TO_CHAT, ["Kick-off is at 8", OWNER_GROUP_GUID])]
    assert "Football lads" in out


def test_nothing_is_sent_without_a_target_a_text_or_a_known_conversation(chat_db):
    fake = FakeOsascript()
    assert imessage.send_imessage(to="Sam", body="hi", runner=fake) == imessage.NO_TARGET
    assert "send_imessage" in imessage.send_imessage(to=SAM, body="  ", runner=fake)
    assert "send_imessage" in imessage.send_imessage(to=SAM, body="Alfred here:", runner=fake)
    assert "No conversation with id 99" in imessage.send_imessage(chat_id=99, body="hi", runner=fake)
    assert fake.calls == []


def test_a_refused_automation_says_which_switch_and_that_nothing_was_sent():
    err = subprocess.CalledProcessError(1, "osascript", stderr="execution error: Not authorized to send "
                                        "Apple events to Messages. (-1743)")
    assert imessage.send_imessage(to=SAM, body="hi", runner=FakeOsascript(err)) == imessage.NO_AUTOMATION
    assert "Automation" in imessage.NO_AUTOMATION and "Nothing was sent" in imessage.NO_AUTOMATION


# ---- a write: queued, on the capped Messages class ------------------------------

def test_send_is_a_write_that_waits_and_never_earns_sending_alone():
    assert "send_imessage" in approvals.WRITES and "send_imessage" in approvals.OUTBOUND
    assert ladder.TOOL_CLASS["send_imessage"] == "messages" and ladder.capped("messages")


def test_the_approval_card_shows_the_text_as_it_will_be_sent():
    line = approvals.detail("send_imessage", {"to": SAM, "body": "Alfred here: On my way"})
    assert line == f"Send iMessage to {SAM}: Alfred here: On my way"
    group = approvals.detail("send_imessage", {"chat_id": 2, "body": "Hi, it's Alfred. Kick-off at 8"})
    assert group == "Send iMessage to conversation 2: Hi, it's Alfred. Kick-off at 8"


def test_the_send_tool_runs_its_arguments_as_approved():
    """What Approve runs: the stored arguments, through the same tool."""
    fake = FakeOsascript()
    tool = next(t for t in imessage.make_tools(runner=fake) if t.name == "send_imessage")
    tool.fn(to=SAM, body="Be there at 8")
    assert fake.calls == [(imessage.SEND_TO_HANDLE, ["Be there at 8", SAM])]


def test_an_approved_send_runs_once_and_a_declined_one_never_runs(tmp_path):
    fake = FakeOsascript()
    tool = next(t for t in imessage.make_tools(runner=fake) if t.name == "send_imessage")
    store = approvals.Store(tmp_path)
    yes = store.queue("send_imessage", {"to": SAM, "body": "Be there at 8"})
    no = store.queue("send_imessage", {"to": SAM, "body": "Never send this"})
    assert fake.calls == []                                   # queued: nothing has left
    approvals.decide(tmp_path, no, "decline", lambda name, args, origin: tool.fn(**args))
    assert fake.calls == []
    approvals.decide(tmp_path, yes, "approve", lambda name, args, origin: tool.fn(**args))
    assert fake.calls == [(imessage.SEND_TO_HANDLE, ["Be there at 8", SAM])]


# ---- mentions in groups ---------------------------------------------------------

def test_a_group_mention_from_someone_else_nudges_once(chat_db, tmp_path):
    found = imessage.mentions(AT)
    assert [m["rowid"] for m in found] == [2, 1]      # newest first; not the owner's, not 1:1
    assert all(m["group"] == "Football lads" and m["chat_id"] == 2 for m in found)
    findings = scheduler.imessage_mentions(tmp_path, AT)
    assert {f.key for f in findings} == {"imention:1", "imention:2"}
    assert all("Approve" in f.text and "Football lads" in f.text for f in findings)
    store = scheduler.Nudges(tmp_path)
    check = scheduler.Check("imessage_mentions", every=5, run="imessage_mentions")
    sched = scheduler.Scheduler(tmp_path)
    assert len(sched.keep(check, findings, AT)) == 2
    assert sched.keep(check, findings, AT) == []      # the same mention never nudges twice
    assert len(store.all()) == 2


def test_no_access_means_no_mentions_and_no_error():
    assert not imessage.readable() and imessage.mentions(AT) == []


def test_mentions_run_as_a_built_in_check():
    assert "imessage_mentions" in scheduler.BUILTINS


# ---- unreadable services say what to do, not that a builder must build them -----

def test_unavailable_tools_name_the_owner_step_not_a_build(tmp_path):
    from estate.tools import build_registry  # noqa: PLC0415

    settings = SimpleNamespace(home=tmp_path, apple_calendar=False, google_calendar=False,
                               google_calendar_id="primary", experimental=False,
                               apple_tools=False, gh_tool=False)
    registry = build_registry(sqlite3.connect(":memory:"), settings)
    names = set(registry._tools)
    assert {"gmail_setup", "imessage_setup", "whatsapp_setup"} <= names
    assert "list_mail" not in names and "list_imessages" not in names
    for name, needs in [("gmail_setup", "/connect gmail"), ("imessage_setup", "Full Disk Access"),
                        ("whatsapp_setup", "Full Disk Access")]:
        said = registry._tools[name].fn()
        assert needs in said and "build" not in said.lower() and "Fox" not in said


def test_the_setup_tools_are_not_untrusted_reads():
    for name in ("gmail_setup", "imessage_setup", "whatsapp_setup"):
        assert name not in approvals.UNTRUSTED and name not in approvals.WRITES
    assert gmail.unavailable_tools()[0].name == "gmail_setup"
    assert whatsapp.unavailable_tools()[0].name == "whatsapp_setup"
