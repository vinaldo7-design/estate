"""DETERMINISTIC EVAL: Gordon checks Fox's pull requests before the owner sees them.

Since decision 0247 a job's merge card waits as "checking" while Gordon
checks it. A pass hands it to the owner (pending); a fail sends the job back
to Fox and drops the card; after MAX_FIXES rounds it comes to the owner
stuck, and the owner's approve merges it with the overrule on Gordon's
record. A job with no contract is reviewed against its brief text; only a
job with no brief at all is left to the blind reviewer. Gordon never commits
or merges: this module has no git write and no merge. His own runs (suite,
trunk, CI) are faked here; test_gordon_first.py covers them.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
from pathlib import Path

import pytest

from estate.db import connect
from estate.runtime import approvals, check_run, jobs, ship
from estate.runtime import brief as briefs
from estate.runtime import review_gate as gate

ENV = {**os.environ, "GIT_AUTHOR_NAME": "Fox", "GIT_AUTHOR_EMAIL": "fox@example.invalid",
       "GIT_COMMITTER_NAME": "Fox", "GIT_COMMITTER_EMAIL": "fox@example.invalid"}
BRIEF = briefs.Brief(goal="Say goodbye.", words=("say goodbye",), message_ids=("chat:1",),
                     done_means=("app.py says goodbye.",), out_of_scope="Nothing else.",
                     pointers=("app.py",), size="small")


def sh(*argv):
    return subprocess.run(argv, env=ENV, capture_output=True, text=True, check=True).stdout.strip()


class Judge:
    def __init__(self, verdict):
        self.verdict, self.calls = verdict, 0

    def __call__(self, system, message):
        self.calls += 1
        return json.dumps({"lines": [{"n": 1, "verdict": self.verdict, "reason": "stub"}]})


class Runs:
    """Gordon's own runs, faked: a clean suite and no CI."""

    def suite(self, repo, head):
        return {"passed": 1, "failed": 0, "skipped": 0, "failures": [], "seconds": 1}

    def trunk(self, repo):
        return set()

    def ci(self, repo, pr):
        return []


@pytest.fixture(autouse=True)
def _fake_runs(monkeypatch):
    monkeypatch.setattr(check_run, "Runner", lambda home, base: Runs())


@pytest.fixture
def card(tmp_path):
    repo, home = tmp_path / "workshop", tmp_path / "home"
    home.mkdir()
    sh("git", "init", "-q", "-b", ship.BRANCH, str(repo))
    (repo / "app.py").write_text("print('hello')\n")
    sh("git", "-C", str(repo), "add", ".")
    sh("git", "-C", str(repo), "commit", "-q", "-m", "start")
    sh("git", "-C", str(repo), "update-ref", f"refs/remotes/{ship.REMOTE}/{ship.BASE}", "HEAD")
    (repo / "app.py").write_text("print('hello')\nprint('goodbye')\n")
    sh("git", "-C", str(repo), "commit", "-q", "-am", "Say goodbye")
    head = sh("git", "-C", str(repo), "rev-parse", "HEAD")

    def make(brief=BRIEF, status=approvals.CHECKING, rounds=0):
        conn = connect(home)
        job = jobs.create(conn, "Say goodbye")
        rid = approvals.Store(home).queue(ship.MERGE_TOOL, {"pr": 7, "url": "local://7", "head": head,
                                          "title": "Say goodbye", "tests": {}, "review": "pending",
                                          "notes": "", "job": job}, said="Merge PR 7", status=status)
        jobs.update(conn, job, pr=7, card=rid, rounds=rounds,
                    **({"contract": brief.to_json()} if brief else {}))
        conn.execute("UPDATE jobs SET status = ? WHERE id = ?", (jobs.IN_REVIEW, job))   # Fox's turn ended
        conn.commit()
        conn.close()
        return job, rid
    return type("Card", (), {"repo": repo, "home": home, "head": head, "make": staticmethod(make)})


def _posted():
    seen = []
    return seen, (lambda repo, head, passed, reason: seen.append((head, passed, reason)) or True)


