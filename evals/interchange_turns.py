"""Trace homes for the Interchange evals (docs/interchange.md).

Three ways to get a home whose traces the map can read, cheapest first:

- `fixture_home` copies the recorded turns in `evals/fixtures/turns/`.
- `write_turns` writes synthetic turns as trace lines, so a test can make
  twenty turns of one route without running the harness twenty times.
- The `*_turn` functions run one real turn through the harness with a
  scripted client, one per route family of the census. They prove the map
  reads what the harness writes, on routes Vinay's own home never took.
"""

from __future__ import annotations

import itertools
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from estate.tools.registry import Tool
from evals.helpers import ScriptedClient, make_alfred, response, text_block, tool_block
from evals.manifest_turn import memory_turn, tool_turn

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "turns"
# The clock the synthetic turns are written against. A test passes it to
# `interchange.payload(now=NOW)`, so a window never depends on today's date.
NOW = datetime(2026, 11, 12, 12, 0, tzinfo=UTC)
SKIP = '{"retrieve": false, "query": "", "reason": "small talk"}'
QUICK = '{"route": "quick", "reason": "just thanks"}'
FULL = '{"route": "full", "reason": "needs the loop"}'

_ids = itertools.count(1)


# ---------------------------------------------------------------------------
# Recorded turns
# ---------------------------------------------------------------------------


def fixture_home(tmp_path: Path, names: tuple[str, ...] | None = None) -> Path:
    """A home whose traces are the recorded fixture turns, one file each."""
    home = Path(tmp_path) / "home"
    (home / "traces").mkdir(parents=True, exist_ok=True)
    for path in sorted(FIXTURES.glob("*.jsonl")):
        if names is None or path.name in names:
            shutil.copy(path, home / "traces" / path.name)
    return home


# ---------------------------------------------------------------------------
# Synthetic turns, written as trace lines
# ---------------------------------------------------------------------------


def _tool_line(turn_id: str, spec, ts: str) -> dict:
    """One v2 `tool` line. `spec` is a tool name, or a dict with `tool` and any
    of `source`, `ok`, `ms`, `read_first`."""
    spec = {"tool": spec} if isinstance(spec, str) else dict(spec)
    line = {"type": "tool", "v": 2, "tool": spec["tool"], "turn_id": turn_id,
            "source": spec.get("source", "local"), "span": "tool", "ok": spec.get("ok", True),
            "duration_ms": spec.get("ms", 120), "args": {}, "output": "ok", "ts": ts}
    if not line["ok"]:
        line["output"] = f"Error running {spec['tool']}: timed out"
    if spec.get("read_first"):
        line["read_first"] = True
    return line


def _llm_line(turn_id: str, ts: str, kind: str | None = None, stop: str = "end_turn") -> dict:
    line = {"type": "llm", "provider": "anthropic", "model": "scripted", "turn_id": turn_id,
            "stop_reason": stop, "usage": {"in": 1000, "out": 50}, "cost_usd": 0.001,
            "span": "llm", "ts": ts}
    if kind:
        line["kind"] = kind
    if kind == "final":
        line["final_answer"] = True
    return line


def turn_lines(spec: dict, at: datetime) -> tuple[str, list[dict]]:
    """(turn id, trace lines) for one synthetic turn that starts at `at`.

    `spec` keys, all optional: `message`, `triage` ("full" or "quick"), `gate`
    ("skip", "retrieve" or None for no gate line), `skills` (names that
    loaded; None for no skill_match line), `tools` (see `_tool_line`), `exit`
    ("answer", "limit" or "unfinished"), `before_end` (raw lines written
    just before the turn ends), `id`."""
    turn_id = spec.get("id") or f"t_syn{next(_ids):05d}"
    clock = itertools.count()

    def ts() -> str:
        return (at + timedelta(seconds=next(clock))).isoformat(timespec="milliseconds")

    lines = [{"type": "turn_start", "turn_id": turn_id,
              "user_message": spec.get("message", "a synthetic message"), "ts": ts()}]
    triage = spec.get("triage")
    if triage:
        lines += [_llm_line(turn_id, ts(), "triage"),
                  {"type": "triage", "route": triage, "reason": "synthetic", "node": "classify",
                   "ts": ts()}]
    if triage == "quick":
        lines.append(_llm_line(turn_id, ts(), "quick"))
    else:
        gate = spec.get("gate", "skip")
        if gate:
            lines += [_llm_line(turn_id, ts(), "gate"),
                      {"type": "gate", "decision": gate, "reason": "synthetic", "ts": ts()}]
        if spec.get("skills") is not None:
            lines.append({"type": "skill_match", "turn_id": turn_id, "threshold": 2, "cap": 2,
                          "skills": [{"name": name, "loaded": True, "score": 3}
                                     for name in spec["skills"]], "ts": ts()})
        for tool in spec.get("tools", []):
            lines += [_llm_line(turn_id, ts(), stop="tool_use"), _tool_line(turn_id, tool, ts())]
        if spec.get("exit", "answer") == "answer":
            lines.append(_llm_line(turn_id, ts()))
        elif spec["exit"] == "limit":
            lines.append(_llm_line(turn_id, ts(), "final"))
    for raw in spec.get("before_end", []):
        lines.append({**raw, "ts": ts()})
    if spec.get("exit", "answer") != "unfinished":
        lines.append({"type": "turn_end", "turn_id": turn_id, "reply": "done", "iterations": 1,
                      "ts": ts()})
    return turn_id, lines


