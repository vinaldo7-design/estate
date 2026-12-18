"""Mr Nair's ship, read and run: which PRs, in what order, and the one-line reply.

`ship.MR` decides whether a message is a ship at all. This module reads the
PRs it names and whether he said "approve anyway" or "override", runs each
waiting merge card through the dashboard's approve, and answers in one line:
what merged, what was refused and why (decision 0248).
"""
from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from estate.runtime import approvals, ship

OVERRIDE_WORDS = re.compile(r"approve\s+anyway|override", re.IGNORECASE)
REASON_MAX = 240   # each refusal's reason in the one-line reply to a ship


def parse(text: str) -> dict | None:
    """The PRs (in the order given) and the override in a ship, or None when
    the message is not one."""
    m = ship.MR.match(text or "")
    if m is None:
        return None
    return {"prs": [int(n) for n in re.findall(r"\d+", m.group("prs") or "")],
            "override": bool(OVERRIDE_WORDS.search(m.group("tail") or ""))}


def card_for_pr(home: Path, number: int) -> dict | None:
    """The newest merge card still waiting for a verdict on PR `number`."""
    rows = [r for r in approvals.Store(Path(home)).all()
            if r["tool"] == ship.MERGE_TOOL and r["status"] == approvals.PENDING
            and r["args"].get("pr") == int(number)]
    return max(rows, key=lambda r: r["id"]) if rows else None


def _one_line(text: str, cap: int = REASON_MAX) -> str:
    line = " ".join(str(text or "").split())
    return line if len(line) <= cap else line[:cap - 3].rstrip() + "..."


def answer(home: Path, text: str, verdict: Callable[[int, bool], dict]) -> str:
    """Mr Nair's ship, run: each PR it names, in order (or the newest waiting
    card when it names none), approved through `verdict(request_id, override)`,
    the dashboard's approve. One line back: what merged, what was refused and
    why."""
    ask = parse(text) or {"prs": [], "override": False}
    if ask["prs"]:
        targets = [(n, card_for_pr(home, n)) for n in dict.fromkeys(ask["prs"])]
    else:
        card = ship.pending_card(home)
        if card is None:
            return "Nothing is waiting for your ship."
        targets = [(card["args"].get("pr"), card)]
    merged, refused, restart = [], [], False
    for number, card in targets:
        if card is None:
            refused.append(f"PR {number}: no merge card is waiting for it")
            continue
        out = verdict(card["id"], ask["override"])
        if not out.get("ok"):
            refused.append(f"PR {number}: {_one_line(out.get('error') or 'the merge could not start')}")
            continue
        row = out["request"]
        result = _one_line(row.get("result") or f"Merge card {row['id']} is {row['status']}")
        if row.get("status") == "approved" and result.startswith("Merged"):
            merged.append(result.split(". ")[0].rstrip("."))
            restart = restart or "restart waits" in result
        else:
            refused.append(f"PR {number}: {result}")
    parts = []
    if merged:
        parts.append("; ".join(merged) + ".")
    if refused:
        parts.append("Refused " + "; ".join(r.rstrip(".") for r in refused) + ".")
    if restart:
        parts.append("The restart waits until Alfred and Fox are idle and no call is on.")
    return " ".join(parts)
