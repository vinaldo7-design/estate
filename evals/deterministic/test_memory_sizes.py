"""DETERMINISTIC EVAL: the memory size report (decision 0020).

Rows and bytes per store, and how many rows each store gained in each of the
last four weeks, for the Memory page. It only reads: every row is still there
after it runs.
"""

from __future__ import annotations

from estate import db
from estate.memory.semantic.store import SqliteFactStore


def test_rows_bytes_and_weekly_growth(tmp_path):
    conn = db.connect(tmp_path)
    facts = SqliteFactStore(conn)
    facts.write("alex", "Alex lives in Paris")
    facts.write("alex", "Alex lives in Berlin")
    conn.execute("INSERT INTO episodes (happened_at, summary, created_at) "
                 "VALUES ('2026-11-20', 'Café', '2026-11-20 10:00:00')")
    conn.execute("INSERT INTO chat_log (role, content, created_at) VALUES ('user', 'hi', '2026-12-08 09:00:00')")
    conn.commit()
    conn.execute("UPDATE facts SET created_at = '2026-12-07 12:00:00'")
    conn.commit()

    report = db.sizes(conn, today="2026-12-08")
    by = {s["name"]: s for s in report["stores"]}
    assert by["facts"]["rows"] == 2 and by["facts"]["closed"] == 1
    assert by["facts"]["bytes"] == len("alex" * 2) + len("Alex lives in Paris") + len("Alex lives in Berlin")
    assert by["episodes"]["bytes"] == len("Café".encode())   # bytes, not characters
    assert by["chat_log"]["rows"] == 1
    assert report["weekly"][0] == {"from": "2026-12-02", "until": "2026-12-09",
                                   "facts": 2, "episodes": 0, "chat_log": 1}
    assert report["weekly"][1]["episodes"] == 0 and report["weekly"][2]["episodes"] == 1
    assert len(report["weekly"]) == 4
    assert report["file_bytes"] > 0


def test_it_never_deletes(tmp_path):
    conn = db.connect(tmp_path)
    SqliteFactStore(conn).write("alex", "Alex lives in Paris")
    before = conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]
    db.sizes(conn)
    assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == before == 1
