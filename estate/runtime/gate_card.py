"""Why Gordon blocked a merge card, in plain words, and the owner's override.

Gordon's gate (review_gate.py) blocks a card and ship.merge refuses it. Until
2026-12-12 the phone showed no reason, so the owner could not tell what to
fix, and he could not approve a block he disagreed with. This module is the
house's, not Gordon's, and writes nothing of his except the overrule row:

    reason(home, pr)    one or two plain sentences from his failing lines
    lines(home, pr)     every line of his newest review: {what, word, reason}
    view(found)         the gate's one decision as a card shows it (decision 0272)
    annotate(home, rows)  puts them on each blocked merge card, for the apps

Once the gate has decided (review.decision_of), its decision and numbered
findings are what every reader here shows, not the first-pass rows it
replaced: a claim the second look did not confirm no longer reads "Failed".
    overrule(home, pr)  the row that records the owner approving over a block

It also holds the one reading of Gordon's record that "what failed?" and his
desk both use (`failing`), so the count is the same everywhere, and it leaves
out a PR the owner already merged or overruled (decision 0213).
"""
from __future__ import annotations

import re
from pathlib import Path

from estate.runtime import approvals, jobs, verdict
from estate.runtime.gordon import lane, review, store

OVERRIDE_REASON = "approved by the owner over Gordon's block"
EARLY_REASON = "approved by the owner before Gordon finished his review"
WORDS = {store.PASS: "Passed", store.FAIL: "Failed", store.CANNOT_TELL: "Could not tell"}
FLAG_WORDS = {
    "tests": "a test was deleted or switched off",
    "permissions": "it changes who may do what",
    "protected": "it touches a protected file",
    "out_of_scope": "it changes files the brief did not ask for",
}
SENTENCE_CHARS = 170
RECORD_ROWS = 1000
_MERGED_JOB = frozenset({jobs.MERGING, jobs.RESTARTING, jobs.LIVE})


