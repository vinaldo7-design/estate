"""Dashboard v2, the read side: what the context ledger, skill trace, memory
ledger, gate audit, search and cost-by-block views are drawn from.

Everything here reads what a turn already wrote: the day's trace, the
manifest stream beside it (estate/ops/manifest.py), the chat log and the
skill_miss table. Nothing here calls a model, and nothing here writes except
`set_skill_miss`, which is Vinay flagging a skill by hand.

Every "why" a view shows is a field one of those writers recorded when the
code ran: a block's `rule`, a filter's `reason`, the gate's own `reason`. No
function in this file composes an explanation.
"""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from pathlib import Path

from estate import db
from estate.memory import consolidation
from estate.ops import manifest, observability
from estate.ops.pricing import price_for

# The cost chart draws this many of the newest turns.
SERIES_TURNS = 40
# The words a kept fact shares with a source turn are counted on words of this
# length or more, the same floor the skill matcher uses.
_WORD = re.compile(r"[a-z0-9]{3,}")


# ---------------------------------------------------------------------------
# Manifests
# ---------------------------------------------------------------------------


def read_manifests(home: Path) -> list[dict]:
    """Every context manifest under traces/manifests, oldest first."""
    out = []
    for path in sorted((Path(home) / "traces" / "manifests").glob("*.jsonl")):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for line in lines:
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(ev, dict) and isinstance(ev.get("blocks"), list):
                out.append(ev)
    return out


def _is_loop(call: dict) -> bool:
    return call.get("kind") in manifest.LOOP_KINDS


def _tokens(blocks: list[dict]) -> int:
    return sum(int(b.get("tokens") or 0) for b in blocks)


def with_stable_prefix(manifests: list[dict]) -> list[dict]:
    """Each loop call with its stable prefix: the leading blocks that are
    byte-for-byte the blocks the previous loop call led with, in this turn or
    the one before. It is what a prompt cache could reuse. Calls to
    Anthropic's own API ask for caching (decision 0025) and other routes do
    not, so this is a count of what could be reused, not a saving."""
    out, previous = [], None
    for call in manifests:
        call = dict(call)
        if _is_loop(call):
            ids = [b.get("block_id") for b in call.get("blocks", [])]
            run = 0
            if previous is not None:
                for mine, theirs in zip(ids, previous, strict=False):
                    if mine != theirs:
                        break
                    run += 1
            call["stable_prefix_blocks"] = run
            call["stable_prefix_tokens"] = _tokens(call.get("blocks", [])[:run])
            previous = ids
        out.append(call)
    return out


def _position(block: dict) -> tuple:
    """Where a block sits in its request. A message block keeps its place for
    the whole turn, because the loop only ever appends to `messages`."""
    if block.get("slot") == "messages":
        return ("messages", block.get("msg"), block.get("part"))
    return (block.get("slot"), block.get("block_id"))


def call_diff(previous: dict, call: dict) -> tuple[dict, list[str]]:
    """What changed between two consecutive loop calls of one turn, and each
    of the later call's blocks marked stable, appended or trimmed.

    A block is stable when the same text sits in the same place, trimmed when
    its place held a longer tool result before (the block's own `rule` names
    the trim step that cut it), and appended otherwise. A block of the
    earlier call that is in neither group was dropped."""
    system_left = Counter(b.get("block_id") for b in previous.get("blocks", [])
                          if b.get("slot") != "messages")
    at = {_position(b): b for b in previous.get("blocks", []) if b.get("slot") == "messages"}
    states, appended, trimmed, kept_ids = [], [], [], set()
    stable_tokens = 0
    for index, block in enumerate(call.get("blocks", [])):
        row = {"index": index, "block_id": block.get("block_id"), "type": block.get("type"),
               "rule": block.get("rule"), "tokens": int(block.get("tokens") or 0)}
        if block.get("slot") != "messages":
            if system_left[block.get("block_id")] > 0:
                system_left[block.get("block_id")] -= 1
                states.append("stable")
                stable_tokens += row["tokens"]
            else:
                states.append("appended")
                appended.append(row)
            continue
        before = at.get(_position(block))
        if before is None:
            states.append("appended")
            appended.append(row)
        elif before.get("block_id") == block.get("block_id"):
            kept_ids.add(id(before))
            states.append("stable")
            stable_tokens += row["tokens"]
        else:
            kept_ids.add(id(before))
            detail = block.get("rule_detail") or {}
            states.append("trimmed")
            trimmed.append({**row, "tool": detail.get("tool", ""),
                            "before_block_id": before.get("block_id"),
                            "before_chars": int(before.get("chars") or 0),
                            "after_chars": int(block.get("chars") or 0),
                            "before_tokens": int(before.get("tokens") or 0)})
    dropped = []
    for block in previous.get("blocks", []):
        if block.get("slot") == "messages":
            gone = id(block) not in kept_ids
        else:
            gone = system_left[block.get("block_id")] > 0
            if gone:
                system_left[block.get("block_id")] -= 1
        if gone:
            dropped.append({"block_id": block.get("block_id"), "type": block.get("type"),
                            "rule": block.get("rule"), "tokens": int(block.get("tokens") or 0)})
    diff = {
        "from_call": previous.get("call_index"), "to_call": call.get("call_index"),
        "before_total": int(previous.get("input_total") or 0),
        "after_total": int(call.get("input_total") or 0),
        "stable_tokens": stable_tokens,
        "appended": appended, "appended_tokens": sum(r["tokens"] for r in appended),
        "trimmed": trimmed,
        "trimmed_saved_tokens": sum(r["before_tokens"] - r["tokens"] for r in trimmed),
        "dropped": dropped, "dropped_tokens": sum(r["tokens"] for r in dropped),
    }
    return diff, states


