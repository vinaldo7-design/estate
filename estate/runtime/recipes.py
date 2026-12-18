"""Proven recipes from shipped builds (decision 0084).

A recipe is a routine for a class of build, learned from a job that shipped
and stayed live. It is a row in self.db's `skills` table with a status
(estate/runtime/selfmem.py), and everything here is decided by rule:

    settle      when a job closes: keep the steps it took, count the trust of
                the recipe it was offered, and, for a live job, `induce`
    induce      one new recipe, or one revision of the recipe of the same
                class. Only a live job with a brief, every check passed, a
                filed report and no rollback
    for_job     at most one trial or proven recipe for a job that starts
                building, as text for Fox's first build message. Never his
                system prompt
    trust       trial to proven after two followed jobs went live; retired
                after two followed jobs failed, rolled back or were reworked
    check_stale a step that names a repo path that is gone flags the recipe,
                and a flagged recipe is not offered (the overnight audit asks)
    view        Fox's page: each recipe with the joined graph of its runs,
                the shared steps as the spine and the rest as detours

A step is a tool call from the job's trace with its specifics blanked:
`estate/runtime/selfmem.py` becomes `estate/runtime/<file>.py`. No step is a
sentence from a message, and every text passes self.db's write gate, which
refuses the owner's words (decision 0078). No model is called here.
`induce` takes a `summarise` callable as the seam for one; text it writes
that the gate refuses is dropped for the rule-built text.
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections import Counter
from pathlib import Path

from estate.runtime import jobs
from estate.runtime.selfmem import (
    RECIPE_MAX_FILES,
    RECIPE_MAX_STEPS,
    RECIPE_MIN_STEPS,
    REPO,
    Refused,
    SelfMemory,
    lesson_words,
)

log = logging.getLogger(__name__)

HEADING = "A recipe that worked before (guidance, depart from it when the code says so)"
PROMOTE_AFTER = RETIRE_AFTER = 2      # followed jobs, for each move on the ladder
OFFERED = ("trial", "proven")
TOPS = ("estate", "evals", "docs", "scripts")
DETOURS_PROPOSED = 3                  # the audit lists this many detours

READ = "Read the files the brief points to, and the tests that cover them."
EXPLORE = "Ask the explorer subagent where the code lives."
QUICK = "Run make eval-changed while iterating."
FULL = "Run make eval once, before the commit."
LINT = "Run make lint."
COMMIT = "Commit the slice with its test."
REVIEW = "Ask the reviewer subagent to read the diff."
PARALLEL = "Build the independent parts at once with build_in_parallel."
SLICES = "Split the job into slices with build_slices, one worker each."
BIND = "Bind each done-means check to its test with bind_check."
REPORT = "File the report with file_report."
PUSH = "Push with ship_push."
OPEN = "Open the pull request with ship_open_pr."
SPARE = (EXPLORE, LINT, PUSH, COMMIT, QUICK)   # dropped first when a build took over ten steps
OWN_TOOLS = {"bind_check": BIND, "file_report": REPORT, "ship_push": PUSH, "ship_open_pr": OPEN,
             "build_in_parallel": PARALLEL, "build_slices": SLICES}

# The areas of the repo a build can change: path prefix, slug, the words for it.
# The first prefix that fits wins. Tests and docs ride with every build, so
# they name a class only when nothing else changed.
AREAS = (
    ("estate/ops/static/", "pages", "the dashboard's pages"),
    ("estate/ops/dashboard.py", "routes", "the dashboard's routes"),
    ("estate/ops/", "ops", "the ops modules"),
    ("estate/runtime/", "runtime", "the runtime"),
    ("estate/tools/", "tools", "the tools"),
    ("estate/memory/", "memory", "the memory"),
    ("estate/gateway/", "gateways", "the gateways"),
    ("estate/loop/", "loop", "the loop"),
    ("estate/graph/", "graph", "the graph workflows"),
    ("estate/", "core", "the core modules"),
    ("scripts/", "scripts", "the scripts"),
    ("evals/", "evals", "the evals"),
    ("docs/", "docs", "the docs"),
)
SUPPORT = frozenset({"evals", "docs"})
AREA_WORDS = {slug: words for _, slug, words in AREAS}
CLASS_AREAS = 3
FILE_ARG = re.compile(r'"file_path":\s*"((?:[^"\\]|\\.)*)')
NAMED_FILE = re.compile(r"[\w.-]+(?:/[\w.-]+)+\.(?:py|js|css|html|md|json|toml|txt)\b")
STEP_PATH = re.compile(r"[\w.-]+(?:/[\w.<>-]+)+")
JOB_LINE = re.compile(r"^Job (\d+)\b")
PLAIN = frozenset({"build", "changes"})      # in every rule-built when_to_use


# ---- from a path to a blanked step ---------------------------------------------

def relative(path: str, roots: tuple = ()) -> str:
    """`path` as a repo-relative path, or '' when it is not inside the repo.
    The trace holds absolute paths in the workshop copy."""
    path = str(path or "").strip()
    if not path.startswith("/"):
        return "" if not path or path.startswith("~") or ".." in Path(path).parts else path
    for root in roots:
        try:
            return Path(path).relative_to(root).as_posix()
        except ValueError:
            continue
    # another checkout of the repo: the path from its last top-level folder,
    # kept only when that names a folder below it (never <repo>/README.md)
    cut = max(path.rfind(f"/{top}/") for top in TOPS)
    found = path[cut + 1:] if cut >= 0 else ""
    return found if found.count("/") >= 2 or found.startswith("scripts/") else ""


def blank(path: str) -> str:
    """The path with its specifics turned into blanks: the folder stays, the
    file's own name goes."""
    p = Path(path)
    folder = p.parent.as_posix()
    if path.startswith("docs/decisions/"):
        return "docs/decisions/<number>-<slug>.md"
    if path.startswith("docs/journal/"):
        return "docs/journal/<date>-<slug>.json"
    name = f"test_<name>{p.suffix}" if p.name.startswith("test_") else f"<file>{p.suffix}"
    return name if folder == "." else f"{folder}/{name}"


