"""DETERMINISTIC EVAL — the self-memory cluster on the Graph page.

GET /api/self/graph answers with nodes and edges for decisions, lessons,
self-skills, the files they name and the tests that import those files
(estate/ops/self_view.py). Every edge is a fact the code reads: a relates_to
entry, a path a decision writes in backticks, or an import in a test.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from estate.ops import dashboard, self_view
from evals.helpers import self_store as _store
from evals.helpers import serve

OWNER = ("Morgan", "Vale")
STORE = "estate/runtime/selfmem.py"
CARD = "estate/runtime/self_card.py"
DECISION = "docs/decisions/0001-two-memories.md"
TEST_STORE = "evals/deterministic/test_store.py"
TEST_CARD = "evals/deterministic/test_card.py"


def _write(repo: Path, path: str, text: str = "") -> None:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    _write(repo, STORE)
    _write(repo, CARD)
    _write(repo, "AGENTS.md", "# AGENTS.md\n")
    _write(repo, DECISION, "# 0001: Keep two memories\n\n## Chosen\n\n"
           f"`{STORE}` owns the file, and `AGENTS.md` names the owner. `selfmem.py` and "
           "`docs/gone.md` and `../outside.md` are not files here.\n")
    _write(repo, TEST_STORE, "from estate.runtime.selfmem import SelfMemory\n")
    _write(repo, TEST_CARD, "def test_it():\n    from estate.runtime import self_card, selfmem\n")
    _write(repo, "evals/deterministic/test_other.py", "import json\nimport estate.config\n")
    (repo / "docs" / "journal").mkdir()
    return repo


def _graph(home: Path, repo: Path) -> dict:
    return self_view.graph(home, repo=repo, owner=OWNER)


def _edges(graph: dict, kind: str) -> set[tuple[str, str]]:
    return {(e["src"], e["dst"]) for e in graph["edges"] if e["kind"] == kind}


def _node(graph: dict, node_id: str) -> dict:
    return next(n for n in graph["nodes"] if n["id"] == node_id)


def test_a_decision_is_joined_to_the_files_it_names_and_their_tests(tmp_path):
    graph = _graph(tmp_path / "home", _repo(tmp_path))
    assert {n["id"] for n in graph["nodes"]} == {
        "decision:0001", f"file:{STORE}", "file:AGENTS.md",
        f"test:{TEST_STORE}", f"test:{TEST_CARD}"}
    assert _edges(graph, "cites") == {("decision:0001", f"file:{STORE}"),
                                      ("decision:0001", "file:AGENTS.md")}
    assert _edges(graph, "covers") == {(f"test:{TEST_STORE}", f"file:{STORE}"),
                                       (f"test:{TEST_CARD}", f"file:{STORE}")}
    assert _node(graph, "decision:0001")["label"] == "0001: Keep two memories"
    assert _node(graph, f"file:{STORE}")["tests"] == 2
    assert _node(graph, "file:AGENTS.md")["tests"] == 0


def test_an_empty_column_is_left_out_and_every_node_has_a_place(tmp_path):
    graph = _graph(tmp_path / "home", _repo(tmp_path))
    assert graph["columns"] == [{"label": "Decisions", "nodes": 1}, {"label": "Files", "nodes": 2},
                                {"label": "Tests", "nodes": 2}]
    places = [(n["column"], n["row"]) for n in graph["nodes"]]
    assert places == [(0, 0), (1, 0), (1, 1), (2, 0), (2, 1)]
    assert [n["id"] for n in graph["nodes"]][1:3] == ["file:AGENTS.md", f"file:{STORE}"]


def test_a_lesson_is_joined_to_what_it_relates_to_and_keeps_its_status(tmp_path):
    home, repo = tmp_path / "home", _repo(tmp_path)
    store = _store(home)
    waiting = store.add_lesson("Build the card on each read.", "A stored card held a name.",
                               "test_result", 0.6, relates_to=[CARD, DECISION])
    used = store.add_lesson("Pin the provider before trusting a red run.", "130 failures went to 0.",
                            "commit", 0.9, relates_to=[f"{TEST_STORE}::test_a", "docs/gone.md"])
    store.set_lesson_status(used, "confirmed")
    graph = _graph(home, repo)
    assert _node(graph, f"lesson:{waiting}")["status"] == "candidate"
    assert _node(graph, f"lesson:{used}")["status"] == "confirmed"
    assert _edges(graph, "relates") == {
        (f"lesson:{waiting}", f"file:{CARD}"), (f"lesson:{waiting}", "decision:0001"),
        (f"lesson:{used}", f"test:{TEST_STORE}"), (f"lesson:{used}", "file:docs/gone.md")}
    assert _node(graph, "file:docs/gone.md")["missing"] is True
    assert _node(graph, f"file:{CARD}")["missing"] is False
    # the card's module is imported by one test, so the lesson reaches it in two steps
    assert (f"test:{TEST_CARD}", f"file:{CARD}") in _edges(graph, "covers")
    assert [c["label"] for c in graph["columns"]] == [
        "Decisions", "Lessons and self-skills", "Files", "Tests"]
    # the most confident lesson is first in its column
    assert (_node(graph, f"lesson:{used}")["row"], _node(graph, f"lesson:{waiting}")["row"]) == (0, 1)


def test_a_retired_lesson_is_counted_and_not_drawn(tmp_path):
    home, repo = tmp_path / "home", _repo(tmp_path)
    store = _store(home)
    lesson_id = store.add_lesson("Build the card on each read.", "A stored card held a name.",
                                 "test_result", 0.6, relates_to=[CARD])
    assert f"file:{CARD}" in {n["id"] for n in _graph(home, repo)["nodes"]}
    store.set_lesson_status(lesson_id, "retired")
    graph = _graph(home, repo)
    assert graph["retired_lessons"] == 1
    assert not [n for n in graph["nodes"] if n["kind"] == "lesson"]
    assert f"file:{CARD}" not in {n["id"] for n in graph["nodes"]}


def test_a_self_skill_is_a_node_beside_the_lessons(tmp_path):
    home, repo = tmp_path / "home", _repo(tmp_path)
    _store(home).add_skill("red-baseline", "The first eval run is red.", ["Read one traceback."],
                           "Worked at commit 125785c.", relates_to=[STORE])
    graph = _graph(home, repo)
    skill = _node(graph, "skill:red-baseline")
    assert skill["kind"] == "skill" and skill["detail"] == "The first eval run is red."
    assert _edges(graph, "relates") == {("skill:red-baseline", f"file:{STORE}")}
    assert graph["columns"][1] == {"label": "Lessons and self-skills", "nodes": 1}


def test_a_file_with_many_tests_draws_eight_and_counts_the_rest(tmp_path):
    repo = _repo(tmp_path)
    for n in range(12):
        _write(repo, f"evals/deterministic/test_more_{n:02}.py", "import estate.runtime.selfmem\n")
    graph = _graph(tmp_path / "home", repo)
    drawn = {src for src, dst in _edges(graph, "covers") if dst == f"file:{STORE}"}
    assert len(drawn) == 8
    assert _node(graph, f"file:{STORE}")["tests"] == 14
    assert graph["tests_not_drawn"] == 6


def test_a_test_file_that_does_not_parse_covers_nothing(tmp_path):
    repo = _repo(tmp_path)
    _write(repo, "evals/deterministic/test_broken.py", "from estate.runtime.selfmem import (\n")
    graph = _graph(tmp_path / "home", repo)
    assert "test:evals/deterministic/test_broken.py" not in {n["id"] for n in graph["nodes"]}


def test_the_route_answers_with_this_repos_own_decision(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "home"))
    httpd = serve(dashboard.Handler)
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}/api/self/graph"
        with urllib.request.urlopen(url, timeout=10) as reply:
            assert reply.headers["Content-Type"] == "application/json"
            graph = json.loads(reply.read())
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert _node(graph, "decision:0001")["detail"] == "docs/decisions/0001-self-memory.md"
    assert ("decision:0001", "file:estate/runtime/selfmem.py") in _edges(graph, "cites")
    covering = {src for src, dst in _edges(graph, "covers")
                if dst == "file:estate/runtime/selfmem.py"}
    assert covering and all(src.startswith("test:evals/deterministic/test_") for src in covering)
    assert _node(graph, "file:estate/runtime/selfmem.py")["tests"] >= len(covering)
