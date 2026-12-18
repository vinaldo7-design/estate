"""DETERMINISTIC EVAL: the What's new page lists the build journal newest first (decision 0014).

GET /api/self/news answers one line per journal entry: the first sentence of
what changed, the outcome, the commit, and the retro when the turn has one.
views/whatsnew.js draws it, with its own name prefix and a rail link.
"""

from __future__ import annotations

import json
from pathlib import Path

from estate.ops import self_view

OWNER = ("Morgan",)
STATIC = Path(self_view.__file__).resolve().parent / "static"


def _journal(folder: Path) -> Path:
    folder.mkdir()
    for key, date, changed in (("2026-12-01-a", "2026-12-01", "Added the store. Then more."),
                               ("2026-12-08-c", "2026-12-08", "Added the canary."),
                               ("2026-12-05-b", "2026-12-05", "x " * 200)):
        (folder / f"{key}.json").write_text(json.dumps(
            {"asked": "The owner asked.", "changed": changed, "outcome": "Committed. Waiting.",
             "date": date, "commit": "abc1234", "after": {"passed": 5, "failed": 0}}), encoding="utf-8")
    return folder


def test_entries_come_newest_first_one_line_each(tmp_path):
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    _journal(repo / "docs" / "journal")
    entries = self_view.whats_new(tmp_path / "home", repo=repo, owner=OWNER)["entries"]
    assert [e["key"] for e in entries] == ["2026-12-08-c", "2026-12-05-b", "2026-12-01-a"]
    first, long, oldest = entries
    assert first == {"key": "2026-12-08-c", "date": "2026-12-08", "line": "Added the canary.",
                     "outcome": "Committed.", "commit": "abc1234", "branch": "",
                     "after": {"passed": 5, "failed": 0}, "retro": None}
    assert len(long["line"]) <= self_view.NEWS_CHARS and long["line"].endswith("…")
    assert oldest["line"] == "Added the store."


def test_the_page_is_its_own_module_with_a_rail_link():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<script src="/static/views/whatsnew.js"></script>' in html
    assert 'href="#whatsnew"' in html
    js = (STATIC / "views" / "whatsnew.js").read_text(encoding="utf-8")
    assert "VIEWS.whatsnew" in js and "/api/self/news" in js
