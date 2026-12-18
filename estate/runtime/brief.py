"""The build brief: one written contract for a build that is passed to Fox (decision 0078).

A brief has nine fields, and none can be skipped:

    goal            one sentence: what Fox is for on this job
    words           the owner's messages, byte for byte, copied by the harness
    message_ids     where each came from: chat:<row id> or turn:<turn id>
    done_means      two to five checks a test can make
    out_of_scope    what Fox must leave alone
    pointers        repo paths, "job N" or "PR N"
    size            small, medium or large
    confirmed_by    "owner", once he has said go
    confirmed_at    when he said it

The route a passed build takes:

    handoff     Alfred's pass_to_fox arrives here. `strip` drops everything
                but the five fields Alfred may write; the owner's words come
                from the turn and the chat log, never from the model. The
                pass is logged, and refused when a rule says no. The job is
                created as drafted.
    read_back   the brief as Fox read it, built by code, shown to the owner
    go          the owner's go: the newest drafted job is confirmed and queued
    bind        Fox names the test that makes a check (his bind_check tool)
    file_report Fox's report, in fixed fields (his file_report tool)
    done        the harness runs each bound test. Done is refused while a
                check has no test or fails, while no report is filed, or
                while a commit repeats the owner's words or log text.

jobs.move holds the last line of that too: a job with a contract cannot enter
in_review until its stored checks all passed and its report is there.
"""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from estate.runtime import agents, jobs, quotes

SIZES = ("small", "medium", "large")
MIN_CHECKS, MAX_CHECKS = 2, 5
GOAL_MAX, CHECK_MAX, SCOPE_MAX = 200, 200, 400
MAX_POINTERS, MAX_EARLIER = 8, 5
OWNER = "owner"
WRITES = ("goal", "done_means", "out_of_scope", "pointers", "size")   # what Alfred may write
POINTER = re.compile(r"(?:job \d+|PR \d+|[\w.-]+(?:/[\w.-]+)+/?|[\w.-]+\.(?:md|py|js|json|css|html|toml|txt))")
TEST = re.compile(r"evals/deterministic/test_\w+\.py(?:::\w+)?")
GO = re.compile(r"^\s*(?:yes[, ]+)?(?:go|go ahead|start)\s*[.!]?\s*$", re.IGNORECASE)
ASKS_FOX = re.compile(r"\b(?:fox|lucius)\b", re.IGNORECASE)
LOG = "handoffs.jsonl"
TEST_TIMEOUT = 600
REPORT_FIELDS = (
    ("changed", "What changed, by file"), ("tests_before", "Tests before"),
    ("tests_after", "Tests after"), ("reviewer", "Reviewer's verdict"),
    ("pr", "Pull request"), ("unsure", "Unsure of"), ("follow_ups", "Follow-ups"))
REPORT_MAX = 3000
FOLLOWED = ("yes", "partly", "no")   # decision 0084: the report's optional `followed` field
RULES = ("Bind each check to a test with bind_check and file your report with file_report: "
         "Done is refused until every check passes. His words are for this job only: never "
         "copy them into a commit, a lesson or the journal.")
REFUSED = "Done refused"     # how every refusal of Done starts (jobs.undone too)
LEAK = (f"{REFUSED}: a commit on this branch repeats the owner's message text or text read "
        "from the logs. Reword it.")
UNREAD = f"{REFUSED}: the branch's commits could not be read, so they could not be checked."


class Refused(ValueError):
    """A pass, a go, a check or a report that may not happen; the message says why."""


@dataclass(frozen=True)
class Brief:
    goal: str
    words: tuple[str, ...]
    message_ids: tuple[str, ...]
    done_means: tuple[str, ...]
    out_of_scope: str
    pointers: tuple[str, ...]
    size: str
    confirmed_by: str = ""
    confirmed_at: str = ""

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> Brief:
        return cls(**{k: tuple(v) if isinstance(v, list) else v for k, v in json.loads(text).items()})


def of(job: dict | None) -> Brief | None:
    """The job's contract, or None for a build typed straight to Fox."""
    return Brief.from_json(job["contract"]) if job and job.get("contract") else None


# ---- the filter, and the fields Alfred writes ----------------------------------

def strip(args: dict) -> tuple[dict, list[str]]:
    """(the fields Alfred may write, the names of everything dropped). This is
    the filter that strips the chat: no history, no memory, no other text
    rides along with a pass."""
    return ({k: args[k] for k in WRITES if k in args}, sorted(k for k in args if k not in WRITES))


