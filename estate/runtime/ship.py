"""The ship path: Fox pushes and opens a pull request; Mr Nair's mr merges (decision 0076).

Fox has two shipping tools, and every command they run is built here from
constants, never from model text, as estate/tools/github.py does it:

    ship_push      git push origin HEAD:refs/heads/<branch>, from his workshop
                   copy, only when that copy is on BRANCH or a job's branch
    ship_open_pr   a draft pull request from that branch into BASE, or the body
                   of the one already open; then a merge card joins the
                   approval queue

Each job builds on its own branch, BRANCH-job-<id> (decision 0144), so each
job is its own pull request and its own ship. The dashboard moves his copy
onto it when the job starts (`start_job`); Fox himself cannot switch
branches. A job's branch starts from where his copy is, so a later job
carries an earlier one that has not merged yet; its PR shrinks to its own
commits once the earlier one merges.

The merge card holds the PR, the commit it was opened at, the test counts and
the review's verdict. A job's card is stored as "checking" (decision 0247):
Gordon checks the PR first (review_gate.py), a failure goes back to Fox, and
only a card he passed, or one still failing after Fox's rounds of fixes, is
released to Mr Nair as pending. Fox never merges. A merge happens only inside
an approval verdict on that card (`runner`), which Mr Nair gives on the
Approvals page or by typing "ship" (or the old "mr") to Alfred; no rule can
approve it for him (approvals.py refuses one). His approve is the last word:
Gordon's verdict is not checked again at the merge. It is refused only when:

    - the request is not a merge card the owner just approved (its id is given)
    - the PR's head has moved since the commit Gordon checked

After the merge the live checkout is fast-forwarded and a restart request is
written. The supervisor (scripts/supervisor.py) restarts when nothing is
running and no call is live, runs the smoke check, and rolls back on a
failure. `settle` reads its log and marks the job live or failed.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from estate.runtime import agent_skills, approvals, jobs, pr_block

BRANCH = "claude/project-thread-yhmc9f"     # Fox's branch, and the stem of each job's branch
JOB_BRANCH = re.compile(rf"^{re.escape(BRANCH)}-job-\d+$")
BASE = "claude/project-thread-u075po"       # what the live checkout runs
REMOTE = "origin"
MERGE_TOOL = "merge_pr"
ATTRIBUTION = (
    '<!-- claude-projects-attribution: {"github_login":"vinaldo7-design"} -->\n'
    "_Requested by **Vinay** · [project thread](https://claude.ai/code/project/"
    "chan_01GawJ4PeXaGvqt11XufEr7R?thread=cmsg_01GawJ4PeXaGvqt11XufEr7RCnKhCWqqdTQphzDmNrZiAy)_"
)
# "ship" is his word to merge and restart (Mr Nair, 2026-12-11), with or without
# PR numbers: "ship", "ship 34", "ship 198 and 197", "ship 180, 188, 189". A
# trailing agent name and "approve anyway" or "override" may follow, as in
# "ship 199, fox" (decision 0248). The old "mr" and "m&r" still work, bare.
_PR = r"(?:pr\s*)?#?\d+"
_AND = r"(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s*&\s*)"
_TAIL = r"(?:fox|lucius|alfred|approve\s+anyway|override)"
MR = re.compile(rf"^\s*(?:m\s*&?\s*r|ship(?P<prs>\s+{_PR}(?:{_AND}{_PR})*)?"
                rf"(?P<tail>(?:[\s,;:-]+{_TAIL})*))\s*[.!]?\s*$", re.IGNORECASE)
# ship_word reads the PRs and the override out of a match, and answers it.
VERDICTS = ("approve", "changes")
TIMEOUT = 120
TITLE_MAX = 120
PLAIN_MAX = 200   # the sentence on the merge card the owner reads (approvals.merge_sentence)
SUMMARY_MAX = 6000


class Refused(ValueError):
    """A shipping step that may not happen, with the reason in a sentence."""


def _run(argv: list[str], cwd: Path | None = None, timeout: int = TIMEOUT) -> tuple[bool, str]:
    try:
        p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           check=False)
    except FileNotFoundError:
        return False, f"{argv[0]} is not installed"
    except subprocess.TimeoutExpired:
        return False, f"{argv[0]} timed out after {timeout}s"
    return p.returncode == 0, (p.stdout if p.returncode == 0 else (p.stderr or p.stdout)).strip()


def git(repo: Path, *args: str) -> tuple[bool, str]:
    return _run(["git", "-C", str(repo), *args])


def branch(repo: Path) -> str:
    ok, out = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    return out if ok else ""


def head(repo: Path) -> str:
    ok, out = git(repo, "rev-parse", "HEAD")
    return out if ok else ""


def job_branch(job_id: int) -> str:
    """The branch one job builds and ships on (decision 0144)."""
    return f"{BRANCH}-job-{int(job_id)}"


def pushable(name: str) -> bool:
    """Fox pushes only BRANCH or a job's branch."""
    return name == BRANCH or bool(JOB_BRANCH.match(name or ""))


