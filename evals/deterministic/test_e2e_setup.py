"""DETERMINISTIC EVAL: the browser suite stays optional and apart (decision 0023).

Playwright is a dev-only extra, never a default dependency; `make e2e` runs
evals/e2e and `make eval` never does; nothing in the fast suite imports it.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_playwright_is_only_in_the_e2e_extra():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert not any("playwright" in d for d in project["dependencies"])
    extras = {name for name, deps in project["optional-dependencies"].items()
              if any("playwright" in d for d in deps)}
    assert extras == {"e2e"}


def test_make_e2e_runs_the_browser_suite_and_make_eval_does_not():
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    e2e = makefile.split("\ne2e:", 1)[1].split("\n\n", 1)[0]
    evals = makefile.split("\neval:", 1)[1].split("\n\n", 1)[0]
    assert "evals/e2e" in e2e and "evals/e2e" not in evals
    assert (ROOT / "evals" / "e2e" / "test_dashboard.py").is_file()


def test_the_dashboard_server_has_room_for_a_page_load():
    """The stdlib backlog of 5 reset static files on a busy page load; the
    dashboard and the e2e harness both use dashboard.Server."""
    from estate.ops import dashboard
    assert dashboard.Server.request_queue_size >= 64
    assert "ThreadingHTTPServer((" not in (ROOT / "estate" / "ops" / "dashboard.py").read_text(encoding="utf-8")
    assert "dash.Server(" in (ROOT / "evals" / "e2e" / "conftest.py").read_text(encoding="utf-8")


def test_the_fast_suite_never_imports_playwright():
    here = Path(__file__).resolve()
    users = [p.name for p in (ROOT / "evals" / "deterministic").glob("*.py")
             if p != here and "playwright" in p.read_text(encoding="utf-8")]
    assert users == []
