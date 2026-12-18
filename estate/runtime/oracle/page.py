"""What Donna's phone page draws (decision 0121), and the two things it writes.

    data(home)            GET  /phone/api/donna: the last night run, each
                          desk's sources and kept items, the brief with his
                          thumbs, the requests filed with her. Read only.
    thumb(home, body)     POST /phone/api/donna/thumb {item, verdict}: up,
                          down, or "" to clear. The same rows "more like 3"
                          writes (decision 0119).
    cancel(home, body)    POST /phone/api/donna/cancel {request}: stop one of
                          his own requests that is waiting, a watch included
    answer(home, body)    POST /phone/api/donna/answer {request, text}: his
                          answer to her one question back, on his own request.
    report(home, id)      GET  /phone/api/donna/report/<id>: a filed report.

Every figure comes from her store. A value the store does not hold is left
out, and the page hides what it was not sent. Headlines and reports were read
from the web: the page shows them as text and never as markup.
"""
from __future__ import annotations

from pathlib import Path

from estate.runtime.oracle import feedback, handoff, requests, store

DESKS = ("estate", "ai", "news", "world", "markets", "career", "sport")     # clockwise from the top
TITLES = {"estate": "Estate", "ai": "AI research", "news": "AI news", "world": "World", "markets": "Markets",
          "career": "Career", "sport": "Sport", "request": "Requests"}
SHORT = {"ai": "Research", "news": "News"}                                  # on the drawing
SHOWN = 5                    # brief items the page opens with, best first; the rest are one tap away
REQUESTS = 8
STOPPABLE = ("queued", "needs_answer")      # waiting, so a stop cannot race her filing a result
STATUS = {"needs_answer": "needs answer", "out_of_budget": "out of budget"}
REPORT_CHARS = 12000


def _run(home: Path) -> dict | None:
    rows = store.rows(home, "SELECT * FROM runs WHERE kind = 'night' ORDER BY id DESC LIMIT 1")
    return rows[0] if rows else None


def data(home: Path) -> dict:
    """The page, or {"filed": False} before her first night."""
    from estate.runtime.oracle import night  # noqa: PLC0415

    if not (store.folder(home) / store.DB).is_file():
        return {"filed": False, "requests": []}
    out: dict = {"filed": False, "requests": _requests(home)}
    run = _run(home)
    if run is None:
        return out
    read = {r["desk"]: r["n"] for r in store.rows(
        home, "SELECT desk, COUNT(*) AS n FROM findings WHERE run_id = ? GROUP BY desk", (run["id"],))}
    kept = {r["desk"]: r["n"] for r in store.rows(
        home, "SELECT desk, COUNT(*) AS n FROM brief_items WHERE run_id = ? GROUP BY desk", (run["id"],))}
    budget = night.budget()
    out["filed"] = True
    out["run"] = {"status": run["status"], "started": run["started_at"], "ended": run["ended_at"],
                  "read": sum(read.values()), "kept": sum(kept.values()), "tokens": run["tokens"],
                  "budget": budget, "window": [t.strftime("%H:%M") for t in night.WINDOW]}
    out["desks"] = [{"desk": d, "title": TITLES[d], "short": SHORT.get(d, TITLES[d]),
                     "read": read.get(d, 0), "kept": kept.get(d, 0)} for d in DESKS if read.get(d)]
    thumbs = _thumbs(home)
    items = [i for i in feedback.numbered(home)]
    full = {r["id"]: r for r in store.rows(
        home, "SELECT id, why_it_matters, rests_on, finding_id FROM brief_items WHERE day = ?",
        (items[0]["day"],))} if items else {}
    score = {r["id"]: r["score"] for r in store.rows(home, "SELECT id, score FROM findings WHERE place = 'brief'")}
    for i in items:
        i.update(full.get(i["id"], {}))
    best = sorted(items, key=lambda i: (-score.get(i.get("finding_id"), 0), i["number"]))
    out["day"] = items[0]["day"] if items else ""
    out["shown"] = SHOWN
    out["brief"] = [{"item": i["id"], "number": i["number"], "desk": i["desk"],
                     "title": TITLES.get(i["desk"], i["desk"]), "headline": i["headline"],
                     "why": i.get("why_it_matters", ""), "rests_on": i.get("rests_on", ""),
                     "went": "private" if i["private"] else "to Fox" if i["desk"] in handoff.PROPOSAL_DESKS else "",
                     "thumb": thumbs.get(i["id"], "")} for i in best]
    # what his thumbs have done so far (decision 0139): absent until he has marked something
    steer = {s["desk"]: s for s in feedback.steer(_thumb_rows(home))}
    if steer:
        out["steer"] = {"days": feedback.DAYS, "lean": feedback.LEAN,
                        "desks": [{"title": TITLES.get(d, d), **{k: steer[d][k] for k in ("up", "down", "places")}}
                                  for d in [*[d for d in DESKS if d in steer], *sorted(set(steer) - set(DESKS))]]}
    return out


