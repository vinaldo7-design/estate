"""DETERMINISTIC EVAL — search_web's fallback chain and its route record.

search_web tries Tavily, then SearXNG, then DuckDuckGo, skipping any backend
that is not configured and handing over when one errors or comes back empty.
Every attempt lands in one `search_route` event, so the dashboard can say why a
search went where it went from code, never from the model.

Offline: backends are replaced with fakes, and SearXNG's parser is fed a fixed
JSON page through a fake urlopen.
"""

from __future__ import annotations

import io
import json
import urllib.error
from datetime import date

import pytest

from estate import integrations
from estate.tools import search
from estate.tools.registry import spotlight


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in ("ESTATE_SEARXNG_URL", "TAVILY_API_KEY", "ESTATE_SEARCH_API_KEY", "ESTATE_SEARCH_ORDER"):
        monkeypatch.delenv(name, raising=False)


def _fakes(monkeypatch, **behaviour):
    def make(name, outcome):
        def fn(query, max_results, params=None):
            if isinstance(outcome, Exception):
                raise outcome
            return outcome, {}
        return fn
    monkeypatch.setattr(search, "BACKENDS", {n: make(n, behaviour.get(n, [])) for n in search.LABELS})


def _run(**kwargs):
    events = []
    out = search.make_tool().fn(kwargs.pop("query", "q"), _notify=lambda k, e: events.append((k, e)))
    return out, events


HIT = [("Title", "snippet", "https://example.com")]


def test_default_order_is_tavily_searxng_duckduckgo():
    assert search.search_order() == ["tavily", "searxng", "duckduckgo"]


def test_unconfigured_backends_are_skipped_and_say_so(monkeypatch):
    _fakes(monkeypatch, duckduckgo=HIT)
    out, events = _run()
    assert "(via DuckDuckGo)" in out
    (kind, ev), = events
    assert kind == "search_route" and ev["winner"] == "duckduckgo"
    assert [(a["backend"], a["status"]) for a in ev["attempts"]] == [
        ("tavily", "skipped"), ("searxng", "skipped"), ("duckduckgo", "answered")]


def test_an_error_hands_over_to_the_next_backend(monkeypatch):
    monkeypatch.setenv("ESTATE_SEARXNG_URL", "http://localhost:8888")
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    _fakes(monkeypatch, tavily=TimeoutError("timed out"), searxng=HIT)
    out, (( _, ev),) = _run()
    assert "(via SearXNG)" in out
    first, second = ev["attempts"][:2]
    assert first["status"] == "error" and "TimeoutError" in first["reason"]
    assert second["status"] == "answered" and second["results"] == 1
    assert len(ev["attempts"]) == 2  # DuckDuckGo never tried once SearXNG answered


def test_empty_results_hand_over_too(monkeypatch):
    monkeypatch.setenv("ESTATE_SEARXNG_URL", "http://localhost:8888")
    _fakes(monkeypatch, searxng=[], duckduckgo=HIT)
    _, ((_, ev),) = _run()
    assert ev["attempts"][1]["status"] == "empty"
    assert ev["winner"] == "duckduckgo"


def test_every_backend_failing_names_each_reason(monkeypatch):
    monkeypatch.setenv("ESTATE_SEARXNG_URL", "http://localhost:8888")
    _fakes(monkeypatch, searxng=OSError("refused"), duckduckgo=[])
    out, ((_, ev),) = _run()
    assert ev["winner"] is None
    assert out.startswith("Web search failed on every backend")
    assert "SearXNG: OSError: refused" in out and "DuckDuckGo: no results" in out


def test_order_can_be_changed(monkeypatch):
    monkeypatch.setenv("ESTATE_SEARCH_ORDER", "duckduckgo, tavily, nonsense")
    assert search.search_order() == ["duckduckgo", "tavily"]


