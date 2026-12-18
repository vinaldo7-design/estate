"""search_web — the second real tool, and a great LOOP demo.

"Find the World Cup games left and put them on my calendar" makes the agent
loop across tools: search_web (read the web) → reason over the results →
create_event once per match. Watch the LOOP box cycle on the dashboard.

Zero new dependencies — just stdlib urllib. Three backends, tried in order
until one answers (a fallback chain):

  tavily      if TAVILY_API_KEY (or ESTATE_SEARCH_API_KEY) is set. An
              agent-friendly API (free tier: 1,000 credits a month). Each
              answer reports the credits it cost (include_usage), and the
              month's total is kept in <home>/search_state.json. When Tavily
              answers HTTP 432 or 433 (a plan or pay-as-you-go limit), it is
              benched until the 1st of next month, so no later search spends
              a request on a refusal.
  searxng     your own SearXNG instance, if ESTATE_SEARXNG_URL is set. Free,
              no account, and it says which upstream engines answered and
              which refused, so the route is visible end to end.
  duckduckgo  always available, no key. Its HTML endpoint blocks automated
              requests often, so it is the last resort.

The model says what kind of search it wants, and ROUTES below picks the
backends for that kind:

  news        Tavily with topic=news, then SearXNG with categories=news
  reference   SearXNG on wikipedia, wikidata, arxiv, semantic scholar,
              pubmed and crossref, then Tavily with topic=general
  general     ESTATE_SEARCH_ORDER (comma-separated names), or the default
              order tavily, searxng, duckduckgo

DuckDuckGo ends every route as the last resort. A `backend` the user named
goes first, with the kind's own parameters for it, and the kind's route
follows it. `time_range` becomes each backend's own parameter (TIME_PARAM).
A backend that is not configured is skipped; one that errors or returns
nothing hands over to the next.

Each search emits one `search_route` event (route_event below): the query,
kind, time_range, the backend the user named, the winner, the Tavily credits
this search cost and the month's total, and one record per attempt with its
backend, decided_by (kind, override or fallback), the parameters sent,
status, reason, ms and results. A SearXNG attempt adds the engines behind
each result, the engines that answered and the engines that failed. The
Search page on the dashboard is drawn from these events. The reasons come
from this code, never from the model.

The tool returns the same plain text the model always read — title, a
snippet of at most 400 characters, URL — whichever backend answered. It
never passes full pages: a full page is more untrusted text in the prompt
and more tokens on every later call of the turn.
"""

from __future__ import annotations

import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

from estate.tools import paging
from estate.tools.registry import Tool, spotlight

_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
SNIPPET_CHARS = 400
MIN_SNIPPET = 120   # the shortest a snippet is cut to, to fit the paging budget
MAX_DEPTH = 20      # results a backend is asked for at most, offset included (Tavily's ceiling)
DEFAULT_ORDER = ("tavily", "searxng", "duckduckgo")
LABELS = {"searxng": "SearXNG", "tavily": "Tavily", "duckduckgo": "DuckDuckGo"}

KINDS = ("news", "reference", "general")
TIME_RANGES = ("day", "week", "month", "year")

Result = tuple[str, str, str]  # (title, snippet, url)

STATE_FILE = "search_state.json"
# Tavily's answers when a plan's monthly credits (432) or the pay-as-you-go
# limit (433) are used up. A 429 is a rate limit and is retried next search.
TAVILY_BENCH_CODES = (432, 433)


def _today() -> date:
    return date.today()  # tests replace this to move the clock


def first_of_next_month(day: date) -> date:
    return date(day.year + 1, 1, 1) if day.month == 12 else date(day.year, day.month + 1, 1)


def _state_path(home: Path | None) -> Path | None:
    return Path(home) / STATE_FILE if home else None


def read_state(home: Path | None, today: date | None = None) -> dict:
    """Tavily's bench and this month's credit count. A missing or unreadable
    file reads as empty. A bench whose date has come is cleared here, and a
    count from an earlier month reads as zero."""
    today = today or _today()
    path = _state_path(home)
    try:
        raw = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}
    except (OSError, ValueError):
        raw = {}
    tav = raw.get("tavily") if isinstance(raw, dict) and isinstance(raw.get("tavily"), dict) else {}
    month = today.strftime("%Y-%m")
    until = tav.get("benched_until")
    try:
        benched = bool(until) and date.fromisoformat(until) > today
    except (TypeError, ValueError):
        benched = False
    credits = tav.get("credits") if tav.get("month") == month else 0
    return {"tavily": {
        "benched_until": until if benched else None,
        "bench_status": tav.get("bench_status") if benched else None,
        "month": month,
        "credits": credits if isinstance(credits, int) and credits >= 0 else 0,
    }}


