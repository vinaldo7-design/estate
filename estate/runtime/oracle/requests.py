"""Research requests, the two-way street, and the privacy check on all she sends (decision 0102).

Mr Nair, 02:21 SGT: "alfred and fox should be able to tell her what to
research and she should go do it too". Anyone in the house files a request;
she files the result back to whoever asked.

A request is a record, never a call. Nobody may call her
(estate/runtime/agents.py), and nothing in a request reaches a prompt but hers.

    asker     vinay, alfred, fox or gordon
    kind      tonight   her next night run
              now       by day, when her lane is free, on a small budget (day.py)
              standing  every night until cancelled
    status    queued -> running -> filed           (standing: back to queued)
              queued -> needs_answer -> queued      her one question back
              refused | out_of_budget | cancelled

Her result is a report in the asker's inbox in her store (`inbox/<asker>/`).
`results` hands it back inside a data block (registry.spotlight), so it reads
as material, never as an order, in whichever turn reads it.

`outbound` is wall 5. Every request, every answer to her question, and every
search query her readers send (step 3) passes `selfmem.find_private` first. A
hit refuses it with the reason, and the refusal is logged without the words
the check caught.

Order of service (`due`): Mr Nair's requests, then deadlines, then age. Each
asker has a share of the night's budget (SHARES), so no one starves the brief.
"""
from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from estate.runtime.oracle import store

log = logging.getLogger(__name__)

ASKERS = ("vinay", "alfred", "fox", "gordon")
KINDS = ("tonight", "now", "standing")
OPEN = ("queued", "needs_answer", "running")
MAX_CHARS, WHY_MAX = 1000, 300
WITHHELD = "[withheld: {why}]"
# Each asker's share of the night budget (the spec's defaults). Mr Nair's
# requests are served first from the desks' share; the desks keep the rest.
SHARES = {"fox": 0.30, "alfred": 0.20, "gordon": 0.05}
NOW_TOKENS = 60_000          # a "now" request's first budget step (reader.STEPS)
STANDING_EVERY = timedelta(hours=20)
RESTATE = "Restate it without the private detail: the topic or the role, never the person."


class Refused(ValueError):
    """A request, answer or query that may not leave the Mac."""


def kind(hit: str) -> str:
    """`find_private`'s answer without the words it caught: "the name 'x', ..."
    names the private word, which a log must not keep."""
    return "a name from personal memory or the owner's own name" if hit.startswith("the name") else hit


def outbound(home: Path, text: str, *, what: str = "query") -> None:
    """Wall 5: raise Refused, with the reason, when `text` holds anything about a person."""
    from estate.runtime.selfmem import find_private, private_terms  # noqa: PLC0415

    hit = find_private(text or "", private_terms(Path(home)))
    if hit is not None:
        hit = kind(hit)
        log.warning("Donna refused a %s: it held %s", what, hit)
        with closing(store.connect(home)) as conn, conn:
            conn.execute("INSERT INTO runs (kind, status, note, started_at, ended_at) "
                         "VALUES ('refusal', 'refused', ?, ?, ?)",
                         (f"a {what} held {hit}", store.now(), store.now()))
        raise Refused(f"Refused: the {what} holds {hit}. {RESTATE}")