def start_job(repo: Path, job_id: int) -> str:
    """Put his copy on the job's own branch, starting from where the copy is.
    A copy with uncommitted changes is left where it is, so nothing of his is
    lost; the job then ships on whatever branch it is on. Returns the branch."""
    on = branch(repo)
    want = job_branch(job_id)
    if on == want or not pushable(on):
        return on
    ok, dirty = git(repo, "status", "--porcelain")
    if not ok or dirty:
        return on
    ok, _ = git(repo, "checkout", "-q", "-B", want, "HEAD")
    return want if ok else on


# ---- the code host -------------------------------------------------------------

class GitHub:
    """Pull requests through the `gh` CLI Mr Nair signed into. Each argv is
    fixed here; only the title, the body file and a PR number fill slots."""

    def find(self, repo: Path) -> dict | None:
        ok, out = _run(["gh", "pr", "list", "--head", branch(repo), "--base", BASE, "--state", "open",
                        "--json", "number,url,headRefOid", "--limit", "1"], cwd=repo)
        if not ok:
            raise Refused(f"gh could not list pull requests: {out[:200]}")
        rows = json.loads(out or "[]")
        return ({"number": rows[0]["number"], "url": rows[0]["url"],
                 "head": rows[0]["headRefOid"]} if rows else None)

    def open(self, repo: Path, title: str, body_file: Path) -> dict:
        found = self.find(repo)
        if found:
            ok, out = _run(["gh", "pr", "edit", str(found["number"]), "--title", title,
                            "--body-file", str(body_file)], cwd=repo)
            if not ok:
                raise Refused(f"gh could not update PR {found['number']}: {out[:200]}")
            return found
        ok, out = _run(["gh", "pr", "create", "--draft", "--base", BASE, "--head", branch(repo),
                        "--title", title, "--body-file", str(body_file)], cwd=repo)
        if not ok:
            raise Refused(f"gh could not open the pull request: {out[:200]}")
        found = self.find(repo)
        if not found:
            raise Refused("gh opened the pull request but cannot find it")
        return found

    def head(self, repo: Path, number: int) -> str:
        ok, out = _run(["gh", "pr", "view", str(int(number)), "--json", "headRefOid,state"], cwd=repo)
        if not ok:
            raise Refused(f"gh could not read PR {number}: {out[:200]}")
        return json.loads(out)["headRefOid"]

    def merge(self, repo: Path, number: int) -> str:
        n = str(int(number))
        _run(["gh", "pr", "ready", n], cwd=repo)   # a draft cannot merge; already ready is fine
        ok, out = _run(["gh", "pr", "merge", n, "--merge"], cwd=repo)
        if not ok:
            raise Refused(f"gh could not merge PR {n}: {out[:200]}")
        ok, out = _run(["gh", "pr", "view", n, "--json", "mergeCommit"], cwd=repo)
        return (json.loads(out).get("mergeCommit") or {}).get("oid", "") if ok else ""


# ---- Fox's two tools -----------------------------------------------------------

def push(repo: Path) -> str:
    """Push Fox's copy to the branch it is on. Refused unless that is BRANCH
    or a job's branch."""
    on = branch(repo)
    if not pushable(on):
        raise Refused(f"Push refused: the workshop copy is on '{on or 'no branch'}', and Fox "
                      f"pushes only {BRANCH} or its job branches.")
    ok, out = git(repo, "push", REMOTE, f"HEAD:refs/heads/{on}")
    if not ok:
        raise Refused(f"Push failed: {out[:300]}")
    return f"Pushed {head(repo)[:7]} to {on}."


def count_tests(repo: Path) -> dict:
    """The deterministic suite's counts in the workshop copy."""
    _, out = _run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                   "evals/deterministic"], cwd=repo, timeout=900)
    found = dict.fromkeys(("passed", "failed", "skipped"), 0)
    for n, word in re.findall(r"(\d+) (passed|failed|skipped|errors?)", out):
        found["failed" if word.startswith("error") else word] += int(n)
    return found


