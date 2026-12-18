"""The Approvals page for Fox's builds (decision 0232).

Fox's and Gordon's paragraphs are written once, by a fake model here, and
stored where their facts live: Fox's on his job's row, Gordon's on his
review's overall verdict. The phone's Approvals sheet only reads them. The
sheet's renderers are pure and run in node; without node those tests skip.
"""

from __future__ import annotations

import inspect
import json
import subprocess

import pytest

from estate.loop import plan_route
from estate.ops import phone
from estate.runtime import approvals, build_notes, jobs, review_gate, ship
from estate.runtime.gordon import review
from estate.runtime.gordon import store as gstore
from evals.deterministic.test_indepth_wing_works import NODE, needs_node
from evals.deterministic.test_ship import (  # noqa: F401  (world is a fixture)
    _fox_builds,
    _ship,
    world,
)

BUILDS = phone.APP / "builds.js"
PHONE_JS = (phone.APP / "phone.js").read_text(encoding="utf-8")
CSS = (phone.APP / "builds.css").read_text(encoding="utf-8")
HTML = (phone.APP / "index.html").read_text(encoding="utf-8")

FOX_SAYS = ("I added a goodbye line to the greeting. You will see it when the app closes. "
            "Nothing else moves.\nUndo: decline this and nothing changes.\nTouches: the greeting only.")
GORDON_SAYS = "I read the change against the brief. It does what it says. The one failing check was a false alarm."


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    build_notes._busy.clear()
    build_notes._failed.clear()
    monkeypatch.setattr(build_notes, "SPAWN", lambda fn, *args: fn(*args))   # at once, in the test
    monkeypatch.setattr(build_notes, "BODY", lambda home, pr: "")             # never reach gh
    yield
    build_notes._busy.clear()
    build_notes._failed.clear()


class FakeModel:
    def __init__(self):
        self.calls = []
        self.prompts = []

    def __call__(self, home, agent, system, prompt):
        self.calls.append(agent)
        self.prompts.append(prompt)
        return FOX_SAYS if agent == build_notes.FOX else GORDON_SAYS


def _job(home) -> int:
    conn = ship._conn(home)
    try:
        jobs.ensure(conn)
        return jobs.create(conn, "the brief")
    finally:
        conn.close()


def _row(home, job_id) -> dict:
    conn = ship._conn(home)
    try:
        return jobs.get(conn, job_id)
    finally:
        conn.close()


def _review(home, pr, overall=gstore.PASS, line=gstore.PASS):
    gstore.record(home, "review", f"PR {pr}", line, item="done 1", evidence=["diff"],
                  reason="the line is there", deterministic=True)
    gstore.record(home, "review", f"PR {pr}", overall, item="overall", evidence=["diff"],
                  reason="matches the brief", deterministic=True)


def _call(expression: str):
    script = (f"const m = require({json.dumps(str(BUILDS))});"
              f"process.stdout.write(JSON.stringify({expression}));")
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


ROWS = [
    {"id": 3, "tool": "merge_pr", "status": "pending", "args": {"pr": 7, "title": "Old build"}},
    {"id": 5, "tool": "merge_pr", "status": "pending", "args": {"pr": 9, "title": "New build"},
     "build": {"pr": 9, "url": "https://github.com/o/r/pull/9", "title": "New build", "job": 56,
               "tests": {"passed": 12, "failed": 0}, "built_at": "2026-12-13T06:00:00+00:00",
               "fox": FOX_SAYS, "gordon": GORDON_SAYS, "gordon_word": "Clear", "gordon_pending": False,
               "lines": [{"what": "Done 1", "word": "Passed", "reason": "the line is there"}]}},
    {"id": 6, "tool": "merge_pr", "status": "approved", "args": {"pr": 4}},
    {"id": 8, "tool": "create_event", "status": "pending", "args": {}},
]


# --- the page lists only waiting Fox merge cards -------------------------------------------


