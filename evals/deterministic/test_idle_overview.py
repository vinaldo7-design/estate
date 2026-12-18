"""DETERMINISTIC EVAL: the overview sits still when no turn is running (decision 0027).

The owner saw the header's "live" pill and the gate badge loop with nothing
sent: motion.css swept `.badge-live` and `.live` forever, and style.css
pulsed `.live .dot` forever. Pinned here:

  1. no infinite animation in the overview's stylesheets applies outside
     `body.working`, except a few classes that only exist while an event is
     playing (a node lit for a second, the streaming caret, the mic while it
     records)
  2. the server says whether a turn is in progress: `working` is true while
     the agent lock is held, or while today's trace has a fresh turn_start
     with no turn_end after it; a stale open turn does not hold it on
  3. /api/data and the events poll both carry it, and main.js sets
     body.working from them
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"
SHEETS = [STATIC / "style.css", *sorted((STATIC / "design").glob("*.css"))]
# Classes a script adds while something runs and removes after, so their
# loop ends with it: a wire lit for a second, the stage label while events
# or a graph run play, the caret while a reply streams, the mic while it
# records, and any .live but the header's pill (a Compare terminal, a graph
# chip). The pill is always on the page, so it must wait for body.working.
TRANSIENT = (".flow.live", ".arch-status .live-dot", ".arch-status:not(:empty)", ".caret",
             "#mic.rec", ".live:not(.paused):not(.live-pill)",
             # call mode: pulses only while it hears you on a call
             "#call.live[data-state=\"hearing you\"]")


def _rules(css: str) -> list[tuple[str, str]]:
    """(selector, body) for every rule that holds declarations, @media unwrapped."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    out, stack, start = [], [], 0
    for i, ch in enumerate(css):
        if ch == "{":
            stack.append((css[start:i].strip(), i + 1))
            start = i + 1
        elif ch == "}":
            if stack:
                selector, body_start = stack.pop()
                body = css[body_start:i]
                if "{" not in body:
                    out.append((selector, body))
            start = i + 1
    return out


def _looping():
    for sheet in SHEETS:
        for selector, body in _rules(sheet.read_text(encoding="utf-8")):
            if re.search(r"animation[^;]*\binfinite\b", body):
                for one in selector.split(","):
                    yield sheet.name, " ".join(one.split())


def test_no_infinite_animation_runs_outside_a_turn():
    loose = [(sheet, sel) for sheet, sel in _looping()
             if not sel.startswith("body.working") and not any(t in sel for t in TRANSIENT)]
    assert not loose, f"these loop forever with no turn running: {loose}"


def test_the_live_pill_and_badge_still_move_while_working():
    looping = {sel for _, sel in _looping()}
    for wanted in ("body.working .badge-live", "body.working .live-pill:not(.paused)",
                   "body.working .live .dot"):
        assert wanted in looping, wanted
    # a Compare terminal or a graph run still sweeps while it runs, lock or no lock
    assert ".live:not(.paused):not(.live-pill)" in looping
    assert ".arch-status:not(:empty)" in looping


def test_the_header_pill_is_named_apart():
    main = (STATIC / "js" / "main.js").read_text(encoding="utf-8")
    assert '<span class="live live-pill"><span class="dot">' in main


def _trace(home: Path, *events):
    path = home / "traces" / (datetime.now().strftime("%Y-%m-%d") + ".jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")


def _home(monkeypatch, tmp_path):
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    monkeypatch.setenv("ESTATE_PROVIDER", "anthropic")
    monkeypatch.delenv("ESTATE_BASE_URL", raising=False)


def test_the_agent_lock_means_working(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    from estate.ops import dashboard

    assert dashboard.working_now() is False
    with dashboard.agent_lock:
        assert dashboard.working_now() is True
    assert dashboard.working_now() is False


def test_an_open_turn_in_the_trace_means_working_until_it_goes_stale(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    from estate.ops import dashboard

    now = datetime.now(UTC)
    fresh = (now - timedelta(seconds=5)).isoformat()
    stale = (now - timedelta(seconds=dashboard.WORKING_STALE_S + 60)).isoformat()
    _trace(tmp_path, {"type": "turn_start", "turn_id": "t_a", "ts": fresh})
    assert dashboard.working_now() is True
    _trace(tmp_path, {"type": "turn_start", "turn_id": "t_a", "ts": fresh},
           {"type": "turn_end", "turn_id": "t_a", "ts": fresh})
    assert dashboard.working_now() is False
    _trace(tmp_path, {"type": "turn_start", "turn_id": "t_a", "ts": stale})
    assert dashboard.working_now() is False


def test_data_and_the_events_poll_carry_the_flag(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    from estate.ops import dashboard

    assert dashboard.events_since(None)["working"] is False
    _trace(tmp_path, {"type": "turn_start", "turn_id": "t_a", "ts": datetime.now(UTC).isoformat()})
    assert dashboard.events_since(None)["working"] is True
    assert dashboard.collect()["working"] is True


def test_the_browser_sets_body_working_from_the_server():
    main = (STATIC / "js" / "main.js").read_text(encoding="utf-8")
    diagram = (STATIC / "js" / "diagram.js").read_text(encoding="utf-8")
    assert 'classList.toggle("working"' in main
    assert "setWorking(D.working)" in main
    assert "setWorking(r.working)" in diagram