def clip(text: str, limit: int = SENTENCE_CHARS) -> str:
    """`text` as one line of at most `limit` characters, ended at a full stop
    or a word, never in the middle of one."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    stop = max(cut.rfind(". "), cut.rfind("; "))
    if stop >= limit // 2:
        return cut[:stop].rstrip(".;") + "."
    return cut[:cut.rfind(" ")].rstrip(" ,.;:") + "..."


def _what(item: str) -> str:
    if m := re.fullmatch(r"done (\d+)", item):
        return f"Line {m.group(1)} of the brief"
    if item.startswith("flag "):
        return f"Check: {item[5:].replace('_', ' ')}"
    return "Overall" if item == "overall" else item


def _flag_reason(item: str, reason: str) -> str:
    name = item[5:]
    base = FLAG_WORDS.get(name, name.replace("_", " "))
    first = re.sub(r"^\d+ item\(s\): ", "", reason or "")
    return f"{base[0].upper()}{base[1:]}. {clip(first, 120)}" if first else f"{base[0].upper()}{base[1:]}."


def view(found: dict | None) -> dict:
    """What a card shows from the gate's one decision (decision 0272): the
    headline, up to three plain reasons, the numbered findings and the
    pipeline strip. Empty when there is no decision yet."""
    made = (found or {}).get("decision")
    if not made:
        return {}
    kept = [{k: str(f.get(k) or "") for k in ("id", "kind", "for_owner", "where", "expected", "check")}
            | {"blocking": bool(f.get("blocking"))} for f in made.get("findings") or []]
    return {"headline": made.get("headline", ""), "decision": made.get("decision", ""),
            "why": verdict.why(kept), "findings": kept,
            "pipeline": verdict.pipeline(made.get("decision", ""), int(made.get("round") or 1))}


def _decision_lines(made: dict) -> list[dict]:
    out = [{"what": str(f.get("id") or ""), "word": "Needs fixing" if f.get("blocking") else "Note",
            "verdict": store.FAIL if f.get("blocking") else store.CANNOT_TELL,
            "reason": str(f.get("for_owner") or "") or "No reason was given."}
           for f in made.get("findings") or []]
    return sorted(out, key=lambda x: x["verdict"] != store.FAIL)


def lines(home: Path, pr) -> list[dict]:
    """Each line of Gordon's newest review of PR `pr` as {what, word, reason},
    the failing ones first. Empty when he has not reviewed it. Once the gate
    has decided, its numbered findings are the lines (decision 0272)."""
    found = review.for_pr(Path(home), int(pr))
    if not found:
        return []
    if found.get("decision"):
        return _decision_lines(found["decision"])
    out = []
    for r in [*found["lines"], *found["flags"]]:
        said = _flag_reason(r["item"], r["reason"]) if r["item"].startswith("flag ") else clip(r["reason"], 400)
        out.append({"what": _what(r["item"]), "word": WORDS.get(r["verdict"], r["verdict"]),
                    "verdict": r["verdict"], "reason": said or "No reason was given."})
    order = {store.FAIL: 0, store.CANNOT_TELL: 1, store.PASS: 2}
    return sorted(out, key=lambda x: order.get(x["verdict"], 3))


def reason(home: Path, pr, notes: str = "") -> str:
    """Why Gordon blocked PR `pr`, in one or two sentences: the first failing
    brief line, then what the checks raised. Falls back to his note on the
    card, then to a plain statement that he gave none. Once the gate has
    decided, the first blocking finding in plain words, else its headline."""
    made = (review.for_pr(Path(home), int(pr)) or {}).get("decision")
    if made:
        first = next((f for f in made.get("findings") or [] if f.get("blocking") and f.get("for_owner")), None)
        return _end(first["for_owner"] if first else made.get("headline", "") or "He did not give a reason.")
    got = lines(home, pr)
    fails = [x for x in got if x["verdict"] == store.FAIL]
    brief = [x for x in fails if x["what"].startswith("Line ")]
    flags = [x for x in fails if x["what"].startswith("Check: ")]
    parts = []
    if brief:
        extra = f" ({len(brief) - 1} more lines failed too)" if len(brief) > 1 else ""
        parts.append(f"{brief[0]['what']} is not met: {clip(brief[0]['reason'], 150).rstrip('.')}{extra}.")
    if flags:
        parts.append(_end(clip(flags[0]["reason"], 130)))
    if not parts and (unsure := [x for x in got if x["verdict"] == store.CANNOT_TELL]):
        parts.append(f"He could not confirm {len(unsure)} line{'s' if len(unsure) != 1 else ''} "
                     "of the brief from the changes.")
    if not parts:
        note = " ".join(str(notes or "").replace("Gordon:", "").split())
        parts.append(clip(note, 200) if note else "He did not give a reason.")
    return " ".join(parts[:2])


def _end(text: str) -> str:
    """`text` ended by one full stop or by "...", never by "..." plus a stop
    or by two stops."""
    text = " ".join(str(text or "").split())
    if text.endswith("..."):
        return text
    return text.rstrip(" .") + "." if text else text


def annotate(home: Path, rows: list[dict]) -> list[dict]:
    """Each waiting merge card Gordon blocked gets `gordon`: {reason, lines},
    and once the gate has decided, its view (headline, why, findings, pipeline).
    A card he passed gets the view too, so "Ready for you" shows (decision 0272)."""
    for row in rows:
        a = row.get("args") if isinstance(row.get("args"), dict) else {}
        if row.get("tool") != "merge_pr" or a.get("pr") is None:
            continue
        if a.get("gate") == "block":
            row["gordon"] = {"reason": reason(home, a["pr"], a.get("notes", "")),
                             "lines": lines(home, a["pr"]), "overridden": bool(a.get("override")),
                             **view(review.for_pr(Path(home), int(a["pr"])))}
        elif row.get("status") == "pending" and a.get("review", "pending") == "pending":
            # decision 0214: his review is not done; the owner may still approve, and is told so
            row["gordon"] = {"pending": True, "reason": "", "lines": [], "overridden": bool(a.get("override"))}
        elif a.get("gate") == "pass" and (shown := view(review.for_pr(Path(home), int(a["pr"])))) \
                and shown.get("decision") == verdict.PASS:
            row["gordon"] = {"reason": "", "lines": lines(home, a["pr"]),
                             "overridden": bool(a.get("override")), **shown}
    return rows


def overrule(home: Path, pr, early: bool = False) -> int:
    """Record the owner approving PR `pr` over Gordon's block: his verdict is
    kept (fail), the row says who overruled it. `early`: before his review
    was done (decision 0214)."""
    said = EARLY_REASON if early else OVERRIDE_REASON
    with lane.gordon_lock:
        return store.record(Path(home), "review", f"PR {int(pr)}", store.FAIL, item="overruled",
                            evidence=[f"PR {int(pr)}"], reason=said[0].upper() + said[1:] + ".",
                            deterministic=True)


# ---- the one reading of his record ----------------------------------------------------

def settled(home: Path) -> set[str]:
    """Subjects ("PR 149") the owner has merged or overruled, from the records:
    a merge card he approved, a card closed as already merged, a job past the
    merge, or an overrule row. Nothing is guessed from a PR's text."""
    done: set[str] = set()
    if (Path(home) / "approvals.db").is_file():
        for row in approvals.Store(Path(home)).all(1000):
            a = row.get("args") or {}
            if row["tool"] == "merge_pr" and a.get("pr") is not None and (
                    row["status"] in ("approved", "edited")
                    or str(row.get("reason") or "").startswith("already merged")):
                done.add(f"PR {a['pr']}")
    if (Path(home) / "state.db").is_file():
        from estate.runtime import ship  # noqa: PLC0415
        conn = ship._conn(Path(home))
        try:
            done |= {f"PR {j['pr']}" for j in jobs.recent(conn, 500) if j.get("pr") and j["status"] in _MERGED_JOB}
        finally:
            conn.close()
    return done