def area(path: str) -> str:
    """The slug of the area `path` is in, or ''. A folder counts as its files."""
    path = path if "." in Path(path).name or path.endswith("/") else path + "/"
    return next((slug for prefix, slug, _ in AREAS if path.startswith(prefix)), "")


def _file(args) -> str:
    if isinstance(args, dict):
        return str(args.get("file_path") or "")
    if not isinstance(args, str):
        return ""
    try:
        parsed = json.loads(args)
        return str(parsed.get("file_path") or "") if isinstance(parsed, dict) else ""
    except ValueError:      # the trace cut a long argument short
        found = FILE_ARG.search(args)
        return found.group(1) if found else ""


def _change(path: str) -> str:
    if path.startswith("evals/") and Path(path).name.startswith("test_"):
        return f"Write the test first, in {blank(path)}."
    if path.startswith("docs/decisions/"):
        return f"Write the plan as a decision record, {blank(path)}."
    if path.startswith("docs/journal/"):
        return f"Write the journal entry, {blank(path)}."
    return f"Change {blank(path)}."


def step_of(event: dict, roots: tuple = ()) -> tuple[str, str]:
    """(the step one traced tool call is, the repo file it changed). Both are
    '' for a call that is no step. Nothing of the call's free text is kept."""
    from estate.ops.workshop_stats import command_of, eval_kind  # noqa: PLC0415

    name = str(event.get("tool") or "").removeprefix("mcp__alfred__")
    args = event.get("args")
    if name in ("Edit", "Write"):
        path = relative(_file(args), roots)
        return (_change(path), path) if area(path) else ("", "")   # a known area, or it is no step
    if name in ("Read", "Grep", "Glob"):
        return READ, ""
    if name == "Bash":
        command = command_of(args)
        kind = eval_kind(command)
        if kind:
            return (FULL if kind == "full" else QUICK), ""
        if command.startswith(("make lint", "ruff")):
            return LINT, ""
        return (COMMIT if command.startswith("git commit") else ""), ""
    if name in ("Agent", "Task"):
        said = json.dumps(args) if isinstance(args, dict) else str(args or "")
        return (REVIEW if "reviewer" in said else EXPLORE if "xplore" in said else ""), ""
    return OWN_TOOLS.get(name, ""), ""


def path_of(events: list[dict], roots: tuple = ()) -> tuple[list[str], list[str]]:
    """(the steps a build took, each once, in order; the files it changed)."""
    steps, files = [], []
    for event in events:
        step, changed = step_of(event, roots)
        if step and step not in steps:
            steps.append(step)
        if changed and changed not in files:
            files.append(changed)
    return steps, files


