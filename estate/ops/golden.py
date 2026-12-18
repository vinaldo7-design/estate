"""Golden trajectories: a traced turn's tool calls, kept as a fixture and replayed (decision 0012).

    estate golden save <turn_id> [--out DIR]

reads one turn from this home's traces and writes
evals/deterministic/golden/<turn_id>.json:

    {"turn_id", "message", "approvals",
     "calls": [{"tool", "args", "outcome"}],      # outcome: ran, queued or refused
     "reply": {"report": bool, "waiting_for_approval": bool}}

`evals/deterministic/test_golden_trajectories.py` replays every fixture with a
scripted model that asks for the recorded calls, in order, and checks the
harness makes the same calls with the same outcomes under the same guards
(the approval queue, the loop guard, the secrets guard) and gives a reply of
the same shape. It grades the harness, not a model: a change that makes the
loop drop, reorder or newly refuse a call fails it.

A fixture is committed to the repo, so a turn holding anything personal (an
email address, a phone number, a home path, the owner's names or a fact from
personal memory) is refused. The arguments are the trace's, which are already
redacted: a turn whose call was refused for carrying a key replays without
the key and is refused on save for that reason. The trace also trims long
arguments, so read a saved file before committing it. A turn that called a
tool outside REPLAYABLE (the web, a shell, a Mac app) is refused, because
`make eval` would really run it.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from estate.runtime.selfmem import REPO, find_private, private_terms

GOLDEN_DIR = REPO / "evals" / "deterministic" / "golden"
# Decision 0013: the turn page's "Promote to eval" button writes a candidate
# here. The replay reads only golden/*.json, so a candidate is never replayed
# until the owner moves it up one folder; deleting it is the other answer.
PENDING_DIR = GOLDEN_DIR / "pending"
REPLY_CHARS = 2000
# `make eval` replays every fixture with the real tools, so a fixture may call
# only tools that touch nothing beyond the test's own throwaway home: no
# network, no shell, no Mac app.
REPLAYABLE = frozenset({"list_events", "create_event", "save_note", "send_message", "manage_memory"})
TURN_ID = re.compile(r"t_[0-9a-f]{4,32}")
REPORT_MARK = "<!-- alfred-report v1 -->"
WAITING = "Waiting for your approval"


class Refused(ValueError):
    """A turn that cannot become a fixture; the message says why."""


def outcome_of(output: str) -> str:
    """ran, queued (the approval queue held it) or refused (a guard stopped it)."""
    text = str(output or "")
    if text.startswith("Refused"):
        return "refused"
    if text.startswith("Queued for the owner's approval"):
        return "queued"
    return "ran"


def reply_shape(reply: str) -> dict:
    text = str(reply or "")
    return {"report": REPORT_MARK in text, "waiting_for_approval": WAITING in text}


def from_turn(turn: dict, approvals: bool) -> dict:
    """The fixture for one grouped trace turn (observability.group_turns)."""
    calls = [{"tool": ev.get("tool") or "", "args": ev.get("args") if isinstance(ev.get("args"), dict) else {},
              "outcome": outcome_of(ev.get("output"))}
             for ev in turn.get("events") or [] if ev.get("type") == "tool"]
    if outside := sorted({c["tool"] for c in calls} - REPLAYABLE):
        raise Refused(f"This turn called {', '.join(outside)}, which a replay in make eval would "
                      f"really run. A fixture may call only {', '.join(sorted(REPLAYABLE))}.")
    if any(c["outcome"] == "refused" and "key" in json.dumps(c["args"]).lower() for c in calls):
        raise Refused("A call in this turn was refused for carrying a key, and the trace keeps "
                      "it redacted, so a replay would not be refused the same way.")
    if any(c["outcome"] == "queued" for c in calls):
        approvals = True
    return {"turn_id": turn.get("turn_id") or "", "message": turn.get("user_message") or "",
            "approvals": bool(approvals), "calls": calls, "reply": reply_shape(turn.get("reply"))}


def save(home: Path, turn_id: str, out_dir: Path = GOLDEN_DIR, approvals: bool = True,
         owner=None, candidate: bool = False) -> Path:
    """Write the fixture for `turn_id` and return its path. A `candidate`
    (decision 0013) also keeps the reply's text, redacted and trimmed, so the
    owner can judge it before keeping it; the privacy check reads it too."""
    from estate.ops import observability as obs

    if not isinstance(turn_id, str) or not TURN_ID.fullmatch(turn_id):
        raise Refused(f"{turn_id!r} is not a turn id, which looks like t_ and 16 hex digits.")
    events, _, _ = obs.read_events(home)
    turn = next((t for t in obs.group_turns(events) if t.get("turn_id") == turn_id), None)
    if turn is None:
        raise Refused(f"No turn {turn_id} in {home / 'traces'}.")
    if turn.get("unfinished"):
        raise Refused(f"Turn {turn_id} never finished, so it has no reply to keep.")
    fixture = from_turn(turn, approvals)
    if not fixture["calls"]:
        raise Refused(f"Turn {turn_id} called no tools, so there is no trajectory to keep.")
    if candidate:
        text = obs.redact(str(turn.get("reply") or ""))
        fixture.update(candidate=True, reply_text=text[:REPLY_CHARS])
    text = json.dumps(fixture, ensure_ascii=False)
    if (found := find_private(text, private_terms(home, owner))) is not None:
        raise Refused(f"Turn {turn_id} holds {found}. A fixture is committed to the repo, "
                      "so it must be synthetic.")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{turn_id}.json"
    path.write_text(json.dumps(fixture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def cli_main(argv: list[str]) -> int:
    from estate.config import load_settings

    if len(argv) < 2 or argv[0] != "save":
        print("usage: estate golden save <turn_id> [--out DIR]")
        return 2
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv[:-1] else GOLDEN_DIR
    settings = load_settings()
    try:
        path = save(settings.home, argv[1], out, approvals=bool(getattr(settings, "approvals", True)))
    except Refused as exc:
        print(f"golden: not saved. {exc}")
        return 1
    print(f"golden: saved {path}. Read it before committing it.")
    return 0


if __name__ == "__main__":
    sys.exit(cli_main(sys.argv[1:]))
