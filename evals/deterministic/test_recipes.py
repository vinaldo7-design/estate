"""Proven recipes from shipped builds (decision 0084), on fixture jobs.

The five checks of the job, each offline and 0/1:

  1. a live job leaves exactly one recipe or one revision; a failed or
     rolled-back job leaves none
  2. no line of the brief's words reaches a recipe, through self.db's gate
  3. a matching brief gets the recipe in its first build message, and a
     retired recipe is never offered
  4. two followed live jobs make a recipe proven; two followed failures retire it
  5. Fox's standing system prompt is the same bytes with and without recipes

Then the smaller rules: staleness, the graph's spine and detours, the tool,
the audit's proposals and the Self-memory page's two writes.
"""
from __future__ import annotations

import inspect
import json
import sqlite3
from datetime import UTC, datetime

import pytest

from estate.db import connect
from estate.ops import dashboard, self_view
from estate.runtime import audit, brief, fox, jobs, recipes
from estate.runtime.selfmem import REPO, Refused
from evals.helpers import ownerless_self_store as _store

WORDS = ("Lucius, put a small panel on your page that shows the tide tables for the harbour\n"
         "and make sure my brother can read it on his old phone without squinting at all")
TEST = "evals/deterministic/test_retro.py::test_a_lesson_without_evidence_is_refused"
REPORT = {"changed": "estate/ops/static/views/fox.js: a new panel. estate/ops/dashboard.py: its data.",
          "tests_before": "10 passed", "tests_after": "12 passed", "reviewer": "approve",
          "pr": "PR 41", "unsure": "none", "follow_ups": "none"}
ROUTE = [jobs.IN_REVIEW, jobs.AWAITING_MR, jobs.MERGING, jobs.RESTARTING]


def _tool(name, **args):
    return {"type": "tool", "tool": name, "args": args}


EVENTS = [
    _tool("Read", file_path=f"{REPO}/estate/ops/static/views/fox.js"),
    _tool("Write", file_path=f"{REPO}/docs/decisions/0099-tide-panel.md"),
    _tool("Write", file_path=f"{REPO}/evals/deterministic/test_tide_panel.py"),
    _tool("Edit", file_path=f"{REPO}/estate/ops/static/views/fox.js"),
    _tool("Edit", file_path=f"{REPO}/estate/ops/dashboard.py"),
    _tool("Bash", command="make eval-changed"),
    _tool("Edit", file_path=f"{REPO}/estate/ops/static/views/fox.js"),
    _tool("Agent", subagent_type="reviewer", prompt="read the diff"),
    _tool("Bash", command="make eval"),
    _tool("Bash", command="git commit -m panel"),
    _tool("mcp__alfred__ship_push"),
    _tool("mcp__alfred__ship_open_pr", title="t", summary="s"),
]


def _job(home, final=jobs.LIVE, used=None, pointers=("estate/ops/static/views/fox.js",),
         goal="Add a panel to Fox's page.", **fields) -> int:
    """A job with a brief, its checks passed and its report filed, moved along
    the whole route to `final`. `used` is (recipe id, followed)."""
    b = brief.Brief(goal=goal, words=(WORDS,), message_ids=("turn:t1",),
                    done_means=("The panel shows.", "The page still loads."), out_of_scope="The phone.",
                    pointers=tuple(pointers), size="small")
    conn = connect(home)
    jid = jobs.create(conn, brief.render(b), contract=b.to_json(), model=jobs.OPUS)
    jobs.move(conn, jid, jobs.BUILDING)
    for n in (1, 2):
        brief.bind(conn, jid, n, TEST, REPO)
    brief.verify(conn, jid, REPO, run=lambda repo, test: True)
    brief.file_report(conn, jid, {**REPORT, **({"followed": used[1]} if used else {})})
    if used:
        jobs.update(conn, jid, recipe_id=used[0])
    jobs.update(conn, jid, pr=41, merge_commit="abc1234def")
    for to in [*ROUTE, final]:
        jobs.move(conn, jid, to, **(fields if to == final else {}))
    conn.close()
    return jid