def _call_usd(call: dict, provider: str) -> dict:
    """List-price dollars for one recorded call, input and output apart."""
    p_in, p_out = price_for(call.get("provider") or provider or "", call.get("model") or "")
    usage = call.get("usage") or {}
    usd_in = int(call.get("input_total") or 0) / 1e6 * p_in
    usd_out = int(usage.get("output_tokens") or 0) / 1e6 * p_out
    return {"usd_in": round(usd_in, 6), "usd_out": round(usd_out, 6),
            "usd": round(usd_in + usd_out, 6), "price_in": p_in, "price_out": p_out}


def turn_calls(manifests: list[dict], turn_id: str, provider: str = "") -> list[dict]:
    """One turn's model calls in the order they ran, each with its cost, its
    stable prefix and, for a loop call after the first, the diff against the
    loop call before it."""
    calls = sorted((c for c in with_stable_prefix(manifests) if c.get("turn_id") == turn_id),
                   key=lambda c: c.get("call_index") or 0)
    previous = None
    for call in calls:
        call.update(_call_usd(call, provider))
        call["blocks"] = [dict(b) for b in call.get("blocks", [])]
        call["diff"] = None
        if _is_loop(call):
            if previous is not None:
                call["diff"], states = call_diff(previous, call)
                for block, state in zip(call["blocks"], states, strict=True):
                    block["state"] = state
            previous = call
    return calls


# ---------------------------------------------------------------------------
# One turn (context ledger, skill trace, gate audit, exit reason)
# ---------------------------------------------------------------------------


def _turns(home: Path) -> tuple[list[dict], list[dict]]:
    events, _, _ = observability.read_events(Path(home))
    return events, observability.group_turns(events)


def _first(events: list[dict], kind: str) -> dict | None:
    return next((e for e in events if e.get("type") == kind), None)


def skill_match_of(home: Path, events: list[dict]) -> dict | None:
    """The turn's skill_match event, with each skill's description filled in
    from the skill files when the trace kept only its name. Older traces that
    carry the description keep their own."""
    event = _first(events, "skill_match")
    if not event or all(s.get("description") for s in event.get("skills", [])):
        return event
    from estate.memory import bundled_skill_dirs  # noqa: PLC0415
    from estate.memory.procedural.loader import SkillLoader  # noqa: PLC0415

    try:
        known = {s.name: s.description for s in SkillLoader([*bundled_skill_dirs(), home / "skills"]).skills}
    except Exception:
        logging.getLogger(__name__).exception("could not read the skills to describe a skill_match")
        known = {}
    return {**event, "skills": [s if s.get("description") else {**s, "description": known.get(s.get("name"), "")}
                                for s in event.get("skills", [])]}