def test_searxng_results_are_normalised_and_engines_recorded(monkeypatch):
    monkeypatch.setenv("ESTATE_SEARXNG_URL", "http://localhost:8888/")
    page = {
        "results": [
            {"url": "https://a.example", "title": "A &amp; B", "content": "<b>bold</b> " + "x" * 600,
             "engines": ["google", "bing"], "score": 2.0},
            {"url": "https://a.example", "title": "dup", "content": "dup", "engines": ["duckduckgo"]},
            {"url": "https://c.example", "title": "C", "content": "c", "engine": "brave"},
        ],
        "unresponsive_engines": [["google news", "CAPTCHA"], ["wikidata", "timeout"]],
    }
    seen = {}

    def fake_urlopen(req, timeout):
        seen["url"] = req.full_url
        return io.BytesIO(json.dumps(page).encode())

    monkeypatch.setattr(search.urllib.request, "urlopen", fake_urlopen)
    results, detail = search._searxng("a b", 5)
    assert seen["url"] == "http://localhost:8888/search?q=a+b&format=json"
    assert [r[2] for r in results] == ["https://a.example", "https://c.example"]  # duplicate dropped
    assert results[0][0] == "A & B" and not results[0][1].startswith("<")
    assert len(results[0][1]) <= search.SNIPPET_CHARS
    assert detail["engines"] == [["google", "bing"], ["brave"]]
    assert detail["engines_answered"] == ["google", "bing", "brave"]
    assert detail["unresponsive"] == [["google news", "CAPTCHA"], ["wikidata", "timeout"]]


def test_the_tool_asks_for_the_observer():
    assert search.make_tool().wants_notify is True


# ---- Tavily's monthly limit and credit count (<home>/search_state.json)


def _http_error(code):
    return urllib.error.HTTPError("https://api.tavily.com/search", code, "limit", {}, None)


def _on(monkeypatch, day):
    monkeypatch.setattr(search, "_today", lambda: day)


def _tavily_counted(monkeypatch, outcome):
    """Fakes every backend; Tavily's fake counts its calls."""
    calls = []
    _fakes(monkeypatch, searxng=HIT, duckduckgo=HIT)

    def tavily(query, max_results, params=None):
        calls.append(query)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
    search.BACKENDS["tavily"] = tavily
    return calls


def _run_home(home, **kwargs):
    events = []
    out = search.make_tool(home).fn(kwargs.pop("query", "q"), _notify=lambda k, e: events.append(e))
    return out, events[-1]


@pytest.mark.parametrize("code", [432, 433])
def test_a_tavily_limit_benches_it_until_the_first_of_next_month(monkeypatch, tmp_path, code):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    monkeypatch.setenv("ESTATE_SEARXNG_URL", "http://localhost:8888")
    _on(monkeypatch, date(2026, 11, 10))
    calls = _tavily_counted(monkeypatch, _http_error(code))
    out, ev = _run_home(tmp_path)
    assert "(via SearXNG)" in out
    assert ev["attempts"][0]["status"] == "error"
    assert ev["attempts"][0]["reason"] == f"Tavily monthly limit (HTTP {code}), benched until 2026-12-01"
    state = json.loads((tmp_path / "search_state.json").read_text())
    assert state["tavily"]["benched_until"] == "2026-12-01" and state["tavily"]["bench_status"] == code
    # the next search does not spend a request on Tavily
    _, ev = _run_home(tmp_path)
    assert len(calls) == 1
    assert ev["attempts"][0] == {"backend": "tavily", "decided_by": "kind", "params": {},
                                 "status": "benched",
                                 "reason": f"Tavily monthly limit (HTTP {code}), benched until 2026-12-01"}


