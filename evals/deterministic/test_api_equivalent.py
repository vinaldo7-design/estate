"""DETERMINISTIC EVAL: what a plan turn would have cost on the API (decision 0026).

The plan route costs $0 of real spend, and stays $0. Beside it, the estimate
prices input, output, cache reads and cache writes at list price, and never
counts the plan route's cache tokens twice.
"""

from __future__ import annotations

import json

import pytest

from estate.ops import pricing

M = 1_000_000


@pytest.mark.parametrize(("part", "usd"), [("in", 4.0), ("out", 20.0),
                                           ("cache_read", 0.20), ("cache_write", 5.0)])
def test_each_part_is_priced_at_its_own_rate(part, usd):
    est = pricing.api_equivalent("claude-opus-5-5", {part: M})
    assert est[part] == {"tokens": M, "usd": usd}
    assert est["usd"] == usd and est["listed"] is True


def test_a_mixed_call_adds_its_parts():
    est = pricing.api_equivalent("claude-sonnet-5-5", {"in": 10_000, "out": 2_000,
                                                       "cache_read": 50_000, "cache_write": 4_000})
    # 10k x $2 + 2k x $10 + 50k x $0.10 + 4k x $2.50, per million
    assert est["usd"] == pytest.approx(0.02 + 0.02 + 0.005 + 0.01)


def test_no_cache_read_price_means_a_tenth_of_input_and_writes_are_1_25x():
    assert pricing.list_price("claude-haiku-5-5") == pytest.approx((0.10, 0.50, 0.01, 0.125))
    assert pricing.list_price("claude-fable-5-2") == pytest.approx((8.0, 40.0, 0.20, 10.0))


def test_a_dated_id_matches_and_an_unknown_model_is_marked_unlisted():
    assert pricing.list_price("claude-opus-5-5-20261101") == pricing.list_price("claude-opus-5-5")
    est = pricing.api_equivalent("some-other-model", {"in": M})
    assert est["listed"] is False and est["usd"] > 0


def test_combine_sums_per_part():
    a = pricing.api_equivalent("claude-opus-5-5", {"in": M})
    b = pricing.api_equivalent("claude-haiku-5-5", {"out": M})
    both = pricing.combine([a, b])
    assert both["in"]["usd"] == 4.0 and both["out"]["usd"] == 0.5 and both["usd"] == 4.5


def test_real_spend_on_the_plan_route_stays_zero(tmp_path):
    assert pricing.price_for(pricing.PLAN, "claude-opus-5-5") == (0.0, 0.0)
    # the list prices sit beside MODEL_PRICING, not in it, so price_for is unchanged
    assert not set(pricing.LIST_PRICES) & set(pricing.MODEL_PRICING)
    (tmp_path / "usage.jsonl").write_text(json.dumps(
        {"provider": pricing.PLAN, "model": "claude-opus-5-5", "in": 5 * M, "out": M,
         "ts": "2026-12-08T01:00:00"}) + "\n")
    assert pricing.usage_summary(tmp_path)["total_cost"] == 0.0


# ---- the receipt and the turn page (step 2) ---------------------------------

def _plan_receipt(n_in, n_out, cache, route="plan"):
    from estate.ops import receipt

    events = [("llm", {"model": "claude-opus-5-5", "usage": {"in": n_in, "out": n_out}})]
    return receipt.build(events, turn_id="t1", model="claude-opus-5-5", provider=pricing.PLAN,
                         default_model="claude-opus-5-5", route=route, cache=cache)


def test_the_plan_receipt_prices_each_part_and_counts_cache_once():
    # plan_route's "in" (60k) already holds 50k cache reads and 5k cache writes
    r = _plan_receipt(60_000, 1_000, {"claude-opus-5-5": {"read": 50_000, "write": 5_000}})
    a = r["api_equivalent"]
    assert (a["in"]["tokens"], a["cache_read"]["tokens"], a["cache_write"]["tokens"]) == (5_000, 50_000, 5_000)
    assert a["in"]["tokens"] + a["cache_read"]["tokens"] + a["cache_write"]["tokens"] == r["model"]["in"]
    assert a["usd"] == pytest.approx(0.02 + 0.02 + 0.01 + 0.025)
    # real spend is still $0, and the estimate is not in the total
    assert r["model"]["usd"] == 0.0 and r["total_usd"] == 0.0


def test_a_cache_split_larger_than_in_is_clamped_never_doubled():
    a = _plan_receipt(1_000, 0, {"claude-opus-5-5": {"read": 900, "write": 900}})["api_equivalent"]
    assert (a["in"]["tokens"], a["cache_read"]["tokens"], a["cache_write"]["tokens"]) == (0, 900, 100)


def test_no_split_prices_all_input_fresh_and_the_api_route_has_none():
    a = _plan_receipt(1_000, 0, None)["api_equivalent"]
    assert a["in"]["tokens"] == 1_000 and a["cache_read"]["tokens"] == 0
    assert _plan_receipt(1_000, 0, None, route="api")["api_equivalent"] is None