def _gate(events: list[dict]) -> dict | None:
    """The retrieval gate's verdict for a turn, with what it led to: the
    memory that was injected on a yes, or the shadow search on a no."""
    gate = _first(events, "gate")
    if gate is None:
        return None
    retrieve = gate.get("decision") == "retrieve"
    found = _first(events, "gate_retrieved" if retrieve else "gate_shadow") or {}
    return {
        "decision": gate.get("decision"), "retrieve": retrieve, "reason": gate.get("reason"),
        # decision 0019: "rule", "cache" or "model"; a turn before it was the model
        "by": gate.get("by") or "model", "window": gate.get("window"),
        "query": found.get("query"), "query_from": found.get("query_from"),
        "top_k": found.get("top_k"),
        "facts": found.get("facts") or [], "episodes": found.get("episodes") or [],
        "injected": bool(found.get("injected")), "recorded": bool(found),
        "slot_gate": found.get("slot_gate"), "slot": found.get("slot") or [],
        "shadow_ran": found.get("ran"), "shadow_skipped": found.get("skipped") or "",
    }


def _ablations(home: Path, turn_id: str) -> list[dict]:
    out = []
    for path in sorted((Path(home) / "traces" / "ablations").glob("*.jsonl")):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for line in lines:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and row.get("turn_id") == turn_id:
                out.append(row)
    return out


def turn_context(home: Path, turn_id: str, provider: str = "", model: str = "") -> dict:
    """Everything the turn view draws for one turn."""
    home = Path(home)
    _, turns = _turns(home)
    turn = next((t for t in turns if t.get("turn_id") == turn_id), None)
    if turn is None or not turn_id:
        return {"turn_id": turn_id, "found": False}
    built = observability.build_turn(turn, observability.mcp_servers(home), provider, model)
    calls = turn_calls(read_manifests(home), turn_id, provider)
    return {
        "turn_id": turn_id, "found": True,
        "turn": {**built, "user_message": turn.get("user_message") or "",
                 "reply": turn.get("reply") or ""},
        "exit": built["exit"],
        "recorded": bool(calls),
        "calls": calls,
        "chars_per_token": manifest.CHARS_PER_TOKEN,
        "skill_match": skill_match_of(home, turn["events"]),
        "gate": _gate(turn["events"]),
        "consolidation": _first(turn["events"], "consolidation"),
        "misses": [m["skill"] for m in skill_misses(home)["misses"] if m["turn_id"] == turn_id],
        "ablations": _ablations(home, turn_id),
    }


def _signals(home: Path) -> tuple[dict[str, str], Counter]:
    """Decision 0013: the owner's thumbs per turn id (the training record) and
    the approvals declined per turn id. Each read fails to nothing: a missing
    store is no signal, and the approvals store is never created by a read."""
    from estate.ops import corpus

    try:
        thumbs = corpus.thumbs(home)
    except Exception:
        thumbs = {}
    declined: Counter = Counter()
    if (home / "approvals.db").exists():
        try:
            from estate.runtime import approvals, redraft

            declined.update(r.get("turn_id") or "" for r in approvals.Store(home).all(limit=10000)
                            if r.get("status") == "declined" and not redraft.withdrawn(r))
        except Exception as exc:   # the ledger still draws, without decline counts
            logging.getLogger(__name__).warning("declined writes could not be counted: %s: %s",
                                                type(exc).__name__, exc)
    return thumbs, declined


def loop_guard_hits(events: list[dict]) -> int:
    """Tool calls in a turn the loop guard refused (decision 0010)."""
    from estate.runtime import loop_guard

    head = loop_guard.REFUSAL.split(":", 1)[0]
    return sum(1 for ev in events if ev.get("type") == "tool" and str(ev.get("output") or "").startswith(head))