def job_events(home: Path, job_id: int) -> list[dict]:
    """The tool calls of the job's build turns, oldest first: fox.respond
    writes the job on each turn_start line of the trace."""
    from estate.ops import workshop_stats  # noqa: PLC0415

    mine, current, found = set(), None, []
    for event in workshop_stats.read(Path(home)):
        kind = event.get("type")
        if kind == "turn_start":
            current = event.get("turn_id")
            if event.get("job") == job_id:
                mine.add(current)
        elif kind == "tool" and event.get("worker") and event.get("job") == job_id:
            found.append(event)   # a build-tree worker's step (decision 0085), traced with its job
        elif kind == "tool" and (event.get("turn_id") or current) in mine:
            found.append(event)
    return found


# ---- induction -----------------------------------------------------------------

def eligible(job: dict) -> bool:
    """Only a build with real evidence that it worked teaches: live, with a
    brief whose checks all passed and whose report is filed, never rolled back."""
    return (job["status"] == jobs.LIVE and bool(job.get("contract")) and jobs.undone(job) is None
            and "rolled back" not in (job.get("reason") or ""))


def _class(files: list[str]) -> tuple[str, str]:
    """(the recipe's name, its when_to_use) for a build that changed `files`:
    the class of task is the set of areas it touched."""
    counts = Counter(a for a in map(area, files) if a)
    main = [a for a, _ in counts.most_common() if a not in SUPPORT][:CLASS_AREAS] or sorted(counts)
    if not main:
        return "build-general", "A build whose trace and report name no file."
    main.sort()
    words = [AREA_WORDS[a] for a in main]
    said = words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
    return "build-" + "-".join(main), f"A build that changes {said}."


def _draft(job: dict, steps: list[str], files: list[str], card: dict | None) -> dict | None:
    """The rule-built recipe of one live job, or None when fewer than
    RECIPE_MIN_STEPS steps are known."""
    from estate.runtime import retro  # noqa: PLC0415

    steps, files = list(steps), list(files)
    report = json.loads(job.get("report") or "{}")
    for named in NAMED_FILE.findall(str(report.get("changed") or "")):
        path = relative(named)
        if path and area(path) and path not in files:
            files.append(path)
            if _change(path) not in steps:
                steps.append(_change(path))
    # what the board proves of any job with a brief that reached live
    for step in (BIND, REPORT, *([OPEN] if job.get("pr") else [])):
        if step not in steps:
            steps.append(step)
    while len(steps) > RECIPE_MAX_STEPS:     # the most general steps go first, then the last change
        spare = [s for s in SPARE if s in steps] or [s for s in reversed(steps) if s.startswith("Change ")]
        steps.remove(spare[0] if spare else steps[-1])
    if len(steps) < RECIPE_MIN_STEPS:
        return None
    name, when = _class(files)
    # a new test, decision or journal file is a specific of this one job: only
    # the code it changed is kept as what the recipe is about
    files = [f for f in files if area(f) not in SUPPORT]
    parts = [f"Job {job['id']}", *([f"PR {job['pr']}"] if job.get("pr") else []),
             *([f"merge commit {job['merge_commit'][:7]}"] if job.get("merge_commit") else [])]
    return {"name": name, "when_to_use": when, "steps": steps, "relates_to": files[:RECIPE_MAX_FILES],
            "pitfalls": [c["text"] for c in retro.candidates(job, card)],
            "evidence": ", ".join(parts) + "."}


def induce(store: SelfMemory, job: dict, steps: list[str], files: list[str],
           card: dict | None = None, summarise=None) -> dict:
    """One recipe from one live job: {"recipe", "kind"}, kind "new" or
    "revised", or {} when the job may not teach, already has, or left too few
    steps. The recipe it followed, or the recipe of the same class, is revised;
    otherwise a new one starts on trial."""
    if not eligible(job):
        return {}
    known = store.recipes()
    if any(JOB_LINE.match(line) and int(JOB_LINE.match(line).group(1)) == job["id"]
           for r in known for line in r["evidence"].splitlines()):
        return {}
    rule = _draft(job, steps, files, card)
    if rule is None:
        return {}
    drafts = [rule]
    if summarise is not None:
        try:
            said = summarise(dict(rule)) or {}
            drafts.insert(0, {**rule, "when_to_use": said.get("when_to_use") or rule["when_to_use"],
                              "steps": list(said.get("steps") or rule["steps"])})
        except Exception:
            log.exception("the summary of job %s's recipe failed; the rule-built text is used", job["id"])
    used = next((r for r in known if r["id"] == job.get("recipe_id")
                 and job.get("followed") in ("yes", "partly")), None)
    same = used or next((r for r in known if r["name"] == rule["name"]), None)
    target = same if same and same["status"] != "retired" else None
    for draft in drafts:
        try:
            if target is not None:
                row = store.revise_recipe(target["id"], steps=draft["steps"], pitfalls=draft["pitfalls"],
                                          evidence=draft["evidence"], relates_to=draft["relates_to"])
                if row["stale"]:      # a revision is a fresh look: flagged only if a path is still gone
                    store.set_recipe_stale(row["id"], missing(row))
                return {"recipe": store.recipe(row["id"]), "kind": "revised"}
            taken = {s["name"] for s in store.skills()}
            name = next(n for n in (draft["name"], *(f"{draft['name']}-{i}" for i in range(2, 99)))
                        if n not in taken)
            return {"recipe": store.recipe(store.add_recipe(**{**draft, "name": name})), "kind": "new"}
        except Refused as exc:
            log.warning("a recipe text of job %s was refused: %s", job["id"], exc)
    return {}