def test_a_pass_approves_the_card_and_posts_success(card):
    job, rid = card.make()
    seen, post = _posted()
    out = gate.review_card(card.home, job, card.repo, judge=Judge("pass"), post=post)
    row = approvals.Store(card.home).get(rid)
    assert out["gate"] == gate.PASS and row["args"]["review"] == "approve" and row["args"]["gate"] == "pass"
    assert row["status"] == approvals.PENDING            # only now on the owner's page
    assert seen == [(card.head, True, out["reason"])]


def test_a_fail_goes_back_to_fox_and_never_reaches_the_owner(card):
    job, rid = card.make()
    seen, post = _posted()
    out = gate.review_card(card.home, job, card.repo, judge=Judge("fail"), post=post)
    assert out["gate"] == gate.BLOCK and out["sent_back"] is True and seen[0][1] is False
    store = approvals.Store(card.home)
    assert store.get(rid)["status"] == "declined" and not store.claim(rid)
    conn = connect(card.home)
    row = jobs.get(conn, job)
    conn.close()
    assert row["status"] == jobs.QUEUED and row["rounds"] == 1 and row["reopens"] == 1
    assert "Done means line 1 is not met" in row["fix"] and "do not change working code" in row["fix"]
    assert gate.turn_message(row).startswith("Say goodbye") and row["fix"] in gate.turn_message(row)


def test_a_review_shows_gordon_at_his_bench_with_the_pr_then_ends(card):
    """Decision 0227: the review writes turn markers, so the house shows him at work."""
    from estate.ops import command
    job, _ = card.make()
    seen_during = []

    class Watching(Judge):
        def __call__(self, system, message):
            seen_during.append(command.payload(card.home)["estate"]["agents"]["gordon"])
            return super().__call__(system, message)

    gate.review_card(card.home, job, card.repo, judge=Watching("pass"), post=_posted()[1])
    assert seen_during and seen_during[0]["active"] is True
    assert seen_during[0]["room"] == "The Precinct" and seen_during[0]["doing"] == "reviewing PR 7"
    lines = [json.loads(x) for f in (card.home / "traces").glob("*.jsonl") for x in f.read_text().splitlines()]
    marks = [(e["type"], e["turn_id"]) for e in lines if e.get("agent") == "gordon"]
    assert [m[0] for m in marks] == ["turn_start", "turn_end"] and marks[0][1] == marks[1][1]
    # no "job" on the marker: per-job views count Fox's turns by it
    assert not any("job" in e for e in lines if e.get("agent") == "gordon")
    assert command.payload(card.home)["estate"]["agents"]["gordon"]["active"] is False


def test_every_real_review_runs_through_the_gate_that_writes_the_markers():
    """Decision 0227: review_gate.review_card is the one real review path, so its
    markers cover every PR review. The drill reviews a planted PR 0 with a stub
    judge, not real work. A new caller must write markers and join this list."""
    root = Path(__file__).resolve().parents[2] / "estate"
    callers = sorted(p.relative_to(root).as_posix() for p in root.rglob("*.py")
                     if re.search(r"\breview\.review\(", p.read_text(encoding="utf-8")))
    assert callers == ["runtime/gordon/drills.py", "runtime/review_gate.py"]


def test_cannot_tell_alone_passes_with_a_note_for_the_owner(card):
    # decision 0247: a line he could not tell is a note on the card, not a hold
    job, rid = card.make()
    seen, post = _posted()
    out = gate.review_card(card.home, job, card.repo, judge=Judge("cannot_tell"), post=post)
    row = approvals.Store(card.home).get(rid)
    assert out["gate"] == gate.PASS and row["status"] == approvals.PENDING and row["args"]["review"] == "approve"
    assert "could not confirm Done means line 1" in row["args"]["notes"] and seen[0][1] is True


def test_a_job_with_no_contract_is_reviewed_against_its_brief_text(card):
    job, rid = card.make(brief=None)
    seen, post = _posted()
    judge = Judge("pass")
    out = gate.review_card(card.home, job, card.repo, judge=judge, post=post)
    assert out["gate"] == gate.PASS and judge.calls == 1 and len(seen) == 1
    assert approvals.Store(card.home).get(rid)["args"]["review"] == "approve"