def turn_list(home: Path, provider: str = "", model: str = "", limit: int = 100) -> dict:
    """The newest turns, one row each, for the Turns page: what was asked, why
    the loop stopped, the gate's verdict and how many calls were recorded,
    and four failure signals (decision 0013): loop-guard refusals, failed tool
    calls, approvals declined and the owner's thumb."""
    home = Path(home)
    _, turns = _turns(home)
    thumbs, declined = _signals(home)
    by_turn: dict[str, list[dict]] = {}
    for call in read_manifests(home):
        by_turn.setdefault(call.get("turn_id") or "", []).append(call)
    servers = observability.mcp_servers(home)
    rows = []
    for turn in turns[::-1][:limit]:
        built = observability.build_turn(turn, servers, provider, model)
        calls = by_turn.get(turn.get("turn_id") or "", [])
        loop = [c for c in calls if _is_loop(c)]
        gate = _first(turn["events"], "gate")
        types = Counter()
        for block in (max(loop, key=lambda c: c.get("input_total") or 0)["blocks"] if loop else []):
            types[block.get("type")] += int(block.get("tokens") or 0)
        rows.append({
            "turn_id": built["turn_id"], "ts": built["ts"], "user_message": built["user_message"],
            # decision 0072 stamps the agent on every line; older lines are Alfred's
            "agent": next((e.get("agent") for e in turn["events"] if e.get("agent")), "alfred"),
            "exit": built["exit"], "gate": gate.get("decision") if gate else None,
            "calls": len(calls), "loop_calls": len(loop), "recorded": bool(calls),
            "tokens_in": built["tokens_in"], "tokens_out": built["tokens_out"],
            "usd": built["usd"], "latency_ms": built["latency_ms"],
            "unfinished": built["unfinished"],
            "loop_guard": loop_guard_hits(turn["events"]),
            "tool_errors": len(built["errors"]),
            "declined": declined.get(built["turn_id"], 0),
            "thumb": thumbs.get(built["turn_id"]),
            "config_hash": turn.get("config_hash"),
            # the largest loop call's blocks by type: the row's small bar
            "peak": dict(types), "peak_total": sum(types.values()),
            "skills": [s.get("name") for s in (_first(turn["events"], "skill_match") or {})
                       .get("skills", []) if s.get("loaded")],
        })
    return {"turns": rows, "total": len(turns)}


# ---------------------------------------------------------------------------
# Memory ledger
# ---------------------------------------------------------------------------


def _meta(row) -> dict:
    try:
        meta = json.loads(row["meta"]) if row["meta"] else {}
    except (TypeError, ValueError):
        meta = {}
    return meta if isinstance(meta, dict) else {}


def _exchanges(rows) -> list[dict]:
    """Chat rows paired into exchanges: a user row and the assistant row that
    answered it. The assistant row's meta holds the turn id."""
    out, current = [], None
    for row in rows:
        if row["role"] == "user":
            current = {"row_ids": [row["id"]], "user": row["content"] or "", "assistant": "",
                       "turn_id": None, "at": row["created_at"]}
            out.append(current)
        else:
            if current is None or current["assistant"]:
                current = {"row_ids": [], "user": "", "assistant": "", "turn_id": None,
                           "at": row["created_at"]}
                out.append(current)
            current["row_ids"].append(row["id"])
            current["assistant"] = row["content"] or ""
            current["turn_id"] = _meta(row).get("turn_id")
    return out


def _words(text: str) -> set[str]:
    return set(_WORD.findall((text or "").lower()))


def _source_turns(conn, event: dict, messages: dict[str, str]) -> list[dict]:
    """The exchanges one consolidation read, from the chat rows it names. When
    the rows are gone (the chat log was cleared), the turn ids the event kept
    and each turn's message from the trace stand in."""
    ids = [i for i in event.get("row_ids") or [] if isinstance(i, int)]
    rows = []
    if ids:
        marks = ",".join("?" * len(ids))
        rows = conn.execute(
            f"SELECT id, role, content, meta, created_at FROM chat_log "   # noqa: S608
            f"WHERE id IN ({marks}) ORDER BY id", ids).fetchall()
    sources = _exchanges(rows)
    known = [t for t in event.get("turn_ids") or [] if t]
    # the batch's last turn had no turn id on its chat row when the event was
    # written; the tracer put the running turn last in `turn_ids`
    missing = [s for s in sources if not s["turn_id"]]
    spare = [t for t in known if t not in {s["turn_id"] for s in sources}]
    for source, turn_id in zip(missing[::-1], spare[::-1], strict=False):
        source["turn_id"] = turn_id
    if not sources:
        sources = [{"row_ids": [], "user": messages.get(t, ""), "assistant": "", "turn_id": t,
                    "at": None, "from_trace": True} for t in known]
    return sources


def _with_overlap(proposed: list[dict], sources: list[dict]) -> list[dict]:
    """Each kept fact with the words it shares with each source exchange. The
    summariser read the whole batch in one call and did not say which turn a
    fact came from, so this is the dashboard counting shared words, not a
    record of where the fact came from."""
    out = []
    for fact in proposed:
        fact = dict(fact)
        if fact.get("verdict") == "kept":
            words = _words(f"{fact.get('subject', '')} {fact.get('content', '')}")
            fact["overlap"] = [
                {"turn_id": s.get("turn_id"),
                 "words": sorted(words & _words(f"{s.get('user', '')} {s.get('assistant', '')}"))}
                for s in sources]
        out.append(fact)
    return out


