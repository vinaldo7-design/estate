"""`make route-replay N=20`: the last N routed turns, and what the other choice was.

Decision 0016. Each line of <home>/routing.jsonl is one turn's routing
decision (estate/runtime/model_router.py). This lists the last N, newest
last, one line each:

    2026-12-08T09:14  t_ab12  shadow  standard  answered Opus 5.5  other Sonnet 5.5
        why: an everyday ask

"answered" is the model that ran the turn. "other" is the choice routing did
not take: the router's pick in shadow mode (or when a model was pinned by
hand), and the owner's own model when the pick answered. A size kept by
escalation or stickiness also shows what the sizer alone said, and a signal
from the last turn is shown with it.

It reads the file and calls no model: a listing, not a rerun.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from estate.runtime.model_router import LEDGER, model_name

DEFAULT_N = 20


def rows(home: Path, n: int = DEFAULT_N) -> list[dict]:
    """The last `n` readable rows of the ledger, oldest first."""
    try:
        lines = (Path(home) / LEDGER).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out[-n:] if n > 0 else []


def other_choice(row: dict) -> str:
    """The model routing did not run: the owner's own when the pick
    answered, else the pick. "" when an old row does not say."""
    return (row.get("own") or "") if row.get("applied") else (row.get("pick") or "")


def _name(model_id: str) -> str:
    return model_name(model_id) or model_id or "?"


def line(row: dict) -> str:
    answered, other = row.get("used") or "", other_choice(row)
    size = row.get("size") or "?"
    if row.get("alone") and row["alone"] != size:
        size += f" (alone: {row['alone']})"
    head = (f"{(row.get('ts') or '?')[:16]}  {row.get('turn_id') or '-'}  "
            f"{row.get('mode') or '?'}  {size}  answered {_name(answered)}  "
            f"other {_name(other)}{' (same)' if other and other == answered else ''}")
    why = f"\n    why: {row.get('reason') or '?'}"
    signal = f"\n    signal: {row['signal']}" if row.get("signal") else ""
    return head + why + signal


def render(found: list[dict]) -> str:
    if not found:
        return "No routed turns yet: routing.jsonl is empty or missing."
    return "\n".join(line(r) for r in found)


def main(argv: list[str] | None = None) -> int:
    from estate.config import load_settings  # noqa: PLC0415

    argv = sys.argv[1:] if argv is None else argv
    try:
        n = int(argv[0]) if argv and argv[0] else DEFAULT_N
    except ValueError:
        print(f"N must be a whole number, such as `make route-replay N={DEFAULT_N}`.")
        return 2
    print(render(rows(load_settings().home, n)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