def test_the_episode_reads_the_cache_split_from_the_sdk_messages(tmp_path):
    from estate.ops import corpus

    ep = corpus.Episode(tmp_path, "hi")
    ep.sdk = {"messages": [
        {"type": "AssistantMessage", "message_id": "m1", "model": "claude-opus-5-5", "content": [],
         "usage": {"input_tokens": 10, "cache_read_input_tokens": 700, "cache_creation_input_tokens": 30}},
        {"type": "AssistantMessage", "message_id": "m2", "model": "claude-opus-5-5", "content": [],
         "usage": {"input_tokens": 5, "cache_read_input_tokens": 300}}]}
    assert ep.cache_tokens() == {"claude-opus-5-5": {"read": 1_000, "write": 30}}


def test_the_chat_receipt_and_the_turn_page_show_it():
    from pathlib import Path

    static = Path(__file__).resolve().parents[2] / "estate/ops/static/js"
    render = (static / "render.js").read_text(encoding="utf-8")
    assert "function receiptApiEq(" in render and '"API-equivalent, est."' in render
    assert "t.api_equivalent" in (static / "observe.js").read_text(encoding="utf-8")


# ---- the overview's today tile and the Workshop stats (step 3) ---------------

def test_today_lists_each_plan_turn_and_totals_them(tmp_path):
    from datetime import datetime, timedelta, timezone

    at = datetime(2026, 12, 8, 20, 0, tzinfo=timezone(timedelta(hours=8)))
    usage = {"input_tokens": 1_000, "cache_read_input_tokens": 50_000, "cache_creation_input_tokens": 5_000}
    rows = [
        # a plan turn with a receipt: its figure is used as is
        {"episode_id": "p1", "ts": "2026-12-08T01:00:00+00:00", "route": "plan", "model": "claude-opus-5-5",
         "tokens": {"in": 56_000, "out": 0}, "receipt": {"api_equivalent": {"usd": 0.5}}, "calls": []},
        # a plan turn without one: priced from the episode, cache taken out of "in" once
        {"episode_id": "p2", "ts": "2026-12-08T02:00:00+00:00", "route": "plan", "model": "claude-opus-5-5",
         "tokens": {"in": 56_000, "out": 1_000}, "calls": [{"response": {"usage": usage}}]},
        # an API turn has real spend instead, and no estimate
        {"episode_id": "a1", "ts": "2026-12-08T03:00:00+00:00", "route": "api", "model": "claude-opus-5-5",
         "tokens": {"in": 9_000, "out": 9_000}, "calls": []}]
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus" / "2026-12.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    u = pricing.daily_tokens(tmp_path, at, env={})
    assert [t["turn_id"] for t in u["api_turns"]] == ["p1", "p2"]
    # p2: 1k in x $4 + 1k out x $20 + 50k reads x $0.20 + 5k writes x $5, per million
    assert u["api_turns"][1]["usd"] == pytest.approx(0.004 + 0.02 + 0.01 + 0.025)
    assert u["api_usd"] == pytest.approx(0.5 + 0.059)


def test_workshop_rows_carry_the_estimate_and_today_has_a_total(tmp_path):
    from datetime import datetime, timedelta, timezone

    from estate.ops import workshop_stats

    def turn(tid, ts, usd):
        return [{"type": "turn_start", "turn_id": tid, "ts": ts, "user_message": tid},
                {"type": "tool", "turn_id": tid, "tool": "Edit", "ts": ts},
                {"type": "receipt", "turn_id": tid, "ts": ts, "api_equivalent": {"usd": usd}},
                {"type": "turn_end", "turn_id": tid, "ts": ts}]
    events = (turn("old", "2026-12-07T01:00:00+00:00", 9.0) + turn("a", "2026-12-08T01:00:00+00:00", 1.25)
              + turn("b", "2026-12-08T02:00:00+00:00", 0.75))
    (tmp_path / "traces").mkdir()
    (tmp_path / "traces" / "t.jsonl").write_text("\n".join(json.dumps(e) for e in events))
    at = datetime(2026, 12, 8, 20, 0, tzinfo=timezone(timedelta(hours=8)))
    got = workshop_stats.payload(tmp_path, at)
    assert [r["api_usd"] for r in got["rows"]] == [9.0, 1.25, 0.75]
    assert got["today_api_usd"] == 2.0
    assert "api $" in workshop_stats.table(got["rows"])


def test_the_overview_tile_and_the_workshop_page_show_it():
    from pathlib import Path

    static = Path(__file__).resolve().parents[2] / "estate/ops/static"
    assert '"API-eq. today"' in (static / "js/views.js").read_text(encoding="utf-8")
    page = (static / "views/workshop-stats.js").read_text(encoding="utf-8")
    assert '"API-eq."' in page and "d.today_api_usd" in page
