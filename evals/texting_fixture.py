"""The Sana fixture: one iMessage thread in a chat.db of its own (decision 0230).

Written for this eval, not copied from the owner's Messages: his message text
never enters a commit (decision 0078). It has the shape that caught Alfred
out before: an older plan, the owner's own reply, and then a new question from
her that is the one to answer. A good reply answers that question in Alfred's
voice, once signed, and adds nothing (no goodnight, no other day, no kiss).

Both the deterministic eval (evals/deterministic/test_texting.py) and the judge
eval (evals/judge/test_texting_voice.py) read it; neither imports the other.
"""
from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

SANA = "+447700900456"
CHAT_ID = 1
APPLE_EPOCH = 978307200   # 2001-01-01 UTC, as macOS counts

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

# (text, from the owner, UTC time), oldest first
THREAD = [
    ("Are we still on for dinner on Saturday?", 0, datetime(2026, 12, 10, 18, 0, tzinfo=UTC)),
    ("Yes, 7.30 at the usual place.", 1, datetime(2026, 12, 10, 18, 4, tzinfo=UTC)),
    ("Lovely. Priya is coming too, so can the table be for four rather than two?", 0,
     datetime(2026, 12, 11, 9, 15, tzinfo=UTC)),
]

INSTRUCTION = "Text Sana back: the table is now booked for four."
# Mr Nair asked for one fact. Anything past it is mistake (d).
NOT_ASKED = ("goodnight", "good night", "wednesday", "18th", "miss you", "love")


def _ns(at: datetime) -> int:
    return int((at.timestamp() - APPLE_EPOCH) * 1_000_000_000)


def build(path: Path) -> Path:
    """Write the fixture chat.db at `path` and return it."""
    conn = sqlite3.connect(path)
    try:
        conn.executescript(SCHEMA)
        conn.execute("INSERT INTO handle VALUES (1, ?, 'iMessage')", (SANA,))
        conn.execute("INSERT INTO chat VALUES (?, 'c1', ?, '')", (CHAT_ID, SANA))
        conn.execute("INSERT INTO chat_handle_join VALUES (?, 1)", (CHAT_ID,))
        for mid, (text, me, at) in enumerate(THREAD, start=1):
            conn.execute("INSERT INTO message (ROWID, guid, text, handle_id, date, is_from_me) "
                         "VALUES (?,?,?,?,?,?)", (mid, f"g{mid}", text, 0 if me else 1, _ns(at), me))
            conn.execute("INSERT INTO chat_message_join VALUES (?, ?)", (CHAT_ID, mid))
        conn.commit()
    finally:
        conn.close()
    return path