def _line(value, label: str, cap: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise Refused(f"the brief needs {label}.")
    value = " ".join(value.split())
    if len(value) > cap:
        raise Refused(f"{label} is {len(value)} characters, over its {cap}. Say it shorter; "
                      "the detail is in his own words.")
    return value


def draft(fields: dict, said: list[tuple[str, str]]) -> Brief:
    """A brief from the fields Alfred wrote and the owner's messages, each an
    (id, text) pair copied by the harness. Refuses a field that is missing,
    too long or the wrong shape."""
    if not said or not all(text.strip() for _, text in said):
        raise Refused("the brief needs the owner's own words, and this turn has none.")
    checks = fields.get("done_means")
    if not isinstance(checks, (list, tuple)) or not MIN_CHECKS <= len(checks) <= MAX_CHECKS:
        raise Refused(f"done_means is {MIN_CHECKS} to {MAX_CHECKS} checks a test can make.")
    pointers = fields.get("pointers") or ()
    if not isinstance(pointers, (list, tuple)) or len(pointers) > MAX_POINTERS:
        raise Refused(f"pointers is a list of at most {MAX_POINTERS}.")
    for p in pointers:
        if not isinstance(p, str) or not POINTER.fullmatch(p.strip()):
            raise Refused(f"the pointer {str(p)[:60]!r} is not a repo path, 'job N' or 'PR N'.")
    if fields.get("size") not in SIZES:
        raise Refused(f"size is one of {', '.join(SIZES)}.")
    return Brief(
        goal=_line(fields.get("goal"), "a goal of one sentence", GOAL_MAX),
        words=tuple(text for _, text in said), message_ids=tuple(i for i, _ in said),
        done_means=tuple(_line(c, "each check", CHECK_MAX) for c in checks),
        out_of_scope=_line(fields.get("out_of_scope"), "what is out of scope", SCOPE_MAX),
        pointers=tuple(p.strip() for p in pointers), size=fields["size"])


def render(brief: Brief) -> str:
    """The brief as text, in the fields' order. Fox builds from this, and the
    owner's words are inside it exactly as he wrote them."""
    said = "\n".join(f"({i})\n<<<\n{text}\n>>>" for i, text in zip(brief.message_ids, brief.words))
    checks = "\n".join(f"{n}. {c}" for n, c in enumerate(brief.done_means, 1))
    confirmed = (f"{brief.confirmed_by}, {brief.confirmed_at}" if brief.confirmed_by
                 else "not yet: wait for his go")
    return (f"Goal: {brief.goal}\n\nMr Nair's words, verbatim:\n{said}\n\nDone means:\n{checks}\n\n"
            f"Out of scope: {brief.out_of_scope}\n"
            f"Pointers: {', '.join(brief.pointers) or 'none'}\n"
            f"Size: {brief.size}\nConfirmed by: {confirmed}\n\n{RULES}")


def read_back(job: dict) -> str:
    """What Fox says before he starts: the brief as he has it, and the ask
    for a go. Built by code, so it cannot paraphrase."""
    return (f"Fox's read-back of job {job['id']}:\n\n{render(of(job))}\n\n"
            "Tell Fox go (\"Fox, go\") and he starts. Nothing is built before that.")


# ---- the pass: logged, and refused when a rule says no -------------------------

def _connect(home: Path) -> sqlite3.Connection:
    from estate.db import connect  # noqa: PLC0415

    return connect(Path(home), check_same_thread=False)


def _log(home: Path, record: dict) -> None:
    path = Path(home) / "logs" / LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"ts": datetime.now(UTC).isoformat(timespec="seconds"), **record})
    with path.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def _earlier(conn: sqlite3.Connection, session: str, n: int) -> list[tuple[str, str]]:
    """The owner's last `n` messages to Alfred in this chat, oldest first.
    Never a message to Fox, and never a shared text (someone else's words)."""
    from estate.gateway import share  # noqa: PLC0415

    rows = conn.execute(
        "SELECT id, content FROM chat_log WHERE role = 'user' AND session_id = ? "
        "AND COALESCE(source, '') != ? ORDER BY id DESC LIMIT ?",
        (session, agents.FOX, max(0, min(int(n or 0), MAX_EARLIER)))).fetchall()
    return [(f"chat:{r[0]}", r[1]) for r in reversed(rows) if not share.is_shared(r[1])]


