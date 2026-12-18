"""News results come newest first, each dated (Mr Nair's "latest on Arsenal" got
last week's preview first, 2026-12-10)."""
from __future__ import annotations

import io
import json

from estate.tools import search


def test_tavily_news_is_sorted_newest_first_and_dated(monkeypatch):
    rows = [{"title": "Preview: Arsenal v Real", "content": "before", "url": "https://a",
             "published_date": "Mon, 08 Dec 2026 10:00:00 GMT"},
            {"title": "Arsenal 2-4 Real Madrid", "content": "after", "url": "https://b",
             "published_date": "Wed, 10 Dec 2026 22:00:00 GMT"},
            {"title": "Club page", "content": "undated", "url": "https://c"}]
    monkeypatch.setattr(search, "_tavily_key", lambda: "k")
    monkeypatch.setattr(search.urllib.request, "urlopen",
                        lambda req, timeout=0: io.BytesIO(json.dumps({"results": rows}).encode()))
    results, _ = search._tavily("arsenal", 3, {"topic": "news"})
    assert [r[0] for r in results] == ["[2026-12-10] Arsenal 2-4 Real Madrid",
                                       "[2026-12-08] Preview: Arsenal v Real", "Club page"]


def test_an_unreadable_date_is_left_off():
    assert search._published({"published_date": "soon"}) == ""
    assert search._published({"published_date": "2026-12-09T08:00:00Z"}) == "2026-12-09"


def test_the_tool_tells_the_model_to_lead_with_the_newest():
    assert "newest first" in search.make_tool().description