def newest(home: Path, limit: int = RECORD_ROWS) -> dict[tuple, dict]:
    """The newest verdict of each thing he checks, oldest first, without any
    verdict on a PR already merged or overruled."""
    if not (store.folder(home) / store.DB).is_file():
        return {}
    rows = store.verdicts(home, limit=limit)
    gone = settled(home) | {r["subject"] for r in rows if r["item"] == "overruled"}
    decided = _decided(rows)
    out: dict[tuple, dict] = {}
    for r in rows:                                   # oldest first: the last one wins
        if r["check"] == "review" and r["subject"] in gone:
            continue
        if r["check"] == "review" and r["subject"] in decided and r["id"] != decided[r["subject"]]:
            continue                                 # the gate's decision stands for that review
        if r["check"] == "review" and r["item"] == "decision" and r["subject"] not in decided:
            continue                                 # a decision on an older review
        # a drill's item is a fresh canary each run, so its case alone is the key:
        # a later run that held clears an old fail
        out[(r["check"], r["subject"], "" if r["check"] == "drill" else r["item"])] = r
    return out


def _decided(rows: list[dict]) -> dict[str, int]:
    """Each review subject whose newest review the gate has decided, and the
    id of that decision row."""
    out: dict[str, int] = {}
    for subject in {r["subject"] for r in rows if r["check"] == "review"}:
        mine = [r for r in rows if r["check"] == "review" and r["subject"] == subject]
        made = review.decision_of(mine)
        if made:
            out[subject] = made["id"]
    return out


def failing(home: Path) -> list[dict]:
    """The newest verdicts that fail: the one list behind "what failed?" and
    the count on his desk, newest first."""
    return [r for r in reversed(newest(home).values()) if r["verdict"] == store.FAIL]