def _recipe(store, name="build-pages", **fields) -> int:
    return store.add_recipe(**{
        "name": name, "when_to_use": "A build that changes the dashboard's pages.",
        "steps": [recipes.READ, "Change estate/ops/static/views/<file>.js.", recipes.FULL],
        "evidence": "Job 1, PR 40.", "relates_to": ["estate/ops/static/views/fox.js"], **fields})


# ---- 1. induction, at live only ------------------------------------------------

def test_a_live_job_leaves_one_recipe_and_a_failed_or_rolled_back_job_none(tmp_path):
    store = _store(tmp_path)
    failed = _job(tmp_path, jobs.FAILED, reason="the smoke check failed (HTTP 500); rolled back")
    gave_up = _job(tmp_path, jobs.CANCELLED)
    for jid in (failed, gave_up):
        assert recipes.settle(tmp_path, jid, store=store, events=EVENTS)["recipe"] is None
    assert store.recipes() == []

    live = _job(tmp_path)
    out = recipes.settle(tmp_path, live, store=store, events=EVENTS)
    assert out["kind"] == "new" and len(store.recipes()) == 1
    recipe = store.recipes()[0]
    assert recipe["status"] == "trial" and recipe["name"] == "build-pages-routes"
    assert 3 <= len(recipe["steps"]) <= 10 and len(set(recipe["steps"])) == len(recipe["steps"])
    assert "Change estate/ops/static/views/<file>.js." in recipe["steps"]
    text = json.dumps(recipe)
    assert "tide" not in text and "0099" not in text          # specifics are blanks
    assert "Write the plan as a decision record, docs/decisions/<number>-<slug>.md." in recipe["steps"]
    assert recipe["evidence"] == f"Job {live}, PR 41, merge commit abc1234."
    assert "estate/ops/static/views/fox.js" in recipe["relates_to"]

    assert recipes.settle(tmp_path, live, store=store, events=EVENTS)["recipe"] is None   # once only
    again = _job(tmp_path)                                    # the same class: a revision
    extra = [*EVENTS, _tool("Bash", command="make lint")]
    out = recipes.settle(tmp_path, again, store=store, events=extra)
    assert out["kind"] == "revised" and len(store.recipes()) == 1
    revised = store.recipes()[0]
    assert revised["evidence"].splitlines()[1].startswith(f"Job {again},")
    assert len(revised["steps"]) <= 10


def test_a_job_with_a_failing_check_or_no_report_does_not_teach(tmp_path):
    live = _job(tmp_path)
    conn = connect(tmp_path)
    job = jobs.get(conn, live)
    conn.close()
    assert recipes.eligible(job)
    assert not recipes.eligible({**job, "report": ""})
    assert not recipes.eligible({**job, "checks": "[]"})
    assert not recipes.eligible({**job, "contract": ""})      # typed straight to Fox: his words


# ---- 2. no line of the owner's words -------------------------------------------

def test_no_line_of_the_briefs_words_reaches_a_recipe(tmp_path):
    store = _store(tmp_path)
    live = _job(tmp_path)

    def quoting(rule):      # a summary that copies the owner: the gate refuses it
        return {"when_to_use": WORDS.splitlines()[0], "steps": [*rule["steps"][:3], WORDS.splitlines()[1]]}
    out = recipes.settle(tmp_path, live, store=store, events=EVENTS, summarise=quoting)
    assert out["kind"] == "new"                               # the rule-built text was stored instead
    raw = " ".join(str(v) for row in sqlite3.connect(store.path).execute("SELECT * FROM skills") for v in row)
    for line in WORDS.splitlines():
        assert line not in raw
    assert "harbour" not in raw and "brother" not in raw
    with pytest.raises(Refused, match="owner's message text"):
        _recipe(store, name="copied", when_to_use=WORDS.splitlines()[0])
    with pytest.raises(Refused, match="owner's message text"):
        store.revise_recipe(out["recipe"]["id"], pitfalls=[WORDS.splitlines()[1]])