def _body(summary: str, tests: dict) -> str:
    # Decision 0273: the "For Mr Nair" block is the first thing in the body;
    # the attribution closes it.
    parts, rest = pr_block.split(summary)
    block = f"{pr_block.markdown(parts)}\n" if not pr_block.missing(parts) else ""
    summary = rest if block else summary
    return (f"{block}## Summary\n\n{summary.strip()}\n\n## Tests\n\n"
            f"Deterministic suite in the workshop copy: {tests.get('passed', 0)} passed, "
            f"{tests.get('failed', 0)} failed, {tests.get('skipped', 0)} skipped.\n\n"
            "Written by Fox. Merges only on Mr Nair's mr, after a blind review.\n\n"
            f"{ATTRIBUTION}\n")


def open_pr(repo: Path, home: Path, title: str, summary: str, *, host=None,
            tests: Callable[[Path], dict] = count_tests, job_id: int | None = None,
            plain: str = "") -> dict:
    """Open (or update) the draft PR for what is pushed, and queue its merge
    card. Returns the card as stored."""
    host = host or GitHub()
    title = " ".join(str(title or "").split())
    if not title or len(title) > TITLE_MAX:
        raise Refused(f"A pull request needs a one-line title of at most {TITLE_MAX} characters.")
    summary = str(summary or "").strip()[:SUMMARY_MAX]
    local = head(repo)
    git(repo, "fetch", REMOTE, branch(repo))
    ok, remote = git(repo, "rev-parse", "FETCH_HEAD")
    if not ok or remote != local:
        raise Refused("Open refused: push first. The branch on GitHub is not the commit in the "
                      "workshop copy.")
    counts = tests(repo)
    body = Path(home) / "run" / "pr-body.md"
    body.parent.mkdir(parents=True, exist_ok=True)
    body.write_text(_body(summary, counts), encoding="utf-8")
    pr = host.open(repo, title, body)
    store = approvals.Store(Path(home))
    for row in store.all():   # an older card for the same PR is superseded, not left to approve
        if row["tool"] != MERGE_TOOL or row["args"].get("pr") != pr["number"]:
            continue
        if row["status"] == approvals.CHECKING:
            drop(home, row["id"], "superseded by a newer push")
        elif row["status"] == approvals.PENDING and store.claim(row["id"]):
            store.finish(row["id"], "declined", reason="superseded by a newer push")
    card = {"pr": pr["number"], "url": pr["url"], "head": local, "title": title,
            "tests": counts, "review": "pending", "notes": "", "job": job_id,
            "plain": " ".join(str(plain or "").split())[:PLAIN_MAX],
            "summary": summary}   # decision 0232: the source of Fox's paragraph
    parts = pr_block.split(summary)[0]
    if not pr_block.missing(parts):
        card["for_mr_nair"] = parts   # decision 0273: the build card's four headings
    # Decision 0247: Gordon checks first. A job's card waits as "checking", out
    # of the owner's sight, until he passes it (review_gate.review_card).
    status = approvals.CHECKING if job_id is not None else approvals.PENDING
    rid = store.queue(MERGE_TOOL, card, said=f"Merge PR {pr['number']}: {title}", status=status)
    if job_id is not None:
        _job_fields(home, job_id, pr=pr["number"], card=rid)
        from estate.runtime import build_notes  # noqa: PLC0415
        build_notes.later_fox(Path(home), card, summary)   # decision 0232: Fox's "What I built"
    return store.get(rid)


def release(home: Path, request_id: int) -> bool:
    """Hand a card Gordon passed to the owner: checking to pending (decision
    0247). One conditional UPDATE, so a card already decided is left alone."""
    with closing(sqlite3.connect(approvals.Store(Path(home)).path)) as conn, conn:
        return conn.execute("UPDATE requests SET status = ? WHERE id = ? AND status = ?",
                            (approvals.PENDING, int(request_id), approvals.CHECKING)).rowcount == 1


def drop(home: Path, request_id: int, reason: str) -> bool:
    """Close a card that never reached the owner (still checking): Gordon sent
    its PR back to Fox, or a newer push superseded it."""
    with closing(sqlite3.connect(approvals.Store(Path(home)).path)) as conn, conn:
        return conn.execute("UPDATE requests SET status = 'declined', reason = ?, decided_at = ? "
                            "WHERE id = ? AND status = ?",
                            (str(reason)[:2000], datetime.now(UTC).isoformat(timespec="seconds"),
                             int(request_id), approvals.CHECKING)).rowcount == 1