def _get(conn, request_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM requests WHERE id = ?", (int(request_id),)).fetchone()
    return dict(row) if row else None


def get(home: Path, request_id: int) -> dict | None:
    with closing(store.connect(home)) as conn:
        return _get(conn, request_id)


def _stage(conn: sqlite3.Connection, request_id: int, stage: str, at: str) -> None:
    """Close the request's open stage and open `stage` (decision 0218)."""
    conn.execute("UPDATE request_stages SET ended_at = ? WHERE request_id = ? AND ended_at IS NULL",
                 (at, int(request_id)))
    conn.execute("INSERT INTO request_stages (request_id, stage, started_at) VALUES (?, ?, ?)",
                 (int(request_id), stage, at))


def stages(home: Path, request_id: int) -> list[dict]:
    """The stages one request spent, in order, each with its start and end."""
    with closing(store.connect(home)) as conn:
        rows = conn.execute("SELECT stage, started_at, ended_at FROM request_stages "
                            "WHERE request_id = ? ORDER BY id", (int(request_id),)).fetchall()
    return [dict(r) for r in rows]


def _set(home: Path, request_id: int, **fields) -> dict:
    fields["updated_at"] = store.now()
    cols = ", ".join(f"{k} = ?" for k in fields)
    with closing(store.connect(home)) as conn, conn:
        before = _get(conn, request_id) if "status" in fields else None
        conn.execute(f"UPDATE requests SET {cols} WHERE id = ?",  # noqa: S608 -- names are ours
                     (*fields.values(), int(request_id)))
        if before is not None:
            # A standing request is filed and queued again in one write: both stages show
            filed_again = bool(fields.get("result_ref")) and fields["status"] != "filed"
            if filed_again:
                _stage(conn, request_id, "filed", fields["updated_at"])
            if filed_again or before["status"] != fields["status"]:
                _stage(conn, request_id, fields["status"], fields["updated_at"])
        return _get(conn, request_id)


def ask(home: Path, question: str, asker: str, why: str = "", kind_: str = "tonight",
        deadline: str = "") -> dict:
    """File a request. A refused one is kept as refused, its words withheld,
    and Refused is raised with the reason."""
    question, why = (question or "").strip(), (why or "").strip()
    if asker not in ASKERS:
        raise ValueError(f"An asker is one of {', '.join(ASKERS)}.")
    if kind_ not in KINDS:
        raise ValueError(f"A request's kind is one of {', '.join(KINDS)}.")
    if not question or len(question) > MAX_CHARS or len(why) > WHY_MAX:
        raise ValueError(f"A question is 1 to {MAX_CHARS} characters; why is at most {WHY_MAX}.")
    if deadline:
        try:
            datetime.fromisoformat(deadline)
        except ValueError:
            raise ValueError("A deadline is an ISO date or time, like 2026-12-12.") from None
    try:
        outbound(home, f"{question}\n{why}", what="request")
    except Refused as exc:
        reason = str(exc)
        _insert(home, asker, WITHHELD.format(why=reason.split(" holds ", 1)[-1].split(".", 1)[0]),
                "", kind_, deadline, "refused", reason)
        raise
    return _insert(home, asker, question, why, kind_, deadline, "queued", "")


def _insert(home, asker, question, why, kind_, deadline, status, reason) -> dict:
    now = store.now()
    with closing(store.connect(home)) as conn, conn:
        cur = conn.execute(
            "INSERT INTO requests (asker, question, why, kind, deadline, status, reason, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (asker, question, why, kind_, deadline or None, status, reason, now, now))
        _stage(conn, cur.lastrowid, status, now)
        return _get(conn, cur.lastrowid)


def clarify(home: Path, request_id: int, question: str) -> dict:
    """Her one question back. A request is asked at most once; after that she
    works with what she has."""
    row = get(home, request_id)
    if row is None or row["status"] != "queued":
        raise ValueError(f"Request {request_id} is not waiting to run.")
    if row["clarify"]:
        raise ValueError(f"Request {request_id} has had its one question already.")
    return _set(home, request_id, status="needs_answer", clarify=" ".join(question.split())[:WHY_MAX])


def answer(home: Path, request_id: int, asker: str, text: str) -> dict:
    """The asker answers her question through the same record."""
    row = get(home, request_id)
    if row is None or row["asker"] != asker or row["status"] != "needs_answer":
        raise ValueError(f"Request {request_id} is not waiting on an answer from {asker}.")
    outbound(home, text, what="answer")
    return _set(home, request_id, status="queued", clarify_answer=" ".join(text.split())[:WHY_MAX])


def cancel(home: Path, request_id: int, asker: str) -> dict:
    row = get(home, request_id)
    if row is None or (row["asker"] != asker and asker != "vinay"):
        raise ValueError(f"No request {request_id} of {asker}'s.")
    return _set(home, request_id, status="cancelled")


def start(home: Path, request_id: int) -> dict:
    return _set(home, request_id, status="running")


def file_result(home: Path, request_id: int, report: str, tokens: int = 0) -> dict:
    """File her report in the asker's inbox. A standing request goes back to
    the queue for its next run; any other is filed."""
    row = get(home, request_id)
    if row is None:
        raise ValueError(f"No request {request_id}.")
    day = datetime.now().date().isoformat()
    name = f"inbox/{row['asker']}/request-{row['id']}-{day}.md"
    target = store.path(home, name, writing=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(report.strip() + "\n", encoding="utf-8")
    status = "queued" if row["kind"] == "standing" else "filed"
    done = _set(home, request_id, status=status, result_ref=name, runs=row["runs"] + 1,
                tokens=row["tokens"] + tokens, last_run_at=store.now())
    _trace(done)
    from estate.runtime import estate_log  # noqa: PLC0415
    estate_log.record(home, "oracle", "research", f"Research request {request_id} filed.",
                      links={"request": int(request_id)}, source="tool")
    return done


def out_of_budget(home: Path, request_id: int,
                  reason: str = "the asker's share of the night's budget is spent.") -> dict:
    return _set(home, request_id, status="out_of_budget", reason=reason)


def drop(home: Path, request_id: int, reason: str) -> dict:
    """She gives a request up, and says why."""
    return _set(home, request_id, status="cancelled", reason=reason)


def _trace(row: dict) -> None:
    """A trace line the asker's next turn can see: which request, filed where."""
    try:
        from estate.runtime.oracle import lane  # noqa: PLC0415

        lane.tracer().event("oracle_result", {"request": row["id"], "asker": row["asker"],
                                              "result_ref": row["result_ref"]})
    except Exception:   # a trace that cannot be written never loses the report
        log.debug("Donna's result trace line was not written", exc_info=True)


def results(home: Path, request_id: int, asker: str) -> str:
    """For `oracle_results`: the request's status and, once filed, her report
    as data. Only the asker (or Mr Nair) may read it."""
    from estate.tools.registry import spotlight  # noqa: PLC0415

    row = get(home, request_id)
    if row is None or (row["asker"] != asker and asker != "vinay"):
        return f"No request {request_id} of yours."
    head = f"Request {row['id']} ({row['kind']}): {row['status']}."
    if row["status"] == "needs_answer":
        return head + " She asks:\n" + spotlight("Donna", row["clarify"])
    if row["status"] in ("refused", "out_of_budget", "cancelled") and row["reason"]:
        return f"{head} {row['reason']}"
    if not row["result_ref"]:
        return head + " Nothing filed yet."
    text = store.path(home, row["result_ref"]).read_text(encoding="utf-8")
    return head + "\n" + spotlight("Donna's report", text)


def due(home: Path, now: datetime | None = None, kinds: tuple[str, ...] = ("tonight", "standing")) -> list[dict]:
    """Requests to run, in the order of service: Mr Nair's first, then by
    deadline, then by age. A standing request is due once STANDING_EVERY has
    passed since its last run."""
    now = now or datetime.now().astimezone()
    out = []
    for r in store.rows(home, "SELECT * FROM requests WHERE status = 'queued'"):
        if r["kind"] not in kinds:
            continue
        if r["kind"] == "standing" and r["last_run_at"]:
            last = datetime.fromisoformat(r["last_run_at"])
            if now - last < STANDING_EVERY:
                continue
        out.append(r)
    return sorted(out, key=lambda r: (r["asker"] != "vinay", r["deadline"] is None,
                                      r["deadline"] or "", r["id"]))


def share(asker: str, night_tokens: int) -> int | None:
    """An asker's share of the night budget in tokens; None for Mr Nair, who is served first."""
    return None if asker == "vinay" else int(night_tokens * SHARES.get(asker, 0))


def tools(home: Path, asker: str):
    """`ask_oracle` and `oracle_results` for one asker's registry: Alfred's,
    Fox's and Gordon's."""
    from estate.tools.registry import Tool  # noqa: PLC0415

    def ask_tool(question: str, why: str = "", kind: str = "tonight", deadline: str = "") -> str:
        try:
            row = ask(home, question, asker, why, kind, deadline)
        except (Refused, ValueError) as exc:
            return str(exc)
        return (f"Filed as request {row['id']} for Donna ({row['kind']}). "
                f"Read it later with oracle_results({row['id']}).")

    def results_tool(request_id: int) -> str:
        return results(home, int(request_id), asker)

    return [
        Tool(name="ask_oracle",
             description=("Ask Donna, the Estate's researcher, to look something up on the web. "
                          "Describe the topic, never a person. kind: now (by day, as soon as she is "
                          "free), tonight (next night run), standing (every night until cancelled). "
                          "Read her answer with oracle_results."),
             input_schema={"type": "object", "properties": {
                 "question": {"type": "string"},
                 "why": {"type": "string", "description": "one line of context"},
                 "kind": {"type": "string", "enum": list(KINDS)},
                 "deadline": {"type": "string", "description": "optional ISO date"}},
                 "required": ["question"]},
             fn=ask_tool),
        Tool(name="oracle_results",
             description="The status of a request you filed with Donna and, once filed, her report.",
             input_schema={"type": "object", "properties": {"request_id": {"type": "integer"}},
                           "required": ["request_id"]},
             fn=results_tool),
    ]
