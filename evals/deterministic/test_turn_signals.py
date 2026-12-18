"""DETERMINISTIC EVAL: the Turns list's failure signals (decision 0013).

Each row of /api/turns counts the calls the loop guard refused, the tool
calls that failed and the approvals the owner declined, and says when the
owner gave the turn a thumbs down. The Turns page filters on each.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from estate.ops import corpus, ledger
from estate.runtime import approvals

REFUSED = "Refused by the loop guard: 'list_events' was already called 5 times this turn"


def _home(tmp_path, monkeypatch):
    lines = [
        {"type": "turn_start", "turn_id": "t_1111111111111111", "ts": "2026-12-08T09:00:00+00:00",
         "user_message": "what is on?", "config_hash": "aaaaaaaaaaaa"},
        {"type": "tool", "tool": "list_events", "args": {}, "output": REFUSED, "ts": "2026-12-08T09:00:01+00:00"},
        {"type": "tool", "tool": "search_web", "args": {}, "output": "search failed: timeout",
         "ts": "2026-12-08T09:00:02+00:00"},
        {"type": "turn_end", "turn_id": "t_1111111111111111", "ts": "2026-12-08T09:00:03+00:00", "reply": "x"},
        {"type": "turn_start", "turn_id": "t_2222222222222222", "ts": "2026-12-08T10:00:00+00:00",
         "user_message": "hello"},
        {"type": "turn_end", "turn_id": "t_2222222222222222", "ts": "2026-12-08T10:00:01+00:00", "reply": "hi"},
    ]
    path = tmp_path / "traces" / "2026-12-08.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    store = approvals.Store(tmp_path)
    store.queue("send_message", {"to": "Sam", "body": "hi"}, "t_1111111111111111")
    with sqlite3.connect(tmp_path / "approvals.db") as conn:
        conn.execute("UPDATE requests SET status = 'declined'")
    monkeypatch.setattr(corpus, "thumbs", lambda home: {"t_1111111111111111": "down"})
    return tmp_path


def test_each_row_carries_the_four_signals(tmp_path, monkeypatch):
    rows = {r["turn_id"]: r for r in ledger.turn_list(_home(tmp_path, monkeypatch))["turns"]}
    bad, fine = rows["t_1111111111111111"], rows["t_2222222222222222"]
    assert (bad["loop_guard"], bad["tool_errors"], bad["declined"], bad["thumb"]) == (1, 1, 1, "down")
    assert (fine["loop_guard"], fine["tool_errors"], fine["declined"], fine["thumb"]) == (0, 0, 0, None)
    assert bad["config_hash"] == "aaaaaaaaaaaa" and fine["config_hash"] is None


def test_no_approvals_store_is_no_signal_and_is_not_created(tmp_path, monkeypatch):
    home = _home(tmp_path, monkeypatch)
    (home / "approvals.db").unlink()
    rows = ledger.turn_list(home)["turns"]
    assert all(r["declined"] == 0 for r in rows)
    assert not (home / "approvals.db").exists()


def test_the_turns_page_shows_and_filters_each_signal():
    js = (Path(ledger.__file__).parent / "static" / "views" / "turn.js").read_text(encoding="utf-8")
    for key in ("loop_guard", "tool_errors", "declined", "thumb"):
        assert key in js
    assert "lgFail(" in js
