"""DETERMINISTIC EVAL: the Workshop stats page (decision 0022).

The page's route serves the same rows as `make workshop-stats`, each with its
steps per minute, and the view module is wired into the dashboard.
"""

from __future__ import annotations

import json
from pathlib import Path

from estate.ops import workshop_stats

STATIC = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"


def _turn(tid: str, start: str, end: str | None, steps: int) -> list[dict]:
    events = [{"type": "turn_start", "turn_id": tid, "ts": start, "user_message": f"task {tid}"},
              {"type": "tool", "turn_id": tid, "tool": "Edit", "ts": start}]
    events += [{"type": "llm", "turn_id": tid, "ts": start}] * steps
    if end:
        events.append({"type": "turn_end", "turn_id": tid, "ts": end})
    return events


def test_payload_adds_steps_per_minute_to_the_table_rows(tmp_path):
    (tmp_path / "traces").mkdir()
    events = (_turn("a", "2026-12-08T01:00:00+00:00", "2026-12-08T01:20:00+00:00", 60)
              + _turn("b", "2026-12-08T02:00:00+00:00", "2026-12-08T02:10:00+00:00", 50)
              + _turn("c", "2026-12-08T03:00:00+00:00", "2026-12-08T03:00:00+00:00", 1))
    (tmp_path / "traces" / "t.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    rows = workshop_stats.payload(tmp_path)["rows"]
    assert [r["turn_id"] for r in rows] == ["a", "b", "c"]          # oldest first, for the trend
    assert [r["steps_per_minute"] for r in rows] == [3.0, 5.0, None]  # c has no measured minutes
    plain = workshop_stats.summarize(workshop_stats.read(tmp_path))
    assert [{k: r[k] for k in plain[0]} for r in rows] == plain       # the same rows as the table


def test_the_view_is_loaded_linked_and_prefixed():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<script src="/static/views/workshop-stats.js"></script>' in html
    assert 'href="#workshop"' in html
    js = (STATIC / "views" / "workshop-stats.js").read_text(encoding="utf-8")
    assert "VIEWS.workshop = lgView(" in js and '"/api/workshop-stats"' in js
    assert "<polyline" in js
    import re
    tops = re.findall(r"^(?:function|const|let|var)\s+([A-Za-z_$][\w$]*)", js, re.MULTILINE)
    assert tops and all(name.startswith("wks") for name in tops), tops


def test_the_dashboard_serves_the_route(monkeypatch, tmp_path):
    from estate.ops import dashboard

    monkeypatch.setattr(dashboard, "load_settings", lambda: type("S", (), {"home": tmp_path})())
    assert dashboard.workshop_stats_data() == {"rows": [], "today_api_usd": 0.0, "by_agent": [], "by_model": []}
