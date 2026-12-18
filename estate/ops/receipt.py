"""The turn receipt: what one turn did and cost, built once (spec 011).

Under every reply the chat draws one line, for example

    claude-sonnet-5 · 12.4k in / 1.9k out · $0.064 est  |  treg 2 · $0.030  |
    memory 4 used · 2 kept  |  $0.094

`build()` makes it from the events the turn already emitted: every `llm`
event (the loop's and the side calls `metered()` reports), every `tool`
event, the `consolidation` event's kept facts and the `report` event. The
`done` payload carries it as `receipt`, the chat log keeps it in
`meta.receipt`, and the tracer writes it as one `receipt` event.

PRIVACY. A receipt holds names, counts, dollars and ids, never text: no
tool arguments, no tool output, no prompt, no reply, no memory body, no
header. A treg call's arguments can carry a header map and a tool's output
can echo a key someone pasted, so this module copies named fields into new
objects and checks every string it copies against a short pattern, rather
than filtering the event it was given.

Model dollars are an estimate from `pricing.py`, labelled "est". On the
hosted free tier, the metering proxy knows the exact charge and the credits
Shared Memory took for the turn; `charges` passes its answer in, and the
receipt shows those numbers instead.
"""

from __future__ import annotations

import json
import re

from estate.ops.pricing import api_equivalent, combine, price_for

# The receipt's keys, at every level. A new field is a deliberate change:
# evals/deterministic/test_turn_receipt.py pins these sets.
KEYS = ("turn_id", "route", "model", "tools", "memory", "total_usd", "credits", "routing", "tainted",
        "retry", "channel", "api_equivalent")
# `api_equivalent`: on the plan route, what the turn's tokens would have cost
# on the API at list price (pricing.api_equivalent, decision 0026), split into
# input, output, cache reads and cache writes; an estimate, never spend, and
# not in `total_usd`. None on the API route.
# `channel`: {"name", "trust", "person"} from the turn's `channel` event
# (decision 0017): the gateway it came through, "owner-mac", "owner-phone" or
# "external", and who sent it from the identity map ("" when nobody is known);
# None when no event said.
# `retry`: {"retries", "fallback"} from the `retry` and `fallback` events of
# estate/runtime/model_retry.py (decision 0016): how many overloaded calls were
# tried again, and the one call sent a size down ({"from", "to"}) or None.
# `tainted`: the untrusted sources the turn read ("web", "mail", "github"), in
# the order it read them, from the approval gate's `taint` events (decision
# 0015). Non-empty means anything that sends data out waited for the owner.
# `routing`: what model routing picked for the turn and why
# (estate/runtime/model_router.py receipt()), or None when it did not run.
# `route`: "plan" when the turn ran on the Claude subscription
# (ESTATE_PROVIDER=claude-plan, estate/loop/plan_route.py), whose model calls
# cost $0 of API spend; "api" for every other provider.
ROUTES = ("plan", "api")
MODEL_KEYS = ("id", "in", "out", "usd", "estimate", "calls")
TOOL_KEYS = ("tool", "provider", "usd", "status")
MEMORY_KEYS = ("searches", "used", "kept", "report")
SEARCH_KEYS = ("tool", "found", "trace_id")
# `sent`: True when Shared Memory took the fact, False when it did not, None
# when no Shared Memory is connected (estate/memory/consolidation.py).
KEPT_KEYS = ("memory_id", "sent")

# The Shared Memory tools whose results are counted as searches, not tools.
# The loop names an MCP tool <server>_<tool>.
SEARCH_TOOLS = {"shared_memory_memory_search": "memory_search",
                "shared_memory_memory_recall": "memory_recall"}

_ID = re.compile(r"[A-Za-z0-9_.:-]{1,80}")
_NAME = re.compile(r"[A-Za-z0-9_.-]{1,64}")
# A provider name comes out of a tool's own answer, so it is held to the
# shape of one ("tomba", "PredictLeads") and kept far shorter than any key.
_PROVIDER = re.compile(r"[A-Za-z][A-Za-z0-9 _.-]{0,23}")


def _id(value) -> str | None:
    """An id copied into the receipt, or None when it is not id-shaped."""
    return value if isinstance(value, str) and _ID.fullmatch(value) else None


def _name(value, pattern: re.Pattern = _NAME) -> str:
    return value if isinstance(value, str) and pattern.fullmatch(value) else ""


def _json(text) -> dict | None:
    try:
        out = json.loads(text) if isinstance(text, str) else None
    except ValueError:
        return None
    return out if isinstance(out, dict) else None


def _status(output) -> str:
    low = (output if isinstance(output, str) else "").lower()
    return "error" if ("failed" in low or "timed out" in low or low.startswith("error")) else "ok"


def tool_cost(event: dict) -> tuple[float, str] | None:
    """(dollars, provider) when a tool's result names what it cost, as treg's
    call does (through the hosted relay too), else None. A named provider wins
    over the endpoint's first segment ("tomba.email.find" -> "tomba"). The
    same rule render.js's toolCost used before the receipt moved it here."""
    out = _json(event.get("output"))
    if out is None:
        return None
    usd = out.get("cost_usd")
    if isinstance(usd, bool) or not isinstance(usd, int | float) or not usd >= 0:
        return None
    args = event.get("args") if isinstance(event.get("args"), dict) else {}
    endpoint = (out.get("endpoint_id") or out.get("endpoint")
                or args.get("endpoint_id") or args.get("endpoint") or "")
    provider = (_name(out.get("provider"), _PROVIDER)
                or _name(str(endpoint).split(".")[0], _PROVIDER))
    return float(usd), provider