# ---- the trust ladder ----------------------------------------------------------

def trust(store: SelfMemory, conn: sqlite3.Connection, recipe_id) -> str | None:
    """Count the closed jobs that followed the recipe and move it when the
    count says so. Returns the new status, or None. Only a "yes" counts: a
    build that left the recipe says nothing about it."""
    recipe = store.recipe(recipe_id) if recipe_id else None
    if recipe is None or recipe["status"] == "retired":
        return None
    rows = [dict(r) for r in conn.execute(
        "SELECT id, status, reopens, attempts FROM jobs WHERE recipe_id = ? AND followed = 'yes' "
        "AND status IN (?, ?) ORDER BY id", (recipe["id"], jobs.LIVE, jobs.FAILED))]
    clean = [r["id"] for r in rows
             if r["status"] == jobs.LIVE and not r["reopens"] and (r["attempts"] or 0) <= 1]
    bad = [r["id"] for r in rows if r["id"] not in clean]

    def named(ids: list[int]) -> str:
        return "Jobs " + ", ".join(map(str, ids[:-1])) + f" and {ids[-1]}"
    if len(bad) >= RETIRE_AFTER:
        store.set_recipe_status(recipe["id"], "retired", reason=f"{named(bad)} followed it and failed, "
                                                                "rolled back or needed rework.")
        return "retired"
    if len(clean) >= PROMOTE_AFTER and recipe["status"] == "trial":
        store.set_recipe_status(recipe["id"], "proven", reason=f"{named(clean)} followed it and went live.")
        return "proven"
    return None


def settle(home: Path, job_id: int, store: SelfMemory | None = None,
           events: list[dict] | None = None, summarise=None) -> dict:
    """A job closed: keep its steps on the board, move the recipe it followed,
    and let a live job leave its recipe. {"moved", "recipe", "kind"}; an open
    job does nothing. `events` are the job's traced tool calls when handed in."""
    from estate.db import connect  # noqa: PLC0415
    from estate.runtime import approvals, ship  # noqa: PLC0415

    home = Path(home)
    conn = connect(home)
    try:
        job = jobs.get(conn, int(job_id))
        if job is None or job["status"] not in jobs.CLOSED:
            return {}
        store = store or SelfMemory(home, journal_dir=None)
        roots = (REPO,)
        try:     # the trace holds paths in the workshop copy, when one is set up
            from estate.runtime import workshop  # noqa: PLC0415

            roots = (workshop.root(), REPO)
        except Exception:
            pass
        from estate.runtime import yard  # noqa: PLC0415

        if (own := yard.root_of(conn, job["id"])) is not None:   # decision 0211: its own worktree
            roots = (own, *roots)
        steps, files = path_of(job_events(home, job["id"]) if events is None else events, roots)
        if steps and not job.get("path"):
            jobs.update(conn, job["id"], path=json.dumps(steps))
        out = {"moved": trust(store, conn, job.get("recipe_id")), "recipe": None, "kind": None}
        card = None
        if job.get("card"):
            row = approvals.Store(home).get(int(job["card"]))
            card = row["args"] if row and row["tool"] == ship.MERGE_TOOL else None
        out.update(induce(store, job, steps, files, card, summarise))
        return out
    finally:
        conn.close()


# ---- the offer, at planning ----------------------------------------------------