def write_turns(home: Path, specs: list[dict], *, start: datetime | None = None,
                step: timedelta = timedelta(minutes=5)) -> list[str]:
    """Append one synthetic turn per spec to the home's day files, `step`
    apart from `start` (an hour before NOW by default). A spec's own `at`
    wins. Returns the turn ids, in order."""
    home = Path(home)
    (home / "traces").mkdir(parents=True, exist_ok=True)
    at = start or NOW - timedelta(hours=1)
    ids = []
    for spec in specs:
        when = spec.get("at") or at
        turn_id, lines = turn_lines(spec, when)
        with (home / "traces" / f"{when:%Y-%m-%d}.jsonl").open("a", encoding="utf-8") as f:
            f.write("".join(json.dumps(line) + "\n" for line in lines))
        ids.append(turn_id)
        at = when + step
    return ids


def write_raw(home: Path, lines: list[dict], at: datetime | None = None) -> None:
    """Append trace lines as they are: a line outside any turn, for example."""
    home = Path(home)
    (home / "traces").mkdir(parents=True, exist_ok=True)
    when = at or NOW - timedelta(minutes=1)
    with (home / "traces" / f"{when:%Y-%m-%d}.jsonl").open("a", encoding="utf-8") as f:
        for n, line in enumerate(lines):
            stamp = (when + timedelta(seconds=n)).isoformat(timespec="milliseconds")
            f.write(json.dumps({"ts": stamp, **line}) + "\n")


def route(n: int, **spec) -> list[dict]:
    """`n` copies of one spec: `n` turns of one route."""
    return [dict(spec) for _ in range(n)]


# ---------------------------------------------------------------------------
# Real turns through the harness, one per route family
# ---------------------------------------------------------------------------


class RaisingClient(ScriptedClient):
    """A scripted client that raises any exception placed in its script."""

    def _create(self, **kwargs):
        item = self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _small_tool() -> Tool:
    return Tool(name="small", description="Returns ok.",
                input_schema={"type": "object", "properties": {}}, fn=lambda **_: "ok")


def _run(home: Path, script: list, message: str = "hello there", *, tools=(), client=None,
         **settings) -> SimpleNamespace:
    app = make_alfred(home, client=client or ScriptedClient(script), **settings)
    for tool in tools:
        app.tools.register(tool)
    events: list[tuple[str, dict]] = []
    raised = None
    result = None
    try:
        result = app.respond(message, observer=lambda kind, event: events.append((kind, event)))
    except RuntimeError as exc:
        raised = exc
    return SimpleNamespace(app=app, home=Path(app.settings.home), result=result, events=events,
                           raised=raised)


def plain_turn(home: Path) -> SimpleNamespace:
    """The gate says skip and the first loop call answers."""
    return _run(home, [response([text_block(SKIP)]), response([text_block("Hi!")])])


def one_tool_turn(home: Path) -> SimpleNamespace:
    """The loop calls one tool, then answers."""
    return _run(home, [response([text_block(SKIP)]),
                       response([tool_block("small", {}, "tu_a")], "tool_use"),
                       response([text_block("Done.")])], tools=[_small_tool()])


def triage_full_turn(home: Path) -> SimpleNamespace:
    """Triage is on and sends the message to the full loop."""
    return _run(home, [response([text_block(FULL)]), response([text_block(SKIP)]),
                       response([text_block("Booked.")])], graph_workflows=True)


def triage_quick_turn(home: Path) -> SimpleNamespace:
    """Triage is on and the small model answers; the loop never runs."""
    return _run(home, [response([text_block(QUICK)]), response([text_block("You're welcome!")])],
                "thanks!", graph_workflows=True, small_model="small-model")


def triage_garbage_turn(home: Path) -> SimpleNamespace:
    """The classifier answers with no JSON, so triage fails open to full."""
    return _run(home, [response([text_block("not json at all")]), response([text_block(SKIP)]),
                       response([text_block("Still here.")])], graph_workflows=True)


def graph_raised_turn(home: Path, monkeypatch) -> SimpleNamespace:
    """Building the triage graph raises, so the plain loop answers."""
    from estate.graph.workflows import triage

    def explode(**_kwargs):
        raise RuntimeError("graph machinery on fire")

    monkeypatch.setattr(triage, "build_triage_graph", explode)
    return _run(home, [response([text_block(SKIP)]), response([text_block("Saved by the loop.")])],
                graph_workflows=True)


def limit_trim_turn(home: Path) -> SimpleNamespace:
    """Three tool calls with long results, a trim, the step limit, a forced
    answer and one consolidation (`evals.manifest_turn.tool_turn`)."""
    return tool_turn(home)


def limit_no_answer_turn(home: Path) -> SimpleNamespace:
    """The step limit is reached and the tools-off call gives no text."""
    return _run(home, [response([text_block(SKIP)]),
                       response([tool_block("small", {}, "tu_a")], "tool_use"),
                       response([])], "do the thing", tools=[_small_tool()], max_iterations=1)


def skill_memory_turn(home: Path) -> SimpleNamespace:
    """The gate says retrieve, a stored fact and a skill both match
    (`evals.manifest_turn.memory_turn`)."""
    return memory_turn(home)


def drifting_turn(home: Path) -> SimpleNamespace:
    """The loop calls `small`, then drafts a message with `send_message`: one
    tool more than a charter drawn from `small` turns allows."""
    return _run(home, [response([text_block(SKIP)]),
                       response([tool_block("small", {}, "tu_a")], "tool_use"),
                       response([tool_block("send_message", {"to": "Rosa", "body": "On my way."},
                                            "tu_b")], "tool_use"),
                       response([text_block("Sent to the outbox.")])], tools=[_small_tool()])


def aborted_turn(home: Path) -> SimpleNamespace:
    """The loop's model call raises, so the trace has no `turn_end`."""
    return _run(home, [], client=RaisingClient([response([text_block(SKIP)]),
                                                RuntimeError("provider down")]))