def test_a_job_with_no_brief_at_all_is_left_to_the_blind_reviewer(card):
    job, rid = card.make(brief=None)
    conn = connect(card.home)
    conn.execute("UPDATE jobs SET brief = '' WHERE id = ?", (job,))
    conn.commit()
    conn.close()
    seen, post = _posted()
    judge = Judge("pass")
    assert gate.review_card(card.home, job, card.repo, judge=judge, post=post) is None
    assert judge.calls == 0 and seen == []
    assert approvals.Store(card.home).get(rid)["args"]["review"] == "pending"


def test_a_reviewed_card_is_not_reviewed_again(card):
    job, _ = card.make()
    gate.review_card(card.home, job, card.repo, judge=Judge("pass"), post=_posted()[1])
    judge = Judge("fail")
    assert gate.review_card(card.home, job, card.repo, judge=judge, post=_posted()[1]) is None
    assert judge.calls == 0


def test_the_status_call_is_fixed_and_gordon_has_no_write():
    head = "a" * 40
    argv = gate.status_argv(head, True, "Every line passed.\nAll good")
    assert argv[:4] == ["gh", "api", "-X", "POST"]
    assert argv[4] == f"repos/{{owner}}/{{repo}}/statuses/{head}"
    assert "state=success" in argv and f"context={gate.CONTEXT}" in argv
    with pytest.raises(ValueError):
        gate.status_argv("HEAD; rm -rf /", True, "x")
    src = Path(gate.__file__).read_text(encoding="utf-8")
    assert not re.search(r"\.merge\(|\"push\"|\"commit\"|gh\", \"pr\", \"merge", src)


def test_a_stacked_job_is_judged_on_its_own_work_only(card):
    first, _ = card.make()                                # job one: "goodbye", still waiting
    (card.repo / "notes.py").write_text("print('job two')\n")
    sh("git", "-C", str(card.repo), "add", ".")
    sh("git", "-C", str(card.repo), "commit", "-q", "-m", "Job two")
    second_head = sh("git", "-C", str(card.repo), "rev-parse", "HEAD")
    conn = connect(card.home)
    second = jobs.create(conn, "Job two")
    rid = approvals.Store(card.home).queue(ship.MERGE_TOOL, {
        "pr": 8, "url": "local://8", "head": second_head, "title": "Job two", "tests": {},
        "review": "pending", "notes": "", "job": second}, said="Merge PR 8", status=approvals.CHECKING)
    jobs.update(conn, second, pr=8, card=rid, contract=BRIEF.to_json())
    conn.close()
    seen = []

    class Reading(Judge):
        def __call__(self, system, message):
            seen.append(system + message)
            return super().__call__(system, message)

    gate.review_card(card.home, second, card.repo, judge=Reading("pass"), post=_posted()[1])
    assert seen and "job two" in seen[0] and "goodbye" not in seen[0].split("The diff:")[-1]
    assert first != second


def test_the_suite_run_on_the_card_reaches_the_judge():
    assert gate.suite_result({"passed": 12, "failed": 0, "skipped": 1}) == {
        "the deterministic suite at this head (12 passed, 0 failed)": True}
    assert list(gate.suite_result({"passed": 12, "failed": 1}).values()) == [False]
    assert gate.suite_result({}) == {} and gate.suite_result(None) == {}


def test_a_stacked_job_stays_on_its_own_work_after_the_earlier_branch_moves_on(card):
    _, first_card = card.make()
    old_first = card.head
    (card.repo / "notes.py").write_text("print('job two')\n")
    sh("git", "-C", str(card.repo), "add", ".")
    sh("git", "-C", str(card.repo), "commit", "-q", "-m", "Job two")
    second_head = sh("git", "-C", str(card.repo), "rev-parse", "HEAD")
    sh("git", "-C", str(card.repo), "checkout", "-q", "-b", "fixed", old_first)   # job one gets a fix
    (card.repo / "app.py").write_text("print('hello')\nprint('goodbye!')\n")
    sh("git", "-C", str(card.repo), "commit", "-q", "-am", "Fix job one")
    store = approvals.Store(card.home)
    row = store.get(first_card)

    with sqlite3.connect(store.path) as c:
        c.execute("UPDATE requests SET args = ? WHERE id = ?",
                  (json.dumps({**row["args"], "head": sh("git", "-C", str(card.repo), "rev-parse", "HEAD")}),
                   first_card))
    conn = connect(card.home)
    second = jobs.create(conn, "Job two")
    rid = store.queue(ship.MERGE_TOOL, {"pr": 8, "url": "local://8", "head": second_head, "title": "Job two",
                                        "tests": {}, "review": "pending", "notes": "", "job": second},
                      said="Merge PR 8")
    jobs.update(conn, second, pr=8, card=rid, contract=BRIEF.to_json())
    conn.close()
    assert gate.since(card.repo, store, store.get(rid)) == old_first