def match(recipe: dict, goal: str, pointers) -> int:
    """How well a recipe fits a brief: its pointers against the recipe's files
    and areas first, then the goal's words. 0 when nothing fits."""
    files = set(recipe["relates_to"])
    areas = {area(f) for f in files} - {""}
    areas = areas - SUPPORT or areas
    points = sum(2 if p in files else 1 if area(p) in areas else 0 for p in pointers)
    shared = len(lesson_words(goal) & (lesson_words(recipe["when_to_use"]) - PLAIN))
    return points * 10 + shared if points or shared >= 2 else 0


def offer(store: SelfMemory, goal: str, pointers) -> dict | None:
    """At most one recipe for a brief: the best match among the trial and
    proven recipes that are not stale; a proven one wins a tie. Retired
    recipes are never offered."""
    found = [(match(r, goal, pointers), r["status"] == "proven", -r["id"], r)
             for r in store.recipes() if r["status"] in OFFERED and not r["stale"]]
    found = [f for f in found if f[0] > 0]
    return max(found, key=lambda f: f[:3])[3] if found else None


def block(recipe: dict) -> str:
    """The recipe as it joins Fox's first build message, after the brief."""
    lines = [f"## {HEADING}", "", f"Recipe \"{recipe['name']}\" ({recipe['status']}). {recipe['when_to_use']}",
             "", *(f"{n}. {step}" for n, step in enumerate(recipe["steps"], 1))]
    if recipe["pitfalls"]:
        lines += ["", "Pitfalls met before:", *(f"- {p}" for p in recipe["pitfalls"])]
    lines += ["", "In file_report, set `followed` to yes, partly or no. The recipe tool reads the others."]
    return "\n\n" + "\n".join(lines) + "\n"


def for_job(home: Path, conn: sqlite3.Connection, job: dict, store: SelfMemory | None = None) -> str:
    """What to add to the first build message of `job`: the block of the one
    recipe that fits its brief, or ''. The job records which recipe it was
    offered, and a job that builds again is offered the same one. A build
    typed straight to Fox has no brief to match and gets nothing. It never
    stops a build."""
    try:
        if not job.get("contract"):
            return ""
        contract = json.loads(job["contract"])
        store = store or SelfMemory(Path(home), journal_dir=None)
        if job.get("recipe_id"):
            recipe = store.recipe(job["recipe_id"])
            recipe = recipe if recipe and recipe["status"] in OFFERED and not recipe["stale"] else None
        else:
            recipe = offer(store, contract.get("goal", ""), contract.get("pointers", []))
            if recipe is not None:
                jobs.update(conn, job["id"], recipe_id=recipe["id"])
        return block(recipe) if recipe else ""
    except Exception:
        log.exception("no recipe could be offered to job %s", job.get("id"))
        return ""


# ---- staleness -----------------------------------------------------------------

def missing(recipe: dict, repo: Path = REPO) -> str:
    """The first repo path the recipe names that is gone, or ''. A blanked
    path in a step is checked up to its first blank."""
    for step in recipe["steps"]:
        for found in STEP_PATH.findall(step):
            kept = []
            for part in found.rstrip(".").split("/"):
                if "<" in part:
                    break
                kept.append(part)
            if kept and kept[0] in TOPS and not Path(repo).joinpath(*kept).exists():
                return "/".join(kept)
    # the steps are blanked to their folders, so the code files the recipe is
    # about are checked by name too
    return next((f for f in recipe["relates_to"] if not Path(repo, f).exists()), "")


def check_stale(store: SelfMemory, repo: Path = REPO) -> list[dict]:
    """Flag every recipe whose steps name a path that is gone, clear the flag
    of one whose paths are back, and return the flagged ones."""
    flagged = []
    for recipe in store.recipes():
        if recipe["status"] == "retired":
            continue
        gone = missing(recipe, repo)
        if gone != recipe["stale"]:
            store.set_recipe_stale(recipe["id"], gone)
        if gone:
            flagged.append({**recipe, "stale": gone})
    return flagged


# ---- the graph view ------------------------------------------------------------

