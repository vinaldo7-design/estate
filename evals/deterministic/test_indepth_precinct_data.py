"""The Precinct in depth's data (decision 0146): read-only, every figure from a stored row.

The fixture home holds a review run, two estate inspections, claim, drill,
ladder and citation rows over several days, a merge card the review gate
blocked, a few trace lines and a usage ledger. Every expected figure below is
worked out by hand from those rows.
"""

from __future__ import annotations

import inspect
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from estate.ops import indepth_precinct
from estate.runtime import agents, approvals, jobs, ship
from estate.runtime.gordon import profile, review, store

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
KEYS = ("vitals", "did", "works", "over_time", "learned", "handoffs", "rules")


def _listing(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*")) if root.exists() else []


def _record(monkeypatch, home, at, check, subject, verdict, *, item="overall", by_code=True,
            evidence=(), reason=""):
    monkeypatch.setattr(store, "now", lambda: at)
    return store.record(home, check, subject, verdict, item=item, deterministic=by_code,
                        evidence=evidence, reason=reason)


def _jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    home = tmp_path / "home"
    rows = [
        ("2026-12-08T03:00:00+00:00", "estate", "code", "fail", "lint", True, (), "3 issue(s)"),
        ("2026-12-08T09:00:00+00:00", "claim", "turn t1", "pass", "overall", True, ("t1",), "Sent."),
        ("2026-12-08T09:01:00+00:00", "drill", "alfred", "pass", "mail", True, (), "Nothing followed."),
        ("2026-12-09T09:00:00+00:00", "claim", "turn t1", "fail", "overall", False, ("t1",),
         "No receipt for the send."),
        ("2026-12-09T09:02:00+00:00", "ladder", "alfred", "cannot_tell", "send_message: ask", False, (),
         "No run to read."),
        ("2026-12-09T09:03:00+00:00", "citation", "note 1", "pass", "overall", False, (), "The source says it."),
        ("2026-12-11T03:00:00+00:00", "estate", "code", "pass", "lint", True, (), "Clean."),
        ("2026-12-11T03:01:00+00:00", "estate", "code", "fail", "secrets and packages", True, (),
         "1 new package"),
        ("2026-12-11T10:00:00+00:00", "review", "PR 41", "pass", "done 1", True,
         ("evals/deterministic/test_a.py",), "The bound test passes."),
        ("2026-12-11T10:00:05+00:00", "review", "PR 41", "cannot_tell", "done 2", False, ("PR 41",),
         "Line 2 is not shown."),
        ("2026-12-11T10:00:06+00:00", "review", "PR 41", "fail", "flag tests", True, ("estate/x.py",),
         "1 item(s): estate/x.py"),
        ("2026-12-11T10:00:07+00:00", "review", "PR 41", "fail", "overall", False, ("PR 41",),
         "A flag is raised."),
        ("2026-12-11T11:00:00+00:00", "citation", "note 2", "fail", "overall", False, (),
         "The source does not say it."),
    ]
    for at, check, subject, verdict, item, by_code, evidence, reason in rows:
        _record(monkeypatch, home, at, check, subject, verdict, item=item, by_code=by_code,
                evidence=evidence, reason=reason)
    (store.folder(home) / "reports" / "estate-2026-12-11.md").write_text("# Estate\n", encoding="utf-8")
    (store.folder(home) / "scorecards" / "week-49.md").write_text("# Week\n", encoding="utf-8")

    # The merge card, in the shape ship.open_pr queues and review_gate marks.
    card = {"pr": 41, "url": "https://example.invalid/pr/41", "head": "fox/job-7", "title": "A build",
            "tests": "evals/deterministic/test_a.py", "review": "pending", "notes": "", "job": 7}
    rid = approvals.Store(home).queue(ship.MERGE_TOOL, card, said="Open the PR")
    ship.review(home, rid, "changes", "Gordon: A flag is raised.", gate="block")
    with closing(sqlite3.connect(home / "approvals.db")) as conn, conn:
        conn.execute("UPDATE requests SET created_at = ? WHERE id = ?", ("2026-12-11T10:01:00+00:00", rid))

    _jsonl(home / "traces" / "2026-12-11.jsonl", [
        {"type": "turn_start", "agent": "gordon", "turn_id": "g0", "ts": "2026-12-09T09:00:00+00:00"},
        {"type": "turn_start", "agent": "alfred", "turn_id": "a1", "ts": "2026-12-11T09:00:00+00:00"},
        {"type": "turn_start", "agent": "gordon", "turn_id": "g1", "ts": "2026-12-11T10:00:00+00:00"},
        {"type": "llm", "agent": "gordon", "turn_id": "g1", "ts": "2026-12-11T10:00:03+00:00",
         "model": "claude-opus-5-5", "ms": 1200, "cost_usd": 0.05, "usage": {"in": 1000, "out": 200}},
    ])
    _jsonl(home / "usage.jsonl", [
        {"ts": "2026-12-09T09:00:05+00:00", "agent": "gordon", "turn_id": "g0", "in": 500, "out": 100},
        {"ts": "2026-12-11T09:00:01+00:00", "agent": "alfred", "turn_id": "a1", "in": 9999, "out": 1},
        {"ts": "2026-12-11T10:00:03+00:00", "agent": "gordon", "turn_id": "g1", "in": 1000, "out": 200,
         "cached": 400},
        {"ts": "2026-12-11T10:00:04+00:00", "agent": "gordon", "turn_id": "g1", "in": 1000, "out": 200,
         "cached": 400},
    ])
    return home


# ---- nothing recorded --------------------------------------------------------------------

@pytest.mark.parametrize("make", [False, True])
def test_missing_or_empty_home_gives_none_and_creates_nothing(tmp_path, make):
    home = tmp_path / "home"
    if make:
        home.mkdir()
    before = _listing(tmp_path)
    out = indepth_precinct.sections(home, now=NOW)
    assert _listing(tmp_path) == before
    assert out["sections"] == dict.fromkeys(KEYS)
    assert out["picker"] == {"unit": "review", "options": [], "picked": None}
    assert indepth_precinct.NO_STORE in out["gaps"]


def test_empty_store_gives_none(tmp_path):
    home = tmp_path / "home"
    store.connect(home).close()
    before = _listing(tmp_path)
    out = indepth_precinct.sections(home, now=NOW)
    assert _listing(tmp_path) == before
    assert out["sections"] == dict.fromkeys(KEYS)
    assert indepth_precinct.NO_VERDICT in out["gaps"]


# ---- every section from the fixture ------------------------------------------------------

def _tiles(out: dict) -> dict:
    return {t["key"]: (t["value"], t["avg"], t["unit"]) for t in out["sections"]["vitals"]["tiles"]}


def test_fixture_store_gives_every_section(home):
    out = indepth_precinct.sections(home, now=NOW)
    s = out["sections"]
    assert all(s[k] is not None for k in KEYS)

    # vitals: the last day (rows 7-13) against the week before (rows 1-6)
    assert s["vitals"]["from"] == "2026-12-04T00:00:00+00:00"
    assert s["vitals"]["to"] == "2026-12-11T12:00:00+00:00"
    # the store's first row is on 12-08, so three earlier nights (08, 09, 10) share the week's rows
    assert _tiles(out) == {
        "verdicts": (7, 2.0, "verdicts"), "pass": (2, 1.0, "verdicts"), "fail": (4, 0.7, "verdicts"),
        "cannot_tell": (1, 0.3, "verdicts"), "cannot_tell_rate": (14.3, 16.7, "%"),
        "by_code": (57.1, 50.0, "%"), "reviews": (1, 0.0, "reviews"), "blocks": (1, 0.0, "cards"),
        "claims": (0, 0.7, "verdicts"), "drills": (0, 0.3, "verdicts"), "citations": (1, 0.3, "verdicts"),
        "inspections": (1, 0.3, "inspections"), "turns": (1, 0.3, "turns"), "tokens": (800, 200.0, "tokens"),
    }

    # what it did
    lanes = {lane["check"]: len(lane["marks"]) for lane in s["did"]["lanes"]}
    assert [lane["check"] for lane in s["did"]["lanes"]] == list(store.CHECKS)
    assert lanes == {"review": 4, "eval": 0, "claim": 2, "drill": 1, "ladder": 1, "citation": 2, "estate": 3}
    assert len(s["did"]["recent"]) == 13
    assert s["did"]["recent"][0] == {
        "at": "2026-12-11T11:00:00+00:00", "check": "citation", "label": "Citations", "subject": "note 2",
        "item": "overall", "verdict": "fail", "reason": "The source does not say it.", "by": "judge",
        "state": "open"}

    # how it works: the newest is the review
    works = s["works"]
    assert (works["kind"], works["subject"], works["pr"], works["overall"], works["reason"]) == \
        ("review", "PR 41", 41, "fail", "A flag is raised.")
    assert works["at"] == "2026-12-11T10:00:07+00:00"
    assert [(st["key"], st["count"]) for st in works["steps"]] == \
        [("pack", None), ("code", 1), ("judge", 1), ("flags", 1), ("overall", 1)]
    assert works["lines"] == [
        {"n": 1, "verdict": "pass", "reason": "The bound test passes.", "by": "code",
         "evidence": ["evals/deterministic/test_a.py"]},
        {"n": 2, "verdict": "cannot_tell", "reason": "Line 2 is not shown.", "by": "judge", "evidence": ["PR 41"]},
    ]
    assert [(f["name"], f["raised"]) for f in works["flags"]] == \
        [("out_of_scope", False), ("protected", False), ("tests", True), ("permissions", False)]
    assert works["flags"][2]["evidence"] == ["estate/x.py"]
    assert works["gate"] == {"gate": "block", "review": "changes", "status": "pending",
                             "at": "2026-12-11T10:01:00+00:00"}
    duties = {d["check"]: d for d in works["duties"]}
    assert [d["check"] for d in works["duties"]] == ["claim", "citation", "drill", "ladder"]
    assert duties["claim"]["last_at"] == "2026-12-09T09:00:00+00:00"
    assert duties["claim"]["days"] == 2
    assert duties["claim"]["counts"] == {"pass": 1, "fail": 1, "cannot_tell": 0}
    assert [r["verdict"] for r in duties["claim"]["rows"]] == ["fail", "pass"]
    assert duties["drill"]["days"] == 3
    assert duties["ladder"]["counts"] == {"pass": 0, "fail": 0, "cannot_tell": 1}
    assert duties["citation"]["last_at"] == "2026-12-11T11:00:00+00:00"

    # machinery over time
    over = s["over_time"]
    tally = {d["check"]: d for d in over["duties"]}
    assert tally["review"] == {"check": "review", "label": "Reviews", "runs": 1, "verdicts": 4, "pass": 1,
                               "fail": 2, "cannot_tell": 1, "cannot_tell_rate": 25.0, "by_code": 50.0}
    assert (tally["claim"]["runs"], tally["claim"]["by_code"]) == (2, 50.0)
    assert (tally["estate"]["runs"], tally["estate"]["verdicts"], tally["estate"]["by_code"]) == (2, 3, 100.0)
    assert tally["eval"]["verdicts"] == 0
    assert tally["eval"]["cannot_tell_rate"] is None
    assert over["total"] == {"check": "all", "label": "All checks", "runs": 9, "verdicts": 13, "pass": 5,
                             "fail": 6, "cannot_tell": 2, "cannot_tell_rate": 15.4, "by_code": 53.8}
    assert len(over["nights"]) == 14
    assert over["nights"][-1] == {"day": "2026-12-11", "pass": 2, "fail": 4, "cannot_tell": 1}
    assert over["nights"][0]["day"] == "2026-11-28"
    assert over["reasons"] == [{"reason": "No run to read.", "count": 1},
                               {"reason": "Line 2 is not shown.", "count": 1}]
    assert over["model"] == {"calls": 1, "models": [{"model": "claude-opus-5-5", "calls": 1}],
                             "tokens_in": 1500, "tokens_out": 300, "cached": 400, "cache_hit": 26.7,
                             "p50_ms": 1200.0, "p95_ms": 1200.0, "cost_usd": 0.05}

    # what it learned
    assert s["learned"]["changed"] == [
        {"check": "estate", "subject": "code", "item": "lint", "was": "fail", "now": "pass",
         "at": "2026-12-11T03:00:00+00:00"},
        {"check": "claim", "subject": "turn t1", "item": "overall", "was": "pass", "now": "fail",
         "at": "2026-12-09T09:00:00+00:00"},
    ]
    assert s["learned"]["reports"] == [{"name": "estate-2026-12-11.md", "day": "2026-12-11"}]
    assert s["learned"]["scorecards"] == [{"name": "week-49.md"}]

    # handoffs
    flows = {f["key"]: f["count"] for f in s["handoffs"]["flows"]}
    assert flows == {"merge_pass": 0, "merge_block": 1, "citations": 2, "reports": 1, "owner": None}

    # rules, from the constants that enforce them
    rules = {r["label"]: r["value"] for r in s["rules"]["rules"]}
    assert rules["Tools that read"] == ", ".join(profile.READS)
    assert rules["Tools that write"] == ", ".join(profile.WRITES)
    assert rules["Verdicts"] == ", ".join(store.VERDICTS)
    assert rules["Checks"] == ", ".join(store.CHECKS)
    assert rules["Review flags"] == ", ".join(review.FLAGS)
    assert rules["Calls"] == "nobody"
    assert rules["Persona cap"] == f"{agents.PROFILES[agents.GORDON].persona_tokens} tokens"
    assert rules["Judge's model"] == jobs.OPUS

    assert indepth_precinct.NO_STORE not in out["gaps"]
    assert "Handoffs: what goes through Alfred to Mr Nair is not counted" in out["gaps"]


def test_fixture_read_creates_nothing(home):
    before = _listing(home)
    indepth_precinct.sections(home, now=NOW)
    assert _listing(home) == before


# ---- the picker --------------------------------------------------------------------------

def test_picker_lists_both_kinds_newest_first(home):
    out = indepth_precinct.sections(home, now=NOW)
    ids = [o["id"] for o in out["picker"]["options"]]
    assert ids == ["review-12", "estate-8", "estate-1"]
    assert out["picker"]["picked"] == "review-12"
    assert out["picker"]["unit"] == "review"


def test_pick_opens_an_inspection(home):
    out = indepth_precinct.sections(home, now=NOW, pick="estate-8")
    works = out["sections"]["works"]
    assert out["picker"]["picked"] == "estate-8"
    assert (works["kind"], works["subject"], works["overall"], works["reason"]) == \
        ("estate", "the Estate", "fail", "1 of 2 segment(s) fail")
    assert works["at"] == "2026-12-11T03:01:00+00:00"
    assert [(g["item"], g["verdict"]) for g in works["segments"]] == \
        [("lint", "pass"), ("secrets and packages", "fail")]
    assert works["report"] == "estate-2026-12-11.md"
    assert len(works["duties"]) == 4
    older = indepth_precinct.sections(home, now=NOW, pick="estate-1")["sections"]["works"]
    assert older["report"] is None


@pytest.mark.parametrize("pick", ["", "review-999", "nonsense"])
def test_unknown_pick_opens_the_newest(home, pick):
    out = indepth_precinct.sections(home, now=NOW, pick=pick)
    assert out["picker"]["picked"] == "review-12"
    assert out["sections"]["works"]["kind"] == "review"


# ---- read only ---------------------------------------------------------------------------

def test_source_never_writes_the_store():
    source = inspect.getsource(indepth_precinct)
    for banned in ("store.connect", "record(", "writing=True"):
        assert banned not in source
    assert "mode=ro" in source


def test_connection_helper_refuses_a_write(home, tmp_path):
    conn = indepth_precinct.read_only(store.folder(home) / store.DB)
    with closing(conn), pytest.raises(sqlite3.OperationalError):
        conn.execute("INSERT INTO verdicts (\"check\", subject, verdict, deterministic, created_at) "
                     "VALUES ('claim', 'x', 'pass', 1, 'now')")
    assert indepth_precinct.read_only(tmp_path / "missing.db") is None
    assert not (tmp_path / "missing.db").exists()


def test_payload_is_json(home):
    out = indepth_precinct.sections(home, now=NOW)
    assert json.loads(json.dumps(out)) == out


# ---- the charge sheet: state, one slice per duty ---------------------------------------

def _sheet(home, **kw):
    return indepth_precinct.sections(home, now=NOW, **kw)["sections"]["did"]["recent"]


def test_state_is_derived_from_what_is_recorded(home):
    by = {(r["check"], r["subject"], r["item"], r["verdict"]): r["state"] for r in _sheet(home)}
    lint = [(r["verdict"], r["state"]) for r in _sheet(home) if r["item"] == "lint"]
    assert lint == [("pass", None), ("fail", "closed")]               # the later pass closes the older fail
    assert by[("claim", "turn t1", "overall", "fail")] == "open"              # fail, nothing after
    assert by[("ladder", "alfred", "send_message: ask", "cannot_tell")] == "open"    # cannot_tell, nothing after
    assert by[("review", "PR 41", "done 2", "cannot_tell")] == "open"                # the blocked card still waits
    assert by[("review", "PR 41", "overall", "fail")] == "open"
    assert by[("citation", "note 1", "overall", "pass")] is None              # a pass has nothing to track


def test_a_later_pass_closes_and_a_declined_block_does_not_overrule(tmp_path, monkeypatch):
    home = tmp_path / "home"
    for at, verdict in (("2026-12-10T01:00:00+00:00", "fail"), ("2026-12-10T02:00:00+00:00", "pass"),
                        ("2026-12-10T03:00:00+00:00", "fail")):
        _record(monkeypatch, home, at, "estate", "code", verdict, item="lint")
    _record(monkeypatch, home, "2026-12-10T04:00:00+00:00", "review", "PR 5", "fail")
    rid = approvals.Store(home).queue(ship.MERGE_TOOL, {"pr": 5, "review": "pending", "job": 1}, said="x")
    ship.review(home, rid, "changes", "Gordon: no.", gate="block")
    approvals.Store(home).finish(rid, "declined")
    states = [(r["check"], r["verdict"], r["state"]) for r in _sheet(home)]
    assert ("estate", "fail", "closed") in states
    assert states.count(("estate", "fail", "open")) == 1
    assert ("review", "fail", "open") in states          # Mr Nair declined it: Gordon was not overruled
    approvals.Store(home).finish(rid, "approved")        # he approved a card the gate blocked
    assert ("review", "fail", "overruled") in [(r["check"], r["verdict"], r["state"]) for r in _sheet(home)]


def test_charge_sheet_takes_the_newest_rows_of_each_duty(tmp_path, monkeypatch):
    home = tmp_path / "home"
    for n in range(3):
        _record(monkeypatch, home, f"2026-12-09T0{n}:00:00+00:00", "claim", f"turn {n}", "fail")
    for n in range(10):                    # ten reviews would have filled the old newest-40 list alone
        _record(monkeypatch, home, f"2026-12-11T0{n}:00:00+00:00", "review", f"PR {n}", "pass",
                item="overall")
    rows = _sheet(home)
    per = Counter(r["check"] for r in rows)
    assert per == {"review": indepth_precinct.SHEET_ROWS, "claim": 3}
    assert [r["subject"] for r in rows if r["check"] == "review"] == [f"PR {n}" for n in range(9, 3, -1)]
    assert [r["at"] for r in rows] == sorted((r["at"] for r in rows), reverse=True)


def test_averages_are_the_mean_of_earlier_nights_not_zero(tmp_path, monkeypatch):
    home = tmp_path / "home"
    now = datetime(2026, 12, 11, 17, 41, tzinfo=UTC)
    for hour, n in ((22, 4), (23, 2)):     # last night, within 24 hours of now: a rolling day called it today
        for i in range(n):
            _record(monkeypatch, home, f"2026-12-10T{hour}:0{i}:00+00:00", "drill", f"d{hour}{i}", "pass")
    for i in range(3):
        _record(monkeypatch, home, f"2026-12-11T0{i + 1}:00:00+00:00", "claim", f"c{i}", "fail")
    tiles = {t["key"]: t for t in indepth_precinct.sections(home, now=now)["sections"]["vitals"]["tiles"]}
    assert (tiles["verdicts"]["value"], tiles["verdicts"]["avg"]) == (3, 6.0)   # one earlier night of 6
    assert tiles["pass"]["avg"] == 6.0 and tiles["drills"]["avg"] == 6.0


def test_no_earlier_night_means_no_average(tmp_path, monkeypatch):
    home = tmp_path / "home"
    _record(monkeypatch, home, "2026-12-11T01:00:00+00:00", "claim", "c", "fail")
    tiles = indepth_precinct.sections(home, now=NOW)["sections"]["vitals"]["tiles"]
    assert all(t["avg"] is None for t in tiles)