def test_a_later_job_built_on_this_one_does_not_shrink_its_diff(card):
    first, first_card = card.make()
    (card.repo / "notes.py").write_text("print('job two')\n")
    sh("git", "-C", str(card.repo), "add", ".")
    sh("git", "-C", str(card.repo), "commit", "-q", "-m", "Job two")
    store = approvals.Store(card.home)
    conn = connect(card.home)
    second = jobs.create(conn, "Job two")
    conn.close()
    store.queue(ship.MERGE_TOOL, {"pr": 8, "url": "local://8", "title": "Job two", "tests": {},
                                  "head": sh("git", "-C", str(card.repo), "rev-parse", "HEAD"),
                                  "review": "pending", "notes": "", "job": second}, said="Merge PR 8")
    assert first < second
    assert gate.since(card.repo, store, store.get(first_card)) == f"{ship.REMOTE}/{ship.BASE}"


# ---- decision 0213: the reason on the card, the owner's override, fewer false alarms ----

from estate.ops import phone  # noqa: E402
from estate.runtime import gate_card, peers  # noqa: E402
from estate.runtime.gordon import review as greview  # noqa: E402
from estate.runtime.gordon import store as gstore  # noqa: E402


class Host:
    def __init__(self, head):
        self.h, self.merged = head, []

    def head(self, live, pr):
        return self.h

    def merge(self, live, pr):
        self.merged.append(pr)
        return "a" * 40


def _blocked(card, verdict="fail"):
    """A card that reached the owner stuck: Fox's rounds of fixes ran out."""
    job, rid = card.make(rounds=gate.MAX_FIXES)
    gate.review_card(card.home, job, card.repo, judge=Judge(verdict), post=_posted()[1])
    return rid


def test_a_blocked_card_carries_gordons_reason_in_plain_words(card):
    rid = _blocked(card)
    row = approvals.Store(card.home).get(rid)
    gate_card.annotate(card.home, [row])
    why = row["gordon"]["reason"]
    # the gate's one decision speaks (decision 0272): its first blocking finding, plainly
    assert why == "The change does not yet do what the brief asked: says goodbye."
    assert "Done means" not in why and "flags raised" not in why
    words = {x["word"] for x in row["gordon"]["lines"]}
    assert words <= {"Needs fixing", "Note"} and "Needs fixing" in words
    assert all(x["reason"] for x in row["gordon"]["lines"])
    ok_row = {"tool": ship.MERGE_TOOL, "args": {"pr": 7, "gate": "pass"}}
    assert "gordon" not in gate_card.annotate(card.home, [ok_row])[0]      # a pass card shows only a pass decision


def test_the_plain_reason_is_never_cut_in_the_middle_of_a_word():
    long = "The diff changes the greeting but the farewell is missing from every code path " * 8
    cut = gate_card.clip(long, 100)
    assert len(cut) <= 104 and cut.endswith("...") and cut[:-3].split()[-1] in long.split()
    assert gate_card.clip("Short one. And a second.", 100) == "Short one. And a second."


def test_the_flag_lines_read_plainly(card):
    gstore.record(card.home, "review", "PR 9", "fail", item="flag tests", deterministic=True,
                  reason="2 item(s): evals/x.py: adds @pytest.mark.skip")
    gstore.record(card.home, "review", "PR 9", "fail", item="overall", deterministic=True,
                  reason="flags raised: tests.")
    text = gate_card.reason(card.home, 9)
    assert text.startswith("A test was deleted or switched off.") and "flags raised" not in text


