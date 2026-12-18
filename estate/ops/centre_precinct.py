"""The Precinct's command centre: Gordon's workbench, read from his record (decision 0207).

`build(home, query)` adds to the shell's frame (estate/ops/centre.py) the line
under his name and the four tabs of the workbench beside his chat:

    case      the verdict under discussion: its Done-means lines and how each
              was decided (by code or by the judge), the flags code raised and
              the lines that raised them, the receipts (verdict ids and times),
              and an overrule when the merge card shows one
    charges   the charge sheet: every subject whose newest verdict is a fail or
              a can't tell, worst first
    drills    the newest result of each planted-instruction drill
    ladder    his advice on each class of write

`?case=<check>:<subject>` opens one case; with none, the newest open charge is
opened, else the newest review. Everything is read from `gordon/gordon.db`
and `approvals.db`, opened read-only; nothing here creates a file, records a
verdict or changes a card. An overrule is the owner shipping a merge card the
gate blocked: the verdict is kept as it was, and his words are shown only when
the card holds them. "Can't tell" is never sent as a pass.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from estate.ops.indepth_precinct import read_only
from estate.runtime.gordon import page
from estate.runtime.gordon import store as gordon_store

CHARGES = 30
ORDER = {gordon_store.FAIL: 0, gordon_store.CANNOT_TELL: 1, gordon_store.PASS: 2}
TABS = (("case", "Case"), ("charges", "Charge sheet"), ("drills", "Drills"), ("ladder", "Ladder"))
CHECKS = {"review": "Review", "estate": "Inspection", "claim": "Claim", "citation": "Sourcing",
          "drill": "Drill", "ladder": "Ladder", "eval": "Eval"}
SHIPPED = ("approved", "running", "done", "merged")


def _rows(home: Path) -> list[dict] | None:
    conn = read_only(gordon_store.folder(home) / gordon_store.DB)
    if conn is None:
        return None
    try:
        with closing(conn):
            rows = [dict(r) for r in conn.execute("SELECT * FROM verdicts ORDER BY id").fetchall()]
    except sqlite3.Error:
        return None
    for r in rows:
        try:
            r["evidence"] = json.loads(r["evidence"] or "[]")
        except ValueError:
            r["evidence"] = []
        r["by"] = "code" if r["deterministic"] else "judge"
    return rows


def _groups(rows: list[dict]) -> dict[tuple[str, str], list[dict]]:
    """Each (check, subject)'s newest run: a review's rows since the one before ended, else the newest per item."""
    out: dict[tuple[str, str], dict[str, dict]] = {}
    closed: set[tuple[str, str]] = set()
    for r in rows:
        key = (r["check"], r["subject"])
        if key in closed:                 # a review's "overall" ends it: the next row starts a new one
            out[key] = {}
            closed.discard(key)
        out.setdefault(key, {})[r["item"]] = r
        if r["item"] == "overall" and r["check"] == "review":
            closed.add(key)
    return {k: sorted(v.values(), key=lambda r: r["id"]) for k, v in out.items()}


def _verdict(lines: list[dict]) -> str:
    overall = [r for r in lines if r["item"] == "overall"]
    if overall:
        return overall[-1]["verdict"]
    return min((r["verdict"] for r in lines), key=lambda v: ORDER.get(v, 1))


def _overrules(home: Path) -> dict[str, dict]:
    """PR subject -> the merge card the gate blocked and he shipped anyway, read-only."""
    conn = read_only(Path(home) / "approvals.db")
    if conn is None:
        return {}
    try:
        with closing(conn):
            cards = conn.execute("SELECT id, args, status, created_at, decided_at, reason FROM requests "
                                 "WHERE tool = 'merge_pr' ORDER BY id").fetchall()
    except sqlite3.Error:
        return {}
    out = {}
    for c in cards:
        try:
            args = json.loads(c["args"] or "{}")
        except ValueError:
            continue
        if isinstance(args, dict) and args.get("gate") == "block" and c["status"] in SHIPPED \
                and args.get("pr") is not None:
            out[f"PR {args['pr']}"] = {"card": c["id"], "status": c["status"],
                                       "at": c["decided_at"] or c["created_at"], "words": c["reason"] or None}
    return out


def _case(key: tuple[str, str], lines: list[dict], overrules: dict) -> dict:
    check, subject = key
    done = [r for r in lines if r["item"].startswith("done ")]
    flags = [r for r in lines if r["item"].startswith("flag ")]
    other = [r for r in lines if not r["item"].startswith(("done ", "flag ")) and r["item"] != "overall"]
    overall = next((r for r in reversed(lines) if r["item"] == "overall"), None)

    def line(r: dict) -> dict:
        return {"id": r["id"], "item": r["item"], "verdict": r["verdict"], "by": r["by"],
                "reason": r["reason"] or None, "evidence": [str(e) for e in r["evidence"]][:12],
                "at": r["created_at"]}

    return {"key": f"{check}:{subject}", "check": check, "label": CHECKS.get(check, check.capitalize()),
            "subject": subject, "verdict": _verdict(lines),
            "reason": (overall or lines[-1])["reason"] or None,
            "lines": [line(r) for r in done + other], "flags": [line(r) for r in flags],
            "receipts": [{"id": r["id"], "item": r["item"], "verdict": r["verdict"], "at": r["created_at"]}
                         for r in lines],
            "overrule": overrules.get(subject) if check == "review" else None}


def _charges(groups: dict, now_cases: dict) -> list[dict]:
    open_ = [(k, v) for k, v in groups.items()
             if k[0] in ("review", "estate", "claim", "citation", "drill")
             and _verdict(v) in (gordon_store.FAIL, gordon_store.CANNOT_TELL)]
    open_.sort(key=lambda kv: (ORDER.get(_verdict(kv[1]), 1), -kv[1][-1]["id"]))
    return [{"key": f"{k[0]}:{k[1]}", "label": CHECKS.get(k[0], k[0]), "subject": k[1],
             "verdict": _verdict(v), "reason": (now_cases.get(k) or {}).get("reason"),
             "at": v[-1]["created_at"], "overruled": bool((now_cases.get(k) or {}).get("overrule"))}
            for k, v in open_[:CHARGES]]


def _status(rows: list[dict] | None, charges: list[dict] | None) -> str | None:
    if not rows:
        return None
    last = datetime.fromisoformat(rows[-1]["created_at"]).astimezone().strftime("%H:%M")
    n = len(charges or [])
    return f"Last verdict {last}. {n or 'Nothing'} open on the sheet."


def build(home: Path, query: dict | None = None, now: datetime | None = None) -> dict:
    """The command centre's payload. With no record every tab is None."""
    home, query, now = Path(home), query or {}, now or datetime.now(UTC)
    out: dict = {"recorded": False,
                 "case": None, "charges": None, "drills": None, "ladder": None, "cases": None}
    rows = _rows(home)
    if rows:
        groups = _groups(rows)
        overrules = _overrules(home)
        cases = {k: _case(k, v, overrules) for k, v in groups.items()}
        charges = _charges(groups, cases)
        want = str(query.get("case") or "")
        reviews = [k for k in groups if k[0] == "review"]
        pick = (next((k for k in cases if f"{k[0]}:{k[1]}" == want), None)
                or (tuple(charges[0]["key"].split(":", 1)) if charges else None)
                or (max(reviews, key=lambda k: groups[k][-1]["id"]) if reviews else None)
                or max(groups, key=lambda k: groups[k][-1]["id"]))
        d = page.data(home, now)
        out.update(recorded=True, case=cases.get(pick), charges=charges, drills=d.get("drills"),
                   ladder=d.get("ladder"),
                   cases=[{"key": f"{k[0]}:{k[1]}", "label": CHECKS.get(k[0], k[0]), "subject": k[1],
                           "verdict": _verdict(v)}
                          for k, v in sorted(groups.items(), key=lambda kv: -kv[1][-1]["id"])
                          if k[0] in ("review", "claim", "citation", "estate")][:12])
        out["line"] = _status(rows, charges)
    else:
        out["line"] = None
    counts = {"case": 1 if out["case"] else None, "charges": len(out["charges"]) if out["charges"] is not None else None,
              "drills": len(out["drills"]["cases"]) if out["drills"] else None,
              "ladder": len(out["ladder"]) if out["ladder"] else None}
    out["tabs"] = [{"key": k, "label": label, "count": counts[k]} for k, label in TABS]
    return out
