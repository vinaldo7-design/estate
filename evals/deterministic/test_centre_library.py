"""The Library's command centre (decision 0205): Donna's workbench, read from
her store. Offline and 0/1.

1. with no store every tab is not recorded, and nothing is created
2. the brief is her phone page's brief, each item with its sources, quote and Gordon's sourcing verdict
3. ?item=<id> opens one brief item
4. a refused request shows its reason and never the words
5. the shelf and the patterns are counted by code from her store
6. the bench's files: no colour literal, no em-dash, web text escaped, links with no referrer
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

from estate.ops import centre_library as cl
from estate.runtime.gordon import store as gstore
from estate.runtime.oracle import requests, store
from evals.deterministic.test_phone_donna import _night

VIEWS = Path(cl.__file__).parent / "static" / "views"
JS = (VIEWS / "centre-library.js").read_text(encoding="utf-8")
CSS = (VIEWS / "centre-library.css").read_text(encoding="utf-8")


def test_with_no_store_every_tab_is_not_recorded_and_nothing_is_created(tmp_path):
    d = cl.build(tmp_path)
    assert d["recorded"] is False and d["line"] is None
    assert all(d[k] is None for k in ("brief", "requests", "shelf", "patterns"))
    assert [t["key"] for t in d["tabs"]] == ["brief", "requests", "shelf", "patterns"]
    assert list(tmp_path.iterdir()) == []


def test_the_brief_carries_sources_quotes_and_gordons_sourcing_verdict(tmp_path):
    _night(tmp_path)
    with store.connect(tmp_path) as conn:
        conn.execute("UPDATE findings SET quote = 'We measured it.', published = '2026-12-03' WHERE place = 'brief'")
        first = conn.execute("SELECT id FROM brief_items ORDER BY id LIMIT 1").fetchone()[0]
    gstore.record(tmp_path, "citation", f"brief item {first}", "pass", item="supports", deterministic=False)
    b = cl.build(tmp_path)["brief"]
    assert b["read"] == 11 and b["kept"] == 2 and b["opened"] is None
    item = next(i for i in b["items"] if i["item"] == first)
    assert item["sources"][0] == {"url": "https://example.com/b", "type": "primary",
                                  "quote": "We measured it.", "published": "2026-12-03"}
    assert item["sourcing"]["verdict"] == "pass" and item["sourcing"]["word"] == "supports"
    other = next(i for i in b["items"] if i["item"] != first)
    assert other["sourcing"] is None


def test_an_item_is_opened_by_its_id(tmp_path):
    _night(tmp_path)
    ids = [i["item"] for i in cl.build(tmp_path)["brief"]["items"]]
    assert cl.build(tmp_path, {"item": str(ids[1])})["brief"]["opened"] == ids[1]
    assert cl.build(tmp_path, {"item": "999"})["brief"]["opened"] is None


def test_a_refused_request_shows_the_reason_and_never_the_words(tmp_path):
    a = requests.ask(tmp_path, "How do fjords form?", "fox", "", "tonight")
    b = requests.ask(tmp_path, "Some words he typed", "vinay", "", "tonight")
    with store.connect(tmp_path) as conn:
        conn.execute("UPDATE requests SET status = 'refused', reason = 'names a person' WHERE id = ?", (b["id"],))
    r = cl.build(tmp_path)["requests"]
    by_id = {q["id"]: q for q in r["list"]}
    assert by_id[b["id"]]["question"] is None and by_id[b["id"]]["reason"] == "names a person"
    assert by_id[a["id"]]["question"] == "How do fjords form?" and by_id[a["id"]]["asker"] == "Fox"
    assert "Some words he typed" not in json.dumps(cl.build(tmp_path))


def test_shelf_and_patterns_are_counted_from_her_store(tmp_path):
    _night(tmp_path)
    weeks = ["2026-11-27", "2026-12-04", "2026-12-10"]
    with store.connect(tmp_path) as conn:
        for n, day in enumerate(weeks):
            for site in ("a.org", "b.org"):
                conn.execute("INSERT INTO findings (desk, claim, source_url, source_type, key, place, topic, "
                             "created_at) VALUES ('ai', 'c', 'u', 'primary', ?, 'shelf', 'speech', ?)",
                             (f"{site}/{n}", f"{day}T01:00:00"))
        conn.execute("INSERT INTO findings (desk, claim, source_url, source_type, key, place, topic, created_at) "
                     "VALUES ('ai', 'c', 'u', 'primary', 'c.org/1', 'shelf', 'memory', '2026-12-10T01:00:00')")
        conn.execute("INSERT INTO findings (desk, claim, source_url, source_type, key, place, topic, created_at) "
                     "VALUES ('ai', 'c', 'u', 'primary', 'c.org/2', 'shelf', 'memory', '2026-12-09T01:00:00')")
    d = cl.build(tmp_path, now=datetime(2026, 12, 11, tzinfo=UTC))
    assert d["shelf"]["total"] == 9 + 8 and len(d["shelf"]["list"]) == 17
    p = d["patterns"]
    assert [(r["topic"], r["weeks"], r["sites"]) for r in p["pattern"]] == [("speech", 3, 2)]
    assert [r["topic"] for r in p["watching"]] == ["memory"]
    assert p["pattern"][0]["per_week"][-3:] == [2, 2, 2] and len(p["weeks"]) == cl.WATCH_WEEKS
    assert d["tabs"][3]["count"] == 1


def test_the_files_hold_no_colour_literal_no_em_dash_and_escape_web_text():
    for text in (JS, CSS):
        assert "—" not in text
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", CSS) and "--room-library-" in CSS
    assert 'rel="noopener noreferrer"' in JS and "/^https?:" in JS
    for field in ("i.headline", "s.quote", "f.claim", "q.question", "r.topic"):
        assert f"esc({field})" in JS
    assert all(name.startswith(("clb", "CLB")) for name in re.findall(r"^(?:function|const|let) (\w+)", JS, re.MULTILINE))
    assert "ctrRoom(\"library\"" in JS and 'set("bench", clbBench(d))' in JS and 'callCover: "chat"' in JS
