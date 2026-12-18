"""Give the blind review's verdict on a merge card (decision 0076).

The reviewer (today Claude Code, reading only the diff and the brief) runs:

    python scripts/ship_review.py <card id> approve "what was checked"
    python scripts/ship_review.py <card id> changes "what must change"

An approve lets Mr Nair's mr merge the PR; changes keeps the card waiting.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from estate.runtime import ship


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("card", type=int)
    ap.add_argument("verdict", choices=ship.VERDICTS)
    ap.add_argument("notes", nargs="?", default="")
    ap.add_argument("--home", type=Path,
                    default=Path(os.getenv("ESTATE_HOME") or Path.home() / ".estate"))
    args = ap.parse_args(argv)
    row = ship.review(args.home.expanduser(), args.card, args.verdict, args.notes)
    print(f"Merge card {row['id']} (PR {row['args']['pr']}): review {row['args']['review']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
