"""The Wing's command centre (decision 0202): Fox's chat and his workbench.

The bench reads the Builds page's own payload, so the two pages agree; the
head's line is drawn from the board as read; the chat is Fox's rows only;
?job=<id> puts that job on the bench. Nothing is made up when a store is
missing.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.ops import centre
from estate.runtime import jobs

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"


def _seed(home: Path) -> None:
    from estate.db import connect

    conn = connect(home)
    conn.execute("INSERT INTO chat_log (role, content, session_id, source, consolidated) VALUES "
                 "('user', 'Fox, show me 11', 'f', 'fox', 1), ('user', 'hello Alfred', 's', 'dashboard', 0)")
    conn.commit()
    db = sqlite3.connect(home / "state.db")
    jobs.ensure(db)
    now = datetime.now(UTC)
    at = (now - timedelta(minutes=30)).isoformat(timespec="seconds")
    for jid, brief, status, model in [(11, "Streaming voice trial", "building", "claude-sonnet-5-5"),
                                      (12, "Rotate old trace files", "queued", ""),
                                      (8, "Faster call pickup", "awaiting_mr", "claude-opus-5-5")]:
        db.execute("INSERT INTO jobs (id, agent, brief, status, model, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                   (jid, "fox", brief, status, model, at, at))
    db.commit()


def test_an_empty_home_draws_nothing_made_up(tmp_path):
    d = centre.payload(tmp_path, "wing", {})
    assert d["agent"] == "fox" and d["who"] == "Lucius Fox"
    assert d["line"] is None and d["board"] is None and d["job"] is None
    assert d["chat"]["model"] is None


def test_the_wing_reads_the_board_the_job_and_his_chat(tmp_path):
    _seed(tmp_path)
    d = centre.payload(tmp_path, "wing", {})
    assert [r["text"] for r in d["chat"]["rows"]] == ["Fox, show me 11"], "only Fox's rows"
    assert d["line"] == "J11 on the bench: Streaming voice trial, 1 waiting for your word, 1 queued, Mr Nair."
    assert {g["key"] for g in d["board"]["groups"]} >= {"needs_you", "building", "queued"}
    assert d["chat"]["model"] == "claude-sonnet-5-5", "the newest job that names a model"
    picked = centre.payload(tmp_path, "wing", {"job": "12"})
    assert picked["job"]["id"] == 12


def test_the_bench_draws_with_the_builds_pages_own_panels_and_the_chat_drives_it():
    js = (STATIC / "views" / "centre-wing.js").read_text()
    for fn in ("bbdTree(", "bbdChecks(", "bbdLog(", "bbdChange(", "bbdFiles(", "bbdBoard(", "bbdSuite(", "bbdReady("):
        assert fn in js
    assert 'ctrRoom("wing"' in js and 'callCover: "chat"' in js
    assert "sent(text){ ctrWingDrive(text); }" in js
    html = (STATIC / "index.html").read_text()
    order = [html.index(f'/static/views/{f}"') for f in ("buildboard.js", "centre.js", "centre-wing.js")]
    assert order == sorted(order)
    assert "—" not in js