@needs_node
def test_the_page_lists_only_waiting_fox_builds_newest_first():
    assert _call(f"m.bdWaiting({json.dumps(ROWS)}).map(r => r.id)") == [5, 3]
    html = _call(f"m.bdSheet({json.dumps(ROWS)}, null)")
    assert "New build" in html and "Old build" in html
    assert 'data-id="6"' not in html and 'data-id="8"' not in html
    assert _call("m.bdSheet([], null)") == '<p class="ph-note">No build from Fox waits for you.</p>'


def test_the_nav_has_an_approvals_tab_with_a_count():
    assert 'data-tab="builds">Approvals <span id="ph-bd-count"' in HTML
    assert '<section id="ph-builds"' in HTML and '/phone/builds.js' in HTML and '/phone/builds.css' in HTML
    assert 'phEl("ph-bd-count").textContent' in PHONE_JS and 'phEl("ph-builds").hidden' in PHONE_JS


# --- a card renders both stored paragraphs plus the facts ----------------------------------


@needs_node
def test_a_card_renders_both_paragraphs_and_the_facts():
    html = _call(f"m.bdCard({json.dumps(ROWS[1])})")
    assert "What I built" in html and "What I checked" in html
    assert "I added a goodbye line to the greeting." in html
    assert "Undo: decline this and nothing changes." in html and "Touches: the greeting only." in html
    assert GORDON_SAYS in html and 'data-word="Clear"' in html
    assert "See Gordon's full verdict" in html and "the line is there" in html
    assert "12 passed, 0 failing" in html and 'href="https://github.com/o/r/pull/9"' in html
    assert ">56<" in html and "2026-12-13" in html
    assert html.index("What I built") < html.index("What I checked") < html.index("Tests")


# --- approve and decline call the existing endpoints ---------------------------------------


@needs_node
def test_approve_and_decline_use_the_existing_buttons_and_swipe():
    html = _call(f"m.bdCard({json.dumps(ROWS[1])})")
    assert 'data-act="approve" data-id="5"' in html and 'data-act="decline" data-id="5"' in html
    assert 'class="ph-bd-card ph-swipe" data-id="5"' in html   # the swipe handlers read .ph-swipe
    assert "`/phone/api/approvals/${id}/${verb}`" in PHONE_JS   # phVerdict, unchanged
    assert 'act === "bd-open" || act === "bd-list"' in PHONE_JS


# --- a missing paragraph says it is still being written ------------------------------------


@needs_node
def test_a_missing_paragraph_says_fox_is_still_writing():
    row = {**ROWS[1], "build": {**ROWS[1]["build"], "fox": None, "gordon": None}}
    html = _call(f"m.bdCard({json.dumps(row)})")
    assert "Fox is still writing this up." in html and "Gordon is still writing this up." in html
    assert "Fox is still writing this up." in _call(f"m.bdCard({json.dumps(ROWS[0])})")
    held = {**ROWS[1], "build": {**ROWS[1]["build"], "gordon_pending": True}}
    assert "Gordon is still reviewing this build." in _call(f"m.bdCard({json.dumps(held)})")


# --- each paragraph is stored with its facts, once -----------------------------------------


def test_foxs_paragraph_is_stored_on_his_job_once_per_commit(tmp_path):
    model = FakeModel()
    jid = _job(tmp_path)
    args = {"pr": 9, "job": jid, "head": "abc", "title": "New build"}
    assert build_notes.write_fox(tmp_path, args, "summary", model) == FOX_SAYS
    assert build_notes.write_fox(tmp_path, args, "summary", model) == FOX_SAYS
    assert model.calls == [build_notes.FOX]
    row = _row(tmp_path, jid)
    assert row["build_note"] == FOX_SAYS and row["build_note_key"] == f"job {jid}:abc"
    build_notes.write_fox(tmp_path, {**args, "head": "def"}, "summary", model)   # a new push
    assert model.calls == [build_notes.FOX, build_notes.FOX]
    assert _row(tmp_path, jid)["build_note_key"] == f"job {jid}:def"