def memory_ledger(home: Path, every_n: int) -> dict:
    """The pending counter and every consolidation the traces hold, newest
    first. `every_n` is settings.consolidate_every."""
    home = Path(home)
    events, turns = _turns(home)
    messages = {t.get("turn_id") or "": t.get("user_message") or "" for t in turns}
    conn = db.connect(home)
    try:
        pending_rows = conn.execute(
            "SELECT id, role, content, meta, created_at FROM chat_log "
            "WHERE consolidated = 0 ORDER BY id").fetchall()
        stored = {r["id"] for r in conn.execute("SELECT id FROM facts").fetchall()}
        batches = []
        for event in events:
            if event.get("type") != "consolidation":
                continue
            sources = _source_turns(conn, event, messages)
            proposed = _with_overlap(event.get("proposed") or [], sources)
            counts = Counter(p.get("filter") or "kept" for p in proposed)
            batches.append({
                "ts": event.get("ts"), "turn_id": event.get("turn_id"),
                "detailed": "proposed" in event,
                "exchanges": event.get("exchanges"), "every_n": event.get("every_n"),
                "sources": sources, "proposed": proposed,
                "filters_run": event.get("filters_run"),
                "kept": [p for p in proposed if p.get("verdict") == "kept"],
                "new_facts": event.get("new_facts", 0),
                "counts": dict(counts),
                "still_stored": [i for i in event.get("kept_ids") or [] if i in stored],
                "episode": event.get("episode") or "", "episode_id": event.get("episode_id"),
            })
    finally:
        conn.close()
    pending = _exchanges(pending_rows)
    every = max(int(every_n or 0), 1)
    return {
        # consolidation.kept_if_due runs when this many chat rows wait: two a turn
        "pending": {"exchanges": len(pending_rows) // 2, "rows": len(pending_rows),
                    "every": every, "left": max(every - len(pending_rows) // 2, 0),
                    "turns": pending},
        "filters": [{"filter": name, "reason": reason}
                    for name, reason in consolidation.REASONS.items()],
        "passed": consolidation.PASSED,
        "consolidations": batches[::-1],
    }


# ---------------------------------------------------------------------------
# Gate audit
# ---------------------------------------------------------------------------


def gate_audit(home: Path, window: str = "all") -> dict:
    """Every turn's retrieval-gate verdict in the window, newest first, with
    what a yes injected and what a no would have found."""
    window = window if window in observability.WINDOWS else "all"
    start = observability.window_start(window)
    _, turns = _turns(Path(home))
    rows = []
    for turn in turns[::-1]:
        if not observability._in_window(turn, start):
            continue
        gate = _gate(turn["events"])
        rows.append({"turn_id": turn.get("turn_id"), "ts": turn.get("ts"),
                     "user_message": turn.get("user_message") or "", "gate": gate})
    gated = [r["gate"] for r in rows if r["gate"]]
    no = [g for g in gated if not g["retrieve"]]
    return {
        "window": window,
        "summary": {
            "turns": len(rows), "gated": len(gated),
            "yes": len(gated) - len(no), "no": len(no),
            "no_with_shadow": sum(1 for g in no if g["recorded"]),
            # a "no" whose shadow search still found something: a possible miss
            "no_with_hits": sum(1 for g in no if g["facts"] or g["episodes"]),
            "yes_empty": sum(1 for g in gated if g["retrieve"] and g["recorded"]
                             and not (g["facts"] or g["episodes"])),
            **{f"by_{by}": sum(1 for g in gated if g["by"] == by)
               for by in ("rule", "cache", "model")},
        },
        "accuracy": gate_accuracy(Path(home)),
        "turns": rows,
    }


def gate_accuracy(home: Path) -> dict:
    """Decision 0019: the gate against its labelled set. The rule path is
    computed here; the model path is the last judge run's number
    (evals/judge/test_retrieval_gate_accuracy.py), or None before one ran."""
    from estate.memory.retrieval_gate import rule_accuracy

    model = None
    try:
        model = json.loads((Path(home) / "self" / "gate_accuracy.json").read_text())
    except (OSError, ValueError):
        pass
    return {"rule": rule_accuracy(), "model": model if isinstance(model, dict) else None}


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def search_audit(home: Path, window: str = "all") -> dict:
    """Every search_route event in the window, newest first, with the turn it
    ran in. The summary counts which backend answered, how many searches
    needed a fallback, and reads Tavily's bench and this month's credits from
    <home>/search_state.json (estate/tools/search.py)."""
    from estate.tools import search  # noqa: PLC0415 -- the tool's own state reader

    window = window if window in observability.WINDOWS else "all"
    start = observability.window_start(window)
    events, _, _ = observability.read_events(Path(home))
    rows, turn = [], {}
    for ev in events:
        kind = ev.get("type")
        if kind == "turn_start":
            turn = {"turn_id": ev.get("turn_id") or "", "user_message": ev.get("user_message") or ""}
        elif kind == "turn_end":
            turn = {}
        elif kind == "search_route" and observability._in_window(ev, start):
            attempts = [a for a in ev.get("attempts") or [] if isinstance(a, dict)]
            won = next((a for a in attempts if a.get("status") == "answered"), None)
            # The tracer stamps the turn id; a search outside a turn (the
            # gather workflow) has none, and its row links nowhere.
            turn_id = ev.get("turn_id") or turn.get("turn_id") or None
            rows.append({
                "ts": ev.get("ts"), "turn_id": turn_id,
                "user_message": turn.get("user_message", "") if turn_id == turn.get("turn_id") else "",
                "query": ev.get("query") or "", "kind": ev.get("kind") or "general",
                "time_range": ev.get("time_range"), "backend": ev.get("backend"),
                "winner": ev.get("winner"), "decided_by": (won or {}).get("decided_by"),
                "credits": ev.get("credits") or 0, "attempts": attempts,
            })
    rows.reverse()
    by_winner = Counter(r["winner"] or "none" for r in rows)
    state = search.read_state(Path(home))["tavily"]
    return {
        "window": window,
        "summary": {
            "searches": len(rows),
            "by_winner": {name: by_winner.get(name, 0) for name in (*search.DEFAULT_ORDER, "none")},
            "share": {name: _share(by_winner.get(name, 0), len(rows))
                      for name in (*search.DEFAULT_ORDER, "none")},
            "fallbacks": sum(1 for r in rows if r["decided_by"] == "fallback"),
            "overrides": sum(1 for r in rows if r["backend"]),
            "credits_window": sum(r["credits"] for r in rows),
            "tavily": state,
        },
        "searches": rows,
    }


# ---------------------------------------------------------------------------
# Cost by block
# ---------------------------------------------------------------------------


def _share(part: float, whole: float) -> float:
    return round(part / whole, 4) if whole else 0.0


def cost_blocks(home: Path, provider: str = "", window: str = "all") -> dict:
    """Where the input tokens went across every recorded call in the window:
    by block type, by rule and by kind of call, in tokens and list-price
    dollars, with the stable prefix and the cache figures for loop calls."""
    window = window if window in observability.WINDOWS else "all"
    start = observability.window_start(window)
    calls = [c for c in with_stable_prefix(read_manifests(Path(home)))
             if observability._in_window(c, start)]
    by_type: dict[str, dict] = {}
    by_rule: dict[str, dict] = {}
    by_kind: dict[str, dict] = {}
    series: dict[str, dict] = {}
    total = {"input_tokens": 0, "output_tokens": 0, "usd_in": 0.0, "usd_out": 0.0, "calls": 0}
    loop = {"input_tokens": 0, "stable_prefix_tokens": 0, "stable_prefix_usd": 0.0,
            "cache_read_tokens": 0, "cache_creation_tokens": 0, "calls": 0}
    residuals = []
    budgets: dict[str, dict] = {}
    budget_turns: set = set()
    for call in calls:
        cost = _call_usd(call, provider)
        usage = call.get("usage") or {}
        total["calls"] += 1
        total["input_tokens"] += int(call.get("input_total") or 0)
        total["output_tokens"] += int(usage.get("output_tokens") or 0)
        total["usd_in"] += cost["usd_in"]
        total["usd_out"] += cost["usd_out"]
        kind = by_kind.setdefault(call.get("kind") or "", {"calls": 0, "tokens": 0, "usd": 0.0,
                                                           "output_tokens": 0})
        kind["calls"] += 1
        kind["tokens"] += int(call.get("input_total") or 0)
        kind["output_tokens"] += int(usage.get("output_tokens") or 0)
        kind["usd"] += cost["usd_in"]
        if call.get("scaled") and call.get("input_total"):
            residuals.append(abs(int(call.get("residual") or 0)) / call["input_total"])
        point = series.setdefault(call.get("turn_id") or "", {
            "turn_id": call.get("turn_id"), "ts": call.get("ts"), "tokens": 0, "by_type": {}})
        for block in call.get("blocks", []):
            tokens = int(block.get("tokens") or 0)
            usd = tokens / 1e6 * cost["price_in"]
            for table, key in ((by_type, block.get("type") or ""), (by_rule, block.get("rule") or "")):
                row = table.setdefault(key, {"tokens": 0, "usd": 0.0, "blocks": 0,
                                             "type": block.get("type") or ""})
                row["tokens"] += tokens
                row["usd"] += usd
                row["blocks"] += 1
                if (block.get("type") or "") not in row.setdefault("types", []):
                    row["types"].append(block.get("type") or "")
            point["tokens"] += tokens
            point["by_type"][block.get("type") or ""] = (
                point["by_type"].get(block.get("type") or "", 0) + tokens)
        if _is_loop(call) and call.get("turn_id") not in budget_turns:
            # decision 0018: each block's cap against what it asked for,
            # once a turn (every loop call of a turn sends the same parts)
            budget_turns.add(call.get("turn_id"))
            for b in call.get("budgets") or []:
                row = budgets.setdefault(b.get("name", ""), {
                    "name": b.get("name", ""), "cap": 0, "turns": 0, "largest": 0,
                    "total": 0, "turns_cut": 0})
                used = int(b.get("used") or 0)
                row.update(cap=int(b.get("cap") or 0), turns=row["turns"] + 1,
                           largest=max(row["largest"], used), total=row["total"] + used,
                           turns_cut=row["turns_cut"] + bool(b.get("cut_chars")))
        if _is_loop(call):
            loop["calls"] += 1
            loop["input_tokens"] += int(call.get("input_total") or 0)
            loop["stable_prefix_tokens"] += int(call.get("stable_prefix_tokens") or 0)
            loop["stable_prefix_usd"] += (int(call.get("stable_prefix_tokens") or 0) / 1e6
                                          * cost["price_in"])
            loop["cache_read_tokens"] += int(usage.get("cache_read_input_tokens") or 0)
            loop["cache_creation_tokens"] += int(usage.get("cache_creation_input_tokens") or 0)

    def table(rows: dict[str, dict], name: str) -> list[dict]:
        return sorted(({name: key, **row, "usd": round(row["usd"], 6),
                        "share": _share(row["tokens"], total["input_tokens"])}
                       for key, row in rows.items()), key=lambda r: -r["tokens"])

    residuals.sort()
    return {
        "window": window,
        "total": {**total, "usd_in": round(total["usd_in"], 6),
                  "usd_out": round(total["usd_out"], 6),
                  "usd": round(total["usd_in"] + total["usd_out"], 6), "turns": len(series)},
        "by_type": table(by_type, "type"),
        "by_rule": table(by_rule, "rule"),
        "by_kind": table(by_kind, "kind"),
        "budgets": [{**{k: v for k, v in row.items() if k != "total"},
                     "average": round(row["total"] / row["turns"]) if row["turns"] else 0}
                    for row in sorted(budgets.values(), key=lambda r: -r["largest"])],
        "loop": {**loop, "stable_prefix_usd": round(loop["stable_prefix_usd"], 6),
                 "stable_prefix_share": _share(loop["stable_prefix_tokens"], loop["input_tokens"]),
                 # the API's own count of input tokens read from its cache
                 "cache_hit_rate": _share(loop["cache_read_tokens"], loop["input_tokens"]),
                 "caching_on": bool(loop["cache_read_tokens"] or loop["cache_creation_tokens"])},
        # how far the 4-characters-a-token estimate was from the provider's
        # count before scaling, as a share of the call's input: the median
        "residual_median": residuals[len(residuals) // 2] if residuals else None,
        "residual_calls": len(residuals),
        "series": list(series.values())[-SERIES_TURNS:],
        "block_types": list(manifest.BLOCK_TYPES),
    }


# ---------------------------------------------------------------------------
# Skill misses
# ---------------------------------------------------------------------------


UNUSED_DAYS = 30


def _turn_day(turn: dict) -> str:
    """The date (YYYY-MM-DD) a grouped turn ran, from its first stamped event."""
    ts = turn.get("ts") or next((e.get("ts") for e in turn.get("events", []) if e.get("ts")), "")
    return str(ts)[:10]


def skill_usage(home: Path, today: str | None = None) -> dict:
    """Decision 0021: each skill on disk, how often it loaded, how many of
    those turns went well (no thumbs down, no claim correction), and its last
    load. A skill with no load in UNUSED_DAYS is flagged `unused`; nothing is
    ever removed."""
    from datetime import date

    from estate.memory import bundled_skill_dirs
    from estate.memory.procedural.loader import SkillLoader

    home = Path(home)
    names = sorted({s.name for s in SkillLoader([*bundled_skill_dirs(), home / "skills"]).skills})
    rows = {n: {"skill": n, "loads": 0, "went_well": 0, "thumbs_down": 0, "corrected": 0,
                "last_loaded": None} for n in names}
    _, turns = _turns(home)
    thumbs, _ = _signals(home)
    for turn in turns:
        loaded = [s.get("name") for s in (_first(turn["events"], "skill_match") or {}).get("skills", [])
                  if s.get("loaded")]
        down = thumbs.get(turn.get("turn_id") or "") == "down"
        corrected = _first(turn["events"], "correction") is not None
        day = _turn_day(turn)
        for name in loaded:
            row = rows.setdefault(name, {"skill": name, "loads": 0, "went_well": 0, "thumbs_down": 0,
                                         "corrected": 0, "last_loaded": None, "gone": True})
            row["loads"] += 1
            row["thumbs_down"] += down
            row["corrected"] += corrected
            row["went_well"] += not (down or corrected)
            if day and (row["last_loaded"] or "") < day:
                row["last_loaded"] = day
    now = date.fromisoformat(today) if today else date.today()
    for row in rows.values():
        last = row["last_loaded"]
        row["days_since"] = (now - date.fromisoformat(last)).days if last else None
        row["unused"] = last is None or row["days_since"] >= UNUSED_DAYS
    out = sorted(rows.values(), key=lambda r: (-r["loads"], r["skill"]))
    return {"skills": out, "unused_days": UNUSED_DAYS,
            "unused": sum(1 for r in out if r["unused"] and not r.get("gone"))}


def skill_misses(home: Path) -> dict:
    """The miss list: every "this skill should have fired" flag, newest first."""
    conn = db.connect(Path(home))
    try:
        rows = conn.execute("SELECT id, turn_id, skill, message, score, terms, created_at "
                            "FROM skill_miss ORDER BY id DESC").fetchall()
    finally:
        conn.close()
    misses = []
    for row in rows:
        try:
            terms = json.loads(row["terms"] or "[]")
        except ValueError:
            terms = []
        misses.append({"id": row["id"], "turn_id": row["turn_id"], "skill": row["skill"],
                       "message": row["message"], "score": row["score"], "terms": terms,
                       "created_at": row["created_at"]})
    return {"misses": misses, "threshold": _threshold()}


def _threshold() -> int:
    from estate.memory.procedural.loader import MATCH_THRESHOLD  # noqa: PLC0415

    return MATCH_THRESHOLD


def set_skill_miss(home: Path, payload: dict) -> dict:
    """POST /api/skill-miss {turn_id, skill, flagged}. The message, score and
    matched words are read from the turn's own `skill_match` event, so a
    request cannot write text of its own into the list."""
    payload = payload if isinstance(payload, dict) else {}
    turn_id, skill = payload.get("turn_id"), payload.get("skill")
    if not isinstance(turn_id, str) or not isinstance(skill, str) or not turn_id or not skill:
        return {"error": "A skill miss needs a turn_id and a skill."}
    _, turns = _turns(Path(home))
    turn = next((t for t in turns if t.get("turn_id") == turn_id), None)
    event = _first(turn["events"], "skill_match") if turn else None
    row = next((s for s in (event or {}).get("skills", []) if s.get("name") == skill), None)
    if row is None:
        return {"error": "That turn has no match result for that skill."}
    conn = db.connect(Path(home))
    try:
        if payload.get("flagged", True):
            conn.execute(
                "INSERT OR IGNORE INTO skill_miss (turn_id, skill, message, score, terms) "
                "VALUES (?, ?, ?, ?, ?)",
                (turn_id, skill, event.get("message") or turn.get("user_message") or "",
                 row.get("score"), json.dumps(row.get("terms") or [])))
        else:
            conn.execute("DELETE FROM skill_miss WHERE turn_id = ? AND skill = ?",
                         (turn_id, skill))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "turn_id": turn_id, "skill": skill,
            "flagged": bool(payload.get("flagged", True)), **skill_misses(home)}
