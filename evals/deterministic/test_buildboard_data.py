"""The Builds page's data (decision 0090): estate/ops/buildboard.payload.

Every panel is proved on made-up fixture homes: the board's groups, the
week's figures, the builders, the picked job and each of its panels, the
suite, and that an empty home answers with every panel null and is left as
it was found.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from estate.db import connect
from estate.ops import buildboard, command
from estate.runtime import approvals, brief, jobs, ship, yard

PANELS = {"now", "board", "week", "builders", "job", "suite"}
JOB_KEYS = {"id", "title", "status", "word", "note", "at"}
DETAIL_KEYS = {"id", "title", "status", "word", "asked_at", "confirmed_at", "must", "must_not",
               "done_when", "reason", "pr", "steps", "log", "files", "slices", "checks", "recipe",
               "change", "cost", "card", "gordon"}
# A fixed local noon, so the day and the week do not move under the test.
NOW = datetime(2026, 12, 11, 12, 0).astimezone()
ASK = "A made-up secret ask about the widget."

# How a fixture job reaches each status: (the status it is created in, its moves).
ROUTES = {
    jobs.DRAFTED: (jobs.DRAFTED, ()),
    jobs.CONFIRMED: (jobs.DRAFTED, (jobs.CONFIRMED,)),
    jobs.QUEUED: (jobs.QUEUED, ()),
    jobs.BUILDING: (jobs.QUEUED, (jobs.BUILDING,)),
    jobs.NEEDS_YOU: (jobs.QUEUED, (jobs.BUILDING, jobs.NEEDS_YOU)),
    jobs.INTERRUPTED: (jobs.QUEUED, (jobs.BUILDING, jobs.INTERRUPTED)),
    jobs.IN_REVIEW: (jobs.QUEUED, (jobs.BUILDING, jobs.IN_REVIEW)),
    jobs.AWAITING_MR: (jobs.QUEUED, (jobs.BUILDING, jobs.IN_REVIEW, jobs.AWAITING_MR)),
    jobs.MERGING: (jobs.QUEUED, (jobs.BUILDING, jobs.IN_REVIEW, jobs.AWAITING_MR, jobs.MERGING)),
    jobs.RESTARTING: (jobs.QUEUED, (jobs.BUILDING, jobs.IN_REVIEW, jobs.AWAITING_MR, jobs.MERGING,
                                    jobs.RESTARTING)),
    jobs.LIVE: (jobs.QUEUED, (jobs.BUILDING, jobs.IN_REVIEW, jobs.AWAITING_MR, jobs.MERGING,
                              jobs.RESTARTING, jobs.LIVE)),
    jobs.FAILED: (jobs.QUEUED, (jobs.BUILDING, jobs.FAILED)),
    jobs.CANCELLED: (jobs.QUEUED, (jobs.CANCELLED,)),
}


def _at(days: float = 0, hours: float = 0, minutes: float = 0) -> str:
    """A local ISO time that long before NOW."""
    return (NOW - timedelta(days=days, hours=hours, minutes=minutes)).isoformat(timespec="seconds")


def _make(conn, status: str, *, contract: str = "", ended: str | None = None, **fields) -> int:
    """A made-up job walked to `status`, with its times set to the fixture's.
    The contract is set after the walk, so its checks never hold a move."""
    start, moves = ROUTES[status]
    job_id = jobs.create(conn, f"Made-up job about widget {status}", status=start,
                         model=jobs.OPUS)
    for to in moves:
        jobs.move(conn, job_id, to)
    closed = _at(minutes=30) if status in jobs.CLOSED else None
    stamps = {"created_at": _at(hours=2), "updated_at": _at(hours=1),
              "ended_at": ended or closed, "contract": contract,
              # create() names a job from its contract; this one gets its contract late
              **({"title": jobs.make_title("", contract)} if contract else {}), **fields}
    sets = ", ".join(f"{k} = ?" for k in stamps)
    conn.execute(f"UPDATE jobs SET {sets} WHERE id = ?", (*stamps.values(), job_id))
    conn.commit()
    return job_id


def _contract() -> str:
    return brief.Brief(goal="Make the made-up widget blue.", words=("made-up words",),
                       message_ids=("turn:t_made_up",),
                       done_means=("The widget is blue.", "The widget test passes."),
                       out_of_scope="The made-up gadget.", pointers=(), size="small",
                       confirmed_by="owner", confirmed_at=_at(hours=3)).to_json()


def _trace(home: Path, job_id: int, turn_id: str = "t_job", start: datetime | None = None,
           extra_tools: int = 0) -> None:
    """A made-up Fox turn on the job: a plan step (1 min in the Drafting room),
    a model call, an edit and a speech (3.2 min in the Workshop), a failed
    check (0.1 min in the Inspection bay)."""
    begun = start or (NOW - timedelta(hours=1))

    def line(kind: str, seconds: float, /, **more) -> dict:
        ts = (begun + timedelta(seconds=seconds)).isoformat(timespec="milliseconds")
        return {"type": kind, "turn_id": turn_id, "agent": "fox", "ts": ts, **more}

    lines = [line("turn_start", 0, user_message=ASK, job=job_id),
             line("tool", 60, tool="build_slices", args={}, ok=True, duration_ms=60000),
             line("llm", 120, kind="loop", model="made-up-model", usage={"in": 100, "out": 50}),
             line("tool", 180, tool="Edit", args={"file_path": "estate/made_up.py"}, ok=True,
                  duration_ms=120000),
             line("tool", 200, tool="bind_check", args={}, ok=False, duration_ms=6000)]
    lines += [line("tool", 201 + n, tool="Read", args={"file_path": "estate/made_up.py"}, ok=True,
                   duration_ms=10) for n in range(extra_tools)]
    lines.append(line("turn_end", 210 + extra_tools, reply="A made-up reply."))
    path = home / "traces" / f"{turn_id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in lines), encoding="utf-8")


def _card(home: Path, job_id: int, review: str = "approve") -> int:
    card = {"pr": 41, "url": "https://example.invalid/pr/41", "head": "abc", "title": "Made-up PR",
            "tests": {"passed": 10, "failed": 0, "skipped": 1}, "review": review, "notes": "",
            "job": job_id}
    return approvals.Store(home).queue(ship.MERGE_TOOL, card, said="Merge PR 41: Made-up PR")


def _groups(out: dict) -> dict[str, list[int]]:
    return {g["key"]: [j["id"] for j in g["jobs"]] for g in out["board"]["groups"]}


# ---------------------------------------------------------------------------
# An empty home
# ---------------------------------------------------------------------------

def test_an_empty_home_answers_with_every_panel_null_and_writes_nothing(tmp_path):
    out = buildboard.payload(tmp_path, now=NOW)
    assert set(out) == PANELS
    assert out["now"] == NOW.isoformat(timespec="seconds")
    assert all(out[k] is None for k in PANELS - {"now"})
    assert list(tmp_path.iterdir()) == []
    assert buildboard.payload(tmp_path, job_id=3, now=NOW)["job"] is None
    assert list(tmp_path.iterdir()) == []


def test_a_state_db_with_no_jobs_table_gives_no_board_and_is_not_changed(tmp_path):
    db = tmp_path / "state.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE made_up (x)")
    conn.close()
    before = sorted(p.name for p in tmp_path.iterdir())
    out = buildboard.payload(tmp_path, now=NOW)
    assert all(out[k] is None for k in PANELS - {"now"})
    assert sorted(p.name for p in tmp_path.iterdir()) == before


# ---------------------------------------------------------------------------
# The board
# ---------------------------------------------------------------------------

@pytest.fixture
def board_home(tmp_path):
    conn = connect(tmp_path)
    made = {s: _make(conn, s) for s in (jobs.DRAFTED, jobs.NEEDS_YOU, jobs.INTERRUPTED,
                                        jobs.AWAITING_MR, jobs.BUILDING, jobs.IN_REVIEW,
                                        jobs.MERGING, jobs.RESTARTING, jobs.CONFIRMED, jobs.QUEUED,
                                        jobs.LIVE)}
    made["live_old"] = _make(conn, jobs.LIVE, ended=_at(days=3), created_at=_at(days=3, hours=1))
    made["rolled"] = _make(conn, jobs.FAILED, ended=_at(days=2),
                           reason="Smoke check failed: rolled back to the made-up commit.")
    made["rolled_old"] = _make(conn, jobs.FAILED, ended=_at(days=10), created_at=_at(days=10),
                               reason="rolled back")
    made["failed"] = _make(conn, jobs.FAILED, reason="A made-up error.")
    made["cancelled"] = _make(conn, jobs.CANCELLED, reason="Made-up cancel.")
    made["cancelled_old"] = _make(conn, jobs.CANCELLED, ended=_at(days=1),
                                  created_at=_at(days=1, hours=1))
    conn.close()
    return tmp_path, made


def test_each_group_holds_its_statuses_newest_first(board_home):
    home, made = board_home
    out = buildboard.payload(home, now=NOW)
    groups = _groups(out)
    assert list(groups) == ["needs_you", "building", "queued", "shipped", "rolled_back", "stopped"]
    assert [g["label"] for g in out["board"]["groups"]] == [
        "Needs you", "Building", "Queued", "Shipped today", "Rolled back", "Stopped"]
    assert groups["needs_you"] == sorted([made[s] for s in (jobs.DRAFTED, jobs.NEEDS_YOU,
                                          jobs.INTERRUPTED, jobs.AWAITING_MR)], reverse=True)
    assert groups["building"] == sorted([made[s] for s in (jobs.BUILDING, jobs.IN_REVIEW,
                                         jobs.MERGING, jobs.RESTARTING)], reverse=True)
    assert groups["queued"] == sorted([made[jobs.CONFIRMED], made[jobs.QUEUED]], reverse=True)
    assert groups["shipped"] == [made[jobs.LIVE]]
    assert groups["rolled_back"] == [made["rolled"]]
    assert groups["stopped"] == [made["cancelled"], made["failed"]]
    # created or ended today: every job but the three from earlier days
    assert out["board"]["today"] == len(made) - 3


def test_a_board_job_has_its_note_and_time(board_home):
    home, made = board_home
    found = {j["id"]: j for g in buildboard.payload(home, now=NOW)["board"]["groups"] for j in g["jobs"]}
    assert all(set(j) == JOB_KEYS for j in found.values())
    building = found[made[jobs.BUILDING]]
    assert building["note"] == "Building" and building["word"] == "Building"
    assert building["at"] == command._local(_at(hours=1)).isoformat(timespec="seconds")
    assert found[made["failed"]]["note"] == "A made-up error."
    assert found[made["rolled"]]["note"].startswith("Smoke check failed")
    assert found[made[jobs.LIVE]]["at"] == command._local(_at(minutes=30)).isoformat(timespec="seconds")
    assert building["title"] == "Made-up job about widget building"


def test_empty_groups_are_left_out(tmp_path):
    conn = connect(tmp_path)
    _make(conn, jobs.QUEUED)
    conn.close()
    assert [g["key"] for g in buildboard.payload(tmp_path, now=NOW)["board"]["groups"]] == ["queued"]


def test_the_builders_are_fox_on_the_job_building(board_home):
    home, made = board_home
    builders = buildboard.payload(home, now=NOW)["builders"]
    assert builders == {"limit": yard.JOBS, "workers": yard.workers_for(1), "rows": [{
        "who": "Fox", "job": made[jobs.BUILDING], "title": "Made-up job about widget building",
        "model": jobs.OPUS}]}


# ---------------------------------------------------------------------------
# The week
# ---------------------------------------------------------------------------

def test_the_week_counts_the_last_seven_days(tmp_path):
    conn = connect(tmp_path)
    _make(conn, jobs.LIVE, created_at=_at(hours=2), ended=_at(hours=1), attempts=1)
    _make(conn, jobs.LIVE, created_at=_at(days=3, minutes=30), ended=_at(days=3), reopens=1)
    _make(conn, jobs.LIVE, created_at=_at(days=8, hours=1), ended=_at(days=8))
    _make(conn, jobs.FAILED, ended=_at(days=2), reason="Rolled back after the smoke check.")
    conn.close()
    week = buildboard.payload(tmp_path, now=NOW)["week"]
    assert week["shipped"] == 2 and week["rolled_back"] == 1
    assert week["first_time_pct"] == 50
    assert week["typical_min"] == 45
    days = week["days"]
    assert [d["date"] for d in days] == [(NOW.date() - timedelta(days=n)).isoformat()
                                         for n in range(6, -1, -1)]
    assert days[-1]["day"] == NOW.strftime("%a")
    assert [d["jobs"] for d in days] == [0, 0, 0, 1, 0, 0, 1]


def test_a_week_with_nothing_shipped_has_no_rates(tmp_path):
    conn = connect(tmp_path)
    _make(conn, jobs.QUEUED)
    conn.close()
    week = buildboard.payload(tmp_path, now=NOW)["week"]
    assert week["shipped"] == 0 and week["first_time_pct"] is None and week["typical_min"] is None


# ---------------------------------------------------------------------------
# The picked job
# ---------------------------------------------------------------------------

def test_the_job_shown_by_default_and_by_id(board_home):
    home, made = board_home
    out = buildboard.payload(home, now=NOW)
    newest_needs = max(made[s] for s in (jobs.DRAFTED, jobs.NEEDS_YOU, jobs.INTERRUPTED,
                                         jobs.AWAITING_MR))
    assert out["job"]["id"] == newest_needs
    assert set(out["job"]) == DETAIL_KEYS
    assert buildboard.payload(home, job_id=made[jobs.LIVE], now=NOW)["job"]["id"] == made[jobs.LIVE]
    assert buildboard.payload(home, job_id=str(made["failed"]), now=NOW)["job"]["id"] == made["failed"]
    unknown = buildboard.payload(home, job_id=9999, now=NOW)
    assert unknown["job"] is None and unknown["board"] is not None


def test_without_a_job_that_needs_you_the_one_building_then_the_newest(tmp_path):
    conn = connect(tmp_path)
    building = _make(conn, jobs.BUILDING)
    newest = _make(conn, jobs.LIVE)
    assert buildboard.payload(tmp_path, now=NOW)["job"]["id"] == building
    jobs.move(conn, building, jobs.CANCELLED)
    conn.close()
    assert buildboard.payload(tmp_path, now=NOW)["job"]["id"] == newest


def test_the_contract_and_the_checks(tmp_path):
    conn = connect(tmp_path)
    job_id = _make(conn, jobs.BUILDING, contract=_contract(), reason="")
    jobs.update(conn, job_id, checks=json.dumps([
        {"n": 1, "says": "x", "test": "evals/deterministic/test_made_up.py::test_a", "passed": True},
        {"n": 2, "says": "y", "test": "evals/deterministic/test_made_up.py::test_b", "passed": None}]))
    conn.close()
    job = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]
    assert job["must"] == ["Make the made-up widget blue."]
    assert job["must_not"] == ["The made-up gadget."]
    assert job["confirmed_at"] == _at(hours=3)
    assert job["done_when"] == [
        {"n": 1, "says": "The widget is blue.", "test": "evals/deterministic/test_made_up.py::test_a",
         "passed": True},
        {"n": 2, "says": "The widget test passes.",
         "test": "evals/deterministic/test_made_up.py::test_b", "passed": None}]
    assert job["checks"] == {"clear": 1, "total": 2, "review": None, "tests": None}
    assert job["title"] == "Make the made-up widget blue"  # the stored title drops the full stop
    assert job["reason"] is None


def test_a_job_with_no_brief_and_no_card_has_no_contract_or_checks(tmp_path):
    conn = connect(tmp_path)
    job_id = _make(conn, jobs.QUEUED)
    conn.close()
    job = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]
    assert job["must"] == [] and job["must_not"] == [] and job["done_when"] == []
    assert job["checks"] is None and job["card"] is None and job["confirmed_at"] is None


def test_the_merge_card_and_when_it_is_ready(tmp_path):
    conn = connect(tmp_path)
    job_id = _make(conn, jobs.AWAITING_MR, contract=_contract())
    other = _make(conn, jobs.BUILDING)
    conn.close()
    card_id = _card(tmp_path, job_id)
    checking = _card(tmp_path, other, review="pending")
    with sqlite3.connect(tmp_path / approvals.FILE) as db:     # decision 0247: Gordon still checking
        db.execute("UPDATE requests SET status = ? WHERE id = ?", (approvals.CHECKING, checking))
    db.close()
    job = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]
    assert job["card"] == {"id": card_id, "pr": 41, "review": "approve", "ready": True,
                           "stuck": False, "notes": None}
    assert job["checks"]["review"] == "approve"
    assert job["checks"]["tests"] == {"passed": 10, "failed": 0, "skipped": 1}
    waiting = buildboard.payload(tmp_path, job_id=other, now=NOW)["job"]
    assert waiting["card"] is None             # not the owner's until Gordon passes it
    # a decided card is no longer the card, but its review still counts in the checks
    with sqlite3.connect(tmp_path / approvals.FILE) as db:
        db.execute("UPDATE requests SET status = 'approved' WHERE id = ?", (card_id,))
    db.close()
    job = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]
    assert job["card"] is None and job["checks"]["review"] == "approve"


# ---------------------------------------------------------------------------
# Steps, log and cost, from the trace
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("status", "minutes", "states"), [
    (jobs.BUILDING, [1.0, 2.0, None, None], ["done", "running", "waiting", "waiting"]),
    (jobs.BUILDING, [None, 2.0, None, None], ["waiting", "running", "waiting", "waiting"]),
    (jobs.QUEUED, [None, None, None, None], ["waiting"] * 4),
    (jobs.IN_REVIEW, [1.0, 2.0, 0.5, None], ["done", "done", "running", "waiting"]),
    (jobs.AWAITING_MR, [1.0, 2.0, 0.5, None], ["done", "done", "done", "waiting"]),
    (jobs.MERGING, [1.0, 2.0, 0.5, None], ["done", "done", "done", "running"]),
    (jobs.LIVE, [None, None, None, None], ["done"] * 4),
    (jobs.FAILED, [1.0, 2.0, None, None], ["done", "stopped", "waiting", "waiting"]),
    (jobs.CANCELLED, [None, None, None, None], ["waiting"] * 4),
])
def test_the_step_states_by_status(status, minutes, states):
    assert buildboard._states(status, minutes) == states


def test_every_status_has_a_step_state():
    assert set(buildboard.STATES) | {jobs.FAILED, jobs.CANCELLED} == set(jobs.WORDS)


def test_steps_take_their_minutes_from_the_job_turns_in_the_trace(tmp_path):
    conn = connect(tmp_path)
    job_id = _make(conn, jobs.BUILDING)
    conn.close()
    _trace(tmp_path, job_id)
    _trace(tmp_path, job_id + 1, turn_id="t_other")   # another job's turn is not counted
    steps = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]["steps"]
    assert [(r["name"], r["room"]) for r in steps["rows"]] == [
        ("Plan", "Drafting room"), ("Build", "Workshop"), ("Test and review", "Inspection bay"),
        ("Merge", "Master switch")]
    assert [r["minutes"] for r in steps["rows"]] == [1.0, 3.2, 0.1, None]
    assert [r["state"] for r in steps["rows"]] == ["done", "running", "waiting", "waiting"]
    assert {r["model"] for r in steps["rows"]} == {jobs.OPUS}
    assert steps["minutes"] == 4.3


def test_a_job_with_no_trace_has_steps_without_time_and_no_log_or_cost(tmp_path):
    conn = connect(tmp_path)
    job_id = _make(conn, jobs.BUILDING)
    conn.close()
    job = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]
    assert job["steps"]["minutes"] is None
    assert [r["state"] for r in job["steps"]["rows"]] == ["waiting", "running", "waiting", "waiting"]
    assert job["log"] is None and job["cost"] is None


def test_the_log_is_the_last_rows_oldest_first_with_no_message_text(tmp_path):
    conn = connect(tmp_path)
    job_id = _make(conn, jobs.BUILDING)
    conn.close()
    _trace(tmp_path, job_id)
    log = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]["log"]
    assert log["live"] is True
    assert [r["label"] for r in log["rows"]] == [
        "Front door", "build_slices", "made-up-model", "Edit", "bind_check", "Speaking"]
    assert [r["ok"] for r in log["rows"]] == [None, True, None, True, False, None]
    assert all(set(r) == {"at", "label", "room", "ok"} for r in log["rows"])
    times = [r["at"] for r in log["rows"]]
    assert times == sorted(times)
    assert ASK not in json.dumps(log) and "made-up reply" not in json.dumps(log).lower()


def test_the_log_keeps_only_the_last_log_max_rows(tmp_path):
    conn = connect(tmp_path)
    job_id = _make(conn, jobs.LIVE)
    conn.close()
    _trace(tmp_path, job_id, extra_tools=buildboard.LOG_MAX)
    log = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]["log"]
    assert len(log["rows"]) == buildboard.LOG_MAX
    assert log["rows"][-1]["label"] == "Speaking" and log["live"] is False


def test_the_cost_is_fox_own_tokens_by_room_and_priced_from_the_ledger(tmp_path):
    conn = connect(tmp_path)
    job_id = _make(conn, jobs.BUILDING)
    conn.close()
    _trace(tmp_path, job_id)
    cost = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]["cost"]
    assert cost == {"tokens": 150, "api_usd": None, "partial": False,
                    "rooms": [{"room": "Workshop", "tokens": 150}], "stored": None}
    row = {"ts": _at(hours=1), "turn_id": "t_job", "agent": "fox", "provider": "anthropic",
           "model": jobs.OPUS, "in": 1000, "out": 100}
    other = {**row, "turn_id": "t_someone_else"}
    (tmp_path / "usage.jsonl").write_text(json.dumps(row) + "\n" + json.dumps(other) + "\n",
                                          encoding="utf-8")
    cost = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]["cost"]
    assert cost["api_usd"] == round(command._api_usd(row), 6)


# ---------------------------------------------------------------------------
# Slices, files, the change and the recipe
# ---------------------------------------------------------------------------

def test_slices_files_and_the_change(tmp_path):
    conn = connect(tmp_path)
    job_id = _make(conn, jobs.IN_REVIEW, report=json.dumps({"changed": "A made-up change."}))
    jobs.record_slice(conn, job_id, {"name": "slice-one", "files": ["a.py", "b.py"],
                                     "model": jobs.SONNET, "steps": 4, "minutes": 2.5,
                                     "step_ups": 0, "verdict": "merged"})
    jobs.record_slice(conn, job_id, {"name": "slice-two", "files": ["b.py", "c.py"],
                                     "model": jobs.OPUS, "steps": 7, "minutes": 6.0, "step_ups": 1,
                                     "verdict": "back_to_fox", "reason": "A made-up reason."})
    plain = _make(conn, jobs.QUEUED)
    conn.close()
    _trace(tmp_path, job_id)
    job = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]
    assert job["files"] == [{"path": p, "slice": s} for p, s in (
        ("a.py", "slice-one"), ("b.py", "slice-one"), ("b.py", "slice-two"), ("c.py", "slice-two"))]
    unrecorded = {"tokens": None, "started_at": None, "ended_at": None}
    assert job["slices"] == [
        {"name": "slice-one", "model": jobs.SONNET, "steps": 4, "minutes": 2.5, "step_ups": 0,
         "verdict": "merged", "reason": None, "files": 2, **unrecorded},
        {"name": "slice-two", "model": jobs.OPUS, "steps": 7, "minutes": 6.0, "step_ups": 1,
         "verdict": "back_to_fox", "reason": "A made-up reason.", "files": 2, **unrecorded}]
    assert job["change"] == {"files": 3, "slices": 2, "report": "A made-up change."}
    assert job["cost"]["partial"] is True
    bare = buildboard.payload(tmp_path, job_id=plain, now=NOW)["job"]
    assert bare["files"] is None and bare["slices"] is None and bare["change"] is None


def test_a_bad_report_makes_only_the_change_null(tmp_path):
    conn = connect(tmp_path)
    job_id = _make(conn, jobs.LIVE, report="{not json")
    conn.close()
    job = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]
    assert job["change"] is None and job["steps"] is not None


def test_the_recipe_in_use(tmp_path):
    conn = connect(tmp_path)
    job_id = _make(conn, jobs.LIVE, recipe_id=7, followed="partly")
    plain = _make(conn, jobs.LIVE)
    conn.close()
    (tmp_path / "self").mkdir()
    with sqlite3.connect(tmp_path / "self" / "self.db") as db:
        db.execute("CREATE TABLE skills (id INTEGER PRIMARY KEY, name TEXT, status TEXT, jobs TEXT)")
        db.execute("INSERT INTO skills VALUES (7, 'made-up-recipe', 'trial', '[1, 2, 3]')")
    db.close()
    job = buildboard.payload(tmp_path, job_id=job_id, now=NOW)["job"]
    assert job["recipe"] == {"name": "made-up-recipe", "status": "trial", "jobs": 3, "followed": "partly"}
    assert buildboard.payload(tmp_path, job_id=plain, now=NOW)["job"]["recipe"] is None


# ---------------------------------------------------------------------------
# The suite, and the whole answer
# ---------------------------------------------------------------------------

def test_the_suite_is_the_newest_scoreboard_run(tmp_path):
    (tmp_path / "self").mkdir()
    board = tmp_path / "self" / "scoreboard.json"
    board.write_text(json.dumps({"run": {"ran_at": _at(hours=5), "commit_sha": "abc", "passed": 900,
                                         "failed": 2, "skipped": 3, "failing": []}}), encoding="utf-8")
    out = buildboard.payload(tmp_path, now=NOW)
    assert out["suite"] == {"ran_at": _at(hours=5), "passed": 900, "failed": 2, "skipped": 3}
    assert out["board"] is None
    board.write_text("{not json", encoding="utf-8")
    assert buildboard.payload(tmp_path, now=NOW)["suite"] is None


def test_the_whole_answer_survives_json(board_home):
    home, made = board_home
    _trace(home, made[jobs.AWAITING_MR])
    _card(home, made[jobs.AWAITING_MR])
    out = buildboard.payload(home, now=NOW)
    assert json.loads(json.dumps(out, default=str))["job"]["id"] == made[jobs.AWAITING_MR]
