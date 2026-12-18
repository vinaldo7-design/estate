"""DETERMINISTIC EVAL: trace search over traces/*.jsonl (decision 0013).

GET /api/traces/search?q=&tool=&errors=1&since= finds turns by words, by a
tool they called, by a failed call and by date, newest first, across every
day file, with secrets redacted in the snippet.
"""

from __future__ import annotations

import json

from estate.ops import trace_search
from evals.helpers import serve


def _write(home, day, lines):
    path = home / "traces" / f"{day}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")


def _turn(tid, ts, message, tools=(), reply="ok"):
    out = [{"type": "turn_start", "turn_id": tid, "ts": ts, "user_message": message,
            "config_hash": "abc123abc123"}]
    out += [{"type": "tool", "tool": name, "args": args, "output": output, "ts": ts}
            for name, args, output in tools]
    return out + [{"type": "turn_end", "turn_id": tid, "ts": ts, "reply": reply}]


def _home(tmp_path):
    _write(tmp_path, "2026-12-01", _turn("t_1", "2026-12-01T09:00:00+00:00", "Book a swim",
                                         [("create_event", {"title": "Swim"}, "Created 'Swim'.")]))
    _write(tmp_path, "2026-12-05", [
        *_turn("t_2", "2026-12-05T09:00:00+00:00", "Search the web for otters",
               [("search_web", {"query": "otters key sk-live-abcdef0123456789"}, "search failed: timeout")]),
        *_turn("t_3", "2026-12-05T10:00:00+00:00", "What is on today?",
               [("list_events", {}, "Nothing on."),
                ("list_events", {}, "Refused by the loop guard: 'list_events' was already called")])])
    return tmp_path


def _ids(out):
    return [t["turn_id"] for t in out["turns"]]


def test_no_filter_lists_every_turn_newest_first(tmp_path):
    out = trace_search.search(_home(tmp_path))
    assert _ids(out) == ["t_3", "t_2", "t_1"] and out["files"] == 2 and out["searched"] == 3


def test_words_tool_errors_and_since_each_filter(tmp_path):
    home = _home(tmp_path)
    assert _ids(trace_search.search(home, q="SWIM")) == ["t_1"]
    assert _ids(trace_search.search(home, q="otters")) == ["t_2"]
    assert _ids(trace_search.search(home, tool="list_events")) == ["t_3"]
    errs = trace_search.search(home, errors=True)
    assert _ids(errs) == ["t_3", "t_2"] and [t["errors"] for t in errs["turns"]] == [1, 1]
    assert _ids(trace_search.search(home, since="2026-12-04")) == ["t_3", "t_2"]
    assert _ids(trace_search.search(home, q="swim", since="2026-12-04")) == []


def test_the_dashboard_serves_the_search(tmp_path, monkeypatch):
    import urllib.request

    from estate.ops import dashboard

    monkeypatch.setenv("ESTATE_HOME", str(_home(tmp_path)))
    httpd = serve(dashboard.Handler)
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}/api/traces/search?tool=list_events&errors=1"
        with urllib.request.urlopen(url, timeout=10) as answer:
            assert _ids(json.loads(answer.read())) == ["t_3"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_the_view_is_on_the_page_with_its_own_prefix():
    from pathlib import Path

    static = Path(trace_search.__file__).parent / "static"
    assert 'src="/static/views/trace-search.js"' in (static / "index.html").read_text()
    js = (static / "views" / "trace-search.js").read_text()
    assert "VIEWS.traces" in js and "/api/traces/search" in js


def test_a_snippet_is_redacted_and_a_bad_date_is_an_error(tmp_path):
    home = _home(tmp_path)
    (row,) = trace_search.search(home, q="otters key")["turns"]
    assert "sk-live" not in row["snippet"] and "***" in row["snippet"]
    assert row["config_hash"] == "abc123abc123"
    assert "not a date" in trace_search.search(home, since="last week")["error"]
