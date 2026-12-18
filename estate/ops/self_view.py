"""The Alfred page's data: what Alfred knows about his own code.

    GET  /api/self                   payload()
    GET  /api/self/graph             graph()
    POST /api/self/lesson/confirm    lesson_action("confirm", ...)
    POST /api/self/lesson/retire     lesson_action("retire", ...)
    POST /api/self/recipe/confirm    recipe_action("confirm", ...)   (decision 0084)
    POST /api/self/recipe/retire     recipe_action("retire", ...)

Everything is read from `estate/runtime/selfmem.py`: the stores in
<home>/self/self.db and the decision files in docs/decisions/. The self card is
built for the reply and never stored (`estate/runtime/self_card.py`).

The two writes are a closed set. The page can confirm a lesson and retire one,
and `SelfMemory.set_lesson_status` refuses a move that LESSON_MOVES does not
list. Nothing here adds a lesson or changes its text.

`graph` is the cluster the Graph page draws: decisions, lessons, self-skills,
the files they name and the tests that import those files. An edge is a fact
the code can read: a `relates_to` entry, a path a decision file writes in
backticks, or an import statement in a test. No model is asked.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable
from pathlib import Path

from estate.runtime import self_card
from estate.runtime.selfmem import (
    GRADUATE_AFTER,
    LESSON_MOVES,
    RECIPE_MOVES,
    REPO,
    Refused,
    SelfMemory,
    decisions,
)

# What the page may do to a lesson, and the status each action moves it to.
ACTIONS = {"confirm": "confirmed", "retire": "retired"}
RECIPE_ACTIONS = {"confirm": "proven", "retire": "retired"}   # decision 0084
RUNS_SHOWN = 60
CAPABILITY_RUNS_SHOWN = 10

# The graph's columns, left to right, and the kinds of node each one holds.
COLUMNS = (("Journal", ("journal",)), ("Decisions", ("decision",)),
           ("Lessons and self-skills", ("lesson", "skill")), ("Files", ("file",)), ("Tests", ("test",)))
JOURNAL_SHOWN = 30                       # the newest entries drawn; older ones are counted
TESTS_PER_FILE = 8                       # a file's other tests are counted, not drawn
TESTS_DIR = ("evals", "deterministic")
CITED = re.compile(r"`([\w./-]+)`")      # a path a decision file writes in backticks


def _store(home: Path, repo: Path, owner: Iterable[str] | None) -> SelfMemory:
    return SelfMemory(home, journal_dir=repo / "docs" / "journal", owner=owner)


def _runs(store: SelfMemory) -> list[dict]:
    """The latest eval runs, newest first. `change` is how many more tests
    passed than in the run before, or None for the oldest run shown."""
    runs = store.eval_runs(RUNS_SHOWN)
    for run, earlier in zip(runs, [*runs[1:], None]):
        run["change"] = None if earlier is None else run["passed"] - earlier["passed"]
    return runs


def payload(home: Path, repo: Path = REPO, card_root: Path | None = None,
            owner: Iterable[str] | None = None) -> dict:
    """Everything the Alfred page draws. `card_root` is the workshop copy when
    one is set up, because that is the checkout a workshop turn's card is built
    from; without it the card is built from `repo`, the copy that is running."""
    store = _store(home, repo, owner)
    lessons = store.lessons()
    on_card = {item["id"] for item in self_card.top_lessons(lessons)}
    counts = dict.fromkeys(LESSON_MOVES, 0)
    for item in lessons:
        counts[item["status"]] += 1
        item["on_card"] = item["id"] in on_card
        item["actions"] = [action for action, status in ACTIONS.items()
                           if status in LESSON_MOVES[item["status"]]]
    card = self_card.build(card_root or repo, lessons, (store.eval_runs(1) or [None])[0])
    return {
        "card": {"text": card, "built_from": "workshop" if card_root else "running",
                 "chars": len(card), "max_chars": self_card.MAX_CHARS},
        "lessons": lessons,
        "lesson_counts": counts,
        "runs": _runs(store),
        "capability": {"runs": store.eval_runs(CAPABILITY_RUNS_SHOWN, suite="capability"),
                       "ready": store.ready_to_graduate(), "streak": GRADUATE_AFTER},
        "flaky": store.flaky(),
        "journal": store.journal(),
        "decisions": decisions(repo / "docs" / "decisions"),
        # decision 0084: a recipe (a skill with a status) can be confirmed or retired
        "skills": [{**item, "actions": [action for action, status in RECIPE_ACTIONS.items()
                                        if status in RECIPE_MOVES.get(item["status"], ())]}
                   for item in store.skills()],
    }


def recipe_action(home: Path, action: str, request: dict, repo: Path = REPO,
                  owner: Iterable[str] | None = None) -> dict:
    """Confirm (trial to proven) or retire the recipe `request["id"]`. Answers
    {"ok", "recipe"}, or {"error"} with the sentence the store refused with.
    A self-skill with no status is not a recipe and cannot be moved."""
    status = RECIPE_ACTIONS.get(action)
    if status is None:
        return {"error": f"A recipe can be confirmed or retired here; '{action}' is neither."}
    recipe_id = request.get("id") if isinstance(request, dict) else None
    if isinstance(recipe_id, bool) or not isinstance(recipe_id, int):
        return {"error": "Send the recipe's id as a whole number."}
    try:
        recipe = _store(home, repo, owner).set_recipe_status(
            recipe_id, status, reason=f"The owner chose to {action} it on the Self-memory page.")
    except Refused as exc:
        return {"error": str(exc)}
    return {"ok": True, "recipe": recipe}


def lesson_action(home: Path, action: str, request: dict, repo: Path = REPO,
                  owner: Iterable[str] | None = None) -> dict:
    """Confirm or retire the lesson `request["id"]`. Answers {"ok", "lesson"},
    or {"error"} with the sentence the store refused the move with."""
    status = ACTIONS.get(action)
    if status is None:
        return {"error": f"A lesson can be confirmed or retired here; '{action}' is neither."}
    lesson_id = request.get("id") if isinstance(request, dict) else None
    if isinstance(lesson_id, bool) or not isinstance(lesson_id, int):
        return {"error": "Send the lesson's id as a whole number."}
    try:
        lesson = _store(home, repo, owner).set_lesson_status(lesson_id, status)
    except Refused as exc:
        return {"error": str(exc)}
    return {"ok": True, "lesson": lesson}


# ---- what's new (decision 0014)

NEWS_SHOWN = 100
NEWS_CHARS = 160


def _first_sentence(text: str) -> str:
    text = " ".join((text or "").split())
    cut = re.search(r"[.!?](\s|$)", text)
    text = text[:cut.end()].strip() if cut else text
    return text if len(text) <= NEWS_CHARS else text[:NEWS_CHARS - 1].rstrip() + "…"


def whats_new(home: Path, repo: Path = REPO, owner: Iterable[str] | None = None) -> dict:
    """GET /api/self/news: the build journal newest first, one line each: the
    first sentence of what changed, the outcome, the commit, and the retro's
    steps and minutes when the turn has one."""
    entries = _store(home, repo, owner).journal(NEWS_SHOWN)
    entries.sort(key=lambda e: (e["happened_on"] or e["created_at"][:10], e["id"]), reverse=True)
    return {"entries": [{
        "key": e["key"], "date": e["happened_on"] or e["created_at"][:10],
        "line": _first_sentence(e["changed"]), "outcome": _first_sentence(e["outcome"]),
        "commit": e["commit_sha"], "branch": e["branch"],
        "after": None if e["after_passed"] is None else {"passed": e["after_passed"], "failed": e["after_failed"]},
        "retro": None if not e.get("retro") else {k: e["retro"][k] for k in ("steps", "minutes", "eval_runs")},
    } for e in entries]}


# ---- the graph

_IMPORTS: dict[Path, tuple[int, frozenset[str]]] = {}


def _imports(path: Path) -> frozenset[str]:
    """Every module a test file imports, as dotted names. `from a.b import c`
    counts as a.b and as a.b.c, because c may be a module. The answer is kept
    until the file changes."""
    try:
        stamp = path.stat().st_mtime_ns
        if (cached := _IMPORTS.get(path)) and cached[0] == stamp:
            return cached[1]
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return frozenset()
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.add(node.module)
            found |= {f"{node.module}.{alias.name}" for alias in node.names}
    _IMPORTS[path] = (stamp, frozenset(found))
    return _IMPORTS[path][1]


def _module(path: str) -> str | None:
    """The dotted module name of a Python file in the repo, or None."""
    if not path.endswith(".py"):
        return None
    parts = Path(path).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts) or None


def _is_test(path: str) -> bool:
    name = Path(path).name
    return name.startswith("test_") and name.endswith(".py")


def graph(home: Path, repo: Path = REPO, owner: Iterable[str] | None = None) -> dict:
    """Nodes and edges for the self-memory cluster on the Graph page.

    A node is a decision, a lesson, a self-skill, a file or a test. A retired
    lesson is left out and counted. An edge is one of three facts:

      relates   a lesson or a self-skill lists the path in `relates_to`
      records   a journal entry lists the path in `relates_to` (decision 0014)
      cites     a decision file writes the path of an existing file in backticks
      covers    a test in evals/deterministic/ imports the file's module

    A file's first TESTS_PER_FILE tests are drawn and the rest are counted.
    Each node carries its column and row, so the page only draws."""
    store = _store(home, repo, owner)
    records = decisions(repo / "docs" / "decisions")
    by_file = {record["file"]: f"decision:{record['number']}" for record in records}
    nodes: dict[str, dict] = {}
    edges: set[tuple[str, str, str]] = set()

    def thing(name: str) -> str:
        """The id of the node a path names: a decision, a test or a file. A
        test id such as path::test_name counts as its file."""
        path = name.split("::", 1)[0]
        if path in by_file:
            return by_file[path]
        kind = "test" if _is_test(path) else "file"
        node_id = f"{kind}:{path}"
        nodes.setdefault(node_id, {"id": node_id, "kind": kind, "label": path, "detail": path,
                                   "missing": not (repo / path).is_file()})
        return node_id

    for record in records:
        node_id = by_file[record["file"]]
        nodes[node_id] = {"id": node_id, "kind": "decision", "label": record["title"],
                          "detail": record["file"], "missing": False}
    for record in records:
        try:
            text = (repo / record["file"]).read_text(encoding="utf-8")
        except OSError:
            continue
        for cited in sorted(set(CITED.findall(text))):
            inside = not cited.startswith("/") and ".." not in Path(cited).parts
            if inside and cited != record["file"] and (repo / cited).is_file():
                edges.add((by_file[record["file"]], thing(cited), "cites"))

    retired = 0
    for item in store.lessons():
        if item["status"] == "retired":
            retired += 1
            continue
        node_id = f"lesson:{item['id']}"
        nodes[node_id] = {"id": node_id, "kind": "lesson", "label": item["text"],
                          "detail": item["evidence"], "status": item["status"], "missing": False}
        for name in item["relates_to"]:
            edges.add((node_id, thing(name), "relates"))
    # Decision 0014: each journal entry, joined to the decisions and files it
    # relates to, so a session links to what it decided and what it touched.
    entries = store.journal(10_000)
    for item in entries[:JOURNAL_SHOWN]:
        node_id = f"journal:{item['key']}"
        nodes[node_id] = {"id": node_id, "kind": "journal", "label": item["key"],
                          "detail": item["changed"], "missing": False}
        for name in item["relates_to"]:
            edges.add((node_id, thing(name), "records"))
    for item in store.skills():
        node_id = f"skill:{item['name']}"
        nodes[node_id] = {"id": node_id, "kind": "skill", "label": item["name"],
                          "detail": item["when_to_use"], "missing": False}
        for name in item["relates_to"]:
            edges.add((node_id, thing(name), "relates"))

    tests = sorted(repo.joinpath(*TESTS_DIR).glob("test_*.py"))
    not_drawn = 0
    for node in [n for n in nodes.values() if n["kind"] == "file" and not n["missing"]]:
        module = _module(node["label"])
        covering = [test.relative_to(repo).as_posix() for test in tests
                    if module and module in _imports(test)]
        # A test that is already on the graph is drawn before any other.
        covering.sort(key=lambda path: (f"test:{path}" not in nodes, path))
        node["tests"] = len(covering)
        for path in covering[:TESTS_PER_FILE]:
            edges.add((thing(path), node["id"], "covers"))
        not_drawn += max(0, len(covering) - TESTS_PER_FILE)

    columns = []
    for label, kinds in COLUMNS:
        members = [node for node in nodes.values() if node["kind"] in kinds]
        if not members:
            continue
        if kinds != ("lesson", "skill"):   # lessons stay most confident first, then skills
            members.sort(key=lambda node: node["id"])
        for row, node in enumerate(members):
            node["column"], node["row"] = len(columns), row
        columns.append({"label": label, "nodes": len(members)})

    return {
        "nodes": sorted(nodes.values(), key=lambda node: (node["column"], node["row"])),
        "edges": [{"src": src, "dst": dst, "kind": kind} for src, dst, kind in sorted(edges)],
        "columns": columns,
        "retired_lessons": retired,
        "tests_not_drawn": not_drawn,
        "journal_not_drawn": max(0, len(entries) - JOURNAL_SHOWN),
    }