def review(home: Path, request_id: int, verdict: str, notes: str = "", gate: str | None = None) -> dict:
    """The blind reviewer's verdict on a merge card: approve, or changes.
    `gate` is Gordon's ("pass" or "block", set by review_gate.py); a card he
    blocked keeps his block whoever reviews it after. A card he is still
    checking (approvals.CHECKING) can take his verdict too."""
    if verdict not in VERDICTS:
        raise Refused(f"A review verdict is one of {', '.join(VERDICTS)}.")
    store = approvals.Store(Path(home))
    row = store.get(int(request_id))
    if row is None or row["tool"] != MERGE_TOOL or row["status"] not in (approvals.PENDING,
                                                                         approvals.CHECKING):
        raise Refused(f"Request {request_id} is not a waiting merge card.")
    card = {**row["args"], "review": verdict, "notes": str(notes)[:2000]}
    if gate is not None:
        card["gate"] = gate
    elif verdict == "approve" and card.get("gate") in HELD_GATES:
        card.pop("gate")    # a later approve settles a held card; a block is kept
    with closing(sqlite3.connect(store.path)) as conn, conn:   # decision 0246: closed, not only committed
        conn.execute("UPDATE requests SET args = ? WHERE id = ?", (json.dumps(card), row["id"]))
    if verdict == "approve":
        _awaiting(home, card.get("job"))
    return store.get(row["id"])


HELD_GATES = ("look", "signoff")   # held by Gordon before decision 0247; old cards may still carry it


def after_turn(home: Path, job_id: int) -> None:
    """Fox's turn ended in review: if its card was already approved by the
    reviewer, the job goes straight on to wait for the ship."""
    conn = _conn(home)
    try:
        job = jobs.get(conn, int(job_id))
    finally:
        conn.close()
    if job and job.get("card"):
        row = approvals.Store(Path(home)).get(int(job["card"]))
        if row and row["args"].get("review") == "approve":
            _awaiting(home, job_id)


def _awaiting(home: Path, job_id) -> None:
    """A reviewed job whose turn has ended waits for the ship. One still
    building gets there when its turn ends (the dashboard calls this too)."""
    if job_id is None:
        return
    conn = _conn(home)
    try:
        job = jobs.get(conn, int(job_id))
        if job and job["status"] == jobs.IN_REVIEW:
            jobs.move(conn, job["id"], jobs.AWAITING_MR)
    finally:
        conn.close()


def set_override(home: Path, request_id: int, on: bool = True) -> None:
    """Mark (or unmark) a waiting merge card as approved by the owner over
    Gordon's block. Set only by the dashboard's verdict route, right before it
    decides the card, and read by `merge` from the stored card, never from the
    arguments of a call, so an edit cannot add it."""
    store = approvals.Store(Path(home))
    row = store.get(int(request_id))
    if row is None or row["tool"] != MERGE_TOOL or row["status"] != approvals.PENDING:
        return
    card = {k: v for k, v in row["args"].items() if k != "override"}
    if on:
        card["override"] = True
    with closing(sqlite3.connect(store.path)) as conn, conn:
        conn.execute("UPDATE requests SET args = ? WHERE id = ?", (json.dumps(card), row["id"]))


def blocked(home: Path, request_id: int) -> bool:
    """Whether the card is one Gordon blocked."""
    row = approvals.Store(Path(home)).get(int(request_id))
    return bool(row and row["tool"] == MERGE_TOOL and row["args"].get("gate") == "block")


def overridable(home: Path, request_id: int) -> bool:
    """Whether the owner may approve this merge card over Gordon: he blocked it,
    or his review has not said approve yet (decision 0214)."""
    row = approvals.Store(Path(home)).get(int(request_id))
    return bool(row and row["tool"] == MERGE_TOOL and row["status"] == approvals.PENDING
                and _owner_may_override(row["args"]))


def _owner_may_override(card: dict) -> bool:
    """A card the owner may approve over Gordon: blocked, held for his look or
    sign-off (decision 0245), or not yet reviewed."""
    return (card.get("gate") == "block" or card.get("gate") in HELD_GATES
            or card.get("review", "pending") == "pending")


