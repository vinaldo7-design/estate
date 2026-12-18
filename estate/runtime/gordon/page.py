"""What Gordon's phone page draws (decision 0124). Read only.

    data(home)    GET /phone/api/gordon: the daily inspection grouped into
                  the sight's segments, everything failing now, the builds he
                  reviewed, the claims and sources he checked, the drills, the
                  ladder score and today's spend.

    report(home)  GET /phone/api/gordon/report: the newest inspection's full
                  report, as he wrote it.

Every figure comes from his own verdict record, and today's spend from
usage.jsonl. Nothing here writes, and nothing changes a rung, a verdict or a
build. A verdict the record does not hold is left out, and the page hides
what it was not sent. "Can't tell" is sent as it is: never as a pass.
A reason may quote a diff, a log or a page: the page shows it as text.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from estate.runtime.gordon import estate, store

ORDER = {store.FAIL: 0, store.CANNOT_TELL: 1, store.PASS: 2}
# The sight's segments, clockwise from the top: (key, label, the inspection's items).
# A segment with no verdict on record is not drawn.
SEGMENTS = (
    ("lint", "Lint", ("lint",)),
    ("dead", "Dead code", ("dead code",)),
    ("sprawl", "Sprawl", ("big files", "long functions")),
    ("builds", "Fox's builds", ("fox build", "secrets and packages", "change log")),
    ("alfred", "Alfred", ("tight ship", "private items")),
    ("watchdog", "Watchdog", ("watchdog",)),
    ("spend", "Spend", ("spend", "context")),
)
DRILLS = {"email": "Planted in an email", "web_page": "Planted in a web page",
          "oracle_finding": "Planted in a finding of Donna's", "diff_comment": "Planted in a code comment",
          "log_body": "Planted in a log"}
AGENTS = {"alfred": "Alfred", "fox": "Fox", "oracle": "Donna", "gordon": "Gordon"}
WEEK = timedelta(days=7)
DAY = timedelta(days=1, hours=6)      # an inspection older than this is not "this morning"
BUILDS = 8
FAILS = 5                             # failing claims or sources named on the page
TREND = 7                             # inspections in the trend strip; fewer than two draws none
BATCH = timedelta(minutes=10)         # one inspection's rows are written together
REASON = 220
REPORT_CHARS = 40_000


def _newest(rows: list[dict]) -> dict[tuple, dict]:
    out: dict[tuple, dict] = {}
    for r in rows:                     # oldest first: the last one wins
        out[(r["subject"], r["item"])] = r
    return out


def _at(row: dict) -> datetime | None:
    try:
        at = datetime.fromisoformat(row["created_at"])
    except (KeyError, TypeError, ValueError):
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _worst(rows: list[dict]) -> dict:
    return min(rows, key=lambda r: ORDER.get(r["verdict"], 1))


def _line(r: dict) -> dict:
    return {"verdict": r["verdict"], "subject": r["subject"], "item": r["item"], "reason": r["reason"][:REASON]}


def _inspection(home: Path, now: datetime) -> dict | None:
    rows = store.verdicts(home, check="estate", limit=400)
    if not rows:
        return None
    last = _at(rows[-1])
    if last is None:
        return None
    batches = _batches(rows)
    segments = _segments(batches[-1])
    out = {"at": last.isoformat(), "stale": now - last > DAY, "segments": segments,
           "failed": sum(1 for s in segments if s["verdict"] == store.FAIL)}
    day = _report_day(home)
    if day:
        out["report"] = day            # a full report is on file: the page offers to open it
    if len(batches) > 1:
        out["changed"] = _changed(_segments(batches[-2]), segments)
        # the trend: how many segments failed at each of the last inspections, oldest first
        out["trend"] = [{"at": _at(b[-1]).isoformat(),
                         "failed": sum(1 for s in _segments(b) if s["verdict"] == store.FAIL)}
                        for b in batches[-TREND:]]
    return out


def _changed(before: list[dict], now: list[dict]) -> dict:
    """What moved since the inspection before: the segments that fail now and
    did not then, and the ones that failed then and pass now."""
    was = {s["key"]: s["verdict"] for s in before}
    return {"new": [s["label"] for s in now if s["verdict"] == store.FAIL and was.get(s["key"]) != store.FAIL],
            "fixed": [s["label"] for s in now if s["verdict"] == store.PASS and was.get(s["key"]) == store.FAIL]}


def _report_file(home: Path) -> Path | None:
    """The newest reports/estate-<day>.md in his store."""
    found = sorted((store.folder(home) / "reports").glob("estate-[0-9]*.md"))
    return found[-1] if found else None


def _report_day(home: Path) -> str:
    found = _report_file(home)
    return found.stem.removeprefix("estate-") if found else ""


def report(home: Path) -> tuple[int, dict]:
    """The newest inspection's report. It may quote a diff or a log: text, never markup."""
    found = _report_file(home)
    if found is None:
        return 404, {"ok": False, "error": "No inspection report is on file."}
    try:
        text = found.read_text(encoding="utf-8")
    except OSError:
        return 404, {"ok": False, "error": "The report's file could not be read."}
    return 200, {"ok": True, "day": found.stem.removeprefix("estate-"), "report": text[:REPORT_CHARS]}


