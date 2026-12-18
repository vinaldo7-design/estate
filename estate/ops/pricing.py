"""Pricing — what a call cost, in dollars a human can feel.

The tracer writes a permanent ledger (`.estate/usage.jsonl`): one line per API call
with provider, model, token counts, the turn's `turn_id` and a `kind`: "loop" for
the loop's own calls, "subagent" for a delegated agent, and "gate",
"consolidation", "report", "triage" or "quick" for the small-model calls around
the loop (spec 011). It deliberately does NOT store a price.
Prices change; tokens don't. So cost is derived HERE, at read time, from the
current tables — which means fixing a wrong rate silently corrects every past
race and every historical spend chart.

Three tables, checked in this order by `price_for()`:

  _price_cache    exact per-model rates learned from a live catalog fetch
                  (OpenRouter reports them) — see catalog.list_models()
  MODEL_PRICING   hand-maintained rates for endpoints with no listable catalog
  PRICING         a provider-level fallback, deliberately rough, labelled "est"

`LIST_PRICES` is apart from those three, and `price_for()` never reads it:
`api_equivalent()` uses it to estimate what a plan turn would have cost on the
API (decision 0026), a figure that is never counted as spend.

Imported by the dashboard (the spend chart), the turn receipt (`receipt.py`),
and `scripts/shootout.py`.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.loop.models import REGISTRY
from estate.loop.plan_route import PROVIDER as PLAN

# Rough $/million tokens (in, out) for a dollar ESTIMATE — the number humans
# actually feel. Keyed by provider; deliberately approximate and labelled "est".
# Rough $/million tokens (in, out) for a dollar ESTIMATE — the number humans
# actually feel. Read from estate/providers.toml so a provider is one table
# there and not a row to remember here; deliberately approximate and labelled
# "est" in the UI. A live catalog (OpenRouter reports one) overrides it per
# model, and ":free" ids never reach it at all — see price_for().
PRICING = {name: tuple(row["price"]) for name, row in REGISTRY.items()}

# model id -> exact ($/M in, $/M out), filled from the live catalog fetch in
# list_models(). OpenRouter reports per-model pricing, so cost estimates can
# be exact per call instead of one number per provider.
_price_cache: dict[str, tuple[float, float]] = {}


# Known per-model prices ($/M in, out) for endpoints with no listable catalog
# (the anthropic wire has no /models), checked before the provider-level
# fallback. Within a provider, models diverge a LOT — fable-5 is ~2x opus,
# gemini-flash undercuts gemini-pro — so pricing per *model* is the only honest
# way; a provider-level guess made fable-5 look cheaper than opus. Rates are
# standard short-context list prices (cache/batch discounts not modelled),
# fact-checked Jul 2026 against each vendor's pricing page. See docs/benchmarks.md.
MODEL_PRICING = {
    # Anthropic — platform.claude.com/docs/.../pricing
    "claude-opus-4-8": (5.0, 25.0),
    "claude-fable-5": (10.0, 50.0),            # Mythos-class flagship, ~2x opus
    "claude-sonnet-5": (3.0, 15.0),
    "claude-haiku-4-5-20251001": (1.0, 5.0),
    # OpenAI — openai.com pricing (Sol = flagship; chat-latest = non-reasoning)
    "gpt-5.6-sol": (5.0, 30.0),
    "gpt-5.3-chat-latest": (1.75, 14.0),
    # Google Gemini — ai.google.dev pricing (standard <200k tier)
    "gemini-3.1-pro-preview": (2.0, 12.0),
    "gemini-3.5-flash": (1.5, 9.0),
    # Moonshot Kimi — platform.kimi.ai (highspeed = 2x the standard k2.7 rate)
    "kimi-k3": (3.0, 15.0),
    "kimi-k2.7-code-highspeed": (1.9, 8.0),
    "kimi-k2.7": (0.95, 4.0),
    # xAI Grok — docs.x.ai/developers/pricing
    "grok-4.5": (2.0, 6.0),
    "grok-4.3": (1.25, 2.5),
    # OpenCode / deepseek — the default model for opencode_go
    "deepseek-v4-flash": (0.15, 0.30),
    # free tier on opencode_zen
    "deepseek-v4-flash-free": (0.0, 0.0),
}


# Decision 0026: Anthropic list prices, $ per million tokens, as (input,
# output, cache read). None means no cache-read price was given, and a tenth of
# input is used. Cache writes cost CACHE_WRITE times input. Source: the owner's
# figures from Anthropic's pricing page (platform.claude.com/docs/en/about-claude/pricing),
# 2026-12-08. Used only for the plan route's "API-equivalent, est." figure,
# never by price_for(), so real spend is untouched.
LIST_PRICES = {
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, None),
    "claude-fable-5-2": (8.0, 40.0, 0.20),
}
CACHE_WRITE = 1.25
PARTS = ("in", "out", "cache_read", "cache_write")


def list_price(model: str) -> tuple[float, float, float, float] | None:
    """($/M in, out, cache read, cache write) for a model in LIST_PRICES, by
    its id or a dated id that starts with it, else None."""
    row = LIST_PRICES.get(model) or next(
        (v for k, v in LIST_PRICES.items() if model.startswith(k + "-")), None)
    if row is None:
        return None
    p_in, p_out, p_read = row
    return (p_in, p_out, p_in / 10 if p_read is None else p_read, p_in * CACHE_WRITE)


def api_equivalent(model: str, tokens: Mapping[str, int]) -> dict:
    """What `tokens` would have cost on the API at list price: each of PARTS
    as {"tokens", "usd"}, the sum as "usd", and "listed" (False when the model
    is not in LIST_PRICES and price_for()'s API rates stood in). "in" is
    uncached input only: a caller whose "in" holds cache tokens takes them
    out first, or they are counted twice."""
    rates = list_price(model or "")
    listed = rates is not None
    if rates is None:
        p_in, p_out = price_for("", model or "")
        rates = (p_in, p_out, p_in / 10, p_in * CACHE_WRITE)
    out: dict = {"listed": listed}
    for name, rate in zip(PARTS, rates, strict=True):
        n = max(int(tokens.get(name) or 0), 0)
        out[name] = {"tokens": n, "usd": round(n / 1e6 * rate, 6)}
    out["usd"] = round(sum(out[p]["usd"] for p in PARTS), 6)
    return out


def combine(estimates: list[dict]) -> dict:
    """Several api_equivalent() results (one per model) as one."""
    out: dict = {"listed": all(e["listed"] for e in estimates)}
    for name in PARTS:
        out[name] = {"tokens": sum(e[name]["tokens"] for e in estimates),
                     "usd": round(sum(e[name]["usd"] for e in estimates), 6)}
    out["usd"] = round(sum(out[p]["usd"] for p in PARTS), 6)
    return out


def remember_price(model: str, price_in: float, price_out: float) -> None:
    """Record an EXACT per-model rate learned from a live catalog fetch, so
    `price_for` stops guessing for this model. Called by catalog.list_models()
    when the endpoint reports pricing (OpenRouter does). Process-lifetime only —
    the ledger stores tokens, so a restart just falls back to the tables above."""
    _price_cache[model] = (price_in, price_out)


def price_for(provider: str, model: str) -> tuple[float, float]:
    """$/M tokens (in, out) for one call: the catalog's per-model price when
    known, $0 for ":free" ids, a known MODEL_PRICING id, else the provider-level
    PRICING estimate. A plan-route call (estate/loop/plan_route.py) is billed
    to the Claude subscription, so it costs $0 of API spend whatever its model."""
    if provider == PLAN:
        return (0.0, 0.0)
    if model in _price_cache:
        return _price_cache[model]
    if model.endswith(":free"):
        return (0.0, 0.0)
    if model in MODEL_PRICING:
        return MODEL_PRICING[model]
    return PRICING.get(provider, (3.0, 15.0))


def usage_summary(home) -> dict:
    """Read the PERMANENT spend ledger (usage.jsonl) → all-time tokens + dollar
    cost, plus per-day and per-provider breakdowns. Cost is derived from tokens
    with PRICING (approximate, labelled 'est'). This survives demo resets, so the
    number is the real running total — trustworthy, not a per-session guess."""
    recs = []
    path = home / "usage.jsonl"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                recs.append(json.loads(line))
            except json.JSONDecodeError:
                pass

    def cost(r) -> float:
        # the ledger stores tokens + provider/model, so old rows reprice too
        pin, pout = price_for(r.get("provider", ""), r.get("model", ""))
        return r.get("in", 0) / 1e6 * pin + r.get("out", 0) / 1e6 * pout

    def add(bucket, key, extra):
        b = bucket.setdefault(key, {**extra, "calls": 0, "in": 0, "out": 0, "cost": 0.0})
        b["calls"] += 1
        b["in"] += r.get("in", 0)
        b["out"] += r.get("out", 0)
        b["cost"] += cost(r)

    by_day, by_provider = {}, {}
    for r in recs:
        day = (r.get("ts") or "")[:10]
        add(by_day, day, {"date": day})
        add(by_provider, r.get("provider", "?"), {"provider": r.get("provider", "?")})

    return {
        "calls": len(recs),
        "total_in": sum(r.get("in", 0) for r in recs),
        "total_out": sum(r.get("out", 0) for r in recs),
        "total_cost": round(sum(cost(r) for r in recs), 4),
        "by_day": sorted(by_day.values(), key=lambda x: x["date"], reverse=True)[:30],
        "by_provider": sorted(by_provider.values(), key=lambda x: -x["cost"]),
    }


# ---- decision 0022: the plan usage meter --------------------------------------

DAILY_ENV = "ESTATE_DAILY_TOKENS"


def daily_limit(env: Mapping[str, str] = os.environ) -> int | None:
    """ESTATE_DAILY_TOKENS as a positive whole number ("2_000_000" and
    "2,000,000" read too), or None when it is unset or not a number."""
    raw = (env.get(DAILY_ENV) or "").replace("_", "").replace(",", "").strip()
    try:
        limit = int(raw)
    except ValueError:
        return None
    return limit if limit > 0 else None


def _aware(value, zone) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return (when if when.tzinfo else when.replace(tzinfo=UTC)).astimezone(zone)


def _add_api_turn(out: dict, episode: dict, tokens: dict, cached: int) -> None:
    """One plan turn's API-equivalent estimate onto today's (decision 0026):
    its receipt's figure when it has one, else priced from the episode, with
    the cache reads and writes taken out of "in", which already holds them."""
    eq = (episode.get("receipt") or {}).get("api_equivalent")
    if not isinstance(eq, dict):
        written = sum(int((((c or {}).get("response") or {}).get("usage") or {})
                          .get("cache_creation_input_tokens") or 0) for c in episode.get("calls") or [])
        n_in = int(tokens.get("in") or 0)
        read = min(cached, n_in)
        write = min(written, n_in - read)
        eq = api_equivalent(str(episode.get("model") or ""), {
            "in": n_in - read - write, "out": int(tokens.get("out") or 0),
            "cache_read": read, "cache_write": write})
    out["api_turns"].append({"turn_id": str(episode.get("episode_id") or ""),
                             "ts": str(episode.get("ts") or ""), "usd": float(eq.get("usd") or 0)})


def daily_tokens(home, at: datetime | None = None, env: Mapping[str, str] = os.environ) -> dict:
    """Today's input, output and cached tokens, on the owner's local day.

    The training record (`corpus.py`) is read first: each episode's tokens, and
    each model call's `cache_read_input_tokens` as reported by the provider.
    A turn the record lacks (recorded while /record off) is filled in from the
    receipt kept in its chat_log row, which has input and output only.
    `used` is input plus output plus the cache reads `in` does not already
    count (it does on the plan route), the figure set against
    ESTATE_DAILY_TOKENS. `api_turns` lists each plan turn's API-equivalent
    estimate and `api_usd` sums them (decision 0026): never spend."""
    from estate.ops import corpus  # noqa: PLC0415 - corpus imports the tracer, which imports this

    at = (at or datetime.now().astimezone())
    zone = at.tzinfo or datetime.now().astimezone().tzinfo
    day = at.astimezone(zone).date()
    start = datetime.combine(day, datetime.min.time(), zone)
    months = sorted({(start + timedelta(hours=h)).astimezone(UTC).strftime("%Y-%m") for h in (0, 24)})
    out = {"day": day.isoformat(), "in": 0, "out": 0, "cached": 0, "turns": 0, "from_receipts": 0,
           "api_usd": 0.0, "api_turns": []}
    seen: set[str] = set()
    extra = 0   # cache reads not already inside "in"
    for month in months:
        for episode in corpus.episodes(home, month):
            when = _aware(episode.get("ts"), zone)
            if when is None or when.date() != day:
                continue
            tokens = episode.get("tokens") or {}
            out["in"] += int(tokens.get("in") or 0)
            out["out"] += int(tokens.get("out") or 0)
            cached = 0
            for call in episode.get("calls") or []:
                usage = ((call or {}).get("response") or {}).get("usage") or {}
                cached += int(usage.get("cache_read_input_tokens") or 0)
            out["cached"] += cached
            # On the plan route "in" already counts cache reads (plan_route
            # sums them in); on the API they are extra, so only there are they
            # added to `used`.
            if episode.get("route") != "plan":
                extra += cached
            else:
                _add_api_turn(out, episode, tokens, cached)
            out["turns"] += 1
            if episode.get("episode_id"):
                seen.add(str(episode["episode_id"]))
    state = Path(home) / "state.db"
    if state.exists():
        try:
            with closing(sqlite3.connect(f"file:{state}?mode=ro", uri=True, timeout=5)) as conn:
                rows = conn.execute("SELECT created_at, meta FROM chat_log WHERE role = 'assistant' "
                                    "AND meta LIKE '%\"receipt\"%'").fetchall()
        except sqlite3.Error:
            rows = []
        for created, meta in rows:
            when = _aware(created, zone)
            try:
                receipt = (json.loads(meta) or {}).get("receipt") or {}
            except (TypeError, ValueError):
                continue
            if when is None or when.date() != day or str(receipt.get("turn_id") or "") in seen:
                continue
            model = receipt.get("model") or {}
            out["in"] += int(model.get("in") or 0)
            out["out"] += int(model.get("out") or 0)
            out["turns"] += 1
            out["from_receipts"] += 1
            if isinstance(receipt.get("api_equivalent"), dict):
                out["api_turns"].append({"turn_id": str(receipt.get("turn_id") or ""), "ts": str(created),
                                         "usd": float(receipt["api_equivalent"].get("usd") or 0)})
    out["api_usd"] = round(sum(t["usd"] for t in out["api_turns"]), 6)
    out["used"] = out["in"] + out["out"] + extra
    out["limit"] = daily_limit(env)
    out["over"] = bool(out["limit"] and out["used"] > out["limit"])
    return out