def _thumbs(home: Path) -> dict[int, str]:
    try:
        return {r["item_id"]: r["verdict"] for r in store.rows(home, "SELECT item_id, verdict FROM feedback")}
    except Exception:   # noqa: BLE001 -- no thumb has been given yet, so the table is not there
        return {}


def _has_store(home: Path) -> bool:
    """Whether her store exists. A request for something in it must not be
    what creates it: `requests.get` would, on a Mac she has never run on."""
    return (store.folder(home) / store.DB).is_file()


def _thumb_rows(home: Path) -> list[dict]:
    """His thumbs that still steer her, read without creating the table."""
    try:
        return store.rows(home, "SELECT desk, verdict FROM feedback WHERE day >= ?", (feedback.since(),))
    except Exception:   # noqa: BLE001 -- no thumb has been given yet, so the table is not there
        return []


def _requests(home: Path) -> list[dict]:
    rows = store.rows(home, "SELECT id, asker, question, status, kind, clarify, reason, result_ref, updated_at, tokens "
                            "FROM requests WHERE status != 'cancelled' ORDER BY id DESC LIMIT ?", (REQUESTS,))
    out = []
    for r in rows:
        detail = {"needs_answer": r["clarify"], "refused": r["reason"], "out_of_budget": r["reason"],
                  "queued": "tonight" if r["kind"] == "tonight" else r["kind"]}.get(r["status"], "")
        out.append({"id": r["id"], "asker": {"vinay": "You"}.get(r["asker"], r["asker"].capitalize()),
                    "question": r["question"], "status": STATUS.get(r["status"], r["status"]),
                    "detail": detail, "at": r["updated_at"], "report": bool(r["result_ref"]),
                    "tokens": r["tokens"] or 0,   # what this request cost (decision 0160)
                    "answer": r["status"] == "needs_answer" and r["asker"] == "vinay",
                    # his own, and waiting: he can stop it from the page (decision 0136)
                    "stop": r["asker"] == "vinay" and r["status"] in STOPPABLE,
                    "watch": r["kind"] == "standing"})
    return out


def thumb(home: Path, body: dict) -> tuple[int, dict]:
    verdict = str(body.get("verdict") or "")
    if verdict not in ("", feedback.UP, feedback.DOWN):
        return 400, {"ok": False, "error": "verdict is up, down or empty."}
    numbers = {i["id"]: i["number"] for i in feedback.numbered(home)}
    try:
        item = int(body.get("item"))
    except (TypeError, ValueError):
        return 400, {"ok": False, "error": "item is the brief item's id."}
    if item not in numbers:
        return 404, {"ok": False, "error": "That item is not in the newest brief."}
    if verdict:
        feedback.thumb(home, numbers[item], verdict == feedback.UP)
    else:
        feedback.clear(home, item)
    return 200, {"ok": True, "item": item, "thumb": verdict}


def cancel(home: Path, body: dict) -> tuple[int, dict]:
    """Stop one of his own requests. One that is running is left to finish:
    filing its result would put a watch back in the queue and undo the stop."""
    try:
        number = int(body.get("request"))
    except (TypeError, ValueError):
        return 400, {"ok": False, "error": "request is the request's number."}
    row = requests.get(home, number) if _has_store(home) else None
    if row is None or row["asker"] != "vinay":
        return 404, {"ok": False, "error": f"There is no request {number} of yours."}
    if row["status"] == "running":
        return 409, {"ok": False, "error": "She is on it now. Stop it once it is filed."}
    if row["status"] not in STOPPABLE:
        return 409, {"ok": False, "error": f"Request {number} is already {row['status'].replace('_', ' ')}."}
    requests.cancel(home, number, "vinay")
    return 200, {"ok": True, "request": number}


def answer(home: Path, body: dict) -> tuple[int, dict]:
    text = " ".join(str(body.get("text") or "").split())
    if not text:
        return 400, {"ok": False, "error": "Say something for her to go on."}
    if not _has_store(home):
        return 404, {"ok": False, "error": "She has no request waiting on an answer."}
    try:
        requests.answer(home, int(body.get("request")), "vinay", text)
    except requests.Refused as exc:
        return 409, {"ok": False, "error": str(exc)}
    except (TypeError, ValueError) as exc:
        return 404, {"ok": False, "error": str(exc)}
    return 200, {"ok": True}


def report(home: Path, request_id: int) -> tuple[int, dict]:
    row = requests.get(home, request_id) if _has_store(home) else None
    if row is None or not row["result_ref"]:
        return 404, {"ok": False, "error": "No report is filed for that request."}
    try:
        text = store.path(home, row["result_ref"]).read_text(encoding="utf-8")
    except (OSError, store.OutsideStore):
        return 404, {"ok": False, "error": "The report's file is missing."}
    return 200, {"ok": True, "question": row["question"], "report": text[:REPORT_CHARS]}


def report_at(home: Path, path: str) -> tuple[int, dict]:
    """`report` for the route /phone/api/donna/report/<id>."""
    last = path.rsplit("/", 1)[-1]
    if not last.isdigit():
        return 404, {"ok": False, "error": "Use /phone/api/donna/report/<id>."}
    return report(home, int(last))
