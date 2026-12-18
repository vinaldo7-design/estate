"""The Builds page is wired into the Estate's shell (decision 0090).

The page's data and script each have their own eval file
(test_buildboard_data.py, test_buildboard_page.py). This one checks what joins
them: the tab, the rail, the load order, the route with its `?job=`, that the
script reads only keys the server sends, and that the old Builds page is still
reachable, as the Job table.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

from estate import db
from estate.ops import buildboard, dashboard
from estate.runtime import jobs
from evals.helpers import static_index as _index

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"
OLD_PAGES = ("jobs", "evals", "whatsnew", "workshop")
PANELS = ("now", "board", "week", "builders", "job", "suite")
JOB_KEYS = {"id", "title", "status", "word", "asked_at", "confirmed_at", "must", "must_not",
            "done_when", "reason", "pr", "steps", "log", "files", "slices", "checks", "recipe",
            "change", "cost", "card", "gordon"}
ROW_KEYS = {"id", "title", "status", "word", "note", "at"}


def _script() -> str:
    return (STATIC / "views" / "buildboard.js").read_text(encoding="utf-8")


def _two_jobs(home: Path) -> tuple[int, int]:
    """Two made-up jobs on the board: one queued, one building."""
    conn = db.connect(home)
    try:
        jobs.ensure(conn)
        first = jobs.create(conn, "A made-up first job.")
        second = jobs.create(conn, "A made-up second job.", status=jobs.BUILDING, model="made-up-model")
        conn.commit()
    finally:
        conn.close()
    return first, second


def test_the_builds_tab_opens_the_new_page():
    html = _index()
    assert '<a href="#builds" data-tab="builds">Builds</a>' in html
    assert re.search(r'<a href="#builds" data-v="builds"[^>]*data-tab="builds"', html)
    assert re.search(r"^VIEWS\.builds = lgView\(", _script(), re.MULTILINE)
    # the old page no longer answers to #builds
    old = (STATIC / "views" / "builds.js").read_text(encoding="utf-8")
    assert "VIEWS.builds" not in old and re.search(r"^VIEWS\.jobs = lgView\(", old, re.MULTILINE)


def test_the_old_pages_under_builds_stay_on_the_rail():
    html = _index()
    for view in OLD_PAGES:
        assert re.search(rf'<a href="#{view}" data-v="{view}"[^>]*data-tab="builds"', html), view
    # the rail's count of jobs that need the owner has one writer, the new page
    assert html.count('id="n-builds"') == 1
    assert "n-builds" not in (STATIC / "views" / "builds.js").read_text(encoding="utf-8")
    assert "n-builds" in _script()


def test_the_page_is_loaded_after_the_kit_and_before_main():
    html = _index()
    assert 'href="/static/views/buildboard.css"' in html
    kit, old, page, main = (html.index(src) for src in (
        "/static/views/kit.js", "/static/views/builds.js", "/static/views/buildboard.js", "/static/js/main.js"))
    assert kit < old < page < main


def test_main_js_does_not_redraw_over_the_page():
    kit = (STATIC / "views" / "kit.js").read_text()
    line = next(row for row in kit.splitlines() if row.startswith("const lgSelfDrawn"))
    assert '"builds"' in line


def test_the_route_answers_with_every_panel_on_an_empty_home(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    data = json.loads(json.dumps(dashboard.buildboard_data(), default=str))
    assert set(data) == set(PANELS)
    assert all(data[key] is None for key in PANELS if key != "now")
    assert not list(tmp_path.iterdir()), "the read must not write to the home"


def test_the_route_reads_the_job_from_the_query(tmp_path, monkeypatch):
    first, second = _two_jobs(tmp_path)
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    # with no id, the job that is building comes before the one that waits its turn
    assert dashboard.buildboard_data()["job"]["id"] == second
    assert dashboard.buildboard_data(str(first))["job"]["id"] == first
    assert dashboard.buildboard_data("999")["job"] is None
    assert dashboard.buildboard_data("999")["board"] is not None
    source = (ROOT / "estate" / "ops" / "dashboard.py").read_text(encoding="utf-8")
    assert 'self.path == "/api/buildboard" or self.path.startswith("/api/buildboard?")' in source
    assert 'parse_qs(urlparse(self.path).query).get("job", [""])[0]' in source


def test_the_script_reads_only_what_the_server_sends(tmp_path):
    """The two slices were built apart from one written shape. Every panel the
    server sends must be read by the script, and every key of a job the script
    reads must be one the server really sends."""
    _two_jobs(tmp_path)
    out = buildboard.payload(tmp_path)
    assert set(out) == set(PANELS)
    assert set(out["job"]) == JOB_KEYS
    listed = [job for group in out["board"]["groups"] for job in group["jobs"]]
    assert len(listed) == 2 and all(set(job) == ROW_KEYS for job in listed)
    assert {group["key"] for group in out["board"]["groups"]} == {"building", "queued"}
    script = _script()
    for panel in PANELS:
        assert re.search(rf"\bd\.{panel}\b", script) or panel == "now", f"the page never reads {panel}"
    job_reads = set(re.findall(r"\bjob\.(\w+)", script))
    assert job_reads and job_reads <= JOB_KEYS, sorted(job_reads - JOB_KEYS)
    # each panel of the job that has its own drawer is handed to it
    for key in ("steps", "log", "gordon", "files", "slices", "checks", "recipe", "change", "cost", "card"):
        assert key in job_reads, f"the page never reads job.{key}"
    # the group the rail counts is a group the server names
    assert 'g.key === "needs_you"' in script
    assert any(key == "needs_you" for key, _label, _statuses in buildboard.GROUPS)


def test_approve_merge_posts_to_the_approvals_route_that_exists():
    script = _script()
    assert 'postJSON("/api/approvals/" + id + "/approve", {})' in script
    source = (ROOT / "estate" / "ops" / "dashboard.py").read_text(encoding="utf-8")
    assert 'self.path.startswith("/api/approvals/")' in source
