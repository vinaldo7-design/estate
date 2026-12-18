"""DETERMINISTIC EVAL — the Alfred page: GET /api/self and the two lesson routes.

The page shows what Alfred knows about his own code (estate/ops/self_view.py):
the self card, lessons, eval runs, the build journal, decisions and self-skills.
Its only writes are the owner's: confirm a lesson, or retire one.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from estate.ops import dashboard, self_view
from evals.helpers import self_store as _store
from evals.helpers import serve

OWNER = ("Morgan", "Vale")
TEXT = "Pin the provider in the evals before trusting a red baseline."
EVIDENCE = "make eval went from 130 failures to 0 at commit 125785c."
DECISION = """# 0001: Keep two memories

## Chosen

A second file.

## Why

- It is checkable.

## Second choice

New tables.
"""


def _repo(tmp_path: Path) -> Path:
    """A small checkout: the rulebook, a status file and one decision."""
    repo = tmp_path / "repo"
    (repo / "docs" / "decisions").mkdir(parents=True)
    (repo / "docs" / "journal").mkdir()
    (repo / "AGENTS.md").write_text(
        "# AGENTS.md\n\nA small harness.\n\n## Hard rules\n\n1. **Never wipe data.** Ask.\n",
        encoding="utf-8")
    (repo / "docs" / "status.md").write_text(
        "# Status\n\n**Last updated:** 2026-12-08\n\n## Known broken\n\n"
        "| What | Where |\n|---|---|\n| The picker lists dead models | #1 |\n", encoding="utf-8")
    (repo / "docs" / "decisions" / "0001-two-memories.md").write_text(DECISION, encoding="utf-8")
    return repo


def _page(home: Path, repo: Path, **kwargs) -> dict:
    return self_view.payload(home, repo=repo, owner=OWNER, **kwargs)


def test_an_empty_store_still_gives_every_panel(tmp_path):
    page = _page(tmp_path / "home", _repo(tmp_path))
    assert page["lessons"] == [] and page["runs"] == []
    assert page["journal"] == [] and page["skills"] == []
    assert page["lesson_counts"] == {"candidate": 0, "confirmed": 0, "promoted": 0, "retired": 0}
    assert [d["title"] for d in page["decisions"]] == ["0001: Keep two memories"]
    assert page["decisions"][0]["second"] == "New tables."
    assert "A small harness." in page["card"]["text"]
    assert "The picker lists dead models" in page["card"]["text"]
    assert page["card"]["built_from"] == "running"


def test_the_card_is_built_from_the_workshop_copy_when_there_is_one(tmp_path):
    repo = _repo(tmp_path)
    workshop = tmp_path / "workshop"
    workshop.mkdir()
    (workshop / "AGENTS.md").write_text("# AGENTS.md\n\nThe workshop copy.\n", encoding="utf-8")
    page = _page(tmp_path / "home", repo, card_root=workshop)
    assert page["card"]["built_from"] == "workshop"
    assert "The workshop copy." in page["card"]["text"]
    assert "A small harness." not in page["card"]["text"]
    assert page["card"]["chars"] == len(page["card"]["text"]) <= 2400


def test_a_candidate_is_off_the_card_and_offers_both_actions(tmp_path):
    home, repo = tmp_path / "home", _repo(tmp_path)
    _store(home).add_lesson(TEXT, EVIDENCE, "test_result", 0.8)
    (lesson,) = _page(home, repo)["lessons"]
    assert lesson["status"] == "candidate" and lesson["on_card"] is False
    assert lesson["actions"] == ["confirm", "retire"]
    assert TEXT not in _page(home, repo)["card"]["text"]


def test_confirming_puts_the_lesson_on_the_card(tmp_path):
    home, repo = tmp_path / "home", _repo(tmp_path)
    lesson_id = _store(home).add_lesson(TEXT, EVIDENCE, "test_result", 0.8)
    answer = self_view.lesson_action(home, "confirm", {"id": lesson_id}, repo=repo, owner=OWNER)
    assert answer["ok"] is True and answer["lesson"]["status"] == "confirmed"
    page = _page(home, repo)
    (lesson,) = page["lessons"]
    assert lesson["on_card"] is True and lesson["actions"] == ["retire"]
    assert TEXT in page["card"]["text"]
    assert page["lesson_counts"]["confirmed"] == 1 and page["lesson_counts"]["candidate"] == 0


def test_a_retired_lesson_stays_retired_and_offers_nothing(tmp_path):
    home, repo = tmp_path / "home", _repo(tmp_path)
    lesson_id = _store(home).add_lesson(TEXT, EVIDENCE, "test_result", 0.8)
    self_view.lesson_action(home, "confirm", {"id": lesson_id}, repo=repo, owner=OWNER)
    assert self_view.lesson_action(home, "retire", {"id": lesson_id}, repo=repo,
                                   owner=OWNER)["lesson"]["status"] == "retired"
    again = self_view.lesson_action(home, "confirm", {"id": lesson_id}, repo=repo, owner=OWNER)
    assert again == {"error": "a retired lesson cannot become confirmed."}
    (lesson,) = _page(home, repo)["lessons"]
    assert lesson["status"] == "retired" and lesson["actions"] == []
    assert lesson["on_card"] is False


def test_the_page_cannot_promote_or_name_a_lesson_that_is_not_there(tmp_path):
    home, repo = tmp_path / "home", _repo(tmp_path)
    lesson_id = _store(home).add_lesson(TEXT, EVIDENCE, "test_result", 0.8)
    for action in ("promote", "promoted", "candidate", ""):
        answer = self_view.lesson_action(home, action, {"id": lesson_id}, repo=repo, owner=OWNER)
        assert "confirmed or retired" in answer["error"]
    for bad in ({}, {"id": "1"}, {"id": True}, {"id": 1.5}, [lesson_id], None):
        answer = self_view.lesson_action(home, "confirm", bad, repo=repo, owner=OWNER)
        assert answer == {"error": "Send the lesson's id as a whole number."}
    missing = self_view.lesson_action(home, "confirm", {"id": 999}, repo=repo, owner=OWNER)
    assert missing == {"error": "there is no lesson 999."}
    assert _store(home).lessons()[0]["status"] == "candidate"


def test_each_run_says_how_many_more_tests_passed_than_the_run_before(tmp_path):
    home, repo = tmp_path / "home", _repo(tmp_path)
    store = _store(home)
    store.record_eval_run(passed=1687, failed=0, commit="125785c")
    store.record_eval_run(passed=1700, failed=12, failing=["evals/deterministic/test_x.py::test_a"])
    store.record_eval_run(passed=1712, failed=0)
    runs = _page(home, repo)["runs"]
    assert [r["passed"] for r in runs] == [1712, 1700, 1687]
    assert [r["change"] for r in runs] == [12, 13, None]
    assert runs[1]["failing"] == ["evals/deterministic/test_x.py::test_a"]


def test_the_journal_and_the_self_skills_are_on_the_page(tmp_path):
    home, repo = tmp_path / "home", _repo(tmp_path)
    (repo / "docs" / "journal" / "2026-12-08-page.json").write_text(json.dumps({
        "date": "2026-12-08", "asked": "The owner asked for the Alfred page.",
        "changed": "Added the page.", "outcome": "Committed on the branch.",
        "skills": [{"name": "red-baseline", "when_to_use": "The first eval run is red.",
                    "steps": ["Read one traceback.", "Run make eval."],
                    "evidence": "Worked at commit 125785c."}]}), encoding="utf-8")
    page = _page(home, repo)
    assert [e["key"] for e in page["journal"]] == ["2026-12-08-page"]
    assert page["journal"][0]["asked"] == "The owner asked for the Alfred page."
    assert [s["steps"] for s in page["skills"]] == [["Read one traceback.", "Run make eval."]]


# ---- over HTTP, as the page calls them

def _get(base: str, path: str) -> dict:
    with urllib.request.urlopen(base + path, timeout=10) as reply:
        assert reply.headers["Content-Type"] == "application/json"
        return json.loads(reply.read())


def _post(base: str, path: str, body: dict) -> dict:
    request = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as reply:
        return json.loads(reply.read())


def test_the_routes_answer_and_a_confirmed_lesson_reaches_the_card(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("ESTATE_HOME", str(home))
    home.mkdir()
    lesson_id = _store(home).add_lesson(TEXT, EVIDENCE, "test_result", 0.8)
    httpd = serve(dashboard.Handler)
    try:
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        page = _get(base, "/api/self")
        assert {"card", "lessons", "lesson_counts", "runs", "journal", "decisions",
                "skills"} <= set(page)
        assert any(d["number"] == "0001" for d in page["decisions"])
        before = next(item for item in page["lessons"] if item["id"] == lesson_id)
        assert before["status"] == "candidate" and TEXT not in page["card"]["text"]

        confirmed = _post(base, "/api/self/lesson/confirm", {"id": lesson_id})
        assert confirmed["lesson"]["status"] == "confirmed"
        assert TEXT in _get(base, "/api/self?t=1")["card"]["text"]

        assert _post(base, "/api/self/lesson/retire", {"id": lesson_id})["lesson"]["status"] == "retired"
        assert "error" in _post(base, "/api/self/lesson/confirm", {"id": lesson_id})
        assert TEXT not in _get(base, "/api/self")["card"]["text"]
    finally:
        httpd.shutdown()
        httpd.server_close()
