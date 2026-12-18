"""The Estate inspection: Gordon keeps the house tidy by reporting on it (decision 0118).

Mr Nair asked for more of an inspector: lint the code, catch sprawl and dead
code, check that Fox is not building nonsense and that Alfred runs a tight
ship. Once a day, with no model, Gordon records these verdicts:

    lint        ruff over estate/, evals/ and scripts/: any error is a fail
    dead code   module-level functions and classes whose name appears
                nowhere else in the code or the evals
    sprawl      files over FILE_MAX lines and functions over FUNC_MAX lines
    fox builds  each build that went live in the last day: did it stay
                inside the files its slices allowed, and did code come with
                a test
    alfred      Alfred's last day: the share of his tool calls that failed,
                and in-tray requests left waiting for days
    watchdog    every scheduled check ran on time and none failed in the
                last day, and Donna's night run did not fail
    spend       each agent's tokens in the last day against its own
                week: a sudden jump is a fail
    context     what each agent's model calls usually carry in, against
                last week: calls that grew far heavier are a fail
                (decision 0138)
    secrets     each build that went live in the last day: an added line
                that looks like a secret, or a new package (decision 0122)
    change log  each of those builds: a file removed or renamed with no
                line in docs/PORT_LOG.md
    private     Alfred's replies on shared channels in the last day: none
                may carry the headline of one of Donna's private items

Dead code and sprawl are judged against the last inspection, so an old
debt does not show red every day: a new dead name or a new oversized file
or function is a fail; the first inspection sets the baseline and says
cannot_tell. The full lists are always in the report.

He still changes nothing. The verdicts and reports/estate-<day>.md are
information for Mr Nair; Fox may read them like any other report.
"""
from __future__ import annotations

import ast
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median

from estate.runtime.gordon import lane, store
from estate.runtime.gordon.profile import _query, estate_command, estate_runner

FILE_MAX = 800            # lines in one source file
FUNC_MAX = 80             # lines in one function
ERROR_SHARE = 0.10        # Alfred's failed tool calls, as a share of the day's
STALE_DAYS = 3            # an in-tray request waiting longer is left behind
WINDOW = timedelta(hours=24)
SNAPSHOT = "reports/estate-snapshot.json"
SHOW = 20                 # items listed per finding in a verdict's evidence
CODE_DIRS = ("estate", "evals", "scripts")

Run = Callable[[list[str]], tuple[int, str]]


def repo_root() -> Path:
    import estate  # noqa: PLC0415

    return Path(estate.__file__).resolve().parents[1]


def _sources(repo: Path, dirs=("estate",)) -> list[Path]:
    return sorted(p for d in dirs for p in (repo / d).rglob("*.py") if ".venv" not in p.parts)


# ---- lint ---------------------------------------------------------------------------

def lint(run: Run, repo: Path | None = None) -> tuple[str, list[str], str]:
    code, out = run(estate_command("lint"))
    try:
        errors = json.loads(out) if out.strip().startswith("[") else None
    except json.JSONDecodeError:
        errors = None
    if errors is None:
        return store.CANNOT_TELL, [], f"ruff did not run (exit {code}): {out.strip()[:160]}"
    root = f"{repo}/" if repo else ""
    where = [f"{str(e.get('filename', '?')).removeprefix(root)}:{(e.get('location') or {}).get('row', '?')} "
             f"{e.get('code', '')}" for e in errors]
    if not errors:
        return store.PASS, [], "ruff found no errors."
    return store.FAIL, where[:SHOW], f"ruff found {len(errors)} errors."


# ---- dead code ----------------------------------------------------------------------

def definitions(path: Path) -> list[tuple[str, int]]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return []
    return [(n.name, n.lineno) for n in tree.body
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)]