def handoff(home: Path, args: dict, *, message: str, turn_id: str = "", session: str = "",
            caller: str = agents.ALFRED) -> dict:
    """Pass a build to Fox. Returns the drafted job. Every pass is one line in
    <home>/logs/handoffs.jsonl, accepted or refused, without the words."""
    base = {"caller": caller, "callee": agents.FOX, "turn_id": turn_id}
    try:
        job, dropped = _handoff(home, args, message, turn_id, session, caller)
    except Refused as exc:
        _log(home, {**base, "accepted": False, "why": str(exc)})
        raise
    _log(home, {**base, "accepted": True, "job": job["id"], "dropped": dropped,
                "message_ids": list(of(job).message_ids)})
    return job


def _handoff(home, args, message, turn_id, session, caller) -> tuple[dict, list[str]]:
    from estate.gateway import share  # noqa: PLC0415
    from estate.ops.manifest import estimate  # noqa: PLC0415
    from estate.runtime import fox  # noqa: PLC0415

    if not agents.may_call(caller, agents.FOX):
        raise Refused(f"{caller} may not call Fox.")
    if not (message or "").strip():
        raise Refused("there is no message from Mr Nair in this turn to pass on.")
    if share.is_shared(message):
        raise Refused("a shared text is someone else's words, never Mr Nair's ask.")
    if not ASKS_FOX.search(message):
        raise Refused("pass a build to Fox only when Mr Nair asks, and his message does not "
                      "name Fox. Offer it; do not pass it.")
    fields, dropped = strip(args)
    conn = _connect(home)
    try:
        earlier = args.get("include_previous") or 0
        if isinstance(earlier, bool) or not isinstance(earlier, int):
            raise Refused(f"include_previous is a whole number from 0 to {MAX_EARLIER}.")
        said = _earlier(conn, session, earlier) if session else []
        said.append((f"turn:{turn_id}" if turn_id else "turn", message))
        brief = draft(fields, said)
        text = render(brief)
        if (n := estimate(text)) > fox.BRIEF_TOKENS:
            raise Refused(f"the brief is about {n:,} tokens, over Fox's {fox.BRIEF_TOKENS:,}. "
                          "Pass fewer earlier messages.")
        job_id = jobs.create(conn, text, status=jobs.DRAFTED, contract=brief.to_json())
        return jobs.get(conn, job_id), dropped
    finally:
        conn.close()


# ---- the owner's go ------------------------------------------------------------

def confirm(conn: sqlite3.Connection, job_id: int, by: str = OWNER, now: datetime | None = None) -> dict:
    """The owner said go: the contract records who and when, and the job is
    queued. Only a drafted job with a contract can be confirmed."""
    job = jobs.get(conn, job_id)
    brief = of(job)
    if brief is None or job["status"] != jobs.DRAFTED:
        raise Refused(f"job {job_id} is not a drafted brief.")
    when = (now or datetime.now(UTC)).isoformat(timespec="seconds")
    brief = Brief(**{**asdict(brief), "confirmed_by": by, "confirmed_at": when})
    jobs.update(conn, job_id, contract=brief.to_json(), brief=render(brief))
    jobs.move(conn, job_id, jobs.CONFIRMED)
    return jobs.move(conn, job_id, jobs.QUEUED)


def waiting(conn: sqlite3.Connection) -> dict | None:
    """What a go applies to, unchanged: the newest drafted brief; else the
    newest job whose Done was refused (never one paused on a question of
    Fox's, which needs an answer, not a go); else None."""
    if (drafted := jobs.newest(conn, jobs.DRAFTED)) is not None and drafted.get("contract"):
        return drafted
    held = jobs.newest(conn, jobs.NEEDS_YOU)
    if held and held.get("contract") and held.get("reason", "").startswith(REFUSED):
        return held
    return None


def go(conn: sqlite3.Connection) -> dict | None:
    """The owner's go: `waiting`, with a drafted brief confirmed and queued."""
    job = waiting(conn)
    return confirm(conn, job["id"]) if job and job["status"] == jobs.DRAFTED else job


# ---- the checks, the report and the Done gate ----------------------------------

def checks(job: dict) -> list[dict]:
    """One row per check in the contract: {n, says, test, passed}. `test` is
    empty until Fox binds one; `passed` is None until the harness has run it."""
    bound = {c["n"]: c for c in json.loads(job.get("checks") or "[]")}
    return [{"n": n, "says": says, "test": bound.get(n, {}).get("test", ""),
             "passed": bound.get(n, {}).get("passed")}
            for n, says in enumerate(of(job).done_means, 1)]