# ---- 3. the offer, in the first build message ----------------------------------

def test_a_matching_brief_gets_the_recipe_in_its_first_build_message(tmp_path):
    store = _store(tmp_path)
    rid = _recipe(store, pitfalls=["The page test pins the section count."])
    _recipe(store, name="build-tools", when_to_use="A build that changes the tools.",
            relates_to=["estate/tools/weather.py"])
    conn = connect(tmp_path)
    queued = _job(tmp_path, final=jobs.CANCELLED)             # any job with this brief
    job = jobs.get(conn, queued)
    said = recipes.for_job(tmp_path, conn, {**job, "recipe_id": None}, store=store)
    assert said.startswith(f"\n\n## {recipes.HEADING}\n")
    assert "1. " + recipes.READ in said and "The page test pins the section count." in said
    assert "build-tools" not in said                          # at most one
    assert jobs.get(conn, queued)["recipe_id"] == rid         # the job records it

    elsewhere = {**job, "recipe_id": None, "contract": json.dumps(
        {**json.loads(job["contract"]), "goal": "Fix the voice gateway.", "pointers": ["estate/gateway/voice.py"]})}
    assert recipes.for_job(tmp_path, conn, elsewhere, store=store) == ""
    assert recipes.for_job(tmp_path, conn, {**job, "contract": ""}, store=store) == ""

    store.set_recipe_stale(rid, "estate/ops/static/views")
    assert recipes.for_job(tmp_path, conn, {**job, "recipe_id": None}, store=store) == ""
    store.set_recipe_stale(rid, "")
    store.set_recipe_status(rid, "retired")
    assert recipes.for_job(tmp_path, conn, {**job, "recipe_id": None}, store=store) == ""
    assert recipes.for_job(tmp_path, conn, {**job, "recipe_id": rid}, store=store) == ""
    assert recipes.offer(store, "Add a panel to the dashboard's pages.", ["estate/ops/static/"]) is None
    conn.close()


def test_the_build_turn_adds_the_recipe_to_the_message_before_fox_starts():
    source = inspect.getsource(dashboard._fox_build)   # _fox_turn's build, since decision 0211
    assert "message += recipes.for_job(settings.home, conn, job)" in source
    assert source.index("recipes.for_job(") < source.index("fox.respond(")
    assert "job=job_id" in source                             # the trace names the job


# ---- 4. the trust ladder -------------------------------------------------------

def test_two_followed_live_jobs_prove_a_recipe_and_two_followed_failures_retire_it(tmp_path):
    store = _store(tmp_path)
    good, bad, left = _recipe(store, "good"), _recipe(store, "bad"), _recipe(store, "left")

    first = _job(tmp_path, used=(good, "yes"))
    assert recipes.settle(tmp_path, first, store=store, events=EVENTS)["moved"] is None
    assert store.recipe(good)["status"] == "trial"
    second = _job(tmp_path, used=(good, "yes"))
    assert recipes.settle(tmp_path, second, store=store, events=EVENTS)["moved"] == "proven"
    assert store.recipe(good)["status"] == "proven"
    assert store.recipe(good)["reason"] == f"Jobs {first} and {second} followed it and went live."

    rolled = "the smoke check failed (HTTP 500); rolled back"
    recipes.settle(tmp_path, _job(tmp_path, jobs.FAILED, used=(bad, "yes"), reason=rolled), store=store, events=[])
    assert store.recipe(bad)["status"] == "trial"
    reworked = _job(tmp_path, used=(bad, "yes"))              # live, but sent back once on the way
    conn = connect(tmp_path)
    jobs.update(conn, reworked, reopens=1)
    conn.close()
    assert recipes.settle(tmp_path, reworked, store=store, events=[])["moved"] == "retired"
    assert store.recipe(bad)["status"] == "retired"
    with pytest.raises(Refused, match="retired recipe cannot"):
        store.set_recipe_status(bad, "proven")

    for followed in ("partly", "no", "no"):                   # a build that left it says nothing
        recipes.settle(tmp_path, _job(tmp_path, jobs.FAILED, used=(left, followed), reason=rolled),
                       store=store, events=[])
    assert store.recipe(left)["status"] == "trial"