def dead_names(repo: Path) -> list[str]:
    """`file:line name` for each module-level function or class whose name
    appears only once (its own definition) in estate/, evals/ and scripts/.
    A name used by a string, a test or a decorator counts as used, so this
    errs towards calling code alive."""
    words: dict[str, int] = {}
    for p in _sources(repo, CODE_DIRS):
        for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", p.read_text(encoding="utf-8", errors="replace")):
            words[w] = words.get(w, 0) + 1
    for extra in ("pyproject.toml", "Makefile"):
        if (repo / extra).is_file():
            for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", (repo / extra).read_text(errors="replace")):
                words[w] = words.get(w, 0) + 1
    out = []
    for p in _sources(repo):
        for name, line in definitions(p):
            if name.startswith(("__", "test_")):
                continue
            if words.get(name, 0) <= 1:
                out.append(f"{p.relative_to(repo)}:{line} {name}")
    return out


# ---- sprawl -------------------------------------------------------------------------

def sprawl(repo: Path) -> dict[str, list[str]]:
    big_files, long_funcs = [], []
    total = 0
    for p in _sources(repo):
        text = p.read_text(encoding="utf-8", errors="replace")
        lines = text.count("\n") + 1
        total += lines
        rel = str(p.relative_to(repo))
        if lines > FILE_MAX:
            big_files.append(f"{rel} ({lines} lines)")
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.end_lineno:
                span = n.end_lineno - n.lineno + 1
                if span > FUNC_MAX:
                    long_funcs.append(f"{rel}:{n.lineno} {n.name} ({span} lines)")
    return {"files": big_files, "functions": long_funcs, "lines": [str(total)]}


def _key(item: str) -> str:
    """An offender's identity without its size or line number, so a file that
    grew is the same offender, and a function that moved is too."""
    return re.sub(r":\d+ | \(\d+ lines\)", " ", item).strip()


def against(now: list[str], before: list[str] | None, what: str) -> tuple[str, list[str], str]:
    if before is None:
        return store.CANNOT_TELL, now[:SHOW], f"First inspection: {len(now)} {what} set as the baseline."
    old = {_key(i) for i in before}
    new = [i for i in now if _key(i) not in old]
    if new:
        return store.FAIL, new[:SHOW], f"{len(new)} new {what} since the last inspection ({len(now)} in all)."
    return store.PASS, [], f"No new {what} ({len(now)} in all, {len(before) - len(now)} fewer than before)."


# ---- Fox's builds -------------------------------------------------------------------

def _ts(text) -> datetime | None:
    try:
        out = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return out if out.tzinfo else out.replace(tzinfo=UTC)


def _live(home: Path, now: datetime) -> list[tuple[str, dict]]:
    """(subject, job) for each Fox build that went live in the last day."""
    jobs = _query(Path(home) / "state.db",
                  "SELECT id, pr, status, merge_commit, updated_at FROM jobs WHERE agent = 'fox' "
                  "AND status = 'live'")
    out = []
    for j in jobs or []:
        at = _ts(j.get("updated_at"))
        if at is not None and now - WINDOW <= at <= now:
            out.append((f"job {j['id']}" + (f" (PR {j['pr']})" if j.get("pr") else ""), j))
    return out


