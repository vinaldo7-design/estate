"""DETERMINISTIC EVAL — the Search page's data (/api/search-audit).

The page lists every search_route event newest first, joined to the turn it
ran in, and its header reads Tavily's bench and month's credits from
<home>/search_state.json. Offline: a hand-written trace in a temporary home.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import UTC, date, datetime, timedelta

import pytest

from estate.ops import dashboard, ledger
from estate.tools import search
from evals.helpers import serve

NOW = datetime.now(UTC)


def _ts(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat(timespec="milliseconds")


def _route(winner, attempts, **extra):
    return {"type": "search_route", "query": extra.pop("query", "q"), "kind": extra.pop("kind", "general"),
            "time_range": None, "backend": extra.pop("backend", None), "winner": winner,
            "credits": extra.pop("credits", 0), "credits_month": None, "attempts": attempts, **extra}


ANSWERED = {"backend": "tavily", "decided_by": "kind", "params": {"topic": "news"}, "status": "answered",
            "results": 3, "credits": 1}
BENCHED = {"backend": "tavily", "decided_by": "kind", "params": {}, "status": "benched",
           "reason": "Tavily monthly limit (HTTP 432), benched until 2026-12-01"}
SEARXNG = {"backend": "searxng", "decided_by": "fallback", "params": {}, "status": "answered", "results": 2,
           "engines": [["wikipedia"]], "engines_answered": ["wikipedia"], "unresponsive": [["arxiv", "timeout"]]}


@pytest.fixture
def home(tmp_path):
    home = tmp_path / "home"
    (home / "traces").mkdir(parents=True)
    events = [
        {"type": "turn_start", "turn_id": "t_old", "user_message": "news on the launch", "ts": _ts(10)},
        {**_route("tavily", [ANSWERED], kind="news", credits=1, query="launch"), "turn_id": "t_old", "ts": _ts(10)},
        {"type": "turn_end", "turn_id": "t_old", "ts": _ts(10)},
        {"type": "turn_start", "turn_id": "t_new", "user_message": "what is entropy", "ts": _ts(1)},
        {**_route("searxng", [BENCHED, SEARXNG], kind="reference", query="entropy",
                  backend="searxng"), "turn_id": "t_new", "ts": _ts(1)},
        {**_route(None, [{**BENCHED}, {"backend": "duckduckgo", "decided_by": "fallback", "params": {},
                                       "status": "empty", "reason": "no results"}]),
         "turn_id": "t_new", "ts": _ts(1)},
        {"type": "turn_end", "turn_id": "t_new", "ts": _ts(1)},
        # the gather workflow searches outside a turn
        {**_route("tavily", [ANSWERED], credits=1, query="weekly"), "ts": _ts(0.5)},
    ]
    (home / "traces" / "2026-11-10.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    today = date.today()
    (home / "search_state.json").write_text(json.dumps({"tavily": {
        "benched_until": search.first_of_next_month(today).isoformat(), "bench_status": 432,
        "month": today.strftime("%Y-%m"), "credits": 1000}}))
    return home


def test_searches_are_listed_newest_first_and_joined_to_their_turn(home):
    out = ledger.search_audit(home)
    rows = out["searches"]
    assert [r["query"] for r in rows] == ["weekly", "q", "entropy", "launch"]
    assert [r["turn_id"] for r in rows] == [None, "t_new", "t_new", "t_old"]
    assert rows[0]["user_message"] == "" and rows[2]["user_message"] == "what is entropy"
    assert rows[2]["decided_by"] == "fallback" and rows[2]["backend"] == "searxng"
    assert rows[2]["attempts"][1]["unresponsive"] == [["arxiv", "timeout"]]


def test_the_summary_counts_backend_share_fallbacks_and_credits(home):
    s = ledger.search_audit(home)["summary"]
    assert s["searches"] == 4
    assert s["by_winner"] == {"tavily": 2, "searxng": 1, "duckduckgo": 0, "none": 1}
    assert s["share"] == {"tavily": 0.5, "searxng": 0.25, "duckduckgo": 0.0, "none": 0.25}
    assert s["fallbacks"] == 1 and s["overrides"] == 1 and s["credits_window"] == 2
    assert s["tavily"]["credits"] == 1000 and s["tavily"]["bench_status"] == 432
    assert s["tavily"]["benched_until"] == search.first_of_next_month(date.today()).isoformat()


def test_the_window_drops_older_searches(home):
    out = ledger.search_audit(home, window="7d")
    assert [r["query"] for r in out["searches"]] == ["weekly", "q", "entropy"]
    assert ledger.search_audit(home, window="nonsense")["window"] == "all"


def test_an_empty_home_has_no_searches(tmp_path):
    out = ledger.search_audit(tmp_path)
    assert out["searches"] == [] and out["summary"]["searches"] == 0
    assert out["summary"]["share"]["tavily"] == 0.0


def test_the_route_answers_over_http(home, monkeypatch):
    monkeypatch.setenv("ESTATE_HOME", str(home))
    httpd = serve(dashboard.Handler)
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}/api/search-audit?window=7d"
        with urllib.request.urlopen(url, timeout=10) as reply:
            out = json.loads(reply.read())
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert out["window"] == "7d" and len(out["searches"]) == 3