def _write_state(home: Path | None, state: dict) -> None:
    path = _state_path(home)
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass  # a read-only home loses the count, never the search


def _bench_tavily(home: Path | None, status: int, today: date) -> str:
    state = read_state(home, today)
    until = first_of_next_month(today).isoformat()
    state["tavily"].update(benched_until=until, bench_status=status)
    _write_state(home, state)
    return until


def _count_tavily(home: Path | None, credits: int, today: date) -> int:
    """Adds this search's Tavily credits to the month and returns the total."""
    state = read_state(home, today)
    state["tavily"]["credits"] += credits
    if credits:
        _write_state(home, state)
    return state["tavily"]["credits"]


def _cut(text: str, n: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else text[:n - 3].rstrip() + "..."


def _strip(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def _tavily_key() -> str:
    return os.getenv("TAVILY_API_KEY") or os.getenv("ESTATE_SEARCH_API_KEY") or ""


def _searxng_url() -> str:
    return os.getenv("ESTATE_SEARXNG_URL", "").strip()


def search_order() -> list[str]:
    raw = os.getenv("ESTATE_SEARCH_ORDER", "")
    names = [n.strip().lower() for n in raw.split(",") if n.strip()] if raw else list(DEFAULT_ORDER)
    return [n for n in names if n in LABELS] or list(DEFAULT_ORDER)


# ---- routing: which backends a kind of search tries, and with what

REFERENCE_ENGINES = "wikipedia,wikidata,arxiv,semantic scholar,pubmed,crossref"
ROUTES: dict[str, tuple[tuple[str, dict], ...]] = {
    "news": (("tavily", {"topic": "news"}), ("searxng", {"categories": "news"}),
             ("duckduckgo", {})),
    "reference": (("searxng", {"engines": REFERENCE_ENGINES}), ("tavily", {"topic": "general"}),
                  ("duckduckgo", {})),
    # "general" has no row: it follows search_order()
}
# time_range as each backend spells it: (parameter, value for day, week, month, year)
TIME_PARAM = {
    "tavily": ("time_range", {"day": "day", "week": "week", "month": "month", "year": "year"}),
    "searxng": ("time_range", {"day": "day", "week": "week", "month": "month", "year": "year"}),
    "duckduckgo": ("df", {"day": "d", "week": "w", "month": "m", "year": "y"}),
}


def plan_route(kind: str, backend: str | None = None,
               time_range: str | None = None) -> list[tuple[str, dict, str]]:
    """The backends to try, in order, as (name, parameters, decided_by).
    decided_by is "kind" or "override" for the first and "fallback" after."""
    steps = list(ROUTES.get(kind) or [(n, {}) for n in search_order()])
    if "duckduckgo" not in [n for n, _ in steps]:
        steps.append(("duckduckgo", {}))
    if backend in LABELS:
        own = next((dict(p) for n, p in steps if n == backend), {})
        steps = [(backend, own)] + [(n, p) for n, p in steps if n != backend]
    planned = []
    for i, (name, params) in enumerate(steps):
        params = dict(params)
        if time_range in TIME_RANGES:
            key, values = TIME_PARAM[name]
            params[key] = values[time_range]
        planned.append((name, params, ("override" if backend in LABELS else "kind") if i == 0
                        else "fallback"))
    return planned


def _configured(name: str) -> bool:
    if name == "searxng":
        return bool(_searxng_url())
    if name == "tavily":
        return bool(_tavily_key())
    return True


# ---- backends: each returns (results, detail for the route event)

def _published(row: dict) -> str:
    """A result's publish date as YYYY-MM-DD, or "" when it has none or it
    cannot be read. Tavily's news results give an RFC 2822 date."""
    from email.utils import parsedate_to_datetime  # noqa: PLC0415

    raw = str(row.get("published_date") or "").strip()
    if not raw:
        return ""
    try:
        return parsedate_to_datetime(raw).date().isoformat()
    except (TypeError, ValueError):
        return raw[:10] if re.match(r"\d{4}-\d\d-\d\d", raw) else ""


def _dated(title: str, day: str) -> str:
    return f"[{day}] {title}" if day else title


def _tavily(query: str, max_results: int, params: dict | None = None) -> tuple[list[Result], dict]:
    body = json.dumps({"api_key": _tavily_key(), "query": query, "max_results": max_results,
                       "include_answer": False, "include_usage": True, **(params or {})}).encode()
    req = urllib.request.Request("https://api.tavily.com/search", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read())
    rows = data.get("results", [])
    # News comes with a publish date. Newest first, each title dated, so the
    # latest result is read first and an old one is seen to be old (Mr Nair's
    # "latest on Arsenal" got last week's preview first, 2026-12-10).
    rows = sorted(rows, key=lambda r: _published(r) or "", reverse=True)
    results = [(_dated(r.get("title", ""), _published(r)), (r.get("content", "") or "")[:SNIPPET_CHARS],
                r.get("url", "")) for r in rows]
    # Tavily reports what the request cost. A basic search costs 1 credit, so
    # an answer without a usage field is counted as 1.
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    credits = usage.get("credits")
    return results, {"credits": credits if isinstance(credits, int) and credits >= 0 else 1}


def _searxng(query: str, max_results: int, params: dict | None = None) -> tuple[list[Result], dict]:
    """SearXNG's JSON: results carry `engines` (every engine that returned the
    result) and a `score`, already sorted best first; `unresponsive_engines`
    lists [name, reason] for each engine that failed this query. Duplicates
    by URL are dropped, HTML is stripped, snippets are cut to the same length
    as Tavily's, so the model reads one format whichever backend answered."""
    base = _searxng_url().rstrip("/")
    url = f"{base}/search?" + urllib.parse.urlencode({"q": query, "format": "json", **(params or {})})
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read())
    results: list[Result] = []
    engines: list[list[str]] = []
    seen: set[str] = set()
    for r in data.get("results", []):
        link = (r.get("url") or "").strip()
        if not link or link in seen:
            continue
        seen.add(link)
        results.append((_strip(r.get("title", "")), _strip(r.get("content", ""))[:SNIPPET_CHARS], link))
        engines.append(list(r.get("engines") or ([r["engine"]] if r.get("engine") else [])))
        if len(results) >= max_results:
            break
    unresponsive = [[str(e[0]), str(e[1]) if len(e) > 1 else ""]
                    for e in data.get("unresponsive_engines", []) if e]
    answered = list(dict.fromkeys(e for names in engines for e in names))
    return results, {"engines": engines, "engines_answered": answered, "unresponsive": unresponsive}


def _duckduckgo(query: str, max_results: int, params: dict | None = None) -> tuple[list[Result], dict]:
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query, **(params or {})})
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        page = resp.read().decode("utf-8", "ignore")
    links = re.findall(r'result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page, re.DOTALL)
    snips = re.findall(r'result__snippet"[^>]*>(.*?)</a>', page, re.DOTALL)
    out = []
    for i, (href, title) in enumerate(links[:max_results]):
        target = href
        m = re.search(r"uddg=([^&]+)", href)  # DDG wraps results in a redirect
        if m:
            target = urllib.parse.unquote(m.group(1))
        out.append((_strip(title), _strip(snips[i]) if i < len(snips) else "", target))
    return out, {}


BACKENDS = {"searxng": _searxng, "tavily": _tavily, "duckduckgo": _duckduckgo}


def route(query: str, max_results: int = 5, home: Path | None = None, kind: str = "general",
          backend: str | None = None,
          time_range: str | None = None) -> tuple[str | None, list[Result], list[dict]]:
    """Try each backend plan_route names, in order. Returns (the backend that
    answered or None, its results, one attempt record per backend tried)."""
    attempts: list[dict] = []
    today = _today()
    for name, params, decided_by in plan_route(kind, backend, time_range):
        base = {"backend": name, "decided_by": decided_by, "params": params}
        if not _configured(name):
            attempts.append({**base, "status": "skipped", "reason": "not configured"})
            continue
        if name == "tavily":
            bench = read_state(home, today)["tavily"]
            if bench["benched_until"]:
                attempts.append({**base, "status": "benched",
                                 "reason": f"Tavily monthly limit (HTTP {bench['bench_status']}), "
                                           f"benched until {bench['benched_until']}"})
                continue
        started = time.perf_counter()
        try:
            results, detail = BACKENDS[name](query, max_results, params)
        except Exception as exc:
            record = {**base, "status": "error",
                      "reason": f"{type(exc).__name__}: {str(exc)[:160]}",
                      "ms": int((time.perf_counter() - started) * 1000)}
            if (name == "tavily" and isinstance(exc, urllib.error.HTTPError)
                    and exc.code in TAVILY_BENCH_CODES):
                until = _bench_tavily(home, exc.code, today)
                record["reason"] = f"Tavily monthly limit (HTTP {exc.code}), benched until {until}"
            attempts.append(record)
            continue
        if name == "tavily":
            _count_tavily(home, detail.get("credits", 0), today)
        record = {**base, "ms": int((time.perf_counter() - started) * 1000),
                  "results": len(results), **detail}
        if not results:
            attempts.append({**record, "status": "empty", "reason": "no results"})
            continue
        attempts.append({**record, "status": "answered"})
        return name, results, attempts
    return None, [], attempts


def route_event(query: str, kind: str, time_range: str | None, backend: str | None,
                winner: str | None, attempts: list[dict], home: Path | None) -> dict:
    """The search_route event: what was asked, who answered, what it cost,
    and every attempt with the reason the route reached it (decided_by)."""
    return {"query": query[:200], "kind": kind, "time_range": time_range, "backend": backend,
            "winner": winner,
            "credits": sum(a.get("credits", 0) for a in attempts),
            "credits_month": read_state(home)["tavily"]["credits"] if home else None,
            "attempts": attempts}


def make_tool(home: Path | None = None) -> Tool:
    """home holds search_state.json. Without one, nothing is benched or counted."""
    def search_web(query: str, kind: str = "general", time_range: str | None = None,
                   backend: str | None = None, max_results: int = 5, offset: int = 0,
                   _notify=None) -> str:
        # The schema requires kind; internal callers (gather) leave it out.
        # A value outside an enum is dropped rather than refused.
        kind = kind if kind in KINDS else "general"
        time_range = time_range if time_range in TIME_RANGES else None
        backend = backend if backend in LABELS else None
        offset, max_results = paging.window(offset, max_results, 5, MAX_DEPTH)
        if offset >= MAX_DEPTH:
            return (f"Search pages stop at {MAX_DEPTH} results, and offset {offset} is past them. "
                    "Answer from what you have, or call it again with a narrower query.")
        # Decision 0015: the backends have no offset, so a later page asks for
        # the first offset + max_results (at most MAX_DEPTH, Tavily's ceiling)
        # and keeps the tail. Each page is a new, billed search.
        depth = min(offset + max_results, MAX_DEPTH)
        winner, results, attempts = route(query, depth, home, kind, backend, time_range)
        if _notify is not None:
            _notify("search_route", route_event(query, kind, time_range, backend, winner, attempts, home))
        if winner is None:
            tried = [a for a in attempts if a["status"] != "skipped"]
            if [a["backend"] for a in tried] == ["duckduckgo"]:
                return ("No results — DuckDuckGo's free endpoint often blocks automated "
                        "requests. For reliable search run SearXNG (ESTATE_SEARXNG_URL) or set a "
                        "free TAVILY_API_KEY in .env; see .env.example. Meanwhile, tell the user "
                        "you couldn't search and ask them to add one.")
            why = "; ".join(f"{LABELS[a['backend']]}: {a.get('reason', a['status'])}" for a in tried)
            return (f"Web search failed on every backend ({why}). Answer from what you know, "
                    "or ask the user.")
        head = f"Web results for '{query}' (via {LABELS[winner]}):"
        shown = results[offset:offset + max_results]
        if not shown:
            return f"{head}\nNo results after the first {offset}. That is the last; answer from what you have."
        # Decision 0015: snippets are cut to share the budget, so every result
        # the model asked for fits and no second (paid) search is needed.
        fixed = (len(head) + sum(len(t) + len(u) + 16 for t, _, u in shown) + paging.FOOTER
                 + len(spotlight("web search", "")))     # the markers, decision 0018
        per = max(MIN_SNIPPET, min(SNIPPET_CHARS, (paging.BUDGET - fixed) // len(shown)))
        items = [f"{i}. {title}\n   {_cut(snippet, per)}\n   {link}"
                 for i, (title, snippet, link) in enumerate(shown, offset + 1)]
        # Decision 0018: titles and snippets are other people's words.
        return paging.page(items, offset, head=head, source="web search",
                           more=len(results) >= depth and depth < MAX_DEPTH)

    return Tool(
        name="search_web",
        description=(
            "Search the public web for current events, facts, schedules or anything you "
            "don't know, then act on what you find. Set backend ONLY when the user names one. "
            "News comes newest first, dated [YYYY-MM-DD]: check dates against today and lead "
            "with the newest. For the latest on something, use time_range day first."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "the search query"},
                "kind": {"type": "string", "enum": list(KINDS),
                         "description": "news: recent events; reference: encyclopedic or "
                                        "scholarly facts; general: anything else"},
                "time_range": {"type": "string", "enum": list(TIME_RANGES),
                               "description": "only results from the last day, week, month or year"},
                "backend": {"type": "string", "enum": list(LABELS),
                            "description": "only when the user names one"},
                "max_results": {"type": "integer", "description": "how many results (default 5)"},
                "offset": {"type": "integer", "description": "skip this many results, to page on"},
            },
            "required": ["query", "kind"],
        },
        fn=search_web,
        wants_notify=True,
    )