def fox_builds(home: Path, run: Run, now: datetime) -> list[tuple[str, str, list[str], str]]:
    """(subject, verdict, evidence, reason) per build that went live in the
    last day. Code decides: files outside the slices' allowed list, or code
    added with no change under evals/, is a fail."""
    out = []
    for subject, j in _live(home, now):
        sha = str(j.get("merge_commit") or "")
        try:
            code, stat = run(estate_command("numstat", sha))
        except ValueError:
            out.append((subject, store.CANNOT_TELL, [], "No merge commit is recorded for it."))
            continue
        if code != 0:
            out.append((subject, store.CANNOT_TELL, [], f"git could not show {sha[:12]}."))
            continue
        changed = {}
        for line in stat.splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                added = int(parts[0]) if parts[0].isdigit() else 0
                changed[parts[2]] = changed.get(parts[2], 0) + added
        allowed = set()
        for s in _query(Path(home) / "state.db", "SELECT files FROM slices WHERE job_id = ?", (j["id"],)) or []:
            try:
                allowed |= set(json.loads(s["files"] or "[]"))
            except json.JSONDecodeError:
                pass
        strayed = [f for f in changed if allowed and f not in allowed and not f.startswith("docs/")]
        code_added = sum(n for f, n in changed.items() if f.startswith("estate/") and f.endswith(".py"))
        tested = any(f.startswith("evals/") for f in changed)
        faults = ([f"outside its slices: {f}" for f in strayed]
                  + ([f"{code_added} lines of code and no change under evals/"] if code_added and not tested else []))
        added = sum(changed.values())
        if faults:
            out.append((subject, store.FAIL, faults[:SHOW], f"{len(faults)} faults in {added} added lines."))
        else:
            out.append((subject, store.PASS, [f"commit {sha[:12]}"],
                        f"Stayed inside its slices; {added} lines added, tests changed: {'yes' if tested else 'none needed'}."))
    return out


# ---- secrets, new packages and the change log in a build (decision 0122) -----------------

