"""Alfred's three tools for Fox's work: pass_to_fox, forward and builds (decision 0078).

Alfred never builds. When the owner asks him to pass something to Fox, he has:

    pass_to_fox   drafts a brief for Fox (estate/runtime/brief.py). Alfred
                  writes the goal, the checks, what is out of scope, pointers
                  and the size. The owner's words are copied by the harness
                  from this turn, so Alfred cannot paraphrase them. Fox does
                  not start until the owner tells him go.
    forward       Fox's report on a job, word for word
    builds        the job board: each job's status, read, never changed

Two things here are the harness's doing, not the model's (`settle_reply`,
called by Alfred.respond after the turn):

    - a forwarded report, and Fox's read-back of a new brief, are put under
      the reply exactly as stored when the reply does not already hold them
    - a reply about a build that says merged, shipped or live gets a
      correction line unless the job board says so

BUILDER_TOOLS names Fox's tools. build_registry drops any of them, so Alfred
never holds one.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from estate.runtime import brief, jobs
from estate.tools.registry import Tool

log = logging.getLogger(__name__)

# Claude Code's file tools, the ship path and Fox's own desk: never Alfred's.
BUILDER_TOOLS = frozenset({"Read", "Edit", "Write", "Glob", "Grep", "Bash", "Agent", "delegate_task",
                           "ship_push", "ship_open_pr", "bind_check", "file_report", "health", "logs",
                           "build_in_parallel", "build_slices"})
NAMES = ("pass_to_fox", "forward", "builds")
LIST_ROWS = 10
BOARD_HEAD = ("Fox's job board, newest first. The status is exact: a job is merged only at "
              "restarting or live.")
PASSED = re.compile(r"^Job (\d+) is drafted for Fox")
REPORT_HEAD = re.compile(r"^Fox's report on job (\d+)")
# A reply is about a build when it names one, or when a desk tool ran this turn.
_ABOUT = re.compile(r"\b(?:job \d+|PR\s*#?\d+|(?:fox|lucius)(?:'s|\s+(?:has|have|had|is|was))?\s+"
                    r"(?:\w+\s+){0,2}?(?:build|job|work|branch|fix|change|PR|merged|shipped|deployed)|"
                    r"the build|pull request)\b", re.IGNORECASE)
_SAYS = re.compile(r"\b(?P<merged>merged|shipped|deployed)\b|"
                   r"(?:\b(?:is|are|went|gone|now)|\b(?:it|that)'s) (?P<live>live)\b", re.IGNORECASE)
_NOT_YET = re.compile(r"\b(?:not|never|nothing|until|once|when|before|after|if|unless|will|would|"
                      r"cannot|to be|waiting|awaiting|whether)\b|n't", re.IGNORECASE)
_QUOTED = re.compile(r'(?<!\w)(?:"[^"\n]{1,200}"|“[^”\n]{1,200}”|`[^`\n]{1,200}`)')
_JOB = re.compile(r"\bjob (\d+)\b", re.IGNORECASE)
_PR = re.compile(r"\bPR\s*#?(\d+)\b", re.IGNORECASE)
MERGED = (jobs.RESTARTING, jobs.LIVE)


@dataclass
class Turn:
    """The turn in progress, as the pass needs it. Alfred.respond fills it."""
    message: str = ""
    turn_id: str = ""
    session: str = ""
    source: str = ""     # decision 0105: the channel, so Donna's private items stay off shared ones


def note_turn(registry, message: str, turn_id: str, session: str, source: str = "") -> None:
    """Tell the desk whose message this turn answers (called by Alfred.respond)."""
    turn = getattr(registry, "fox_turn", None)
    if turn is not None:
        turn.message, turn.turn_id, turn.session, turn.source = message, turn_id, session, source


def _board(home: Path):
    from estate.db import connect  # noqa: PLC0415

    return connect(Path(home), check_same_thread=False)


def _goal(job: dict) -> str:
    contract = brief.of(job)
    text = contract.goal if contract else " ".join(job["brief"].split())
    return text if len(text) <= 100 else text[:97] + "..."


def _report(home: Path, job: dict) -> str:
    """Fox's report, with what the build cost in tokens under it when the
    trace holds any (decision 0126). The cost is the harness's line, not
    part of what Fox filed."""
    from estate.runtime import job_spend  # noqa: PLC0415

    text = brief.report_text(job)
    try:
        cost = job_spend.line(job_spend.of(home, job))
    except Exception:
        cost = ""       # the report is never lost to a ledger that cannot be read
    return f"{text}\n{cost}" if cost else text


def _line(job: dict) -> str:
    pr = f", PR {job['pr']}" if job.get("pr") else ""
    why = f" ({job['reason']})" if job.get("reason") else ""
    return f"Job {job['id']}: {job['status']}{pr}{why}. {_goal(job)}"


def make_tools(home: Path, turn: Turn) -> list[Tool]:
    def pass_to_fox(**args) -> str:
        try:
            job = brief.handoff(home, args, message=turn.message, turn_id=turn.turn_id,
                                session=turn.session)
        except brief.Refused as exc:
            return f"Refused: {exc}"
        return (f"Job {job['id']} is drafted for Fox, not started. His read-back is shown to "
                "Mr Nair under your reply, word for word, so do not retell it. Fox starts only "
                "when Mr Nair tells him go.")

    def forward(job: int = 0) -> str:
        conn = _board(home)
        try:
            row = jobs.get(conn, int(job)) if job else next(
                (j for j in jobs.recent(conn, LIST_ROWS) if j.get("report") or j.get("reply")), None)
        finally:
            conn.close()
        if row is None:
            return f"No job {job} on the board." if job else "Fox has reported on no job yet."
        return _report(home, row)

    def builds(job: int = 0) -> str:
        conn = _board(home)
        try:
            if job:
                row = jobs.get(conn, int(job))
                if row is None:
                    return f"No job {job} on the board."
                lines = [_line(row), f"Model {row['model']}, {row['steps']} steps, updated {row['updated_at']}."]
                if brief.of(row) is not None:
                    lines += [f"Check {c['n']}: {c['says']} [{'passed' if c['passed'] else 'not passed'}]"
                              for c in brief.checks(row)]
                return "\n".join(lines)
            rows = jobs.recent(conn, LIST_ROWS)
        finally:
            conn.close()
        if not rows:
            return "The job board is empty."
        return "\n".join([BOARD_HEAD] + [_line(r) for r in rows])

    return [
        Tool(name="pass_to_fox",
             description="Pass a build to Fox, the house's builder. Use it only when Mr "
                         "Nair asks you to pass something to Fox. You write the goal, the checks "
                         "and the scope; his own message is attached by the harness, word for "
                         "word. Fox starts only on Mr Nair's go.",
             input_schema={"type": "object", "properties": {
                 "goal": {"type": "string", "description": "One sentence: what Fox is to build."},
                 "done_means": {"type": "array", "items": {"type": "string"},
                                "description": "Two to five checks a test can make."},
                 "out_of_scope": {"type": "string", "description": "What Fox must leave alone."},
                 "pointers": {"type": "array", "items": {"type": "string"},
                              "description": "Repo paths, 'job N' or 'PR N'."},
                 "size": {"type": "string", "enum": list(brief.SIZES)},
                 "include_previous": {"type": "integer",
                                      "description": "Earlier messages of his to attach too, 0 to 5."}},
                 "required": ["goal", "done_means", "out_of_scope", "size"]},
             fn=pass_to_fox),
        Tool(name="forward",
             description="Fox's report on a job, word for word. The harness shows it to Mr Nair "
                         "under your reply as written: introduce it, never retell it.",
             input_schema={"type": "object", "properties": {
                 "job": {"type": "integer", "description": "The job's number; the newest report when left out."}}},
             fn=forward),
        Tool(name="builds",
             description="Read Fox's job board: each build's exact status, pull request and "
                         "checks. Call it before you say what state a build is in. Read-only.",
             input_schema={"type": "object", "properties": {
                 "job": {"type": "integer", "description": "One job in full; the newest ten when left out."}}},
             fn=builds),
    ]


# ---- after the turn: quote, do not retell; merged needs the status --------------

def _name(call: dict) -> str:
    return str(call.get("tool") or "").split("__")[-1]


def _verbatim(home: Path, tool_calls: list[dict]) -> list[str]:
    """What must stand in the reply as stored: each forwarded report and each
    new brief's read-back, read again from the board."""
    out = []
    conn = _board(home)
    try:
        for call in tool_calls or []:
            if not isinstance(call, dict):
                continue
            head = str(call.get("output") or "")
            if _name(call) == "forward" and (m := REPORT_HEAD.match(head)):
                out.append(_report(home, jobs.get(conn, int(m.group(1)))))
            elif _name(call) == "pass_to_fox" and (m := PASSED.match(head)):
                out.append(brief.read_back(jobs.get(conn, int(m.group(1)))))
    finally:
        conn.close()
    return out