def test_the_bench_holds_to_the_last_day_and_lifts_on_the_first(monkeypatch, tmp_path):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    _on(monkeypatch, date(2026, 11, 3))
    calls = _tavily_counted(monkeypatch, _http_error(432))
    _run_home(tmp_path)
    search.BACKENDS["tavily"] = lambda q, n, p=None: (calls.append(q), (HIT, {"credits": 1}))[1]
    _on(monkeypatch, date(2026, 11, 30))
    _, ev = _run_home(tmp_path)
    assert ev["attempts"][0]["status"] == "benched" and len(calls) == 1
    _on(monkeypatch, date(2026, 12, 1))
    out, ev = _run_home(tmp_path)
    assert "(via Tavily)" in out and len(calls) == 2
    assert search.read_state(tmp_path, date(2026, 12, 1))["tavily"]["benched_until"] is None


def test_a_december_bench_lifts_on_the_first_of_january(monkeypatch, tmp_path):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    _on(monkeypatch, date(2026, 12, 15))
    _tavily_counted(monkeypatch, _http_error(433))
    _run_home(tmp_path)
    assert search.read_state(tmp_path, date(2026, 12, 31))["tavily"]["benched_until"] == "2027-01-01"
    assert search.read_state(tmp_path, date(2027, 1, 1))["tavily"]["benched_until"] is None


def test_a_rate_limit_falls_through_without_benching(monkeypatch, tmp_path):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    _on(monkeypatch, date(2026, 11, 10))
    calls = _tavily_counted(monkeypatch, _http_error(429))
    out, ev = _run_home(tmp_path)
    assert "(via DuckDuckGo)" in out
    assert ev["attempts"][0]["status"] == "error" and "HTTPError" in ev["attempts"][0]["reason"]
    assert search.read_state(tmp_path)["tavily"]["benched_until"] is None
    _run_home(tmp_path)
    assert len(calls) == 2  # tried again on the next search


def test_credits_add_up_and_a_new_month_starts_from_zero(monkeypatch, tmp_path):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    _on(monkeypatch, date(2026, 11, 10))
    _tavily_counted(monkeypatch, (HIT, {"credits": 2}))
    _run_home(tmp_path)
    _run_home(tmp_path)
    assert search.read_state(tmp_path)["tavily"] == {
        "benched_until": None, "bench_status": None, "month": "2026-11", "credits": 4}
    _on(monkeypatch, date(2026, 12, 1))
    assert search.read_state(tmp_path)["tavily"]["credits"] == 0
    _run_home(tmp_path)
    assert search.read_state(tmp_path)["tavily"]["credits"] == 2


def test_an_error_spends_no_counted_credit(monkeypatch, tmp_path):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    _tavily_counted(monkeypatch, TimeoutError("slow"))
    _, ev = _run_home(tmp_path)
    assert "credits" not in ev["attempts"][0]
    assert search.read_state(tmp_path)["tavily"]["credits"] == 0