def _search(tool: str, event: dict) -> dict:
    out = _json(event.get("output"))
    entries = out.get("entries") if out else None
    return {"tool": tool,
            "found": len(entries) if isinstance(entries, list) else None,
            "trace_id": _id(out.get("retrieval_trace_id")) if out else None}


def build(events: list[tuple[str, dict]], *, turn_id: str, model: str, provider: str,
          default_model: str, used: int = 0, charges: dict | None = None,
          route: str = "api", routing: dict | None = None, cache: dict | None = None) -> dict:
    """One receipt from a turn's (kind, event) pairs, in the order they came.

    `model` is the id that answered (the small model on a quick graph turn),
    `default_model` the one a loop `llm` event that names none was sent to,
    and `used` how many memories went into the prompt. `charges` is the
    metering proxy's answer for this turn, or None. `route` is "plan" or
    "api" (plan_route.route_of); anything else reads as "api". `cache` is
    {model id: {"read", "write"}}, the plan turn's cache tokens per model
    (corpus.Episode.cache_tokens), or None when unknown."""
    tokens_in = tokens_out = 0
    usd = 0.0
    by_model: dict[str, list[int]] = {}
    calls: dict[str, int] = {}
    tools: list[dict] = []
    searches: list[dict] = []
    kept: list[dict] = []
    tainted: list[str] = []
    report = None
    retries, fallback = 0, None
    channel = None
    for kind, ev in events:
        if not isinstance(ev, dict):
            continue
        if kind == "channel":
            trust = ev.get("trust")
            channel = {"name": _name(ev.get("channel")) or "unknown",
                       "trust": trust if trust in ("owner-mac", "owner-phone") else "external",
                       "person": _name(ev.get("person"))}
        elif kind == "retry":
            retries += 1
        elif kind == "fallback":
            fallback = {"from": str(ev.get("from") or "")[:80], "to": str(ev.get("to") or "")[:80]}
        elif kind == "taint":
            source = _name(ev.get("source"))
            if source and source not in tainted:
                tainted.append(source)
        elif kind == "llm":
            usage = ev.get("usage") if isinstance(ev.get("usage"), dict) else {}
            n_in, n_out = (max(int(usage.get(k) or 0), 0) for k in ("in", "out"))
            call_model = ev.get("model") or default_model or ""
            p_in, p_out = price_for(provider, call_model)
            tokens_in, tokens_out = tokens_in + n_in, tokens_out + n_out
            usd += n_in / 1e6 * p_in + n_out / 1e6 * p_out
            sums = by_model.setdefault(str(call_model)[:80], [0, 0])
            sums[0], sums[1] = sums[0] + n_in, sums[1] + n_out
            call_kind = _name(ev.get("kind")) or "loop"
            calls[call_kind] = calls.get(call_kind, 0) + 1
        elif kind == "tool":
            name = ev.get("tool") if isinstance(ev.get("tool"), str) else ""
            if name in SEARCH_TOOLS:
                searches.append(_search(SEARCH_TOOLS[name], ev))
                continue
            cost = tool_cost(ev)
            tools.append({"tool": _name(name) or "tool",
                          "provider": cost[1] if cost else "",
                          "usd": round(cost[0], 6) if cost else None,
                          "status": _status(ev.get("output"))})
        elif kind == "consolidation":
            kept = [{"memory_id": _id(k.get("memory_id")),
                     "sent": k.get("sent") if isinstance(k.get("sent"), bool) else None}
                    for k in (ev.get("kept") or []) if isinstance(k, dict)]
        elif kind == "report":
            report = _id(ev.get("memory_id"))

    # A plan turn's $0 is exact: its calls are billed to the subscription.
    route = route if route in ROUTES else "api"
    estimate = route != "plan"
    credits = None
    if isinstance(charges, dict):
        exact = charges.get("model_usd")
        if isinstance(exact, int | float) and not isinstance(exact, bool) and exact >= 0:
            usd, estimate = float(exact), False
        got = charges.get("credits")
        if isinstance(got, int) and not isinstance(got, bool) and got >= 0:
            credits = got
    model_usd = round(usd, 6)
    total = model_usd + sum(t["usd"] for t in tools if t["usd"] is not None)
    api_eq = _api_equivalent(by_model, cache) if route == "plan" and by_model else None
    return {
        "turn_id": _id(turn_id) or "",
        "route": route,
        # the configured model id, never text from a tool or the model
        "model": {"id": str(model or "")[:80],
                  "in": tokens_in, "out": tokens_out, "usd": model_usd,
                  "estimate": estimate,
                  "calls": [{"kind": k, "n": n} for k, n in calls.items()]},
        "tools": tools,
        "memory": {"searches": searches, "used": max(int(used or 0), 0),
                   "kept": kept, "report": report},
        "total_usd": round(total, 6),
        "credits": credits,
        "routing": dict(routing) if isinstance(routing, dict) else None,
        "tainted": tainted,
        "retry": {"retries": retries, "fallback": fallback},
        "channel": channel,
        "api_equivalent": api_eq,
    }


def _api_equivalent(by_model: dict[str, list[int]], cache: dict | None) -> dict:
    """The plan turn priced at list price, per model, then summed. On the plan
    route a call's "in" already holds its cache reads and writes
    (plan_route._usage sums them in), so they are taken out of "in" once and
    priced at their own rates: every input token is counted exactly once."""
    cache = cache if isinstance(cache, dict) else {}
    estimates = []
    for model, (n_in, n_out) in by_model.items():
        seen = cache.get(model) if isinstance(cache.get(model), dict) else {}
        read = min(max(int(seen.get("read") or 0), 0), n_in)
        write = min(max(int(seen.get("write") or 0), 0), n_in - read)
        estimates.append(api_equivalent(model, {"in": n_in - read - write, "out": n_out,
                                                "cache_read": read, "cache_write": write}))
    return combine(estimates)
