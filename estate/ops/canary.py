"""The canary: replay the golden fixtures before a switch (decision 0014).

    make canary        (or: python -m estate.ops.canary)

A shadow run. Each fixture in evals/deterministic/golden/ is a turn's tool
calls (estate/ops/golden.py). The canary builds an Alfred with the current
prompt, tools and guards in a throwaway home, gives it a scripted model that
asks for the recorded calls in order, and lists every call whose tool,
arguments or outcome (ran, queued, refused) is not what the fixture recorded,
and every reply whose shape changed.

Every write tool (`approvals.WRITES`) is replaced by a stub that answers
"Stubbed" and touches nothing, so a replay writes no event, note or draft,
even to the throwaway home. A stub still counts as "ran", as the real tool
would. No model is called and nothing leaves the machine. Exit code 0 when no
call changed, 1 when one did or a fixture could not be read (each unreadable
fixture is named, and the rest still replay).

`make eval` replays the same fixtures as tests (test_golden_trajectories.py);
the canary is the readable list to look at before switching a prompt or a
model. Its exit code lets a script stop on a change; neither `make gate` nor
CI runs it.
"""

from __future__ import annotations

import dataclasses
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from estate.ops import golden

GATE = '{"retrieve": false, "query": "", "reason": "replay"}'


def _response(blocks, stop_reason="end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, content=blocks,
                           usage=SimpleNamespace(input_tokens=0, output_tokens=0))


class _Script:
    """A model that plays back a fixed list of responses."""

    def __init__(self, script: list):
        self._script = list(script)
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **_):
        if not self._script:   # a harness that asks for more steps than were recorded
            return _response([SimpleNamespace(type="text", text="(the replay ran out of steps)")])
        return self._script.pop(0)


def _script(fixture: dict) -> _Script:
    text = "Here it is.\n\n" + golden.REPORT_MARK if fixture["reply"]["report"] else "Here it is."
    steps = [_response([SimpleNamespace(type="text", text=GATE)])]
    steps += [_response([SimpleNamespace(type="tool_use", id=f"tu_{i}", name=c["tool"], input=c["args"])],
                        "tool_use") for i, c in enumerate(fixture["calls"], 1)]
    steps.append(_response([SimpleNamespace(type="text", text=text)]))
    return _Script(steps)


def _stub(name: str):
    def stub(**_):
        return f"Stubbed: {name} was not run by the canary."
    return stub


def build(home: Path, fixture: dict):
    """An Alfred at `home` with the current prompt and tools, writes stubbed."""
    from estate.app import Alfred
    from estate.config import Settings
    from estate.runtime.approvals import WRITES

    known = {f.name for f in dataclasses.fields(Settings)}
    pins = {"provider": "anthropic", "api_key": "offline", "record": False,
            "approvals": bool(fixture.get("approvals")), "apple_calendar": False,
            "google_calendar": False, "apple_tools": False, "graph_workflows": False}
    app = Alfred(settings=Settings(home=home, **{k: v for k, v in pins.items() if k in known}),
                 client=_script(fixture))
    for name in WRITES:
        if (tool := app.tools.get(name)) is not None:
            tool.fn = _stub(name)
    return app


def replay(fixture: dict, home: Path) -> dict:
    """{"calls": what the harness made now, "changed": [...], "reply": shape}.
    A change names the call's position, what was recorded and what was made."""
    app = build(home, fixture)
    registered = {schema["name"] for schema in app.tools.schemas()}
    result = app.respond(fixture["message"])
    made = [{"tool": c["tool"], "args": c["args"], "outcome": golden.outcome_of(c["output"])}
            for c in result.tool_calls]
    changed = []
    for i in range(max(len(made), len(fixture["calls"]))):
        was = fixture["calls"][i] if i < len(fixture["calls"]) else None
        now = made[i] if i < len(made) else None
        # An unknown tool answers with an error text, which reads as "ran",
        # so a tool that is gone is a change whatever the outcome says.
        gone = bool(was) and was["tool"] not in registered
        if was != now or gone:
            note = "the tool is no longer registered" if gone else ""
            changed.append({"call": i + 1, "was": was, "now": now, "note": note})
    shape = golden.reply_shape(result.reply)
    if shape != fixture["reply"]:
        changed.append({"call": None, "was": fixture["reply"], "now": shape, "note": "the reply's shape"})
    return {"calls": made, "changed": changed, "reply": shape}


NEEDS = ("message", "calls", "reply")


def _load(path: Path) -> tuple[dict | None, str]:
    """(fixture, "") or (None, why it cannot be replayed)."""
    try:
        fixture = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"could not be read: {exc}"
    if not isinstance(fixture, dict):
        return None, "could not be read: not a JSON object"
    missing = [k for k in NEEDS if k not in fixture]
    if missing:
        return None, f"could not be read: missing {', '.join(missing)}"
    calls = fixture["calls"]
    if not isinstance(fixture["reply"], dict) or not isinstance(calls, list) or not all(
            isinstance(c, dict) and "tool" in c and isinstance(c.get("args"), dict) for c in calls):
        return None, "could not be read: reply must be an object and each call a tool with args"
    return fixture, ""


def run(folder: Path = golden.GOLDEN_DIR) -> list[dict]:
    """One row per fixture: its name, how many calls it holds and what changed.
    A fixture that cannot be read is a row with an `error`, and the rest still
    replay (decision 0043)."""
    rows = []
    for path in sorted(folder.glob("*.json")):
        fixture, error = _load(path)
        if fixture is None:
            rows.append({"fixture": path.stem, "calls": 0, "changed": [], "error": error})
            continue
        with tempfile.TemporaryDirectory(prefix="alfred-canary-") as tmp:
            out = replay(fixture, Path(tmp))
        rows.append({"fixture": path.stem, "calls": len(fixture["calls"]), "changed": out["changed"]})
    return rows


def render(rows: list[dict]) -> str:
    if not rows:
        return "canary: no golden fixtures to replay."
    lines = []
    for row in rows:
        if row.get("error"):
            lines.append(f"{row['fixture']}: {row['error']}")
            continue
        lines.append(f"{row['fixture']}: {row['calls']} calls, "
                     f"{len(row['changed']) or 'none'} changed")
        for c in row["changed"]:
            where = f"call {c['call']}" if c["call"] else "reply"
            lines.append(f"  {where}: was {json.dumps(c['was'])}")
            lines.append(f"  {' ' * len(where)}  now {json.dumps(c['now'])}"
                         + (f" ({c['note']})" if c["note"] else ""))
    total = sum(len(r["changed"]) for r in rows)
    bad = sum(1 for r in rows if r.get("error"))
    tail = f", {bad} unreadable" if bad else ""
    lines.append(f"\ncanary: {len(rows) - bad} fixtures replayed with writes stubbed, "
                 f"{total} changed{tail}.")
    return "\n".join(lines)


def main() -> int:
    rows = run()
    print(render(rows))
    return 1 if any(r["changed"] or r.get("error") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
