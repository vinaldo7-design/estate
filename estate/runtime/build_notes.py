"""Build notes: what Fox built and what Gordon checked, in plain words (decision 0232).

The phone's Approvals page shows each waiting Fox build as one card. Its two
paragraphs are written once and stored where their facts already live, never
per view:

    write_fox(home, args, summary)  Fox's "What I built", on his job's row
                                    (jobs.build_note, keyed by job and commit)
    write_gordon(home, pr)          Gordon's "What I checked", on the overall
                                    row of his newest review (verdicts.note)
    annotate(home, rows)            puts both, and the facts, on each waiting card

A paragraph already stored for this job and commit, or for this review, is
never written again; a missing one is written in the background, one write at
a time. A card with no job has no row to keep Fox's paragraph on, so it shows
the one line Fox wrote for Mr Nair when he opened the PR, and no model is
asked. Gordon's one word (Clear, Concerns or Blocked) is decided here from his
verdicts, never by the model. His paragraph is a report only: it gates nothing.

Every paragraph passes `plain` on the way in: no em-dashes, no file paths, no
confidence numbers. The real writer is capped at OUTPUT_CAP output tokens
through Claude Code's own limit.
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from estate.runtime import agents, jobs, style

FOX, GORDON = agents.FOX, agents.GORDON
CLEAR, CONCERNS, BLOCKED = "Clear", "Concerns", "Blocked"
OUTPUT_CAP = 400        # output tokens per paragraph; a paragraph is under 150 words
TEXT_MAX = 900          # characters kept, a backstop behind the cap
SOURCE_MAX = 6000
REPO = Path(__file__).resolve().parents[2]

FOX_SYSTEM = (
    "You are Fox, the engineer of the Estate. Mr Nair does not read code. Tell him, in your own "
    "plain, brisk voice, in four parts, each headed exactly as here (decision 0273):\n"
    "What changes for you: one or two sentences on what he will notice.\n"
    "How to try it: numbered steps, one to a line, starting 1.\n"
    "What could go wrong: one sentence.\n"
    "Undo: how to take it back, in one sentence.\n"
    "Say what he will notice, not how it works. No file names, no paths, no jargon, no numbers "
    "about confidence, no em-dashes. Nothing else.")
GORDON_SYSTEM = (
    "You are Gordon, the Estate's inspector. You certify work you did not do. Tell Mr Nair, who "
    "does not read code, what you checked on Fox's build, in two to four short, dry, plain "
    "sentences. If a failure looks like a false alarm, call it a false alarm. No file names, no "
    "paths, no jargon, no confidence numbers, no em-dashes. Do not say whether to approve.")

# ask(home, agent, system, prompt) -> the reply. The evals pass a fake.
Ask = Callable[[Path, str, str, str], str]

_PATH = re.compile(r"`?[\w.\-]*(?:/[\w.\-]+)+/?`?|`?\b[\w\-]+\.(?:py|js|css|html|md|json|toml|db|sh)\b`?")
_CONFIDENCE = re.compile(r"\(?\b(?:confidence\s*)?(?:0\.\d+|\d{1,3}\s?%)\)?", re.IGNORECASE)
RETRY_SECONDS = 600
_lock = threading.Lock()
_busy: set[tuple] = set()              # paragraphs being written now
_failed: dict[tuple, float] = {}       # paragraphs whose last write failed, and when


def plain(text: str) -> str:
    """`text` as the card shows it: no em-dashes, paths or confidence numbers,
    each line tidied, and at most TEXT_MAX characters."""
    text = style.no_em_dashes(str(text or ""))
    text = _CONFIDENCE.sub("", _PATH.sub("it", text))
    rows = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(r for r in rows if r)[:TEXT_MAX].strip()


def fox_key(args: dict) -> str:
    return f"job {args.get('job')}:{args.get('head', '')}"


def gordon_key(found: dict | None) -> str:
    return f"review {found.get('id', '')}" if found else ""


def word(found: dict | None) -> str:
    """Gordon's one word, from his verdicts: a failed review is Blocked, a line
    he could not tell or a failed line is Concerns, else Clear. Once the gate
    has decided (decision 0272), its decision rules: sent back or stuck is
    Blocked, a pass with findings is Concerns, a pass with none is Clear."""
    from estate.runtime import verdict  # noqa: PLC0415
    from estate.runtime.gordon import store  # noqa: PLC0415

    if not found:
        return ""
    if made := found.get("decision"):
        if made.get("decision") != verdict.PASS:
            return BLOCKED
        return CONCERNS if made.get("findings") else CLEAR
    if found.get("overall") == store.FAIL:
        return BLOCKED
    seen = {r.get("verdict") for r in [*found.get("lines", []), *found.get("flags", [])]}
    return CONCERNS if seen & {store.FAIL, store.CANNOT_TELL} else CLEAR


def _conn(home: Path):
    from estate.runtime import ship  # noqa: PLC0415

    conn = ship._conn(Path(home))
    jobs.ensure(conn)
    return conn


def _job(home: Path, job_id) -> dict:
    if job_id is None:
        return {}
    conn = _conn(home)
    try:
        return jobs.get(conn, int(job_id)) or {}
    finally:
        conn.close()


def fox_note(home: Path, args: dict) -> str | None:
    """Fox's stored paragraph for merge card `args`, when it was written for
    this job and this commit; else None."""
    job = _job(home, args.get("job"))
    if job.get("build_note") and job.get("build_note_key") == fox_key(args):
        return job["build_note"]
    return None


def pr_body(home: Path, pr) -> str:
    """The PR's body on GitHub, for a card queued before the summary was kept
    on it. Empty when gh cannot read it."""
    from estate.runtime import ship  # noqa: PLC0415

    ok, out = ship._run(["gh", "pr", "view", str(int(pr)), "--json", "body"], cwd=REPO)
    try:
        return str(json.loads(out).get("body") or "")[:SOURCE_MAX] if ok else ""
    except ValueError:
        return ""


# How the PR body is read for an older card. The evals swap it.
BODY: Callable[[Path, int], str] = pr_body


def write_fox(home: Path, args: dict, summary: str = "", ask: Ask | None = None) -> str | None:
    """Write Fox's paragraph onto the job of merge card `args`, unless it is
    already written for this job and commit. Returns the stored text; None for
    a card with no job, which has no row to keep it on."""
    pr = args.get("pr")
    job = _job(home, args.get("job"))
    if pr is None or not job:
        return None
    key = fox_key(args)
    if job.get("build_note") and job.get("build_note_key") == key:
        return job["build_note"]
    summary = summary or str(args.get("summary") or "") or BODY(Path(home), int(pr))
    source = (f"Title: {args.get('title', '')}\nFor Mr Nair: {args.get('plain', '')}\n"
              f"Pull request summary:\n{summary}\nJob report:\n{job.get('report') or ''}")[:SOURCE_MAX]
    text = plain((ask or plan_ask)(Path(home), FOX, FOX_SYSTEM, source))
    if text:
        conn = _conn(home)
        try:
            jobs.update(conn, int(job["id"]), build_note=text, build_note_key=key)
        finally:
            conn.close()
    return text or None


def write_gordon(home: Path, pr, ask: Ask | None = None) -> str | None:
    """Write Gordon's paragraph onto his newest review of PR `pr`, unless that
    review already has one. Returns the stored text."""
    from estate.runtime import gate_card  # noqa: PLC0415
    from estate.runtime.gordon import review  # noqa: PLC0415
    from estate.runtime.gordon import store as gstore  # noqa: PLC0415

    found = review.for_pr(Path(home), int(pr))
    if not found:
        return None
    if found.get("note"):
        return found["note"]
    said = "\n".join(f"{x['what']}: {x['word']}. {x['reason']}" for x in gate_card.lines(home, pr))
    overall = (found.get("decision") or {}).get("headline") or found.get("reason", "")
    source = f"Your verdict: {word(found)}.\nOverall: {overall}\nYour lines:\n{said}"
    text = plain((ask or plan_ask)(Path(home), GORDON, GORDON_SYSTEM, source[:SOURCE_MAX]))
    if text:
        gstore.set_note(Path(home), found["id"], text)
    return text or None


def _thread(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True, name="build-notes").start()


# How a paragraph is written off the request: a daemon thread. The evals swap it.
SPAWN: Callable[..., None] = _thread


def _once(tag: tuple, fn, *args) -> None:
    ok = False
    try:
        fn(*args)
        ok = True
    except Exception:   # a paragraph that cannot be written stays "still writing", never breaks a page
        pass
    finally:
        with _lock:
            _busy.discard(tag)
            if ok:
                _failed.pop(tag, None)
            else:
                _failed[tag] = time.monotonic()


def later(tag: tuple, fn, *args) -> None:
    """Run `fn(*args)` in the background unless the paragraph `tag` names is
    already being written, so a page view never starts a second model call.
    A write that failed is tried again after RETRY_SECONDS."""
    with _lock:
        failed = _failed.get(tag)
        if tag in _busy or (failed is not None and time.monotonic() - failed < RETRY_SECONDS):
            return
        _busy.add(tag)
    SPAWN(_once, tag, fn, *args)


def later_fox(home: Path, args: dict, summary: str = "", ask: Ask | None = None) -> None:
    """Fox's paragraph for merge card `args`, written in the background. A
    card with no job is left alone: there is nowhere to keep the paragraph."""
    if args.get("pr") is not None and args.get("job") is not None:
        later((FOX, int(args["pr"]), fox_key(args)), write_fox, Path(home), args, summary, ask)


def later_gordon(home: Path, pr, ask: Ask | None = None, found: dict | None = None) -> None:
    """Gordon's paragraph for his newest review of PR `pr`, written in the background."""
    from estate.runtime.gordon import review  # noqa: PLC0415

    try:
        found = found or review.for_pr(Path(home), int(pr))
    except Exception:   # a review that cannot be read leaves the paragraph to the next page view
        return
    if found and not found.get("note"):
        later((GORDON, int(pr), gordon_key(found)), write_gordon, Path(home), pr, ask)