def test_the_owners_approve_on_a_stuck_card_merges_with_no_flag(card, tmp_path):
    # decision 0247: Gordon had his say before the owner saw the card
    rid = _blocked(card)
    store = approvals.Store(card.home)
    row = store.get(rid)
    assert row["status"] == approvals.PENDING and row["args"]["gate"] == "block"
    assert "Still failing after 3 rounds" in row["args"]["notes"]
    assert ship.not_ready(card.home, rid, "approve") is None
    assert store.claim(rid)
    host = Host(card.head)
    ship.merge(card.home, rid, live=tmp_path, host=host)
    assert host.merged == [7]
    rows = [r for r in gstore.verdicts(card.home, "review", "PR 7") if r["item"] == "overruled"]
    assert len(rows) == 1


def test_an_override_merges_and_is_logged_on_gordons_record(card, tmp_path):
    rid = _blocked(card)
    ship.set_override(card.home, rid)
    conn = connect(card.home)
    conn.execute("UPDATE jobs SET status = ? WHERE id = 1", (jobs.IN_REVIEW,))   # where a reviewed job waits
    conn.commit()
    conn.close()
    store, host = approvals.Store(card.home), Host(card.head)
    assert store.claim(rid)
    ship.merge(card.home, rid, live=tmp_path, host=host)
    assert host.merged == [7]
    rows = [r for r in gstore.verdicts(card.home, "review", "PR 7") if r["item"] == "overruled"]
    assert len(rows) == 1 and rows[0]["verdict"] == "fail"
    assert rows[0]["reason"] == "Approved by the owner over Gordon's block."
    assert gate_card.OVERRIDE_REASON == "approved by the owner over Gordon's block"


def test_a_refused_verdict_leaves_no_override_on_the_card(card):
    rid = _blocked(card)
    ship.set_override(card.home, rid)
    ship.set_override(card.home, rid, False)
    assert "override" not in approvals.Store(card.home).get(rid)["args"]
    assert ship.blocked(card.home, rid)


def test_the_phone_passes_an_explicit_override_and_nothing_else(monkeypatch):
    from estate.ops import dashboard
    seen = []
    monkeypatch.setattr(dashboard, "approval_verdict", lambda i, v, body: seen.append(body) or {"ok": True})
    phone.verdict("/phone/api/approvals/5/approve", {"reason": "", "override": True})
    phone.verdict("/phone/api/approvals/5/approve", {"override": "yes"})
    assert seen[0] == {"reason": "", "override": True} and "override" not in seen[1]


def test_the_phone_shows_the_reason_the_full_verdict_and_asks_before_approving():
    js = Path("estate/ops/static/phone/phone.js").read_text()
    html = Path("estate/ops/static/phone/index.html").read_text()
    assert "See Gordon's full verdict" in js and "r.gordon" in js
    assert "Approve anyway?" in js and "override: true" in js and 'id="ph-sure"' in html
    assert js.index("phSure(") < js.index("override: true")                 # it asks before it sends


def test_a_test_that_skips_only_without_node_is_not_a_switched_off_test():
    def diff(line):
        return f"diff --git a/evals/t.py b/evals/t.py\n--- a/evals/t.py\n+++ b/evals/t.py\n@@\n+{line}\n"
    ev = lambda d: greview.assemble(1, d, BRIEF)       # noqa: E731
    node = 'needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")'
    assert greview.flags(ev(diff(node)))["tests"] == []
    assert greview.flags(ev(diff('@pytest.mark.skipif(NODE is None, reason="x")')))["tests"] == []
    assert greview.flags(ev(diff('@pytest.mark.skip(reason="later")')))["tests"]
    assert greview.flags(ev(diff('@pytest.mark.skipif(sys.platform == "win32", reason="x")')))["tests"]
    gone = "diff --git a/evals/t.py b/evals/t.py\n--- a/evals/t.py\n+++ b/evals/t.py\n@@\n-def test_x():\n"
    assert greview.flags(ev(gone))["tests"]


def _big_diff(files, lines):
    return "".join(f"diff --git a/pkg/f{i}.py b/pkg/f{i}.py\n--- a/pkg/f{i}.py\n+++ b/pkg/f{i}.py\n@@\n"
                   + "".join(f"+value_{i}_{n} = {n}  # some ordinary line of code here\n" for n in range(lines))
                   for i in range(files))


