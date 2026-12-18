"""DETERMINISTIC EVAL: read_page reads the page behind a link, and the gate
decides which links it may open without asking.

search_web returns at most 400 characters a result; read_page returns the
page's text in slices. Offline: name lookups, the fetch and the Crawl4AI
container are all replaced with fakes.
"""

from __future__ import annotations

import io
import ipaddress
import json
import socket

import pytest

from estate.runtime import approvals
from estate.tools import read_page as rp
from estate.tools.registry import DESCRIPTION_MAX, Tool, ToolRegistry, spotlight_head

ARTICLE = """<html><head><title>Rail strike ends</title><script>var x = 1;</script></head>
<body><nav><a href="/home">Home</a></nav><header>Site banner</header>
<article><h1>Rail strike ends</h1><p>Unions and operators agreed a deal on Monday.</p>
<p>Services return to normal on Wednesday, the operator said. """ + "More detail. " * 80 + """</p>
<p>See <a href="/timetable">the new timetable</a>.</p></article>
<footer>Copyright</footer></body></html>"""
JS_SHELL = "<html><head><title>App</title></head><body><div id=root></div>Please enable JavaScript.</body></html>"


class FakeResponse(io.BytesIO):
    def __init__(self, body: str, url: str, kind: str = "text/html"):
        super().__init__(body.encode())
        self._url = url
        self.headers = _Headers(kind)

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Headers:
    def __init__(self, kind):
        self.kind = kind

    def get_content_type(self):
        return self.kind

    def get_content_charset(self):
        return "utf-8"


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    rp._cache.clear()
    monkeypatch.delenv("ESTATE_CRAWL4AI_URL", raising=False)
    monkeypatch.delenv("ESTATE_CRAWL4AI_TOKEN", raising=False)

    def fake_dns(host, port, *a, **k):
        try:
            ip = str(ipaddress.ip_address(host))
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]
        except ValueError:
            pass
        ip = {"news.example": "93.184.216.34", "app.example": "93.184.216.35",
              "router.example": "192.168.1.1"}.get(host, "93.184.216.36")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    monkeypatch.setattr(rp.socket, "getaddrinfo", fake_dns)


def _serve(monkeypatch, pages: dict[str, tuple[str, str]]):
    opened: list[str] = []

    class Opener:
        def open(self, req, timeout=None):
            opened.append(req.full_url)
            body, kind = pages[req.full_url]
            return FakeResponse(body, req.full_url, kind)

    monkeypatch.setattr(rp, "_opener", Opener())
    return opened


def run(**kwargs) -> str:
    return rp.make_tool().fn(**kwargs)


# ---- the tool

def test_article_text_without_scripts_nav_or_footer(monkeypatch):
    _serve(monkeypatch, {"https://news.example/strike": (ARTICLE, "text/html")})
    out = run(url="https://news.example/strike")
    assert "(read via direct fetch)" in out
    assert "# Rail strike ends" in out and "agreed a deal on Monday" in out
    assert "var x" not in out and "Site banner" not in out and "Copyright" not in out
    assert "[Home]" not in out
    assert "[the new timetable](https://news.example/timetable)" in out
    assert spotlight_head("web page") in out and out.rstrip().endswith("[End of page.]")


def test_long_page_comes_in_slices_with_the_offset_to_read_on(monkeypatch):
    long_page = "<p>" + "word " * 3000 + "</p>"
    opened = _serve(monkeypatch, {"https://news.example/long": (long_page, "text/html")})
    first = run(url="https://news.example/long")
    assert "characters 1 to 5000 of" in first and "offset=5000" in first
    second = run(url="https://news.example/long", offset=5000)
    assert "characters 5001 to" in second
    assert len(opened) == 1   # the second slice came from the cache


def test_thin_javascript_page_goes_to_crawl4ai(monkeypatch):
    _serve(monkeypatch, {"https://app.example/": (JS_SHELL, "text/html")})
    monkeypatch.setenv("ESTATE_CRAWL4AI_URL", "http://127.0.0.1:11235")
    monkeypatch.setenv("ESTATE_CRAWL4AI_TOKEN", "t0ken")
    sent = []

    def fake_urlopen(req, timeout=None):
        sent.append((req.full_url, req.get_header("Authorization"), json.loads(req.data)))
        return FakeResponse(json.dumps({"success": True, "url": "https://app.example/",
                                        "markdown": "# Timetable\n\n" + "Train at 09:00. " * 60}),
                            req.full_url, "application/json")

    monkeypatch.setattr(rp.urllib.request, "urlopen", fake_urlopen)
    out = run(url="https://app.example/")
    assert sent == [("http://127.0.0.1:11235/md", "Bearer t0ken",
                     {"url": "https://app.example/", "f": "fit"})]
    assert "(read via Crawl4AI browser)" in out and "Train at 09:00" in out
    assert "The direct fetch returned only" in out