def annotate(home: Path, rows: list[dict], ask: Ask | None = None) -> list[dict]:
    """Each waiting merge card gets `build`: both paragraphs as stored (None
    while still being written), Gordon's word and the facts. A paragraph
    missing or out of date is written once, in the background, from the PR
    summary kept on the card."""
    from estate.runtime import gate_card  # noqa: PLC0415
    from estate.runtime.gordon import review  # noqa: PLC0415

    for row in rows:
        a = row.get("args") if isinstance(row.get("args"), dict) else {}
        if row.get("tool") != "merge_pr" or row.get("status") != "pending" or a.get("pr") is None:
            continue
        pr = a["pr"]
        if a.get("job") is None:
            fox = plain(a.get("plain") or "") or None   # the same rules as a written paragraph
        else:
            fox = fox_note(home, a)
            if fox is None:
                later_fox(home, a, str(a.get("summary") or ""), ask)
        pending = a.get("review", "pending") == "pending" and not a.get("gate")
        found = None if pending else review.for_pr(Path(home), int(pr))
        if found and not found.get("note"):
            later_gordon(home, pr, ask, found)
        row["build"] = {
            "pr": pr, "url": a.get("url", ""), "title": a.get("title", ""), "job": a.get("job"),
            "tests": a.get("tests") or {}, "built_at": row.get("created_at", ""),
            "fox": fox,
            "for_mr_nair": a.get("for_mr_nair"),   # decision 0273: Fox's four parts, as he wrote them
            "gordon": (found.get("note") or None) if found else None,
            "gordon_word": word(found) if found else "",
            "gordon_pending": pending,
            "lines": gate_card.lines(home, pr) if found else [],
            **gate_card.view(found),
        }
    return rows


def plan_ask(home: Path, agent: str, system: str, prompt: str) -> str:
    """The real writer: one turn on the agent's talk model, on the Claude plan,
    with no tools, its output capped at OUTPUT_CAP tokens by Claude Code."""
    from estate.loop import plan_route  # noqa: PLC0415
    from estate.runtime import talk_models  # noqa: PLC0415
    from estate.tools.registry import ToolRegistry  # noqa: PLC0415

    cwd = Path(home) / "run"
    cwd.mkdir(parents=True, exist_ok=True)
    result = plan_route.run_turn(
        plan_route.PlanClient(cwd=cwd), model=talk_models.model_for(home, agent, jobs.SONNET),
        system=system, history=[], user_message=prompt, tools=ToolRegistry(), max_iterations=1,
        cwd=cwd, env={"CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(OUTPUT_CAP)})
    return str(result.reply or "")