def merged_note(home: Path, reply: str, tool_calls: list[dict] | None = None) -> str:
    """A correction line when `reply` says a build is merged, shipped or live
    and the job board does not. Read from the board, never from a model."""
    used_desk = any(_name(c) in NAMES for c in tool_calls or [] if isinstance(c, dict))
    if not (used_desk or _ABOUT.search(reply or "")):
        return ""
    text = _QUOTED.sub(lambda q: " " * len(q.group()), reply or "")
    claims = set()
    for m in _SAYS.finditer(text):
        before = re.split(r"[.!?\n]", text[max(0, m.start() - 80):m.start()])[-1]
        after = re.split(r"[.!\n]", text[m.end():m.end() + 80])[0]
        if not _NOT_YET.search(before) and "?" not in after:
            claims.add("live" if m.group("live") else "merged")
    if not claims:
        return ""
    conn = _board(home)
    try:
        rows = jobs.recent(conn, 200)
    finally:
        conn.close()
    prs = _PR.findall(text)
    named = {int(n) for n in _JOB.findall(text)} | {
        r["id"] for r in rows if r.get("pr") and str(r["pr"]) in prs}
    if prs and not named:
        return ""        # a pull request that is not one of Fox's jobs: not the board's to judge
    about = [r for r in rows if r["id"] in named] if named else [
        r for r in rows if r["status"] not in (jobs.DRAFTED, jobs.CANCELLED)][:1]
    if not about:
        return "\n\nCorrection: no build on the job board is merged."
    lines = []
    for row in about:
        merged = (bool(row.get("merge_commit")) or row["status"] in MERGED
                  or (row["status"] == jobs.FAILED and row.get("reason", "").startswith("merged")))
        if "merged" in claims and not merged:
            lines.append(f"Correction: job {row['id']} is not merged. The job board says {row['status']}.")
        elif "live" in claims and row["status"] != jobs.LIVE:
            lines.append(f"Correction: job {row['id']} is not live. The job board says {row['status']}.")
    return ("\n\n" + "\n".join(lines)) if lines else ""


def settle_reply(home: Path, reply: str, tool_calls: list[dict] | None) -> str:
    """Alfred's reply once the harness has had its say (see the module's top)."""
    used = [c for c in tool_calls or [] if isinstance(c, dict) and _name(c) in NAMES]
    if not used and not _ABOUT.search(reply or ""):
        return reply                         # an everyday turn: the board is not opened
    quoted = _verbatim(home, used)
    said = reply
    for block in quoted:
        said = said.replace(block, " ")      # Fox's own words are not Alfred's claim
    note = merged_note(home, said, used)
    return reply + "".join(f"\n\n{b}" for b in quoted if b not in reply) + note
