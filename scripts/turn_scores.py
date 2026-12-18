"""Smart Turn's scores on real calls, from the trace (decision 0069).

Reads every `end_of_turn` line in ~/.estate/traces (or $ESTATE_HOME/traces)
and prints each with its score and quiet, then how many ends the bars in
estate/gateway/hearing.py would now delay: an end before CONFIRM_MS of quiet
with a score under SURE_AT. Reads only; prints no words he said (the trace
keeps none). Run:

  uv run python scripts/turn_scores.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from estate.gateway import hearing  # noqa: E402


def records(home: Path) -> list[dict]:
    out = []
    for path in sorted((home / "traces").glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("type") == "end_of_turn":
                out.append(row)
    return out


def delayed(row: dict) -> bool:
    """An end by the model that the 0069 bars would have held."""
    score = row.get("score")
    return (row.get("decision") == "end" and score is not None
            and row.get("silence_ms", 0) < hearing.CONFIRM_MS and score < hearing.SURE_AT)


def main() -> int:
    home = Path(os.environ.get("ESTATE_HOME") or "~/.estate").expanduser()
    rows = records(home)
    if not rows:
        print(f"No end_of_turn lines under {home / 'traces'}.")
        return 0
    for r in rows:
        print(f"{r.get('ts', '')}  {r.get('door', ''):9} {r.get('decision', ''):6} "
              f"score {r.get('score')}  quiet {r.get('silence_ms')} ms  words {r.get('words')}"
              f"{'  <- now held' if delayed(r) else ''}")
    ends = [r for r in rows if r.get("decision") == "end" and r.get("by") == "model"]
    print(f"\n{len(rows)} decisions, {len(ends)} ends by the model, "
          f"{sum(map(delayed, rows))} of them now held until {hearing.CONFIRM_MS} ms "
          f"(score under {hearing.SURE_AT}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