def bind(conn: sqlite3.Connection, job_id: int, number: int, test: str, repo: Path) -> dict:
    """Name the test that makes check `number`. The test is a pytest id under
    evals/deterministic/ and its file must exist in the workshop copy."""
    job = jobs.get(conn, job_id)
    if of(job) is None:
        raise Refused(f"job {job_id} has no brief, so it has no checks to bind.")
    rows = checks(job)
    test = str(test or "").strip()
    if not 1 <= int(number) <= len(rows):
        raise Refused(f"the brief has checks 1 to {len(rows)}.")
    if not TEST.fullmatch(test):
        raise Refused("a check's test is a pytest id such as "
                      "evals/deterministic/test_x.py::test_name.")
    if not (Path(repo) / test.split("::")[0]).is_file():
        raise Refused(f"{test.split('::')[0]} is not in the workshop copy.")
    rows[int(number) - 1].update(test=test, passed=None)
    jobs.update(conn, job_id, checks=json.dumps(rows))
    return rows[int(number) - 1]


def run_test(repo: Path, test: str) -> bool:
    """Run one bound test in the workshop copy. The command is built from
    constants and a test id that matched TEST, never from free text."""
    if not TEST.fullmatch(test):
        return False
    try:
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", test],
                              cwd=repo, capture_output=True, text=True, timeout=TEST_TIMEOUT,
                              check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def verify(conn: sqlite3.Connection, job_id: int, repo: Path,
           run: Callable[[Path, str], bool] | None = None) -> list[dict]:
    """Run every bound check (with `run_test` unless told otherwise) and store
    what each did."""
    rows, run = checks(jobs.get(conn, job_id)), run or run_test
    for row in rows:
        row["passed"] = bool(run(Path(repo), row["test"])) if row["test"] else None
    jobs.update(conn, job_id, checks=json.dumps(rows))
    return rows


def _changes(repo: Path) -> str | None:
    """Every commit on Fox's branch that the live branch does not have, with
    its message and its diff. None when git could not say."""
    from estate.runtime import ship  # noqa: PLC0415

    ok, out = ship.git(repo, "log", "-p", f"{ship.REMOTE}/{ship.BASE}..HEAD")
    return out if ok else None


def split_log(log: str) -> tuple[str, str]:
    """`git log -p` split into (new, old) (decision 0274). new is the commit
    messages and the added lines of the diffs, without the leading "+"; old
    is the removed and context lines, without their first character. A
    removed or context line is the trunk's text already. Header lines
    (commit, Author, Date, diff, index, ---, +++) and "\\ No newline" are in
    neither."""
    new, old, hunk = [], [], False
    for line in (log or "").splitlines():
        if line.startswith(("commit ", "diff --git ")):
            hunk = False
        elif line.startswith("@@"):
            hunk = True
        elif hunk and line.startswith("+"):
            new.append(line[1:])
        elif hunk and line.startswith((" ", "-")):
            old.append(line[1:])
        elif not hunk and line.startswith("    "):  # git indents a message by four
            new.append(line)
    return "\n".join(new), "\n".join(old)


def leak(home: Path, repo: Path, extra: str = "",
         changes: Callable[[Path], str | None] | None = None) -> str | None:
    """LEAK when the branch's new text (commit messages and added lines), or
    `extra` (a PR's title and summary, checked whole), repeats the owner's
    words or log text; UNREAD when the commits could not be read; else None.
    A run the diff also removes or keeps as context is already on the trunk
    and does not count (decision 0274). Asked before a push, before a PR and
    at Done."""
    quoted = quotes.sources(home)
    if quotes.found(extra, quoted):
        return LEAK
    text = (changes or _changes)(Path(repo))
    if text is None:
        return UNREAD if quoted else None     # nothing to protect: nothing to read
    new, old = split_log(text)
    return LEAK if not (quotes.runs(new) - quotes.runs(old)).isdisjoint(quoted) else None