def not_ready(home: Path, request_id: int, verb: str, override: bool = False) -> str | None:
    """Why an approve on this request must wait, before it is claimed: a merge
    card whose blind review has not said approve. None for anything else, so
    an early ship leaves the card waiting instead of using it up."""
    row = approvals.Store(Path(home)).get(int(request_id))
    if verb != "approve" or row is None or row["tool"] != MERGE_TOOL:
        return None
    if row["status"] == approvals.PENDING:
        return None     # decision 0247: Gordon already had his say before the owner saw it
    if override and _owner_may_override(row["args"]):
        return None     # the owner's explicit override; merge() still checks the card holds it
    if row["args"].get("gate") == "block":
        return (f"Gordon blocked PR {row['args'].get('pr')}: {row['args'].get('notes', '')} "
                "Fox fixes it and pushes again; a new push gets a new review.")
    if row["args"].get("gate") in HELD_GATES:
        return (f"PR {row['args'].get('pr')} needs your decision, not Gordon's: "
                f"{row['args'].get('notes', '')} Approve it over his review to merge it.")
    if row["args"].get("review") != "approve":
        return (f"PR {row['args'].get('pr')} is waiting for the blind review "
                f"(it is '{row['args'].get('review', 'pending')}'). Your ship counts once it has passed.")
    return None


def pending_card(home: Path) -> dict | None:
    """The newest merge card still waiting for a verdict."""
    rows = [r for r in approvals.Store(Path(home)).all()
            if r["tool"] == MERGE_TOOL and r["status"] == approvals.PENDING]
    return max(rows, key=lambda r: r["id"]) if rows else None


# ---- the merge, inside an approval ---------------------------------------------

def merge(home: Path, request_id: int | None, *, live: Path, host=None,
          run_args: dict | None = None) -> str:
    """Merge the card's PR. Called only from `runner`, inside an approval
    verdict, so the request is running (claimed) when it arrives here."""
    host = host or GitHub()
    if request_id is None:
        raise Refused("Merge refused: no approval id. Only Mr Nair's mr on a merge card merges.")
    row = approvals.Store(Path(home)).get(int(request_id))
    if row is None or row["tool"] != MERGE_TOOL or row["status"] != approvals.RUNNING:
        raise Refused(f"Merge refused: request {request_id} is not a merge card being approved.")
    card = row["args"]
    if run_args is not None and (run_args.get("pr"), run_args.get("head")) != (card["pr"], card["head"]):
        raise Refused("Merge refused: a merge card cannot be edited to another PR or commit.")
    # Decision 0247: Gordon checks before the owner sees a card, so the owner's
    # approve is the last word and nothing of Gordon's is checked here. Only a
    # card that reached the owner can be claimed, so this card got past him,
    # or came to the owner stuck after Fox's rounds of fixes ran out.
    if host.head(Path(live), card["pr"]) != card["head"]:
        raise Refused(f"Merge refused: PR {card['pr']} has moved since Gordon checked it. "
                      "The new push gets its own check and its own card.")
    if card.get("gate") == "block" or card.get("review") != "approve":
        # decision 0213: Gordon's verdict is kept, and the owner's ship over it is on his record
        from estate.runtime import gate_card  # noqa: PLC0415
        gate_card.overrule(home, card["pr"], early=card.get("gate") != "block")
    job_id = card.get("job")
    if job_id is not None:
        _awaiting(home, job_id)
        _move(home, job_id, jobs.MERGING)
    try:
        commit = host.merge(Path(live), card["pr"])
    except Exception as exc:
        if job_id is not None:   # 2026-12-12: PR 164's job sat in merging after GitHub refused the merge
            _move(home, job_id, jobs.IN_REVIEW, reason=f"the merge failed: {str(exc)[:200]}")
        raise
    _log_merge(home, card["pr"], job_id, commit)
    _close_cases(home, card["pr"])     # decision 0233: a merged PR's cases close
    note =f"Merged PR {card['pr']}" + (f" as {commit[:7]}" if commit else "")
    ok, _ = git(live, "fetch", REMOTE, BASE)
    ok = ok and git(live, "merge", "--ff-only", "FETCH_HEAD")[0]
    if not ok:
        # merged on GitHub, but the live copy did not follow: no restart, say why
        if job_id is not None:
            _move(home, job_id, jobs.FAILED, reason="merged, but the live copy would not "
                                                     "fast-forward; restart held")
        return f"{note}, but the live copy at {live} would not fast-forward, so no restart was asked."
    request = Path(home) / "run" / "restart-request"
    request.parent.mkdir(parents=True, exist_ok=True)
    request.write_text(f"{note} (job {job_id}), commit {head(live)[:12]}", encoding="utf-8")
    if job_id is not None:
        _move(home, job_id, jobs.RESTARTING, merge_commit=head(live),
              restart_at=datetime.now(UTC).isoformat(timespec="seconds"))
    return f"{note}. The restart waits until Alfred and Fox are idle and no call is on."