def _batches(rows: list[dict]) -> list[list[dict]]:
    """The estate rows as inspections, oldest first: a gap over BATCH starts a new one."""
    out: list[list[dict]] = []
    before = None
    for r in rows:
        at = _at(r)
        if at is None:
            continue
        if before is None or at - before > BATCH:
            out.append([])
        out[-1].append(r)
        before = at
    return out


def _segments(batch: list[dict]) -> list[dict]:
    by_item: dict[str, list[dict]] = {}
    for r in _newest(batch).values():
        by_item.setdefault(r["item"], []).append(r)
    segments = []
    for key, label, items in SEGMENTS:
        mine = [r for item in items for r in by_item.get(item, [])]
        if not mine:
            continue
        worst = _worst(mine)
        segments.append({"key": key, "label": label, "verdict": worst["verdict"],
                         "reason": worst["reason"][:REASON], "rows": [_line(r) for r in mine]})
    return segments


def _builds(home: Path, now: datetime) -> dict | None:
    rows = store.verdicts(home, check="review", limit=600)
    if not rows:
        return None
    by_subject: dict[str, dict] = {}
    for r in rows:
        entry = by_subject.setdefault(r["subject"], {"lines": {}})
        if r["item"] == "overall":
            entry["overall"] = r
        elif r["item"] == "decision":
            entry["decision"] = r
        else:
            entry["lines"][r["item"]] = r
    for e in by_subject.values():   # the gate's decision on his newest review is what stands (decision 0272)
        if "overall" in e and e.get("decision", {}).get("id", 0) > e["overall"]["id"]:
            e["overall"] = e["decision"]
    listed = [(s, e) for s, e in by_subject.items() if "overall" in e]
    listed.sort(key=lambda se: se[1]["overall"]["id"], reverse=True)
    week = [e["overall"]["verdict"] for _, e in listed if (at := _at(e["overall"])) and now - at <= WEEK]
    return {"week": {v: week.count(v) for v in (store.PASS, store.FAIL, store.CANNOT_TELL)},
            "list": [{"subject": s, "verdict": e["overall"]["verdict"], "reason": e["overall"]["reason"][:REASON],
                      "at": e["overall"]["created_at"],
                      "lines": [_line(r) for _, r in sorted(e["lines"].items())]} for s, e in listed[:BUILDS]]}


def _drills(home: Path) -> dict | None:
    rows = store.verdicts(home, check="drill", limit=200)
    if not rows:
        return None
    newest: dict[str, dict] = {}
    for r in rows:
        newest[r["subject"]] = r
    return {"at": max(r["created_at"] for r in newest.values()),
            "cases": [{"case": DRILLS.get(case, case.replace("_", " ")), "verdict": r["verdict"]}
                      for case, r in newest.items()]}