def graph(runs: list[dict]) -> dict:
    """The joined graph of the builds that used one recipe. `runs` are
    {"job", "path"} rows. A step that at least half the runs took (and two of
    them, when there are two) is on the spine, in the order the runs took it;
    every other step is a detour, hung after the spine step it followed. Each
    carries how many runs took it and which jobs."""
    total = len(runs)
    took: dict[str, list[int]] = {}
    place: dict[str, list[int]] = {}
    for run in runs:
        for i, step in enumerate(run["path"]):
            took.setdefault(step, []).append(run["job"])
            place.setdefault(step, []).append(i)
    need = 1 if total <= 1 else max(2, -(-total // 2))
    spine = sorted((s for s in took if len(took[s]) >= need),
                   key=lambda s: (sum(place[s]) / len(place[s]), s))
    detours: dict[tuple[str, str], list[int]] = {}
    for run in runs:
        after = ""
        for step in run["path"]:
            if step in spine:
                after = step
            else:
                detours.setdefault((after, step), []).append(run["job"])
    return {"runs": total,
            "spine": [{"step": s, "runs": len(took[s]), "jobs": took[s]} for s in spine],
            "detours": [{"after": after, "step": step, "runs": len(ids), "jobs": ids}
                        for (after, step), ids in sorted(detours.items(), key=lambda d: (-len(d[1]), d[0]))]}


def _runs(home: Path, recipe: dict) -> list[dict]:
    """The builds that used a recipe: the jobs it was learned from (its
    evidence lines) and the jobs it was offered to. state.db is read-only."""
    db = Path(home) / "state.db"
    if not db.is_file():
        return []
    learned = [int(m.group(1)) for line in recipe["evidence"].splitlines() if (m := JOB_LINE.match(line))]
    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    try:
        marks = ", ".join("?" * len(learned)) or "NULL"
        rows = conn.execute(f"SELECT id, path, followed, status FROM jobs WHERE path != '' AND "
                            f"(recipe_id = ? OR id IN ({marks})) ORDER BY id",
                            (recipe["id"], *learned)).fetchall()
    except sqlite3.OperationalError:     # no job board yet, or one from before the columns
        return []
    finally:
        conn.close()
    return [{"job": r[0], "path": json.loads(r[1]), "followed": r[2], "status": r[3]} for r in rows]


def view(home: Path, store: SelfMemory | None = None) -> list[dict]:
    """Fox's page: every recipe, the trusted first, each with its graph. A
    read never makes a self.db."""
    if store is None and not (Path(home) / "self" / "self.db").is_file():
        return []
    store = store or SelfMemory(Path(home), journal_dir=None)
    order = {"proven": 0, "trial": 1, "retired": 2}
    return [{**r, "graph": graph(_runs(Path(home), r))}
            for r in sorted(store.recipes(), key=lambda r: (order[r["status"]], r["name"]))]


def audit(home: Path, repo: Path = REPO, store: SelfMemory | None = None) -> dict:
    """What the overnight audit reads: the recipes flagged stale just now, and
    the detours most runs took that their recipe does not hold. A house with
    no self.db has no recipe, and the audit does not make one."""
    if store is None and not (Path(home) / "self" / "self.db").is_file():
        return {"stale": [], "detours": []}
    store = store or SelfMemory(Path(home), journal_dir=None)
    stale = [{"name": r["name"], "gone": r["stale"]} for r in check_stale(store, repo)]
    detours = [{"recipe": r["name"], **d} for r in view(home, store) if r["status"] != "retired"
               for d in r["graph"]["detours"] if d["step"] not in r["steps"]]
    detours.sort(key=lambda d: (-d["runs"], d["recipe"], d["step"]))
    return {"stale": stale, "detours": detours[:DETOURS_PROPOSED]}


# ---- the tool Fox sees ---------------------------------------------------------

def tools(home: Path) -> list:
    """recipe: read one recipe by name, or list them all."""
    from estate.tools.registry import Tool  # noqa: PLC0415

    def recipe(name: str = "") -> str:
        try:
            made = (Path(home) / "self" / "self.db").is_file()
            found = SelfMemory(Path(home), journal_dir=None).recipes() if made else []
        except (sqlite3.Error, OSError) as exc:
            return f"Refused: the recipes could not be read ({type(exc).__name__})."
        if not found:
            return "No recipe yet. A build that goes live leaves the first one."
        one = next((r for r in found if r["name"] == str(name).strip()), None)
        if one is None:
            return "Recipes, by name:\n" + "\n".join(
                f"- {r['name']} ({r['status']}{', stale' if r['stale'] else ''}): {r['when_to_use']}"
                for r in found)
        note = "\nRetired: do not follow it.\n" if one["status"] == "retired" else ""
        return block(one).strip() + note

    return [Tool(name="recipe",
                 description="Read a recipe from a build that shipped: its steps and pitfalls. "
                             "Guidance only. With no name, lists every recipe.",
                 input_schema={"type": "object", "properties": {
                     "name": {"type": "string", "description": "The recipe's name; empty lists them."}}},
                 fn=recipe)]
