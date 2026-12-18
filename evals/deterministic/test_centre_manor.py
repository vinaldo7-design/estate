"""Each room's command centre (decision 0200) and the Manor's (decision 0201).

The shell: the four rooms' data route, the /estate/<room> address, the top
bar's room links and the script that falls through to in depth. The Manor:
its threads, search, numbers and in-tray come from the stores, and a store
that is not there reads as None, never as a made-up number.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.ops import centre, dashboard
from estate.runtime import approvals

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"


class _Fake:
    def __init__(self, path):
        self.path, self.status, self.headers, self.body = path, None, {}, None

    def send_response(self, status):
        self.status = status

    def send_header(self, name, value):
        self.headers[name] = value

    def end_headers(self):
        pass

    def _send(self, body, ctype, **_):
        self.status, self.body = 200, body

    def _status_json(self, status, body):
        self.status, self.body = status, body


def _get(path):
    fake = _Fake(path)
    dashboard.Handler._centre_get(fake)
    return fake


NOON = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)


class _Noon(datetime):
    """The clock at midday UTC today, so turns seeded hours ago are still today's
    (an unpinned clock failed this test between 00:00 and 05:00 UTC)."""

    @classmethod
    def now(cls, tz=None):
        return NOON


def _seed(home: Path, monkeypatch) -> None:
    from estate.db import connect
    from estate.ops import centre_manor

    monkeypatch.setattr(centre_manor, "datetime", _Noon)
    conn = connect(home)
    now = NOON
    at = lambda m: (now - timedelta(minutes=m)).strftime("%Y-%m-%d %H:%M:%S")  # noqa: E731
    for role, text, sid, src, m in [
        ("user", "When is the dentist again?", "s-2", "voice", 200),
        ("assistant", "Thursday at 10:15.", "s-2", "voice", 199),
        ("user", "Anything from Priya?", "s-1", "dashboard", 300),
        ("assistant", "Two from Priya.", "s-1", "dashboard", 299),
        ("user", "Fox, show me 11", "f", "fox", 30),
        ("assistant", "On the bench.", "f", "fox", 29),
        ("user", "an old one", "s-0", "dashboard", 60 * 24 * 3),
    ]:
        conn.execute("INSERT INTO chat_log (role, content, session_id, source, consolidated, created_at) "
                     "VALUES (?,?,?,?,1,?)", (role, text, sid, src, at(m)))
    conn.commit()
    a = sqlite3.connect(home / approvals.FILE)
    a.executescript(approvals.SCHEMA)
    a.execute("INSERT INTO requests (tool, args, summary, created_at) VALUES ('calendar_add', '{}', 'Dentist hold', ?)",
              (now.isoformat(),))
    a.commit()


def test_every_room_answers_with_the_shared_frame(tmp_path):
    for room, (agent, who, name, _) in centre.ROOMS.items():
        d = centre.payload(tmp_path, room, {})
        assert (d["room"], d["agent"], d["who"], d["name"]) == (room, agent, who, name)
        assert "chat" in d and "line" in d


def test_an_empty_home_reads_as_not_recorded(tmp_path):
    d = centre.payload(tmp_path, "manor", {})
    assert d["threads"] is None and d["waiting"] is None and d["line"] is None
    assert all(n["series"] is None for n in d["numbers"])


def test_the_manor_reads_threads_search_numbers_and_the_in_tray(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    d = centre.payload(tmp_path, "manor", {})
    today = d["threads"]["today"]
    assert [t["id"] for t in today] == ["s-2", "s-1"], "Fox's chat is not Alfred's, and newest first"
    assert d["threads"]["older"] == 1
    assert d["chat"]["thread"] == "s-2" and d["chat"]["rows"][0]["text"] == "When is the dentist again?"
    assert d["line"] == "On duty, Master Nair. 1 for your word."
    assert [w["summary"] for w in d["waiting"]] == ["Dentist hold"]
    turns = d["numbers"][0]
    assert turns["label"] == "Turns a day" and len(turns["series"]) == 7 and turns["series"][-1] == 2
    picked = centre.payload(tmp_path, "manor", {"thread": "s-1", "q": "priya"})
    assert picked["chat"]["thread"] == "s-1"
    assert {h["thread"] for h in picked["search"]["hits"]} == {"s-1"}


def test_the_route_answers_redirects_and_refuses():
    assert _get("/estate/manor").headers["Location"] == "/#centre/manor"
    assert _get("/estate/wing").status == 302
    assert _get("/api/centre/attic").status == 404
    ok = _get("/api/centre/manor?thread=s-1")
    assert ok.status == 200 and json.loads(ok.body)["room"] == "manor"


def test_the_room_links_open_the_centre_and_the_scripts_load_in_order():
    html = (STATIC / "index.html").read_text()
    for room in centre.ROOMS:
        assert f'<a href="#centre/{room}" data-room="{room}">' in html
    order = [html.index(f'/static/views/{f}"') for f in ("centre.js", "centre-manor.js")]
    assert order == sorted(order)
    js = (STATIC / "views" / "centre.js").read_text()
    assert 'location.replace("#indepth/" + room)' in js, "a room with no centre falls through to in depth"
    manor = (STATIC / "views" / "centre-manor.js").read_text()
    assert 'ctrRoom("manor"' in manor and '"/api/approvals/"' in manor
    assert "—" not in js + manor, "no em-dashes in copy"


def test_centre_manor_has_no_writes():
    src = (ROOT / "estate" / "ops" / "centre_manor.py").read_text() + (ROOT / "estate" / "ops" / "centre.py").read_text()
    for word in ("INSERT", "UPDATE ", "DELETE", "commit("):
        assert word not in src