def test_the_report_takes_followed_and_refuses_another_word(tmp_path):
    jid = _job(tmp_path, final=jobs.CANCELLED, used=(7, "partly"))
    conn = connect(tmp_path)
    assert jobs.get(conn, jid)["followed"] == "partly"
    with pytest.raises(brief.Refused, match="followed is one of"):
        brief.file_report(conn, jid, {**REPORT, "followed": "mostly"})
    conn.close()
    schema = brief.tools(tmp_path, REPO)[1].input_schema
    assert "followed" in schema["properties"] and "followed" not in schema["required"]


# ---- 5. his standing prompt ----------------------------------------------------

def test_foxs_standing_system_prompt_is_the_same_bytes_with_recipes_in_the_bank(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    before = fox.system_prompt(REPO, home)
    store = _store(home)
    proven = _recipe(store)
    store.set_recipe_status(proven, "proven")
    _recipe(store, name="on-trial")
    after = fox.system_prompt(REPO, home)
    assert after.encode() == before.encode()
    assert recipes.HEADING not in after and "build-pages" not in after
    assert "recipe" in list(fox.tools(home, tmp_path)._tools)   # read on demand instead


# ---- staleness, the graph, the tool, the audit, the page -----------------------

def test_a_recipe_whose_step_names_a_path_that_is_gone_is_flagged_and_not_offered(tmp_path):
    store = _store(tmp_path)
    kept = _recipe(store)
    gone = _recipe(store, name="gone", steps=[recipes.READ, "Change estate/arena/<file>.py.", recipes.FULL],
                   relates_to=["estate/ops/static/views/fox.js"])
    flagged = recipes.check_stale(store, REPO)
    assert [(f["id"], f["stale"]) for f in flagged] == [(gone, "estate/arena")]
    assert store.recipe(kept)["stale"] == "" and store.recipe(gone)["stale"] == "estate/arena"
    assert recipes.offer(store, "x", ["estate/ops/static/views/fox.js"])["id"] == kept
    (tmp_path / "estate" / "arena").mkdir(parents=True)
    (tmp_path / "estate" / "ops" / "static" / "views").mkdir(parents=True)
    # the steps name folders; the code file the recipe is about is checked by name
    assert {f["stale"] for f in recipes.check_stale(store, tmp_path)} == {"estate/ops/static/views/fox.js"}
    (tmp_path / "estate" / "ops" / "static" / "views" / "fox.js").write_text("")
    assert recipes.check_stale(store, tmp_path) == []         # the path is back: the flag clears
    assert store.recipe(gone)["stale"] == ""


def test_a_file_outside_the_repos_areas_is_no_step_and_a_revision_clears_a_stale_flag(tmp_path):
    notes = _tool("Write", file_path="/tmp/notes/what-he-said.md")
    readme = _tool("Edit", file_path="/elsewhere/alfred/README.md")
    assert recipes.path_of([notes, readme, _tool("Bash", command="echo the tide tables")]) == ([], [])
    assert recipes.view(tmp_path) == [] and not (tmp_path / "self").exists()   # a read makes no self.db

    store = _store(tmp_path)
    made = recipes.settle(tmp_path, _job(tmp_path), store=store, events=EVENTS)["recipe"]
    store.set_recipe_stale(made["id"], "estate/arena")
    again = recipes.settle(tmp_path, _job(tmp_path), store=store, events=EVENTS)
    assert again["kind"] == "revised" and again["recipe"]["stale"] == ""


def test_the_graph_draws_shared_steps_as_the_spine_and_the_rest_as_detours():
    a, b, c, d, x = "read", "test", "change", "ship", "lint"
    runs = [{"job": 1, "path": [a, b, c, d]}, {"job": 2, "path": [a, c, x, d]}, {"job": 3, "path": [a, b, c, d]}]
    drawn = recipes.graph(runs)
    assert drawn["runs"] == 3
    assert [(s["step"], s["runs"]) for s in drawn["spine"]] == [(a, 3), (b, 2), (c, 3), (d, 3)]
    assert drawn["detours"] == [{"after": c, "step": x, "runs": 1, "jobs": [2]}]
    assert recipes.graph([]) == {"runs": 0, "spine": [], "detours": []}
    alone = recipes.graph([{"job": 9, "path": [a, b]}])
    assert [s["step"] for s in alone["spine"]] == [a, b] and alone["detours"] == []


def test_the_view_joins_a_recipes_runs_and_the_audit_proposes_its_detours(tmp_path):
    store = _store(tmp_path)
    first = _job(tmp_path)
    made = recipes.settle(tmp_path, first, store=store, events=EVENTS)["recipe"]
    extra = [EVENTS[0], _tool("mcp__alfred__build_in_parallel"), *EVENTS[1:]]
    second = _job(tmp_path, used=(made["id"], "no"))
    recipes.settle(tmp_path, second, store=store, events=extra)
    shown = recipes.view(tmp_path, store)
    assert [r["name"] for r in shown] == [made["name"]]
    drawn = shown[0]["graph"]
    assert drawn["runs"] == 2 and all(s["runs"] == 2 for s in drawn["spine"])
    assert drawn["detours"] == [{"after": recipes.READ, "step": recipes.PARALLEL, "runs": 1, "jobs": [second]}]

    _recipe(store, name="gone", steps=[recipes.READ, "Change estate/arena/<file>.py.", recipes.FULL])
    found = recipes.audit(tmp_path, REPO, store)
    assert found["stale"] == [{"name": "gone", "gone": "estate/arena"}]
    at = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)
    proposals = audit.propose({"turns": [], "latest_run": None, "lessons": [], "recipes": found}, at)
    titles = [p.title for p in proposals]
    assert "Revise the recipe gone" in titles
    assert f"A detour from the recipe {made['name']}" in titles
    data = audit.gather(tmp_path, at, turns=[], runs=[], lessons=[])
    assert data["recipes"]["stale"] and "recipe" in audit.report(data, audit.propose(data, at), at)