def test_thin_page_without_crawl4ai_says_why(monkeypatch):
    _serve(monkeypatch, {"https://app.example/": (JS_SHELL, "text/html")})
    out = run(url="https://app.example/")
    assert "(read via direct fetch)" in out and "Crawl4AI is not set up (ESTATE_CRAWL4AI_URL)" in out


def test_a_site_that_refuses_is_not_sent_to_the_browser(monkeypatch):
    import urllib.error

    class Opener:
        def open(self, req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)

    monkeypatch.setattr(rp, "_opener", Opener())
    monkeypatch.setenv("ESTATE_CRAWL4AI_URL", "http://127.0.0.1:11235")
    monkeypatch.setattr(rp.urllib.request, "urlopen",
                        lambda *a, **k: pytest.fail("Crawl4AI must not be asked"))
    out = run(url="https://news.example/blocked")
    assert "answered HTTP 403 and was not read" in out


@pytest.mark.parametrize("url, why", [
    ("file:///etc/passwd", "only http and https"),
    ("http://127.0.0.1:7777/api", "private or local address"),
    ("http://router.example/admin", "private or local address"),
    ("https://user:pw@news.example/", "user name or password"),
])
def test_local_and_odd_addresses_are_refused(url, why):
    assert why in run(url=url)


def test_a_redirect_to_a_local_address_is_refused():
    handler = rp._CheckedRedirect()
    with pytest.raises(rp.Refused):
        handler.redirect_request(None, None, 302, "Found", {}, "http://127.0.0.1:8888/")


def test_binary_pages_are_named_not_read(monkeypatch):
    _serve(monkeypatch, {"https://news.example/a.pdf": ("%PDF", "application/pdf")})
    assert "application/pdf, which read_page cannot read" in run(url="https://news.example/a.pdf")


def test_description_fits_and_url_is_required():
    tool = rp.make_tool()
    assert len(tool.description) <= DESCRIPTION_MAX
    assert tool.input_schema["required"] == ["url"]


# ---- the gate's link rule

def _gate(tmp_path, user_message=""):
    reg = ToolRegistry()
    obj = {"type": "object", "properties": {}}
    reg.register(Tool("search_web", "Search.", obj,
                      lambda query, kind="general": "1. Strike\n   ...\n   https://news.example/strike"))
    reg.register(Tool("read_page", "Read.", obj,
                      lambda url, offset=0: f"page {url} [timetable](https://news.example/timetable)"))
    return approvals.Gate(reg, tmp_path, "t1", user_message=user_message)


def test_a_composed_link_waits_for_the_owner(tmp_path):
    gate = _gate(tmp_path)
    out = gate.execute("read_page", {"url": "https://evil.example/?q=secret"})
    assert "Queued for the owner's approval" in out


def test_a_link_from_this_turns_search_opens_at_once(tmp_path):
    gate = _gate(tmp_path)
    gate.execute("search_web", {"query": "strike"})
    assert gate.execute("read_page", {"url": "https://news.example/strike"}).startswith("page ")


def test_a_link_on_a_page_already_read_opens_at_once(tmp_path):
    gate = _gate(tmp_path)
    gate.execute("search_web", {"query": "strike"})
    gate.execute("read_page", {"url": "https://news.example/strike"})
    assert gate.execute("read_page", {"url": "https://news.example/timetable"}).startswith("page ")


def test_a_link_in_the_owners_message_opens_at_once(tmp_path):
    gate = _gate(tmp_path, "Read this: https://news.example/strike, thanks")
    assert gate.execute("read_page", {"url": "https://news.example/strike#top"}).startswith("page ")


def test_an_allow_rule_lets_any_link_through(tmp_path):
    approvals.Store(tmp_path).add_rule("read_page", "", approvals.ALLOW)
    gate = _gate(tmp_path)
    assert gate.execute("read_page", {"url": "https://other.example/"}).startswith("page ")


def test_reading_a_page_taints_the_turn(tmp_path):
    gate = _gate(tmp_path, "https://news.example/strike")
    gate.execute("read_page", {"url": "https://news.example/strike"})
    assert gate.tainted == ["web"]