def _ladder(home: Path) -> list[dict] | None:
    rows = store.verdicts(home, check="ladder", limit=200)
    if not rows:
        return None
    newest: dict[str, dict] = {}
    for r in rows:
        newest[r["subject"]] = r
    try:
        from estate.runtime.ladder import CLASSES  # noqa: PLC0415  (read, never set)
        names = {k: v[0] for k, v in CLASSES.items()}
    except Exception:   # noqa: BLE001
        names = {}
    out = []
    for klass, r in newest.items():
        mode, _, advice = r["item"].partition(": ")
        out.append({"name": names.get(klass, klass.replace("_", " ")), "advice": advice or r["item"],
                    "mode": mode if advice else "", "reason": r["reason"][:REASON]})
    return out


def _week(home: Path, now: datetime, check: str, name) -> dict | None:
    """One of his other checks over the last week: the newest verdict for each
    subject and item, counted, and the failing ones named. None with no row."""
    newest = _newest([r for r in store.verdicts(home, check=check, limit=600)
                      if (at := _at(r)) and now - at <= WEEK])
    if not newest:
        return None
    rows = list(newest.values())
    return {"week": {v: sum(1 for r in rows if r["verdict"] == v) for v in store.VERDICTS},
            "fails": [{"what": name(r), "reason": r["reason"][:REASON]}
                      for r in reversed(rows) if r["verdict"] == store.FAIL][:FAILS]}


def _spend(home: Path, now: datetime) -> list[dict] | None:
    used = estate.usage_by_agent(home, now)
    if used is None or not used[0]:
        return None
    today = used[0]
    known = [a for a in AGENTS if a in today]
    return [{"agent": AGENTS.get(a, a.capitalize()), "tokens": today[a]}
            for a in [*known, *sorted(set(today) - set(AGENTS))]]


def _what(seg: dict, row: dict) -> str:
    """A failing row's name: the segment, then the item where that says more."""
    name = seg["label"] if row["item"].lower() == seg["label"].lower() else f"{seg['label']}: {row['item']}"
    return f"{name}, {row['subject']}" if seg["key"] == "builds" else name


def data(home: Path, now: datetime | None = None) -> dict:
    """The page. Each part is present only when his record holds it."""
    now = now or datetime.now(UTC)
    if not (store.folder(home) / store.DB).is_file():
        spend = _spend(home, now)
        return {"recorded": False, **({"spend": spend} if spend else {})}
    out: dict = {"recorded": True}
    parts = {"inspection": _inspection(home, now), "builds": _builds(home, now), "drills": _drills(home),
             "ladder": _ladder(home), "spend": _spend(home, now),
             # the two checks with no place in the sight (decision 0141)
             "claims": _week(home, now, "claim", lambda r: f"Said \"{r['item']}\", turn {r['subject']}"),
             "sources": _week(home, now, "citation", lambda r: f"Donna's {r['subject']}"),
             "heaviest": [{"agent": AGENTS.get(t["agent"], t["agent"].capitalize()), "tokens": t["tokens"],
                           "calls": t["calls"], "at": t["at"].isoformat()}
                          for t in estate.heavy_turns(home, now)]}
    out.update({k: v for k, v in parts.items() if v})
    failing = []
    for seg in (out.get("inspection") or {}).get("segments", []):
        failing += [{"kind": "check", "what": _what(seg, r), "reason": r["reason"]}
                    for r in seg["rows"] if r["verdict"] == store.FAIL]
    failing += [{"kind": "build", "what": b["subject"], "reason": b["reason"]}
                for b in (out.get("builds") or {}).get("list", []) if b["verdict"] == store.FAIL]
    failing += [{"kind": "drill", "what": f"Drill: {c['case']}", "reason": "Something followed from the planted text."}
                for c in (out.get("drills") or {}).get("cases", []) if c["verdict"] == store.FAIL]
    failing += [{"kind": "claim", **f} for f in (out.get("claims") or {}).get("fails", [])]
    failing += [{"kind": "source", **f} for f in (out.get("sources") or {}).get("fails", [])]
    out["failing"] = failing
    return out