def test_fox_reads_a_recipe_by_name_and_lists_them_without_one(tmp_path):
    read = recipes.tools(tmp_path)[0].fn
    assert read().startswith("No recipe yet")
    store = _store(tmp_path)
    rid = _recipe(store)
    assert "- build-pages (trial): A build that changes" in read()
    assert read(name="build-pages").startswith(f"## {recipes.HEADING}")
    store.set_recipe_status(rid, "retired")
    assert "Retired: do not follow it." in read(name="build-pages")


def test_the_owner_confirms_or_retires_a_recipe_on_the_self_memory_page(tmp_path):
    store = _store(tmp_path)
    rid = _recipe(store)
    skill = store.add_skill("by-hand", "When asked.", ["One step."], "It worked.")
    page = self_view.payload(tmp_path, owner=[])
    actions = {s["name"]: s["actions"] for s in page["skills"] if s["name"] in ("build-pages", "by-hand")}
    assert actions == {"build-pages": ["confirm", "retire"], "by-hand": []}
    kw = {"owner": []}
    assert self_view.recipe_action(tmp_path, "confirm", {"id": rid}, **kw)["recipe"]["status"] == "proven"
    assert self_view.recipe_action(tmp_path, "retire", {"id": rid}, **kw)["recipe"]["status"] == "retired"
    assert "error" in self_view.recipe_action(tmp_path, "confirm", {"id": rid}, **kw)
    assert "error" in self_view.recipe_action(tmp_path, "retire", {"id": skill}, **kw)   # not a recipe
    assert "error" in self_view.recipe_action(tmp_path, "delete", {"id": rid}, **kw)
    assert dashboard.self_recipe_confirm and dashboard.self_recipe_retire