def runner(home: Path, request_id: int, *, live: Path, fallback, host=None):
    """The `run` approvals.decide takes: a merge card merges; a standing-brief
    card writes Donna's standing brief; anything else runs as before."""
    from estate.runtime.oracle import standing  # noqa: PLC0415

    def run(tool: str, args: dict, origin: str) -> str:
        if tool == MERGE_TOOL:
            return merge(home, request_id, live=live, host=host, run_args=args)
        if tool == standing.EDIT_TOOL:   # decision 0102: Donna's standing brief
            return standing.apply(home, request_id, args)
        return fallback(tool, args, origin)
    return run


# ---- after the restart ---------------------------------------------------------

def settle(home: Path, live: Path) -> list[tuple[int, str]]:
    """Mark restarting jobs live or failed from the supervisor's log: live once
    a smoke check passed on a commit that contains the merge, failed when it
    rolled back. Jobs with no verdict yet stay restarting. A live job merged
    on GitHub gets its merge commit filled in first (`_record_pr_merges`)."""
    with closing(_conn(home)) as conn:
        _record_pr_merges(conn, live)
        _settle_merging(home, conn, live, log=Path(home) / "logs" / "supervisor.jsonl")
    close_merged_cards(home, live)
    log = Path(home) / "logs" / "supervisor.jsonl"
    if not log.exists():
        return []
    events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    done = []
    conn = _conn(home)
    try:
        for job in [j for j in jobs.recent(conn, 200) if j["status"] == jobs.RESTARTING]:
            after = [e for e in events if e.get("ts", "") >= (job.get("restart_at") or "")]
            for e in after:
                if e.get("event") == "rolled back" and e.get("commit") == job["merge_commit"]:
                    jobs.move(conn, job["id"], jobs.FAILED,
                              reason=f"the smoke check failed ({e.get('why', '')}); rolled back")
                    done.append((job["id"], jobs.FAILED))
                    break
                if e.get("event") == "live" and e.get("commit") == job["merge_commit"]:
                    jobs.move(conn, job["id"], jobs.LIVE)
                    done.append((job["id"], jobs.LIVE))
                    shipped_line(conn, jobs.get(conn, job["id"]))
                    break
    finally:
        conn.close()
    for job_id, _ in done:
        retrospect(home, job_id)
    return done


def _live_commit(log: Path) -> str:
    """The commit of the supervisor's newest "live" event, or ""."""
    try:
        lines = log.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("event") == "live":
            return str(event.get("commit") or "")
    return ""


def _settle_merging(home: Path, conn, live: Path, log: Path) -> list[int]:
    """A job left in merging resolves from the records (2026-12-12: Fox still
    listed PRs 164 and 165 as waiting for a ship). Merged in the live
    checkout's history (by hand, after the card's merge was refused): it
    moves on to restarting, and to live once the running commit contains the
    merge. Not merged, and its card's merge failed: it goes back to review
    with GitHub's reason. Nothing goes over the network. Returns ids moved."""
    moved, running = [], _live_commit(log)
    for job in [j for j in jobs.recent(conn, 200) if j["status"] == jobs.MERGING and j.get("pr")]:
        ok, out = git(live, "log", "--format=%H", "-E",
                      f"--grep=^Merge pull request #{int(job['pr'])} from", "-n", "1")
        sha = out.strip() if ok else ""
        if re.fullmatch(r"[0-9a-f]{40}", sha):
            jobs.move(conn, job["id"], jobs.RESTARTING, merge_commit=sha)
            if running and git(live, "merge-base", "--is-ancestor", sha, running)[0]:
                jobs.move(conn, job["id"], jobs.LIVE)
                shipped_line(conn, jobs.get(conn, job["id"]))
            moved.append(job["id"])
            continue
        row = approvals.Store(Path(home)).get(int(job["card"])) if job.get("card") else None
        result = str((row or {}).get("result") or "")
        if row and row["status"] != approvals.PENDING and result.startswith("Error running"):
            jobs.move(conn, job["id"], jobs.IN_REVIEW, reason=f"the merge failed: {result[:200]}")
            moved.append(job["id"])
    return moved