def test_a_card_with_no_job_asks_no_model_and_shows_foxs_line(tmp_path):
    model = FakeModel()
    assert build_notes.write_fox(tmp_path, {"pr": 9, "job": None, "head": "abc"}, "s", model) is None
    rows = [{"id": 1, "tool": "merge_pr", "status": "pending",
             "args": {"pr": 9, "head": "abc", "job": None, "plain": "A goodbye line."}}]
    build_notes.annotate(tmp_path, rows, model)
    assert model.calls == [] and rows[0]["build"]["fox"] == "A goodbye line."


def test_a_card_with_no_job_shows_foxs_line_under_the_plain_rules(tmp_path):
    """The no-job path keeps the same rules as a written paragraph: no
    em-dashes, file paths or confidence numbers."""
    model = FakeModel()
    raw = "Calls sound better — see estate/gateway/call.py (confidence 0.9)."
    rows = [{"id": 1, "tool": "merge_pr", "status": "pending",
             "args": {"pr": 9, "head": "abc", "job": None, "plain": raw}}]
    build_notes.annotate(tmp_path, rows, model)
    fox = rows[0]["build"]["fox"]
    assert model.calls == [] and fox.startswith("Calls sound better")
    assert "—" not in fox and "estate/" not in fox and ".py" not in fox and "0.9" not in fox


def test_gordons_paragraph_is_stored_on_his_verdict_once_per_review(tmp_path):
    model = FakeModel()
    assert build_notes.write_gordon(tmp_path, 9, model) is None   # no review yet, no call
    _review(tmp_path, 9)
    build_notes.write_gordon(tmp_path, 9, model)
    build_notes.write_gordon(tmp_path, 9, model)
    assert model.calls == [build_notes.GORDON]
    found = review.for_pr(tmp_path, 9)
    assert found["note"] == GORDON_SAYS and build_notes.word(found) == "Clear"
    overall = [r for r in gstore.verdicts(tmp_path, "review", "PR 9") if r["item"] == "overall"]
    assert overall[0]["note"] == GORDON_SAYS and overall[0]["verdict"] == gstore.PASS
    _review(tmp_path, 9, overall=gstore.FAIL, line=gstore.FAIL)   # a fresh review
    build_notes.write_gordon(tmp_path, 9, model)
    assert model.calls == [build_notes.GORDON, build_notes.GORDON]
    assert build_notes.word(review.for_pr(tmp_path, 9)) == "Blocked"


def test_an_older_verdicts_table_gains_the_note_column(tmp_path):
    import sqlite3

    base = gstore.folder(tmp_path)
    base.mkdir(parents=True)
    old = sqlite3.connect(base / gstore.DB)
    old.execute('CREATE TABLE verdicts (id INTEGER PRIMARY KEY AUTOINCREMENT, "check" TEXT NOT NULL, '
                "subject TEXT NOT NULL, item TEXT NOT NULL DEFAULT 'overall', verdict TEXT NOT NULL, "
                "evidence TEXT NOT NULL DEFAULT '[]', reason TEXT NOT NULL DEFAULT '', "
                "deterministic INTEGER NOT NULL, created_at TEXT NOT NULL)")
    old.commit()
    old.close()
    _review(tmp_path, 9)
    assert review.for_pr(tmp_path, 9)["note"] == ""