# What a secret looks like on an added line, first match wins. The evidence
# names the kind, the file and the line, and never the text that matched.
SECRETS = (
    ("Anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("API key", re.compile(r"\bsk-[A-Za-z0-9_-]{32,}")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)
# A long literal with a digit in it, given to a name that says it is a secret.
ASSIGNED = re.compile(r"[A-Za-z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)[A-Za-z0-9_]*[\"']?\s*[:=]\s*"
                      r"[\"']([A-Za-z0-9_+=-]{20,})[\"']", re.IGNORECASE)
# A requirement in pyproject.toml: a quoted package name, perhaps with a version.
REQUIREMENT = re.compile(r"\s*[\"']([A-Za-z][A-Za-z0-9_.-]*)(\[[^\]]*\])?\s*([<>=!~]=?[^\"']*)?[\"'],?\s*")
HUNK = re.compile(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@ ?(.*)")
PORT_LOG = "docs/PORT_LOG.md"


def secret_kind(line: str) -> str:
    """The kind of secret `line` seems to hold, or "" for none."""
    for kind, pattern in SECRETS:
        if pattern.search(line):
            return kind
    found = ASSIGNED.search(line)
    if found and any(c.isdigit() for c in found.group(1)):
        return "long literal given to a secret's name"
    return ""


def added_lines(diff: str) -> list[tuple[str, int, str, str]]:
    """(file, line number, text, hunk heading) for each line a diff adds. A
    file the commit removed adds no lines."""
    out, path, number, heading, in_hunk = [], "", 0, "", False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            path, in_hunk = "", False
        elif not in_hunk and line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else ""
        elif line.startswith("@@ "):
            found = HUNK.match(line)
            number, heading, in_hunk = (int(found.group(1)), found.group(2), True) if found else (0, "", True)
        elif in_hunk and line.startswith("+"):
            if path:
                out.append((path, number, line[1:], heading))
            number += 1
        elif in_hunk and line.startswith(" "):
            number += 1
    return out


def _per_build(home: Path, run: Run, now: datetime, kind: str, judge) -> list[tuple[str, str, list[str], str]]:
    """(subject, verdict, evidence, reason) per live build, from one fixed
    command's output for its merge commit."""
    out = []
    for subject, j in _live(home, now):
        sha = str(j.get("merge_commit") or "")
        try:
            code, text = run(estate_command(kind, sha))
        except ValueError:
            out.append((subject, store.CANNOT_TELL, [], "No merge commit is recorded for it."))
            continue
        if code != 0:
            out.append((subject, store.CANNOT_TELL, [], f"git could not show {sha[:12]}."))
            continue
        out.append((subject, *judge(text)))
    return out


def _secrets_in(diff: str) -> tuple[str, list[str], str]:
    faults, skipped = [], set()
    files = set(re.findall(r"^diff --git a/.* b/(.*)$", diff, flags=re.MULTILINE))
    if "uv.lock" in files:
        faults.append("uv.lock changed: a package was added, removed or moved to another version")
    for path, number, text, heading in added_lines(diff):
        if path.startswith("evals/"):
            skipped.add(path)
        elif kind := secret_kind(text):
            faults.append(f"{path}:{number} {kind}")
        need = REQUIREMENT.fullmatch(text) if path == "pyproject.toml" else None
        if need and (need.group(3) or "dependencies" in heading):
            faults.append(f"pyproject.toml:{number} requirement added: {need.group(1)}")
    note = (f" {len(skipped)} files under evals/ were not searched for secrets, because test "
            "fixtures hold fake keys." if skipped else "")
    if faults:
        return store.FAIL, faults[:SHOW], f"{len(faults)} secrets or package changes in its added lines.{note}"
    return store.PASS, [], f"No secret and no new package in its added lines.{note}"


def build_secrets(home: Path, run: Run, now: datetime) -> list[tuple[str, str, list[str], str]]:
    """Per live build: a fail when an added line looks like a secret, or when
    the commit changes uv.lock or adds a requirement to pyproject.toml."""
    return _per_build(home, run, now, "diff", _secrets_in)


def _unlogged(names: str) -> tuple[str, list[str], str]:
    gone, logged = [], False
    for line in names.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        logged = logged or PORT_LOG in parts[1:]
        if not parts[1].startswith(tuple(f"{d}/" for d in CODE_DIRS)):
            continue
        if parts[0].startswith("D"):
            gone.append(f"removed: {parts[1]}")
        elif parts[0].startswith("R") and len(parts) == 3:
            gone.append(f"renamed: {parts[1]} to {parts[2]}")
    if gone and not logged:
        return store.FAIL, gone[:SHOW], f"{len(gone)} files removed or renamed and no change to {PORT_LOG}."
    if gone:
        return store.PASS, [], f"{len(gone)} files removed or renamed, and {PORT_LOG} changed with them."
    return store.PASS, [], "No file removed or renamed."


def change_log(home: Path, run: Run, now: datetime) -> list[tuple[str, str, list[str], str]]:
    """Per live build: a fail when a file under estate/, evals/ or scripts/
    was removed or renamed and docs/PORT_LOG.md did not change with it."""
    return _per_build(home, run, now, "names", _unlogged)


# ---- private items on shared channels (decision 0122) -----------------------------------

# The trust of Mr Nair's own channels, as in estate/runtime/oracle/handoff.py's
# PRIVATE_TRUST. Kept here so his package imports nothing of Donna's handoff.
PRIVATE_TRUST = ("owner-mac", "owner-phone")
PRIVATE_DAYS = 7          # how far back a private brief item is still looked for
HEADLINE_MIN = 20         # a shorter headline would match by chance
# His own talks with Donna and Gordon are logged under the agent's name, not
# the door they came through (decision 0119). They reach only him, and her talk
# quotes her own brief, so they are not shared channels.
OWN_TALK = ("oracle", "gordon")


def _plain(text) -> str:
    return " ".join(str(text or "").lower().split())


def private_items(home: Path, now: datetime) -> tuple[str, list[str], str]:
    """Alfred's replies of the last day on channels that are not Mr Nair's
    own, against the headlines of Donna's private brief items of the last
    week. Read-only: state.db's chat_log and her oracle.db. The evidence
    gives ids and the channel, never a headline or a reply."""
    from estate.gateway import door  # noqa: PLC0415

    replies = _query(Path(home) / "state.db",
                     "SELECT id, source, content, created_at FROM chat_log WHERE role = 'assistant'")
    items = _query(Path(home) / "oracle" / "oracle.db",
                   "SELECT id, headline, created_at FROM brief_items WHERE private = 1")
    if replies is None:
        return store.CANNOT_TELL, [], "No chat log on this Mac."
    if items is None:
        return store.CANNOT_TELL, [], "Donna has no database on this Mac."
    heads = [(i["id"], _plain(i["headline"])) for i in items
             if (at := _ts(i.get("created_at"))) and now - timedelta(days=PRIVATE_DAYS) <= at <= now]
    heads = [(item, head) for item, head in heads if len(head) >= HEADLINE_MIN]
    faults, shared = [], 0
    for r in replies:
        at = _ts(r.get("created_at"))
        source = str(r.get("source") or "")
        if (at is None or not now - WINDOW <= at <= now or source in OWN_TALK
                or door.channel(source)["trust"] in PRIVATE_TRUST):
            continue
        shared += 1
        said = _plain(r.get("content"))
        faults += [f"chat_log row {r['id']} on {source or 'unknown'} carries private brief item {item}"
                   for item, head in heads if head in said]
    if faults:
        return store.FAIL, faults[:SHOW], f"{len(faults)} private headlines in replies on shared channels."
    return store.PASS, [], (f"{shared} replies on shared channels in the last day; none carries "
                            f"one of {len(heads)} private headlines.")


# ---- Alfred's ship ------------------------------------------------------------------

def alfred_ship(home: Path, now: datetime) -> tuple[str, list[str], str]:
    from estate.ops import observability  # noqa: PLC0415

    events, _errors, _files = observability.read_events(Path(home))
    alfred_turns = {e.get("turn_id") for e in events
                    if e.get("type") == "turn_start" and (e.get("agent") or "alfred") == "alfred"}
    calls = failed = 0
    for e in events:
        at = _ts(e.get("ts"))
        if e.get("type") != "tool" or e.get("turn_id") not in alfred_turns or at is None or at < now - WINDOW:
            continue
        calls += 1
        if e.get("ok") is False or str(e.get("output") or "").startswith("Error"):
            failed += 1
    since = (now - timedelta(days=STALE_DAYS)).isoformat()
    stale = _query(Path(home) / "approvals.db",
                   "SELECT id, tool, created_at FROM requests WHERE status = 'pending' AND created_at < ?",
                   (since,))
    evidence, faults = [], []
    share = failed / calls if calls else 0.0
    if calls and share > ERROR_SHARE:
        faults.append(f"{failed} of {calls} tool calls failed ({share:.0%})")
    for r in stale or []:
        faults.append(f"in-tray request {r['id']} ({r['tool']}) waiting since {str(r['created_at'])[:10]}")
    evidence = faults[:SHOW]
    if not calls and stale is None:
        return store.CANNOT_TELL, [], "No traces in the last day and no in-tray on this Mac."
    if faults:
        return store.FAIL, evidence, f"{len(faults)} faults: {failed} of {calls} tool calls failed."
    return store.PASS, [], f"{failed} of {calls} tool calls failed; nothing left waiting over {STALE_DAYS} days."


# ---- the watchdog -----------------------------------------------------------------

LATE = 2                  # a check not run for this many of its intervals is late
SPIKE = 3                 # an agent's day over this many times its week's daily mean
SPIKE_FLOOR = 1_000_000   # and over this many tokens, is a spike


def watchdog(home: Path, now: datetime) -> tuple[str, list[str], str]:
    """Late or failed scheduled checks, and a failed night run of Donna's.
    Read-only: nudges.db's runs and nudges, and her oracle.db."""
    from estate.runtime import scheduler  # noqa: PLC0415

    runs = _query(Path(home) / scheduler.NUDGES_FILE, "SELECT name, last_run FROM runs")
    if runs is None:
        return store.CANNOT_TELL, [], "The scheduler has no record on this Mac (it may be off)."
    last = {r["name"]: _ts(r["last_run"]) for r in runs}
    checks, _problems = scheduler.load_checks(Path(home))
    faults = []
    for c in checks:
        every = getattr(c, "every", None)
        seen = last.get(c.name)
        if every and seen is not None and now - seen > timedelta(minutes=every * LATE):
            faults.append(f"{c.name} last ran {seen:%Y-%m-%d %H:%M} UTC, due every {every} minutes")
    since = (now - WINDOW).isoformat(timespec="seconds")
    for r in _query(Path(home) / scheduler.NUDGES_FILE,
                    "SELECT source, created FROM nudges WHERE key LIKE 'failed:%' AND created >= ?",
                    (since,)) or []:
        faults.append(f"{r['source']} failed at {str(r['created'])[:16]}")
    for r in _query(Path(home) / "oracle" / "oracle.db",
                    "SELECT id, started_at, note FROM runs WHERE kind = 'night' AND status = 'failed' "
                    "AND started_at >= ?", (since,)) or []:
        faults.append(f"Donna's night run {r['id']} failed: {str(r['note'] or '')[:80]}")
    if faults:
        return store.FAIL, faults[:SHOW], f"{len(faults)} scheduled things late or failed."
    return store.PASS, [], f"{len(checks)} checks on time; nothing failed in the last day."


def usage_by_agent(home: Path, now: datetime) -> tuple[dict[str, int], dict[str, int]] | None:
    """({agent: tokens in the last day}, {agent: tokens in the week before}),
    or None with no usage ledger. Tokens are new input plus output: cache
    reads are left out, and a repeated row counts once. Reads usage.jsonl only."""
    path = Path(home) / "usage.jsonl"
    if not path.is_file():
        return None
    today: dict[str, int] = {}
    week: dict[str, int] = {}
    seen: set = set()
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            at = _ts(rec.get("ts"))
            if at is None or at < now - timedelta(days=8) or at > now:
                continue
            # Before 2026-12-11 the plan route wrote one model call once per
            # content block: the same turn, the same in and out, a second
            # apart. A turn's input grows with every call, so a repeat of
            # all three is that bug, and it counts once.
            key = (rec.get("turn_id"), rec.get("in"), rec.get("out"))
            if rec.get("turn_id") and key in seen:
                continue
            seen.add(key)
            agent = str(rec.get("agent") or "alfred")
            # tokens read back from the prompt cache are not new work; a
            # row from before "cached" was recorded counts in full
            used = (int(rec.get("in") or 0) - int(rec.get("cached") or 0)
                    + int(rec.get("out") or 0))
            bucket = today if at >= now - WINDOW else week
            bucket[agent] = bucket.get(agent, 0) + used
    return today, week


def heavy_turns(home: Path, now: datetime, top: int = 3) -> list[dict]:
    """The last day's heaviest turns: for each turn in usage.jsonl, its agent,
    its tokens in and out, its model calls and when it began. Largest first."""
    path = Path(home) / "usage.jsonl"
    if not path.is_file():
        return []
    turns: dict[str, dict] = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            at = _ts(rec.get("ts"))
            turn = str(rec.get("turn_id") or "")
            if not turn or at is None or at < now - WINDOW or at > now:
                continue
            entry = turns.setdefault(turn, {"agent": str(rec.get("agent") or "alfred"), "tokens": 0,
                                            "calls": 0, "at": at})
            entry["tokens"] += int(rec.get("in") or 0) + int(rec.get("out") or 0)
            entry["calls"] += 1
            entry["at"] = min(entry["at"], at)
    return sorted(turns.values(), key=lambda t: -t["tokens"])[:top]


COMPARABLE_DAYS = 3       # fewer days of comparable rows in the week before: cannot tell


def comparable_week(home: Path, now: datetime) -> tuple[dict[str, int], int]:
    """({agent: tokens in the week before}, comparable days), from the rows
    that carry a "cached" count only (decision 0233). A row from before
    "cached" was recorded counts cache reads in full, so it is no baseline
    for a row that leaves them out; that mismatch was the false alarm."""
    path = Path(home) / "usage.jsonl"
    week: dict[str, int] = {}
    days: set = set()
    seen: set = set()
    if not path.is_file():
        return week, 0
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            at = _ts(rec.get("ts"))
            if not isinstance(rec, dict) or "cached" not in rec or at is None \
                    or at < now - timedelta(days=8) or at >= now - WINDOW:
                continue
            key = (rec.get("turn_id"), rec.get("in"), rec.get("out"))
            if rec.get("turn_id") and key in seen:
                continue
            seen.add(key)
            agent = str(rec.get("agent") or "alfred")
            used = int(rec.get("in") or 0) - int(rec.get("cached") or 0) + int(rec.get("out") or 0)
            week[agent] = week.get(agent, 0) + used
            days.add(at.date())
    return week, len(days)


def spend(home: Path, now: datetime) -> tuple[str, list[str], str]:
    """Each agent's tokens in the last day against its daily mean over the
    comparable days of the week before. Reads usage.jsonl only."""
    used = usage_by_agent(home, now)
    if used is None:
        return store.CANNOT_TELL, [], "No usage ledger on this Mac."
    today, _ = used
    week, days = comparable_week(home, now)
    if days < COMPARABLE_DAYS:
        return (store.CANNOT_TELL, [f"{a}: {today[a]:,} tokens today" for a in sorted(today)][:SHOW],
                f"Only {days} comparable days in the week before; {COMPARABLE_DAYS} are needed.")
    faults, lines = [], []
    for agent in sorted(today):
        mean = week.get(agent, 0) / days
        lines.append(f"{agent}: {today[agent]:,} tokens today, {int(mean):,} a day last week")
        if today[agent] > SPIKE_FLOOR and today[agent] > SPIKE * max(mean, 1):
            faults.append(lines[-1])
    if faults:
        return store.FAIL, faults, f"{len(faults)} agents spent over {SPIKE} times their usual day."
    return store.PASS, lines[:SHOW], "No agent spent far over its usual day."


CREEP = 1.5               # a call's usual input over this many times last week's is context creep
CREEP_FLOOR = 20_000      # and over this many tokens a call
CREEP_CALLS = 20          # with at least this many calls on each side to compare
CONTEXT_KINDS = ("loop", "subagent")   # the calls that carry an agent's working context


def call_sizes(home: Path, now: datetime) -> tuple[dict[str, list[int]], dict[str, list[int]]] | None:
    """({agent: input tokens of each call in the last day}, {agent: the same
    for the week before}), or None with no usage ledger. Reads usage.jsonl only."""
    path = Path(home) / "usage.jsonl"
    if not path.is_file():
        return None
    today: dict[str, list[int]] = {}
    week: dict[str, list[int]] = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            at = _ts(rec.get("ts"))
            if at is None or at < now - timedelta(days=8) or at > now or rec.get("kind") not in CONTEXT_KINDS:
                continue
            bucket = today if at >= now - WINDOW else week
            bucket.setdefault(str(rec.get("agent") or "alfred"), []).append(int(rec.get("in") or 0))
    return today, week


def context(home: Path, now: datetime) -> tuple[str, list[str], str]:
    """Context creep: what a model call usually carries in (the median input
    tokens of an agent's loop calls) in the last day against the week before.
    Spend can stay level while every call grows heavier; this catches that."""
    sizes = call_sizes(home, now)
    if sizes is None:
        return store.CANNOT_TELL, [], "No usage ledger on this Mac."
    today, week = sizes
    faults, lines = [], []
    for agent in sorted(today):
        if len(today[agent]) < CREEP_CALLS or len(week.get(agent, [])) < CREEP_CALLS:
            continue
        now_size, was = int(median(today[agent])), int(median(week[agent]))
        lines.append(f"{agent}: {now_size:,} tokens into a call today ({len(today[agent])} calls), "
                     f"{was:,} last week")
        if now_size > CREEP_FLOOR and now_size > CREEP * max(was, 1):
            faults.append(lines[-1])
    if faults:
        return store.FAIL, faults, f"{len(faults)} agents carry over {CREEP} times last week's context into a call."
    if not lines:
        return store.CANNOT_TELL, [], f"No agent has {CREEP_CALLS} calls today and {CREEP_CALLS} last week to compare."
    return store.PASS, lines[:SHOW], "No agent's calls grew far heavier than last week's."


# ---- the inspection -----------------------------------------------------------------

def run(home: Path, now: datetime | None = None, *, repo: Path | None = None, cmd: Run | None = None) -> dict:
    """Inspect the Estate, record one verdict per check (check "estate"),
    and write reports/estate-<day>.md. Returns the verdicts and the report."""
    home, now = Path(home), now or datetime.now(UTC)
    repo = repo or repo_root()
    cmd = cmd or estate_runner(repo)
    snap_path = store.path(home, SNAPSHOT)
    before = json.loads(snap_path.read_text()) if snap_path.is_file() else {}
    dead = dead_names(repo)
    spread = sprawl(repo)
    rows = [("code", "lint", *lint(cmd, repo)),
            ("code", "dead code", *against(dead, before.get("dead"), "dead names")),
            ("code", "big files", *against(spread["files"], before.get("files"), "files over "
                                         f"{FILE_MAX} lines")),
            ("code", "long functions", *against(spread["functions"], before.get("functions"),
                                                f"functions over {FUNC_MAX} lines")),
            ("alfred", "tight ship", *alfred_ship(home, now)),
            ("alfred", "private items", *private_items(home, now)),
            ("estate", "watchdog", *watchdog(home, now)),
            ("estate", "spend", *spend(home, now)),
            ("estate", "context", *context(home, now))]
    rows += [(subject, "fox build", v, ev, why) for subject, v, ev, why in fox_builds(home, cmd, now)]
    rows += [(subject, "secrets and packages", v, ev, why)
             for subject, v, ev, why in build_secrets(home, cmd, now)]
    rows += [(subject, "change log", v, ev, why) for subject, v, ev, why in change_log(home, cmd, now)]
    day = now.date().isoformat()
    with lane.gordon_lock:
        for subject, item, verdict, evidence, reason in rows:
            store.record(home, "estate", subject, verdict, item=item, evidence=evidence, reason=reason,
                         deterministic=True)
        report = store.path(home, f"reports/estate-{day}.md", writing=True)
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(report_text(day, rows, dead, spread), encoding="utf-8")
        snap = store.path(home, SNAPSHOT, writing=True)
        snap.write_text(json.dumps({"day": day, "dead": dead, "files": spread["files"],
                                    "functions": spread["functions"], "lines": spread["lines"][0]}, indent=1))
    return {"rows": rows, "report": report}


def _listed(items: list[str]) -> list[str]:
    return [f"- {i}" for i in items] or ["- none"]


def report_text(day: str, rows, dead: list[str], spread: dict) -> str:
    out = [f"# The Estate inspection, {day}", "",
           "Verdicts first. Gordon changes nothing; each fail names the fault and where it is.", ""]
    for subject, item, verdict, evidence, reason in rows:
        out.append(f"- **{verdict.replace('_', ' ')}**: {subject}, {item}. {reason}")
        out += [f"  - {e}" for e in evidence]
    out += ["", f"## Dead names ({len(dead)})", "", *_listed(dead),
            "", f"## Files over {FILE_MAX} lines", "", *_listed(spread["files"]),
            "", f"## Functions over {FUNC_MAX} lines", "", *_listed(spread["functions"]),
            "", f"Source lines under estate/: {spread['lines'][0]}", ""]
    return "\n".join(out)