def _record_pr_merges(conn, live: Path) -> list[int]:
    """Fill in the merge commit of a live job whose PR was merged on GitHub
    rather than through `merge` (2026-12-11: jobs for PRs 31, 32 and 34 had
    none, so Gordon could not check they stayed in scope). The commit is read
    from the live checkout's own history, GitHub's "Merge pull request #N"
    commit; nothing goes over the network. A job with no such commit stays as
    it is. Returns the ids filled in."""
    filled, merged = [], []
    for job in jobs.recent(conn, 200):
        if job["status"] != jobs.LIVE or job.get("merge_commit") or not job.get("pr"):
            continue
        ok, out = git(live, "log", "--format=%H", "-E",
                      f"--grep=^Merge pull request #{int(job['pr'])} from", "-n", "1")
        sha = out.strip() if ok else ""
        if re.fullmatch(r"[0-9a-f]{40}", sha):
            conn.execute("UPDATE jobs SET merge_commit = ? WHERE id = ?", (sha, job["id"]))
            filled.append(job["id"])
            merged.append((int(job["pr"]), job["id"], sha))
    if filled:
        conn.commit()
    for number, job_id, sha in merged:   # after the commit, or the write lock blocks the log
        _log_merge(None, number, job_id, sha, conn=conn)
    return filled


def _log_merge(home: Path | None, number, job_id, sha, conn=None) -> None:
    """One Estate log row per merged PR; the origin makes a re-check add none."""
    from estate.runtime import estate_log  # noqa: PLC0415
    links = {"pr": number, "job": job_id}
    if sha:
        links["commit"] = sha
    args = ("fox", "build", f"PR #{number} merged.")
    kw = {"links": links, "source": "trace", "origin": f"pr-merged:{number}"}
    if conn is not None:
        estate_log.record_conn(conn, *args, **kw)
    elif home is not None:
        estate_log.record(home, *args, **kw)


def _merged_here(live: Path, number) -> bool:
    ok, out = git(live, "log", "--format=%H", "-E",
                  f"--grep=^Merge pull request #{int(number)} from", "-n", "1")
    return ok and re.fullmatch(r"[0-9a-f]{40}", out.strip()) is not None


def close_merged_cards(home: Path, live: Path) -> list[int]:
    """A merge card still waiting for a PR that was merged on GitHub (the
    owner pressed Merge there) is closed, so Waiting for you lists only real
    asks (2026-12-12: cards for PRs 121 to 138 waited after their merges).
    Read from the live checkout's history, as `_record_pr_merges`; nothing
    goes over the network. Returns the card ids closed."""
    if not (Path(home) / "approvals.db").is_file():
        return []
    store, closed = approvals.Store(Path(home)), []
    for row in store.all():
        pr = (row.get("args") or {}).get("pr")
        if row["tool"] != MERGE_TOOL or row["status"] != approvals.PENDING or pr is None:
            continue
        if _merged_here(live, pr) and store.claim(row["id"]):
            store.finish(row["id"], "declined", reason="already merged on GitHub")
            closed.append(row["id"])
            _log_merge(home, pr, (row.get("args") or {}).get("job"), None)
            _close_cases(home, pr)
    return closed


def _close_cases(home: Path, pr) -> None:
    """Close Gordon's open cases on a merged or closed PR (decision 0233).
    Housekeeping: a failure here is logged and never breaks a merge."""
    from estate.runtime import review_gate  # noqa: PLC0415  (review_gate imports ship)
    try:
        review_gate.close_pr_cases(home, pr)
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).warning("closing Gordon's cases on PR %s failed: %s", pr, exc)


SHIPPED_SOURCE = "fox_shipped"


def shipped_line(conn, job: dict) -> None:
    """Decision 0082: one line in Alfred's own conversation per job that went
    live, so he knows what Fox built for him without holding the builder's
    records. It joins his newest dashboard session's window and is never
    consolidated into the owner's memory. The brief is not quoted."""
    from estate.memory import log_chat_row  # noqa: PLC0415
    from estate.runtime.session import WINDOW_SKIPS  # noqa: PLC0415  (other agents' talk)

    others = (*WINDOW_SKIPS, SHIPPED_SOURCE)
    row = conn.execute(f"SELECT session_id FROM chat_log WHERE source NOT IN ({', '.join('?' * len(others))}) "  # noqa: S608
                       "ORDER BY id DESC LIMIT 1", others).fetchone()
    pr = f", PR {job['pr']}" if job.get("pr") else ""
    log_chat_row(conn, f"[Fox shipped job {job['id']}]",
                 f"Fox shipped job {job['id']}{pr}; it is live since {job['updated_at']}. "
                 "The builds tool has the details.",
                 session_id=row[0] if row else "default", source=SHIPPED_SOURCE)
    conn.commit()