def done(conn: sqlite3.Connection, job_id: int, home: Path, repo: Path | None = None,
         run: Callable[[Path, str], bool] | None = None,
         changes: Callable[[Path], str | None] | None = None) -> str | None:
    """Why this job may not be marked done yet, or None when it may. A build
    typed straight to Fox has no contract and is never held here."""
    job = jobs.get(conn, job_id)
    if of(job) is None:
        return None
    if repo is None:
        from estate.runtime import workshop  # noqa: PLC0415

        repo = workshop.root()
    verify(conn, job_id, repo, run)
    if (why := jobs.undone(jobs.get(conn, job_id))) is not None:
        return why
    return leak(home, repo, changes=changes)


def file_report(conn: sqlite3.Connection, job_id: int, fields: dict, now: datetime | None = None) -> dict:
    """Store Fox's report. Every fixed field must be there; steps and minutes
    come from the board, not from him."""
    job = jobs.get(conn, job_id)
    if job is None:
        raise Refused(f"no job {job_id}.")
    report = {}
    for key, label in REPORT_FIELDS:
        value = fields.get(key)
        if not isinstance(value, str) or not value.strip():
            raise Refused(f"the report needs '{label}' ({key}). Write 'none' when there is none.")
        report[key] = value.strip()[:REPORT_MAX]
    start = job.get("started_at") or job.get("created_at")
    elapsed = (now or datetime.now(UTC)) - datetime.fromisoformat(start)
    report.update(steps=job.get("steps", 0), minutes=max(0, int(elapsed.total_seconds() // 60)))
    # Decision 0084: whether he followed the recipe he was offered, when he says
    followed = str(fields.get("followed") or "").strip().lower()
    if followed and followed not in FOLLOWED:
        raise Refused(f"followed is one of {', '.join(FOLLOWED)}.")
    jobs.update(conn, job_id, report=json.dumps(report, ensure_ascii=False),
                **({"followed": followed} if followed else {}))
    return report


def report_text(job: dict) -> str:
    """Fox's report as the owner reads it, field by field in the fixed order.
    A job with no filed report gives Fox's last reply as he wrote it."""
    head = f"Fox's report on job {job['id']} (status: {job['status']})"
    if not job.get("report"):
        if job.get("reply"):
            return f"{head}, as he wrote it:\n\n{job['reply']}"
        return f"{head}: he has filed no report yet."
    report = json.loads(job["report"])
    lines = [f"{label}: {report[key]}" for key, label in REPORT_FIELDS]
    lines.append(f"Steps and minutes: {report['steps']} steps, {report['minutes']} minutes")
    return head + "\n\n" + "\n".join(lines)


# ---- the tools Fox sees --------------------------------------------------------

def tools(home: Path, repo: Path, job: int | None = None) -> list:
    """bind_check and file_report, for the job on his bench."""
    from estate.tools.registry import Tool  # noqa: PLC0415

    def on_bench(act) -> str:
        conn = _connect(home)
        try:
            row = jobs.get(conn, job) if job is not None else jobs.running(conn)
            if row is None:
                return "Refused: no job is on the bench."
            return act(conn, row)
        except Refused as exc:
            return f"Refused: {exc}"
        finally:
            conn.close()

    def bind_check(check: int = 0, test: str = "") -> str:
        def act(conn, job):
            row = bind(conn, job["id"], check, test, repo)
            return f"Check {row['n']} (\"{row['says']}\") is bound to {row['test']}. The harness runs it when you finish."
        return on_bench(act)

    def do_report(**fields) -> str:
        def act(conn, job):
            report = file_report(conn, job["id"], fields)
            return f"Report filed for job {job['id']}: {report['steps']} steps, {report['minutes']} minutes."
        return on_bench(act)

    text = {"type": "string"}
    return [
        Tool(name="bind_check",
             description="Name the test that makes one of the brief's Done-means checks. The "
                         "harness runs it when your turn ends and refuses Done while it fails.",
             input_schema={"type": "object", "properties": {
                 "check": {"type": "integer", "description": "The check's number in the brief."},
                 "test": {"type": "string",
                          "description": "evals/deterministic/test_x.py::test_name"}},
                 "required": ["check", "test"]},
             fn=bind_check),
        Tool(name="file_report",
             description="File your report on the job, in its fixed fields. Write 'none' for a "
                         "field with nothing to say. Steps and minutes are added for you.",
             input_schema={"type": "object",
                           "properties": {
                               **{key: {**text, "description": label} for key, label in REPORT_FIELDS},
                               "followed": {**text, "enum": list(FOLLOWED), "description":
                                            "Only when a recipe was offered: did you follow it?"}},
                           "required": [key for key, _ in REPORT_FIELDS]},
             fn=do_report),
    ]
