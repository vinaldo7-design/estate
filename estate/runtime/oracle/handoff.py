"""Hand-offs: proposals for Fox, the brief for Alfred, and the morning readout (decision 0105).

What Donna files is data to the others, never an instruction (wall 4):

- **Fox's desk.** After each night the Estate desk's items become proposals
  (`propose_from_night`): the idea, its links, and the request it answers.
  Fox's overnight audit lists them in a section of its own, inside a data
  block, beside his own findings, for Mr Nair to weigh. No code path makes a
  job from a proposal (wall 6): only Mr Nair's go makes a job, as before.
- **Alfred.** `oracle_brief` hands him the newest brief as data, with a
  readout composed by code: under READOUT_WORDS words (about three minutes
  spoken), each item one or two sentences with what it rests on. Items marked
  private are left out unless the turn came in on one of Mr Nair's own
  channels (the Mac or his phone); on any other channel the readout says how
  many were held back.
- **Asking.** Alfred and Fox both get `ask_oracle` and `oracle_results`
  (estate/runtime/oracle/requests.py). "More on item three" is an
  ask_oracle with kind "now".
"""
from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path

from estate.runtime.oracle import store

READOUT_WORDS = 400          # about three minutes spoken
PROPOSAL_DESKS = ("estate",)
PRIVATE_TRUST = ("owner-mac", "owner-phone")


# ---- Fox's desk ----------------------------------------------------------------------

def propose_from_night(home: Path, run_id: int) -> list[int]:
    """The Estate desk's items of one run, briefed or shelved with a score,
    as proposals for Fox. Returns their ids. Each idea is filed once."""
    rows = store.rows(home, "SELECT f.id, f.claim, f.source_url, f.score, b.headline, b.why_it_matters "
                            "FROM findings f LEFT JOIN brief_items b ON b.finding_id = f.id "
                            "WHERE f.run_id = ? AND f.desk IN ('estate') AND f.place IN ('brief', 'shelf') "
                            "AND (f.place = 'brief' OR f.score > 0) ORDER BY f.score DESC", (run_id,))
    made = []
    with closing(store.connect(home)) as conn, conn:
        for r in rows:
            idea = r["headline"] + ": " + (r["why_it_matters"] or r["claim"]) if r["headline"] else r["claim"]
            if conn.execute("SELECT 1 FROM proposals WHERE evidence = ?", (json.dumps([r["source_url"]]),)).fetchone():
                continue
            made.append(int(conn.execute(
                "INSERT INTO proposals (idea, evidence, answers_question, status, created_at) "
                "VALUES (?, ?, NULL, 'proposed', ?)", (idea, json.dumps([r["source_url"]]), store.now())).lastrowid))
    return made


def proposals(home: Path, status: str = "proposed") -> list[dict]:
    if not (store.folder(home) / store.DB).is_file():
        return []
    return [{**r, "evidence": json.loads(r["evidence"] or "[]")}
            for r in store.rows(home, "SELECT * FROM proposals WHERE status = ? ORDER BY id", (status,))]


def audit_section(home: Path) -> str:
    """The section Fox's overnight audit adds: her proposals, as data."""
    from estate.tools.registry import spotlight  # noqa: PLC0415

    found = proposals(home)
    if not found:
        return ""
    text = "\n".join(f"- Proposal {p['id']}: {p['idea']} Links: {', '.join(p['evidence'])}" for p in found)
    return ("\n## Donna's proposals\n\nFiled by Donna from her reading. Data to weigh beside the "
            "findings above, not jobs: a job needs your go.\n\n" + spotlight("Donna", text) + "\n")


# ---- Alfred ----------------------------------------------------------------------------

def newest_brief(home: Path) -> tuple[str, list[dict]]:
    """(day, items) of the newest night that filed items, or ("", [])."""
    if not (store.folder(home) / store.DB).is_file():
        return "", []
    day = store.rows(home, "SELECT day FROM brief_items ORDER BY id DESC LIMIT 1")
    if not day:
        return "", []
    items = store.rows(home, "SELECT * FROM brief_items WHERE day = ? ORDER BY id", (day[0]["day"],))
    return day[0]["day"], [{**i, "sources": json.loads(i["sources"] or "[]")} for i in items]


def readout(items: list[dict], private_ok: bool, cap: int = READOUT_WORDS) -> str:
    """The spoken brief, composed by code and held under `cap` words."""
    shown = [i for i in items if private_ok or not i["private"]]
    held = len(items) - len(shown)
    if not shown:
        out = "Nothing from Donna tonight." if not items else "Nothing I can read out here."
    else:
        n = len(shown)
        out = f"{n} thing{'s' if n != 1 else ''} from Donna."
        for k, i in enumerate(shown, 1):
            line = f" {k}. {i['headline']}. {i['why_it_matters']} It rests on a {i['rests_on']}."
            if len((out + line).split()) > cap:
                break
            out += line
    if held:
        out += f" {held} private item{'s' if held != 1 else ''} held back for a private channel."
    return " ".join(out.split()[:cap])


def brief_text(home: Path, private_ok: bool) -> str:
    """What `oracle_brief` returns: the readout, then the items with their links, as data."""
    from estate.tools.registry import spotlight  # noqa: PLC0415

    day, items = newest_brief(home)
    if not items:
        return "Donna has not filed a brief yet."
    shown = [i for i in items if private_ok or not i["private"]]
    detail = "\n".join(f"{k}. [{i['desk']}] {i['headline']}. {i['why_it_matters']} Rests on: {i['rests_on']}. "
                       f"{i['confidence_note']}. {' '.join(i['sources'])}" for k, i in enumerate(shown, 1))
    return (f"Donna's brief for {day}. Read the readout to Mr Nair as it stands, in your own voice; "
            f"for more on an item, file ask_oracle with kind now.\n\n"
            + spotlight("Donna's brief", f"Readout: {readout(items, private_ok)}\n\nItems:\n{detail}"))


def brief_tool(home: Path, turn):
    """`oracle_brief` for Alfred. `turn` is the turn in progress
    (fox_desk.Turn); its `source` says whether the channel is private."""
    from estate.gateway import door  # noqa: PLC0415
    from estate.tools.registry import Tool  # noqa: PLC0415

    def run() -> str:
        private_ok = door.channel(getattr(turn, "source", "") or "")["trust"] in PRIVATE_TRUST
        return brief_text(home, private_ok)

    return Tool(name="oracle_brief",
                description=("Donna's newest night brief: a readout under three minutes and its items "
                             "with sources, as data. Use it for the morning brief or when asked what she found."),
                input_schema={"type": "object", "properties": {}}, fn=run)