def retrospect(home: Path, job_id: int) -> None:
    """The closed job's retrospective (decision 0079). It never stops a ship."""
    from estate.runtime import retro  # noqa: PLC0415

    try:
        retro.run(Path(home), job_id)
    except Exception:
        logging.getLogger(__name__).exception("the retrospective of job %s failed", job_id)
    try:   # decision 0084: the recipe it used earns or loses trust; a live job leaves one
        from estate.runtime import recipes  # noqa: PLC0415

        recipes.settle(Path(home), job_id)
    except Exception:
        logging.getLogger(__name__).exception("the recipe step of job %s failed", job_id)


# ---- the job board, from here ---------------------------------------------------

def _conn(home: Path) -> sqlite3.Connection:
    from estate.db import connect  # noqa: PLC0415

    return connect(Path(home), check_same_thread=False)


def _job_fields(home: Path, job_id: int, **fields) -> None:
    conn = _conn(home)
    try:
        jobs.ensure(conn)
        sets = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE jobs SET {sets} WHERE id = ?", (*fields.values(), job_id))
        conn.commit()
    finally:
        conn.close()


def _move(home: Path, job_id: int, to: str, **fields) -> None:
    conn = _conn(home)
    try:
        jobs.move(conn, int(job_id), to, **fields)
    finally:
        conn.close()


# ---- the tools Fox sees --------------------------------------------------------

def tools(home: Path, repo: Path, host=None, job: int | None = None):
    """Fox's registry: the two shipping tools, nothing else."""
    from estate.tools.registry import Tool, ToolRegistry  # noqa: PLC0415

    def _running_job() -> int | None:
        if job is not None:
            return job
        conn = _conn(home)
        try:
            row = jobs.running(conn)
            return row["id"] if row else None
        finally:
            conn.close()

    def _leak(extra: str = "") -> str | None:
        """Decision 0078: nothing leaves the Mac that repeats the owner's
        message text or what Fox read in the logs."""
        from estate.runtime import brief  # noqa: PLC0415

        why = brief.leak(home, repo, extra)
        return why.replace(brief.REFUSED, "Refused") if why else None

    def do_push() -> str:
        if (why := _leak()) is not None:
            return why
        try:
            return push(repo)
        except Refused as exc:
            return str(exc)

    def do_open(title: str = "", summary: str = "", plain: str = "") -> str:
        if (why := _leak(f"{title}\n{summary}\n{plain}")) is not None:
            return why
        if (why := pr_block.refusal(summary)) is not None:   # decision 0273
            return why
        try:
            card = open_pr(repo, home, title, summary, host=host, job_id=_running_job(),
                           plain=plain)
        except Refused as exc:
            return str(exc)
        a = card["args"]
        t = a["tests"]
        return (f"PR {a['pr']} is open as a draft ({a['url']}), tests {t['passed']} passed, "
                f"{t['failed']} failed. Merge card {card['id']} waits for the blind review and "
                "Mr Nair's mr. You do not merge.")

    reg = ToolRegistry()
    reg.register(Tool(
        name="ship_push",
        description=f"Push the workshop copy's commits to {BRANCH}. Takes no arguments; "
                    "refused on any other branch.",
        input_schema={"type": "object", "properties": {}}, fn=do_push))
    reg.register(Tool(
        name="ship_open_pr",
        description=f"Open a draft pull request from {BRANCH} into {BASE} (or update the open "
                    "one) for what you pushed, run the tests, and queue the merge card for the "
                    "blind review and Mr Nair's mr. Push first. The summary must open with "
                    "the \"For Mr Nair\" block in four parts, or it is refused.\n\n"
                    + agent_skills.load("fox", "describe-pr"),
        input_schema={"type": "object", "properties": {
            "title": {"type": "string", "description": "One line, what the PR does."},
            "summary": {"type": "string", "description": (
                "Opens with the For Mr Nair block: What changes for you, How to try it "
                "(numbered steps), What could go wrong, Undo. Then what changed and why, "
                "by file.")},
            "plain": {"type": "string", "description": (
                "One sentence for Mr Nair, who does not read code: what he will notice once it "
                "is live, in everyday words. No PR or job numbers, file names or jargon. "
                "Example: \"Donna and Gordon answer calls in their own voices.\"")}},
            "required": ["title", "summary", "plain"]},
        fn=do_open))
    return reg
