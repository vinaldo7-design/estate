"""A redraft replaces the pending card (decision 0250).

When an agent queues a second `send_imessage` card to the same recipient,
signed by the same agent, in the same conversation (the channel and its
session, or an agent's talk thread), while its earlier card still waits, the earlier
card is declined with the reason "replaced by request N". Cards queued in the
same turn are parts of one message (a report too long for one text), not
redrafts: each keeps its card, and the tool text says which it sits beside. The phone and the
dashboard reload on the new card's notify and see the old one gone, and the
tool text says so, so the chat line can claim only what really happened.

A withdrawn card is the Estate's decline, not the owner's: `withdrawn(row)`
marks it, and the ladder, Gordon's ladder score and the ledger skip it.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime

PENDING = "pending"
TOOL = "send_imessage"
REPLACED = "It replaces request {ids}, which is withdrawn."   # added to the tool text
REPLACED_BY = "replaced by request "    # the reason on a withdrawn card
ALONGSIDE = "It is queued alongside request {ids}, as another part, each on its own card."


def add_columns(conn) -> None:
    """Add the columns older state.db files lack to the approvals table.

    taint (decision 0015): what had tainted the turn when the call was queued.
    conversation (decision 0250): the thread that queued it, so a redraft stays in it.
    """
    have = {r[1] for r in conn.execute("PRAGMA table_info(requests)")}
    for column in ("taint", "conversation"):
        if column in have:
            continue
        try:
            conn.execute(f"ALTER TABLE requests ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError:   # the dashboard and a turn raced to add it
            pass


def withdrawn(row: dict) -> bool:
    """True for a card a redraft replaced: declined by the Estate, not by
    the owner, so it is never counted as his verdict."""
    return row.get("status") == "declined" and str(row.get("reason") or "").startswith(REPLACED_BY)


def supersede(store, new_id: int, tool: str, same: Callable[[dict], bool],
              conversation: str) -> list[int]:
    """Decline every other pending `tool` row in `store` in the same
    `conversation` whose args `same` matches, as replaced by `new_id`, however
    long it has waited: the conversation is the only bound. A card with no
    conversation never withdraws one: a redraft is only ever recognised
    within one thread. Each UPDATE is conditional on pending, so a verdict
    landing at the same moment wins cleanly. Returns the ids withdrawn."""
    if not conversation:
        return []
    now = datetime.now(UTC)
    with closing(store._connect()) as conn, conn:
        turn = (conn.execute("SELECT turn_id FROM requests WHERE id = ?", (new_id,)).fetchone() or [""])[0]
        # parts queued in the same turn are not redrafts (15 Dec, requests 126 to 128)
        rows = conn.execute("SELECT * FROM requests WHERE tool = ? AND status = ? AND id != ? "
                            "AND conversation = ? AND (? = '' OR turn_id != ?) ORDER BY id",
                            (tool, PENDING, new_id, conversation, turn, turn)).fetchall()
        gone = []
        for row in rows:
            if not same(store._row(row)["args"] or {}):
                continue
            cur = conn.execute("UPDATE requests SET status = 'declined', decided_at = ?, reason = ? "
                               "WHERE id = ? AND status = ?",
                               (now.isoformat(timespec="seconds"), f"{REPLACED_BY}{new_id}",
                                row["id"], PENDING))
            if cur.rowcount == 1:
                gone.append(int(row["id"]))
        return gone


def replace(store, new_id: int, tool: str, args: dict, conversation: str) -> list[int]:
    """The ids a newly queued card withdraws: none unless it is a text."""
    return supersede(store, new_id, tool, same_recipient(args), conversation) if tool == TOOL else []


def note(replaced: list[int], beside: list[int] = ()) -> str:
    """What the tool text adds when cards were withdrawn or sit beside it, or ""."""
    out = " " + REPLACED.format(ids=", ".join(str(i) for i in replaced)) if replaced else ""
    return out + (" " + ALONGSIDE.format(ids=", ".join(str(i) for i in beside)) if beside else "")


def alongside(store, new_id: int, tool: str, args: dict, conversation: str) -> list[int]:
    """The pending parts to the same person queued earlier in the same turn."""
    if tool != TOOL or not conversation:
        return []
    same = same_recipient(args)
    with closing(store._connect()) as conn:
        turn = (conn.execute("SELECT turn_id FROM requests WHERE id = ?", (new_id,)).fetchone() or [""])[0]
        if not turn:
            return []
        rows = conn.execute("SELECT * FROM requests WHERE tool = ? AND status = ? AND id != ? "
                            "AND conversation = ? AND turn_id = ? ORDER BY id",
                            (tool, PENDING, new_id, conversation, turn)).fetchall()
    return [int(r["id"]) for r in rows if same(store._row(r)["args"] or {})]


def on_queue(store, new_id: int, tool: str, args: dict, pending: bool,
             conversation: str = "") -> tuple[dict, str]:
    """For Gate.queue, once a card is saved: the approval_queued payload,
    and what the tool text adds. Only a pending card withdraws."""
    replaced = replace(store, new_id, tool, args, conversation) if pending else []
    beside = alongside(store, new_id, tool, args, conversation) if pending else []
    payload = {"id": new_id, "tool": tool, "summary": store.get(new_id)["summary"]}
    return ({**payload, "replaced": replaced} if replaced else payload), note(replaced, beside)


def recipient(args: dict) -> str:
    """Who a send_imessage card is to, the same however it was typed."""
    from estate.tools.imessage import _handle  # noqa: PLC0415
    if str(args.get("chat_id") or "").strip():
        return "chat:" + str(args["chat_id"]).strip()
    to = str(args.get("to") or "").strip()
    return _handle(to) or to.lower()


def same_recipient(args: dict) -> Callable[[dict], bool]:
    """True for an earlier card from the same signer to the same recipient."""
    who, signer = recipient(args), str(args.get("agent") or "alfred")
    return lambda old: bool(who) and recipient(old) == who and str(old.get("agent") or "alfred") == signer


def earlier_parts(store, row: dict) -> list[int]:
    """The pending parts queued before `row` in its turn, to the same person:
    the owner approves them first, so the texts arrive in order (15 Dec:
    the phone showed part 2 first, and the two went out reversed)."""
    if row.get("tool") != TOOL or not row.get("turn_id") or not row.get("conversation"):
        return []
    same = same_recipient(row.get("args") or {})
    with closing(store._connect()) as conn:
        rows = conn.execute("SELECT * FROM requests WHERE tool = ? AND status = ? AND id < ? "
                            "AND conversation = ? AND turn_id = ? ORDER BY id",
                            (TOOL, PENDING, int(row["id"]), row["conversation"], row["turn_id"])).fetchall()
    return [int(r["id"]) for r in rows if same(store._row(r)["args"] or {})]


def out_of_order(store, row: dict, verdict: str) -> str:
    """Why approving `row` now would send a later part of a message before an
    earlier one, or "". A decline is never out of order."""
    if verdict == "declined" or row.get("status") != PENDING:
        return ""
    first = earlier_parts(store, row)
    return (f"Request {first[0]} is an earlier part of this message. Approve or decline it first, "
            "so the texts arrive in order.") if first else ""
