"""What one of Fox's builds cost in tokens (decision 0126).

A job's report said its steps and minutes and never its tokens, though
tokens are what a build spends. Nothing new is recorded here: the figure is
put together from what the trace and the ledger already hold.

    Fox's own calls      usage.jsonl rows whose turn is one of the job's turns
                         (kind loop), found by the `job` on each turn_start
    his subagents        the same turns' rows of kind subagent
    summaries            rows of kind compact (decision 0121)
    tree workers         the trace's llm lines that carry the job and a worker

Rows written before 2026-12-11 counted a model call once per content block
(see docs/context/gotchas.md), so a run of rows with the same turn, kind and
input size is one call, and only the last of the run is counted.

Decision 0151 adds what the job store copies when work ends: `of` also says
the cached tokens, `slice_tokens` reads one slice's worker and reviewer rows
in its window, `job_tokens` reduces `of` to in, out, cached and calls, and
`used` is in minus cached plus out. Cached is None, not zero, when no counted
row carried it, since the ledger writes it only when it is above zero.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

PARTS = ("fox", "subagents", "workers", "summaries")


def _days(job: dict) -> list[str]:
    """The trace days a job can have lines in: from its creation to its last change."""
    def day(value) -> datetime | None:
        try:
            when = datetime.fromisoformat(str(value))
        except ValueError:
            return None
        return when if when.tzinfo else when.replace(tzinfo=UTC)
    first, last = day(job.get("created_at")), day(job.get("ended_at") or job.get("updated_at"))
    if first is None:
        return []
    last = max(last or first, first)
    # trace files are named by the local day
    first, last = first.astimezone(), last.astimezone()
    out, at = [], first.date()
    while at <= last.date() and len(out) < 14:
        out.append(at.isoformat())
        at += timedelta(days=1)
    return out


def _lines(path: Path):
    try:
        with path.open(encoding="utf-8") as f:
            for raw in f:
                try:
                    row = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    yield row
    except OSError:
        return


class _Calls:
    """Adds up model calls, counting once a call that was written once per
    content block. Rows of one stream (a worker, or a turn's own loop) with
    the same input size in a row are one call; streams interleave when
    workers run side by side, so each is followed on its own."""

    def __init__(self) -> None:
        self._last: dict[tuple, tuple[int, int, bool]] = {}

    def add(self, part: dict, stream: tuple, tokens_in: int, out: int,
            cached: int = 0, cached_seen: bool = False) -> None:
        """Count one row. `cached_seen` says the row carried a cached field;
        only then does the part gain "cached" and "cached_seen", and a call's
        cached is counted once however many rows it was written as."""
        seen = self._last.get(stream)
        if seen is not None and seen[0] == tokens_in:
            part["out"] += max(0, out - seen[1])
            done = seen[2]
            if cached_seen and not done:
                self._cached(part, cached)
                done = True
            self._last[stream] = (tokens_in, max(seen[1], out), done)
            return
        self._last[stream] = (tokens_in, out, cached_seen)
        part["in"] += tokens_in
        part["out"] += out
        part["calls"] += 1
        if cached_seen:
            self._cached(part, cached)

    @staticmethod
    def _cached(part: dict, cached: int) -> None:
        part["cached"] = part.get("cached", 0) + cached
        part["cached_seen"] = True


def _cached_of(holder: dict) -> tuple[int, bool]:
    """(cached, carried) from a ledger row or a trace line's usage."""
    if "cached" not in holder or holder.get("cached") is None:
        return 0, False
    try:
        return int(holder["cached"]), True
    except (TypeError, ValueError):
        return 0, False


def _total_cached(parts) -> int | None:
    seen = [p for p in parts if p.get("cached_seen")]
    return sum(p.get("cached", 0) for p in seen) if seen else None


def of(home: Path, job: dict) -> dict:
    """{"in", "out", "cached", "calls", "parts": {fox, subagents, workers, summaries}}
    for one job. All zero when the trace has nothing for it. "cached" is None
    when not one counted row carried it; a part gains "cached" only when one
    of its rows did (decision 0151)."""
    home, job_id = Path(home), str(job.get("id"))
    parts = {name: {"in": 0, "out": 0, "calls": 0} for name in PARTS}
    turns: set[str] = set()
    calls = _Calls()
    for day in _days(job):
        for e in _lines(home / "traces" / f"{day}.jsonl"):
            if str(e.get("job")) != job_id:
                continue
            if e.get("type") == "turn_start" and e.get("turn_id"):
                turns.add(e["turn_id"])
            elif e.get("type") == "llm" and e.get("worker"):
                usage = e.get("usage") or {}
                calls.add(parts["workers"], ("worker", e["worker"], e.get("model")),
                          int(usage.get("in") or 0), int(usage.get("out") or 0),
                          *_cached_of(usage if isinstance(usage, dict) else {}))
    if turns:
        kinds = {"loop": "fox", "final": "fox", "subagent": "subagents", "compact": "summaries"}
        for r in _lines(home / "usage.jsonl"):
            if r.get("turn_id") not in turns or r.get("kind", "loop") not in kinds:
                continue
            calls.add(parts[kinds[r.get("kind", "loop")]],
                      (r["turn_id"], r.get("kind"), r.get("subagent"), r.get("model")),
                      int(r.get("in") or 0), int(r.get("out") or 0), *_cached_of(r))
    cached = _total_cached(parts.values())
    for p in parts.values():
        p.pop("cached_seen", None)
    return {"in": sum(p["in"] for p in parts.values()), "out": sum(p["out"] for p in parts.values()),
            "cached": cached, "calls": sum(p["calls"] for p in parts.values()), "parts": parts}


def _when(value) -> datetime | None:
    """An aware time from an ISO string; a naive one is taken as UTC, as in `_days`."""
    try:
        when = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def slice_tokens(home: Path, name: str, started_at, ended_at) -> dict | None:
    """One slice's tokens (decision 0151): the usage.jsonl rows its worker and
    its reviewer wrote (`writer:<name>`, `writer:<name>-review`) between its
    start and its end, both included. {"in", "out", "cached", "calls"}, with
    "cached" None when no counted row carried it. None when no row matched,
    the ledger is missing or unreadable, or a time cannot be read. Never raises."""
    try:
        start, end = _when(started_at), _when(ended_at)
        path = Path(home) / "usage.jsonl"
        if start is None or end is None or not path.is_file():
            return None
        names = {f"writer:{name}", f"writer:{name}-review"}
        part = {"in": 0, "out": 0, "calls": 0}
        calls = _Calls()
        for r in _lines(path):
            if r.get("subagent") not in names:
                continue
            when = _when(r.get("ts"))
            if when is None or not start <= when <= end:
                continue
            calls.add(part, (r.get("subagent"), r.get("model")),
                      int(r.get("in") or 0), int(r.get("out") or 0), *_cached_of(r))
        if not part["calls"]:
            return None
        return {"in": part["in"], "out": part["out"], "cached": _total_cached([part]),
                "calls": part["calls"]}
    except (OSError, ValueError, TypeError):
        return None


def job_tokens(home: Path, job: dict) -> dict | None:
    """`of` reduced to {"in", "out", "cached", "calls"} for the job store
    (decision 0151). None when no call was found or the files cannot be read."""
    try:
        spend = of(home, job)
    except (OSError, ValueError):
        return None
    if not spend["calls"]:
        return None
    return {k: spend[k] for k in ("in", "out", "cached", "calls")}


def store(conn, home: Path, job_id: int) -> dict | None:
    """Copy `job_tokens` onto the job's row when its turn ends (decision 0151),
    and return them. None, with the row left alone, when the ledger has nothing
    or anything goes wrong. Never raises: it runs as a turn closes."""
    from estate.runtime import jobs  # noqa: PLC0415

    try:
        tokens = job_tokens(home, jobs.get(conn, job_id))
        if tokens is not None:
            jobs.set_tokens(conn, job_id, tokens)
        return tokens
    except Exception as exc:   # noqa: BLE001 -- a missing figure must not break the turn
        logging.getLogger(__name__).warning("job %s tokens not stored: %s: %s",
                                            job_id, type(exc).__name__, exc)
        return None


def used(tokens: dict | None) -> int | None:
    """The work a build cost: in minus cached plus out, a None cached counted
    as 0. The same sum Gordon's Estate inspection uses
    (estate/runtime/gordon/estate.py). None for a None dict."""
    if tokens is None:
        return None
    return int(tokens.get("in") or 0) - int(tokens.get("cached") or 0) + int(tokens.get("out") or 0)


def _short(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} million"
    return f"{n:,}"


def line(spend: dict) -> str:
    """One line for a report: the total, then who spent it. "" when nothing was found."""
    if not spend or not spend.get("calls"):
        return ""
    names = {"fox": "Fox", "subagents": "his subagents", "workers": "tree workers", "summaries": "summaries"}
    who = ", ".join(f"{names[k]} {_short(p['in'])}" for k, p in spend["parts"].items() if p["in"])
    return (f"Tokens: {_short(spend['in'])} read and {_short(spend['out'])} written "
            f"over {spend['calls']:,} model calls ({who})")


# ---- /spend: today, by who spent it ------------------------------------------------

def today(home: Path, at: datetime | None = None) -> dict:
    """Today's tokens on the owner's local day, by agent, from usage.jsonl:
    {"day", "in", "out", "calls", "agents": {name: {"in", "out", "calls"}}}.
    A call the ledger wrote once per block is counted once, as in `of`."""
    at = (at or datetime.now().astimezone()).astimezone()
    day = at.date()
    agents: dict[str, dict] = {}
    calls = _Calls()
    for r in _lines(Path(home) / "usage.jsonl"):
        try:
            when = datetime.fromisoformat(str(r.get("ts")))
        except ValueError:
            continue
        if (when if when.tzinfo else when.replace(tzinfo=UTC)).astimezone().date() != day:
            continue
        name = str(r.get("agent") or "alfred")
        calls.add(agents.setdefault(name, {"in": 0, "out": 0, "calls": 0}),
                  (name, r.get("turn_id"), r.get("kind"), r.get("subagent"), r.get("model")),
                  int(r.get("in") or 0), int(r.get("out") or 0))
    return {"day": day.isoformat(), "in": sum(p["in"] for p in agents.values()),
            "out": sum(p["out"] for p in agents.values()),
            "calls": sum(p["calls"] for p in agents.values()), "agents": agents}


def reply(home: Path, at: datetime | None = None, recent: int = 5) -> str:
    """The `/spend` reply: today by agent, then what the newest builds cost.
    Reads the ledger, the trace and the job board; no model is asked."""
    from estate.db import connect  # noqa: PLC0415
    from estate.runtime import jobs  # noqa: PLC0415

    home = Path(home)
    spent = today(home, at)
    if not spent["calls"]:
        lines = ["No tokens spent yet today."]
    else:
        lines = [(f"Today: {_short(spent['in'])} tokens read and {_short(spent['out'])} written, "
                  f"over {spent['calls']:,} model calls.")]
        for name, p in sorted(spent["agents"].items(), key=lambda kv: -kv[1]["in"]):
            lines.append(f"- {name.capitalize()}: {_short(p['in'])} read, {_short(p['out'])} written, "
                         f"{p['calls']:,} calls")
    builds = []
    if (home / "state.db").is_file():
        conn = connect(home)
        try:
            jobs.ensure(conn)
            for job in jobs.recent(conn, recent):
                cost = of(home, job)
                if cost["calls"]:
                    builds.append(f"- Job {job['id']} ({job['status']}): {_short(cost['in'])} read, "
                                  f"{_short(cost['parts']['workers']['in'])} of it by tree workers")
        finally:
            conn.close()
    if builds:
        lines += ["", "The newest builds, in all:", *builds]
    lines += ["", "On the Claude plan these are tokens, not dollars."]
    return "\n".join(lines)