def test_page_views_read_what_is_stored_and_never_write_twice(tmp_path):
    model = FakeModel()
    jid = _job(tmp_path)
    _review(tmp_path, 9, line=gstore.CANNOT_TELL)
    rows = [{"id": 1, "tool": "merge_pr", "status": "pending", "created_at": "2026-12-13 06:00:00",
             "args": {"pr": 9, "head": "abc", "job": jid, "title": "New build", "review": "approve",
                      "summary": "the PR body", "tests": {"passed": 3, "failed": 0}}},
            {"id": 2, "tool": "create_event", "status": "pending", "args": {}}]
    for _ in range(3):
        build_notes.annotate(tmp_path, rows, model)
    assert sorted(model.calls) == [build_notes.FOX, build_notes.GORDON]
    built = rows[0]["build"]
    assert built["fox"] == FOX_SAYS and built["gordon"] == GORDON_SAYS
    assert built["gordon_word"] == "Concerns" and built["tests"] == {"passed": 3, "failed": 0}
    assert built["lines"] and "build" not in rows[1]


def test_a_card_waiting_for_review_has_no_gordon_paragraph(tmp_path):
    model = FakeModel()
    rows = [{"id": 1, "tool": "merge_pr", "status": "pending",
             "args": {"pr": 9, "head": "abc", "job": _job(tmp_path), "review": "pending"}}]
    build_notes.annotate(tmp_path, rows, model)
    assert model.calls == [build_notes.FOX]
    assert rows[0]["build"]["gordon_pending"] is True and rows[0]["build"]["gordon"] is None


# --- the backfill writes from the PR summary, never from nothing ---------------------------


def test_the_backfill_writes_from_the_summary_kept_on_the_card(tmp_path):
    model = FakeModel()
    rows = [{"id": 1, "tool": "merge_pr", "status": "pending",
             "args": {"pr": 9, "head": "abc", "job": _job(tmp_path), "summary": "Adds a goodbye line."}}]
    build_notes.annotate(tmp_path, rows, model)
    assert "Adds a goodbye line." in model.prompts[0]


def test_an_older_card_without_a_summary_reads_the_pr_body(tmp_path, monkeypatch):
    model = FakeModel()
    asked = []
    monkeypatch.setattr(build_notes, "BODY", lambda home, pr: asked.append(pr) or "Body from GitHub.")
    rows = [{"id": 1, "tool": "merge_pr", "status": "pending",
             "args": {"pr": 9, "head": "abc", "job": _job(tmp_path)}}]
    build_notes.annotate(tmp_path, rows, model)
    assert asked == [9] and "Body from GitHub." in model.prompts[0]


def test_the_merge_card_keeps_the_pr_summary(world, monkeypatch):  # noqa: F811
    model = FakeModel()
    monkeypatch.setattr(build_notes, "plan_ask", model)
    _conn, job = _fox_builds(world)
    card = _ship(world, job)
    assert card["args"]["summary"]
    assert card["args"]["summary"] in model.prompts[0]
    # the phone's "whole ask" never prints the file-by-file summary to the owner
    assert '"tests", "summary"]);' in PHONE_JS.split("function phAskFull", 1)[1].split("\nfunction ", 1)[0]


def test_opening_a_pr_writes_foxs_paragraph_once(world, monkeypatch):  # noqa: F811
    model = FakeModel()
    monkeypatch.setattr(build_notes, "plan_ask", model)
    _conn, job = _fox_builds(world)
    card = _ship(world, job)
    assert model.calls == [build_notes.FOX]
    assert build_notes.fox_note(world.home, card["args"]) == FOX_SAYS
    approvals_rows = approvals.Store(world.home).all()
    build_notes.annotate(world.home, approvals_rows)
    assert model.calls == [build_notes.FOX]   # the page read it, it did not write again


def test_a_second_review_through_the_hook_gets_a_new_paragraph(tmp_path):
    model = FakeModel()
    _review(tmp_path, 9)
    build_notes.later_gordon(tmp_path, 9, model)
    build_notes.later_gordon(tmp_path, 9, model)
    assert model.calls == [build_notes.GORDON]
    _review(tmp_path, 9, overall=gstore.FAIL, line=gstore.FAIL)   # Gordon reviews a new push
    build_notes.later_gordon(tmp_path, 9, model)
    assert model.calls == [build_notes.GORDON, build_notes.GORDON]
    assert review.for_pr(tmp_path, 9)["note"] == GORDON_SAYS