def test_tavily_is_asked_for_usage_and_its_count_is_read(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    sent = {}

    def fake_urlopen(req, timeout):
        sent["body"] = json.loads(req.data)
        return io.BytesIO(json.dumps({"results": [{"title": "T", "content": "c", "url": "u"}],
                                      "usage": {"credits": 2}}).encode())

    monkeypatch.setattr(search.urllib.request, "urlopen", fake_urlopen)
    _, detail = search._tavily("q", 5)
    assert sent["body"]["include_usage"] is True
    assert detail["credits"] == 2


def test_an_answer_without_usage_counts_one_credit(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    monkeypatch.setattr(search.urllib.request, "urlopen",
                        lambda req, timeout: io.BytesIO(b'{"results": []}'))
    assert search._tavily("q", 5)[1]["credits"] == 1


def test_a_corrupt_state_file_reads_as_empty(tmp_path):
    (tmp_path / "search_state.json").write_text("{not json")
    assert search.read_state(tmp_path, date(2026, 11, 10))["tavily"] == {
        "benched_until": None, "bench_status": None, "month": "2026-11", "credits": 0}


def test_without_a_home_nothing_is_written(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    _tavily_counted(monkeypatch, _http_error(432))
    search.make_tool().fn("q", _notify=lambda k, e: None)
    assert list(tmp_path.iterdir()) == []


# ---- the schema the model sees

def test_the_schema_requires_kind_and_offers_three_enums():
    schema = search.make_tool().input_schema
    props = schema["properties"]
    assert schema["required"] == ["query", "kind"]
    assert props["kind"]["enum"] == ["news", "reference", "general"]
    assert props["time_range"]["enum"] == ["day", "week", "month", "year"]
    assert props["backend"]["enum"] == ["searxng", "tavily", "duckduckgo"]
    assert "Set backend ONLY when the user names one" in search.make_tool().description


def test_values_outside_the_enums_do_not_break_a_search(monkeypatch):
    _fakes(monkeypatch, duckduckgo=HIT)
    out = search.make_tool().fn("q", kind="gossip", time_range="decade", backend="bing",
                                _notify=lambda k, e: None)
    assert "(via DuckDuckGo)" in out


# ---- the routing table

REF = "wikipedia,wikidata,arxiv,semantic scholar,pubmed,crossref"


def test_each_kind_has_its_own_route():
    assert search.plan_route("news") == [
        ("tavily", {"topic": "news"}, "kind"),
        ("searxng", {"categories": "news"}, "fallback"),
        ("duckduckgo", {}, "fallback")]
    assert search.plan_route("reference") == [
        ("searxng", {"engines": REF}, "kind"),
        ("tavily", {"topic": "general"}, "fallback"),
        ("duckduckgo", {}, "fallback")]
    assert search.plan_route("general") == [
        ("tavily", {}, "kind"), ("searxng", {}, "fallback"), ("duckduckgo", {}, "fallback")]


def test_search_order_changes_the_general_route_only(monkeypatch):
    monkeypatch.setenv("ESTATE_SEARCH_ORDER", "searxng")
    assert [n for n, _, _ in search.plan_route("general")] == ["searxng", "duckduckgo"]
    assert [n for n, _, _ in search.plan_route("news")] == ["tavily", "searxng", "duckduckgo"]


def test_time_range_becomes_each_backends_own_parameter():
    assert search.plan_route("news", time_range="week") == [
        ("tavily", {"topic": "news", "time_range": "week"}, "kind"),
        ("searxng", {"categories": "news", "time_range": "week"}, "fallback"),
        ("duckduckgo", {"df": "w"}, "fallback")]
    assert search.plan_route("general", time_range="day")[2] == ("duckduckgo", {"df": "d"}, "fallback")


def test_an_override_goes_first_with_its_kinds_parameters():
    assert search.plan_route("news", backend="searxng", time_range="month") == [
        ("searxng", {"categories": "news", "time_range": "month"}, "override"),
        ("tavily", {"topic": "news", "time_range": "month"}, "fallback"),
        ("duckduckgo", {"df": "m"}, "fallback")]
    assert search.plan_route("general", backend="duckduckgo")[0] == ("duckduckgo", {}, "override")


def _capture(monkeypatch, pages):
    """A fake urlopen that records every request and answers from pages,
    keyed by host. A host with no page raises, as a dead server would."""
    sent = []

    def fake_urlopen(req, timeout):
        sent.append(req)
        for host, page in pages.items():
            if host in req.full_url:
                if isinstance(page, Exception):
                    raise page
                return io.BytesIO(page if isinstance(page, bytes) else json.dumps(page).encode())
        raise OSError("no such host in the test")

    monkeypatch.setattr(search.urllib.request, "urlopen", fake_urlopen)
    return sent


DDG_PAGE = (b'<a class="result__a" href="https://d.example">D</a>'
            b'<a class="result__snippet" href="x">dd</a>')


def test_the_requests_each_backend_sends(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    monkeypatch.setenv("ESTATE_SEARXNG_URL", "http://localhost:8888")
    sent = _capture(monkeypatch, {"tavily": {"results": []}, "localhost": {"results": []},
                                  "duckduckgo": DDG_PAGE})
    out = search.make_tool().fn("mars rover", kind="news", time_range="week", _notify=lambda k, e: None)
    tavily, searxng, ddg = sent
    body = json.loads(tavily.data)
    assert (body["topic"], body["time_range"], body["query"]) == ("news", "week", "mars rover")
    assert searxng.full_url == ("http://localhost:8888/search?q=mars+rover&format=json"
                                "&categories=news&time_range=week")
    assert ddg.full_url == "https://html.duckduckgo.com/html/?q=mars+rover&df=w"
    assert out == spotlight("web search",
                            "Web results for 'mars rover' (via DuckDuckGo):\n1. D\n   dd\n   https://d.example")


def test_a_reference_search_asks_searxng_for_the_reference_engines(monkeypatch):
    monkeypatch.setenv("ESTATE_SEARXNG_URL", "http://localhost:8888")
    sent = _capture(monkeypatch, {"localhost": {"results": [{"url": "https://w.example", "title": "W",
                                                              "content": "w", "engines": ["wikipedia"]}]}})
    out = search.make_tool().fn("entropy", kind="reference", _notify=lambda k, e: None)
    assert "(via SearXNG)" in out and len(sent) == 1
    assert "engines=wikipedia%2Cwikidata%2Carxiv%2Csemantic+scholar%2Cpubmed%2Ccrossref" in sent[0].full_url


def test_a_reference_search_falls_back_to_tavily_general(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    monkeypatch.setenv("ESTATE_SEARXNG_URL", "http://localhost:8888")
    sent = _capture(monkeypatch, {"localhost": OSError("refused"),
                                  "tavily": {"results": [{"title": "T", "content": "t", "url": "https://t.example"}]}})
    out = search.make_tool().fn("entropy", kind="reference", _notify=lambda k, e: None)
    assert "(via Tavily)" in out
    assert json.loads(sent[1].data)["topic"] == "general"


def test_a_news_search_falls_back_to_searxng_news(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    monkeypatch.setenv("ESTATE_SEARXNG_URL", "http://localhost:8888")
    sent = _capture(monkeypatch, {"tavily": TimeoutError("slow"),
                                  "localhost": {"results": [{"url": "https://n.example", "title": "N",
                                                             "content": "n", "engines": ["bing news"]}]}})
    out = search.make_tool().fn("election", kind="news", _notify=lambda k, e: None)
    assert "(via SearXNG)" in out and "categories=news" in sent[1].full_url


def test_a_failing_override_falls_back_to_the_kinds_route(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    monkeypatch.setenv("ESTATE_SEARXNG_URL", "http://localhost:8888")
    sent = _capture(monkeypatch, {"localhost": OSError("refused"),
                                  "tavily": {"results": [{"title": "T", "content": "t", "url": "https://t.example"}]}})
    out = search.make_tool().fn("q", kind="general", backend="searxng", _notify=lambda k, e: None)
    assert "(via Tavily)" in out
    assert ["localhost" in sent[0].full_url, "tavily" in sent[1].full_url] == [True, True]


def test_snippets_stay_at_most_400_characters_on_every_backend(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    _capture(monkeypatch, {"tavily": {"results": [{"title": "T", "content": "x" * 900, "url": "u"}]}})
    out = search.make_tool().fn("q", kind="news", _notify=lambda k, e: None)
    snippet = out.splitlines()[3].strip()      # after the spotlight line (decision 0018)
    assert len(snippet) == search.SNIPPET_CHARS


# ---- the search_route event

def test_the_event_records_kind_route_reasons_credits_and_engines(monkeypatch, tmp_path):
    """One news search: Tavily is benched, SearXNG answers from two engines
    while one failed. The whole event is compared, so a field added or lost
    shows here."""
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    monkeypatch.setenv("ESTATE_SEARXNG_URL", "http://localhost:8888")
    _on(monkeypatch, date(2026, 11, 10))
    (tmp_path / "search_state.json").write_text(json.dumps({"tavily": {
        "benched_until": "2026-12-01", "bench_status": 432, "month": "2026-11", "credits": 1000}}))
    _capture(monkeypatch, {"localhost": {
        "results": [{"url": "https://a.example", "title": "A", "content": "a", "engines": ["bing news"]},
                    {"url": "https://b.example", "title": "B", "content": "b",
                     "engines": ["bing news", "yahoo news"]}],
        "unresponsive_engines": [["google news", "CAPTCHA"]]}})
    monkeypatch.setattr(search.time, "perf_counter", lambda: 0.0)
    events = []
    search.make_tool(tmp_path).fn("launch", kind="news", time_range="day",
                                  _notify=lambda k, e: events.append((k, e)))
    assert events == [("search_route", {
        "query": "launch", "kind": "news", "time_range": "day", "backend": None,
        "winner": "searxng", "credits": 0, "credits_month": 1000,
        "attempts": [
            {"backend": "tavily", "decided_by": "kind", "params": {"topic": "news", "time_range": "day"},
             "status": "benched", "reason": "Tavily monthly limit (HTTP 432), benched until 2026-12-01"},
            {"backend": "searxng", "decided_by": "fallback",
             "params": {"categories": "news", "time_range": "day"},
             "status": "answered", "ms": 0, "results": 2,
             "engines": [["bing news"], ["bing news", "yahoo news"]],
             "engines_answered": ["bing news", "yahoo news"],
             "unresponsive": [["google news", "CAPTCHA"]]},
        ]})]


def test_the_event_names_an_override_and_its_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    monkeypatch.setenv("ESTATE_SEARXNG_URL", "http://localhost:8888")
    _fakes(monkeypatch, searxng=OSError("down"))
    search.BACKENDS["tavily"] = lambda q, n, p=None: (HIT, {"credits": 1})
    events = []
    search.make_tool(tmp_path).fn("q", kind="general", backend="searxng",
                                  _notify=lambda k, e: events.append(e))
    ev, = events
    assert ev["backend"] == "searxng" and ev["winner"] == "tavily"
    assert [(a["backend"], a["decided_by"], a["status"]) for a in ev["attempts"]] == [
        ("searxng", "override", "error"), ("tavily", "fallback", "answered")]
    assert ev["credits"] == 1 and ev["credits_month"] == 1


# ---- the SearXNG connection test reads /config

REF_NAMES = REF.split(",")


def _instance(monkeypatch, enabled, search_status=200):
    asked = []

    def fake_urlopen(req, timeout):
        asked.append(req.full_url)
        if req.full_url.endswith("/config"):
            return io.BytesIO(json.dumps({"engines": [{"name": n, "enabled": n in enabled, "categories": []}
                                                      for n in REF_NAMES + ["google"]]}).encode())
        if search_status != 200:
            raise urllib.error.HTTPError(req.full_url, search_status, "Forbidden", {}, None)
        return io.BytesIO(b'{"results": []}')

    monkeypatch.setattr(integrations.urllib.request, "urlopen", fake_urlopen)
    return asked


def test_the_probe_passes_when_every_reference_engine_is_on(monkeypatch):
    asked = _instance(monkeypatch, set(REF_NAMES))
    integrations._searxng_probe({"ESTATE_SEARXNG_URL": "http://127.0.0.1:8888/"})
    assert asked == ["http://127.0.0.1:8888/config",
                     "http://127.0.0.1:8888/search?q=health+check&format=json"]


def test_the_probe_names_the_reference_engines_that_are_off(monkeypatch):
    _instance(monkeypatch, set(REF_NAMES) - {"crossref", "pubmed"})
    with pytest.raises(ValueError, match="disabled or missing: pubmed, crossref"):
        integrations._searxng_probe({"ESTATE_SEARXNG_URL": "http://127.0.0.1:8888"})


def test_the_probe_explains_a_403_on_json(monkeypatch):
    _instance(monkeypatch, set(REF_NAMES), search_status=403)
    with pytest.raises(ValueError, match="Add json under search.formats"):
        integrations._searxng_probe({"ESTATE_SEARXNG_URL": "http://127.0.0.1:8888"})