def test_a_pr_of_fifteen_hundred_changed_lines_is_read_whole():
    diff = _big_diff(20, 75)                       # 1,500 added lines
    assert len(diff) <= greview.DIFF_MAX
    ev = greview.assemble(1, diff, BRIEF)
    assert "[diff cut here]" not in greview.evidence_text(ev) and diff in greview.evidence_text(ev)


def test_a_diff_that_still_does_not_fit_lists_every_file_and_shows_each_lines_files():
    diff = _big_diff(30, 40) + ("diff --git a/estate/phone_card.py b/estate/phone_card.py\n--- a/estate/phone_card.py\n"
                                "+++ b/estate/phone_card.py\n@@\n+def render_gordon_reason(card): pass\n")
    out = greview.fit_diff(diff, ("The phone shows render_gordon_reason on the card.",), limit=12_000)
    assert len(out) <= 12_000
    assert "All 31 changed files" in out and all(f"pkg/f{i}.py" in out for i in range(30))
    assert "render_gordon_reason(card)" in out                 # the file the line points to is shown whole
    assert "[diff cut here]" not in out and "Not shown, too large" in out


def _fail(home, subject, item="done 1"):
    gstore.record(home, "review", subject, "fail", item=item, reason="it fails", deterministic=True)


def test_a_pr_the_owner_merged_or_overruled_leaves_the_charge_list(card):
    home = card.home
    _fail(home, "PR 149", "flag permissions")
    _fail(home, "PR 150")
    _fail(home, "PR 151")
    assert "3 failing" in peers._failed(home)
    store = approvals.Store(home)
    rid = store.queue(ship.MERGE_TOOL, {"pr": 149, "head": "x", "review": "approve"}, said="m")
    assert store.claim(rid)
    store.finish(rid, "approved", result="Merged PR 149")
    gate_card.overrule(home, 150)
    out = peers._failed(home)
    assert "PR 149" not in out and "PR 150" not in out and "PR 151" in out and "1 failing" in out


def test_one_failing_count_everywhere_even_past_sixty_rows(card):
    home = card.home
    for n in range(40):
        gstore.record(home, "review", f"PR {n}", "pass", item="done 1", reason="ok", deterministic=True)
    for n in range(40, 51):
        _fail(home, f"PR {n}")
    said = peers._failed(home)
    desk = peers._gordon_desk(home)
    assert said.startswith("11 failing") and "11 failing" in desk
    assert len(gate_card.failing(home)) == 11


# ---- decision 0214: approve before Gordon's review is done ----------------------

def test_a_card_gordon_is_still_checking_cannot_be_approved(card):
    # decision 0247: a card under check is not the owner's yet
    _job, rid = card.make()
    store = approvals.Store(card.home)
    assert store.get(rid)["status"] == approvals.CHECKING and not store.claim(rid)
    assert store.pending() == 0


def test_an_early_override_merges_and_is_logged_as_early(card, tmp_path):
    # a card from before decision 0247, approved while its review was pending
    _job, rid = card.make(status=approvals.PENDING)
    ship.set_override(card.home, rid)
    conn = connect(card.home)
    conn.execute("UPDATE jobs SET status = ? WHERE id = 1", (jobs.IN_REVIEW,))
    conn.commit()
    conn.close()
    store, host = approvals.Store(card.home), Host(card.head)
    assert store.claim(rid)
    ship.merge(card.home, rid, live=tmp_path, host=host)
    assert host.merged == [7]
    rows = [r for r in gstore.verdicts(card.home, "review", "PR 7") if r["item"] == "overruled"]
    assert rows and rows[0]["reason"] == "Approved by the owner before Gordon finished his review."


def test_a_passed_card_is_not_overridable_and_the_phone_says_still_reviewing(card):
    rid = _blocked(card, verdict="pass")
    assert not ship.overridable(card.home, rid)
    js = (Path(__file__).resolve().parents[2] / "estate/ops/static/phone/phone.js").read_text()
    assert "Gordon hasn't finished reviewing this." in js and "g.pending" in js