def test_a_paragraph_being_written_is_not_started_again(tmp_path, monkeypatch):
    queued = []
    monkeypatch.setattr(build_notes, "SPAWN", lambda fn, *args: queued.append((fn, args)))
    model = FakeModel()
    card = {"pr": 9, "head": "abc", "job": _job(tmp_path), "title": "New build"}
    build_notes.later_fox(tmp_path, card, "the summary", model)      # the ship hook
    build_notes.later_fox(tmp_path, dict(card), "", model)           # a phone poll before it lands
    assert len(queued) == 1
    fn, args = queued[0]
    fn(*args)
    assert model.calls == [build_notes.FOX]


def test_a_failed_write_is_tried_again_later(tmp_path, monkeypatch):
    def broken(*_a):
        raise TimeoutError("plan timed out")

    card = {"pr": 9, "head": "abc", "job": _job(tmp_path)}
    build_notes.later_fox(tmp_path, card, "", broken)
    build_notes.later_fox(tmp_path, card, "", FakeModel())        # too soon: not tried again
    assert build_notes.fox_note(tmp_path, card) is None
    monkeypatch.setattr(build_notes, "RETRY_SECONDS", 0)
    build_notes.later_fox(tmp_path, card, "", FakeModel())
    assert build_notes.fox_note(tmp_path, card) == FOX_SAYS


def test_the_ship_hook_and_the_listing_are_wired():
    assert "build_notes.later_fox" in inspect.getsource(ship.open_pr)
    assert "build_notes.annotate" in inspect.getsource(phone.approvals_listing)


def test_gordons_review_hook_is_wired():
    assert "build_notes.later_gordon" in inspect.getsource(review_gate.review_card)


@pytest.mark.parametrize("landed, wanted", [
    ({"gate": review_gate.PASS, "pr": 7, "reason": "ok", "sent_back": False}, [7]),
    ({"gate": review_gate.BLOCK, "pr": 7, "reason": "no", "sent_back": True}, [7]),
    ({"gate": None, "pr": 7, "reason": "git could not show the diff"}, []),
    (None, []),
])
def test_a_landed_review_starts_gordons_paragraph(tmp_path, monkeypatch, landed, wanted):
    started = []
    monkeypatch.setattr(review_gate, "_check", lambda *a: landed)
    monkeypatch.setattr(build_notes, "later_gordon", lambda home, pr: started.append(pr))
    assert review_gate.review_card(tmp_path, 3, tmp_path) == landed
    assert started == wanted
    assert 3 not in review_gate._running


# --- the real writer is capped before it writes --------------------------------------------


def test_the_real_writer_passes_claude_codes_output_cap(tmp_path, monkeypatch):
    seen = {}

    class Done:
        reply = "x" * 5000

    def run_turn(client, **kw):
        seen.update(kw)
        return Done()

    monkeypatch.setattr(plan_route, "PlanClient", lambda cwd: object())
    monkeypatch.setattr(plan_route, "run_turn", run_turn)
    build_notes.plan_ask(tmp_path, build_notes.FOX, "system", "prompt")
    assert seen["env"] == {"CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(build_notes.OUTPUT_CAP)}
    assert seen["max_iterations"] == 1 and not seen["tools"].schemas()
    assert "should_stop" not in seen


# --- plain language ------------------------------------------------------------------------


def test_plain_strips_paths_dashes_and_confidence():
    said = build_notes.plain("I changed estate/ops/phone.py — it works (confidence 0.9).\n\n  Done 85%.")
    assert "/" not in said and "phone.py" not in said and "—" not in said
    assert "0.9" not in said and "85" not in said


def test_the_sheet_css_holds_no_colour_literal():
    assert "#" not in CSS.replace("/*", "").split("*/", 1)[-1]
    assert "rgb" not in CSS and "hsl" not in CSS
