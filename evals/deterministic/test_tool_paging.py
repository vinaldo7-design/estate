"""DETERMINISTIC EVAL: list-style tools page, and a default answer stays small (decision 0015).

list_events, search_web, list_mail and manage_memory search each take an
offset, say when there is more and the offset to ask for, and answer under
estate.tools.paging.BUDGET characters by default. A failure prints the size.
"""

import re

import pytest

from estate.tools import gmail, paging, search
from evals.helpers import ScriptedClient, make_alfred

BUDGET = 2000


class FakeGmail:
    """messages().list and messages().get over n made-up messages."""

    def __init__(self, n):
        self.msgs = [{"id": f"m{i}", "threadId": f"t{i}", "snippet": f"snippet {i} " + "s" * 200,
                      "labelIds": ["INBOX"],
                      "payload": {"headers": [{"name": "From", "value": f"Sender {i} <a{i}@example.com>"},
                                              {"name": "Subject", "value": f"Subject number {i}"},
                                              {"name": "Date", "value": "Mon, 7 Dec 2026 09:00:00 +0800"}]}}
                     for i in range(n)]

    def users(self):
        return self

    def messages(self):
        return self

    def list(self, userId, maxResults, q=None, **_):
        out = {"messages": [{"id": m["id"]} for m in self.msgs[:maxResults]]}
        if maxResults < len(self.msgs):
            out["nextPageToken"] = "next"
        self._out = out
        return self

    def get(self, userId, id, **_):
        self._out = next(m for m in self.msgs if m["id"] == id)
        return self

    def execute(self):
        return self._out


@pytest.fixture
def agent(tmp_path):
    a = make_alfred(tmp_path / "home", client=ScriptedClient([]))
    yield a
    a.close()


def _offset(text):
    m = re.search(r"offset=(\d+)", text)
    return int(m.group(1)) if m else None


def _fake_route(n_available):
    def route(query, max_results=5, home=None, kind="general", backend=None, time_range=None):
        found = [(f"Result title {i}", "word " * 80, f"https://example.com/{i}")
                 for i in range(min(max_results, n_available))]
        return "tavily", found, []
    return route


def test_list_events_default_is_small_and_pages(agent):
    for i in range(40):
        agent.tools.execute("create_event", {"title": f"Planning meeting number {i} with the design team",
                                             "start": f"2026-12-{10 + i % 18:02d}T{8 + i % 10:02d}:00",
                                             "attendees": "alex@example.com, sam@example.com"})
    first = agent.tools.execute("list_events", {})
    assert len(first) <= BUDGET, f"list_events default answer is {len(first)} characters"
    nxt = _offset(first)
    assert nxt and "more" in first
    second = agent.tools.execute("list_events", {"offset": nxt})
    assert second.count("- Planning") and first.splitlines()[1] not in second


def test_search_web_default_is_small_and_pages(agent, monkeypatch):
    monkeypatch.setattr(search, "route", _fake_route(12))
    first = agent.tools.execute("search_web", {"query": "q", "kind": "general"})
    assert len(first) <= BUDGET, f"search_web default answer is {len(first)} characters"
    assert first.count("https://example.com/") == 5, "the default still returns five results"
    nxt = _offset(first)
    assert nxt == 5
    second = agent.tools.execute("search_web", {"query": "q", "kind": "general", "offset": 5})
    assert "https://example.com/5\n" in second + "\n" and "https://example.com/0\n" not in second + "\n"


def test_search_never_asks_a_backend_past_its_ceiling(agent, monkeypatch):
    asked = []

    def route(query, max_results=5, *a, **k):
        asked.append(max_results)
        return _fake_route(40)(query, max_results)
    monkeypatch.setattr(search, "route", route)
    last = agent.tools.execute("search_web", {"query": "q", "kind": "general", "offset": 15, "max_results": 20})
    assert asked == [search.MAX_DEPTH] and "offset=" not in last
    past = agent.tools.execute("search_web", {"query": "q", "kind": "general", "offset": 20})
    assert asked == [search.MAX_DEPTH] and "Answer from what you have" in past


def test_list_events_one_offset_skips_nothing_in_either_calendar(agent, monkeypatch, tmp_path):
    from estate.tools import google_calendar

    for i in range(6):
        agent.tools.execute("create_event", {"title": f"Local {i}", "start": f"2026-12-1{i}T09:00"})
    google = [f"Google event {i} | 2026-12-1{i}T10:00 | " + "x" * 300 for i in range(6)]
    monkeypatch.setattr(google_calendar, "is_connected", lambda home: True)
    monkeypatch.setattr(google_calendar, "list_google_events", lambda home, s, e, limit: "\n".join(google[:limit]))
    seen_local, seen_google, offset = set(), set(), 0
    for _ in range(10):
        text = agent.tools.execute("list_events", {"offset": offset})
        seen_local |= set(re.findall(r"Local \d", text))
        seen_google |= set(re.findall(r"Google event \d", text))
        offset = _offset(text)
        if offset is None:
            break
    assert len(seen_local) == 6 and len(seen_google) == 6


def test_list_mail_default_is_small_and_pages(tmp_path):
    service = FakeGmail(30)
    first = gmail.list_mail(tmp_path, service=service)
    assert len(first) <= BUDGET, f"list_mail default answer is {len(first)} characters"
    nxt = _offset(first)
    assert nxt and "more" in first.lower()
    second = gmail.list_mail(tmp_path, service=service, offset=nxt)
    assert f"id: m{nxt}\n" in second and "id: m0\n" not in second


def test_memory_search_pages(agent):
    for i in range(30):
        # one subject each: decision 0020 reads same-subject facts that differ
        # only by a number as one fact that changed
        agent.tools.execute("save_note", {"subject": f"coffee-{i}", "content": f"Coffee fact {i}: likes a flat white at {i} am"})
    first = agent.tools.execute("manage_memory", {"action": "search", "query": "coffee"})
    assert len(first) <= BUDGET
    nxt = _offset(first)
    assert nxt == 8
    second = agent.tools.execute("manage_memory", {"action": "search", "query": "coffee", "offset": nxt})
    assert not set(first.splitlines()[:8]) & set(second.splitlines())


def test_page_says_how_many_more_and_the_last_page():
    text = paging.page([f"item {i}" for i in range(5)], 10, total=30)
    assert "15 more" in text and "offset=15" in text
    assert "that is the last" in paging.page(["a", "b"], 10, total=12)
    assert paging.page(["a"], 0, total=1) == "a"
