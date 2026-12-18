"""DETERMINISTIC EVAL: the plan usage meter (decision 0022).

Today's input, output and cached tokens come from the training record, with
receipts filling in for turns it lacks; ESTATE_DAILY_TOKENS sets the line, and
the scheduler nudges once a day when it is passed.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta, timezone

import pytest

from estate import db
from estate.ops import pricing
from estate.runtime import scheduler

SGT = timezone(timedelta(hours=8))
AT = datetime(2026, 12, 8, 20, 0, tzinfo=SGT)


def _episode(eid: str, ts: str, tin: int, tout: int, cached: int) -> dict:
    return {"episode_id": eid, "ts": ts, "tokens": {"in": tin, "out": tout},
            "calls": [{"response": {"usage": {"input_tokens": tin, "cache_read_input_tokens": cached}}}]}


def _seed(home):
    (home / "corpus").mkdir(parents=True)
    rows = [_episode("t1", "2026-12-08T01:00:00.000+00:00", 1000, 200, 5000),   # 09:00 SGT today
            _episode("t2", "2026-12-07T17:30:00.000+00:00", 300, 100, 0),      # 01:30 SGT today
            _episode("t0", "2026-12-07T15:00:00.000+00:00", 9999, 9999, 9999)]  # 23:00 SGT yesterday
    (home / "corpus" / "2026-12.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    conn = db.connect(home)
    for turn, created, tin, tout in (("t1", "2026-12-08 01:00:05", 1000, 200),    # in the record too
                                     ("t3", "2026-12-08 05:00:00", 40, 10),       # record off
                                     ("t9", "2026-12-06 05:00:00", 777, 777)):    # another day
        meta = {"turn_id": turn, "receipt": {"turn_id": turn, "model": {"in": tin, "out": tout}}}
        conn.execute("INSERT INTO chat_log (role, content, created_at, meta) VALUES ('assistant', 'x', ?, ?)",
                     (created, json.dumps(meta)))
    conn.commit()
    conn.close()


def test_today_sums_record_and_receipts_once_each_on_the_local_day(tmp_path):
    _seed(tmp_path)
    u = pricing.daily_tokens(tmp_path, AT, env={})
    assert (u["day"], u["in"], u["out"], u["cached"]) == ("2026-12-08", 1340, 310, 5000)
    assert u["turns"] == 3 and u["from_receipts"] == 1
    assert u["used"] == 1340 + 310 + 5000 and u["limit"] is None and u["over"] is False


def test_the_limit_reads_from_the_env_and_marks_over(tmp_path):
    _seed(tmp_path)
    assert pricing.daily_limit({"ESTATE_DAILY_TOKENS": "2_000_000"}) == 2_000_000
    assert pricing.daily_limit({"ESTATE_DAILY_TOKENS": "lots"}) is None
    assert pricing.daily_tokens(tmp_path, AT, env={"ESTATE_DAILY_TOKENS": "6000"})["over"] is True
    assert pricing.daily_tokens(tmp_path, AT, env={"ESTATE_DAILY_TOKENS": "7000"})["over"] is False


def test_an_empty_home_reads_zero(tmp_path):
    u = pricing.daily_tokens(tmp_path, AT, env={})
    assert u["used"] == 0 and u["turns"] == 0


@pytest.fixture
def singapore_tz(monkeypatch):
    """The scheduler reads the owner's day in the machine's zone; pin it to
    Singapore so CI (UTC) agrees with the Mac, then put the zone back."""
    monkeypatch.setenv("TZ", "Asia/Singapore")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_the_nudge_fires_once_a_day_only_past_the_limit(tmp_path, monkeypatch, singapore_tz):
    _seed(tmp_path)
    monkeypatch.delenv("ESTATE_DAILY_TOKENS", raising=False)
    assert scheduler.tokens_over(tmp_path, AT) == []
    monkeypatch.setenv("ESTATE_DAILY_TOKENS", "7000")
    assert scheduler.tokens_over(tmp_path, AT) == []
    monkeypatch.setenv("ESTATE_DAILY_TOKENS", "6000")
    (finding,) = scheduler.tokens_over(tmp_path, AT)
    assert finding.key == "tokens:2026-12-08" and "6,650 tokens" in finding.text
    assert "tokens_over" in scheduler.BUILTINS


def test_plan_route_cache_reads_are_not_counted_twice(tmp_path):
    """Review fix: on the plan route an episode's "in" already holds its cache
    reads (plan_route sums them in), so `used` must not add them again."""
    (tmp_path / "corpus").mkdir()
    plan = {**_episode("p1", "2026-12-08T01:00:00.000+00:00", 6000, 100, 5000), "route": "plan"}
    api = {**_episode("a1", "2026-12-08T02:00:00.000+00:00", 1000, 100, 5000), "route": "api"}
    (tmp_path / "corpus" / "2026-12.jsonl").write_text(json.dumps(plan) + "\n" + json.dumps(api) + "\n")
    u = pricing.daily_tokens(tmp_path, AT, env={})
    assert u["cached"] == 10000
    assert u["used"] == (6000 + 100) + (1000 + 100 + 5000)


def test_the_nudge_counts_the_local_day_from_a_utc_clock(tmp_path, monkeypatch):
    """Review fix: the scheduler's clock is UTC; the day is the owner's."""
    _seed(tmp_path)
    monkeypatch.setenv("TZ", "Asia/Singapore")
    import time
    time.tzset()
    try:
        monkeypatch.setenv("ESTATE_DAILY_TOKENS", "6000")
        # 17:30 UTC on the 7th is 01:30 on the 8th in Singapore
        (finding,) = scheduler.tokens_over(tmp_path, datetime(2026, 12, 7, 17, 30, tzinfo=UTC))
        assert finding.key == "tokens:2026-12-08"
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_broken_record_never_takes_the_overview_down(tmp_path, monkeypatch):
    from estate.ops import dashboard

    def boom(home):
        raise ValueError("bad line")
    monkeypatch.setattr(dashboard, "daily_tokens", boom)
    assert dashboard._plan_usage(tmp_path) == {"used": 0, "limit": None, "over": False, "error": "bad line"}


def test_the_overview_reads_the_meter():
    from pathlib import Path

    views = (Path(__file__).resolve().parents[2] / "estate/ops/static/js/views.js").read_text()
    assert "d.plan_usage" in views and "no daily limit set" in views
