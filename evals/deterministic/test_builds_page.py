"""The Builds page (decision 0079): every status renders, the data comes
from the job board, and the merge cards waiting for a ship are listed."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from estate.db import connect
from estate.ops import dashboard
from estate.runtime import approvals, jobs, ship

STATIC = Path(__file__).resolve().parents[2] / "estate" / "ops" / "static"


def test_every_status_has_words_and_a_badge_tone():
    js = (STATIC / "views" / "builds.js").read_text()
    for status in jobs.WORDS:
        assert f"{status}:" in js.split("const BD_TONE")[1].split("};")[0], status
    assert set(jobs.WORDS) == {jobs.DRAFTED, jobs.CONFIRMED, jobs.QUEUED, jobs.BUILDING,
                               jobs.NEEDS_YOU, jobs.INTERRUPTED, jobs.IN_REVIEW, jobs.AWAITING_MR,
                               jobs.MERGING, jobs.RESTARTING, jobs.LIVE, jobs.FAILED, jobs.CANCELLED}


def test_the_page_reads_the_board_and_the_cards(tmp_path, monkeypatch):
    conn = connect(tmp_path)
    a = jobs.create(conn, "Add the Builds page")
    b = jobs.create(conn, "Fix a typo")
    jobs.move(conn, b, jobs.BUILDING)
    conn.close()
    approvals.Store(tmp_path).queue(ship.MERGE_TOOL, {"pr": 31, "title": "Builds page", "review": "pending",
                                                      "tests": {"passed": 9, "failed": 0}})
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    d = dashboard.builds_data()
    assert [j["id"] for j in d["jobs"]] == [b, a]
    assert d["counts"][jobs.BUILDING] == 1 and d["counts"][jobs.QUEUED] == 1
    assert [(c["pr"], c["review"]) for c in d["cards"]] == [(31, "pending")]
    assert d["words"] == jobs.WORDS


def test_an_empty_home_has_an_empty_board(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "load_settings", lambda: SimpleNamespace(home=tmp_path))
    assert dashboard.builds_data()["jobs"] == []


# ---- the trace filter and the stats, by agent (decision 0079) ----------------

def test_workshop_stats_split_by_agent_and_model():
    from estate.ops import workshop_stats

    def turn(tid, agent, model, minutes):
        start = "2026-12-10T10:00:00+00:00"
        end = f"2026-12-10T10:{minutes:02d}:00+00:00"
        return [{"type": "turn_start", "turn_id": tid, "ts": start, "agent": agent, "model": model,
                 "user_message": "build"},
                {"type": "tool", "turn_id": tid, "tool": "Edit", "ts": start},
                {"type": "llm", "turn_id": tid, "ts": start},
                {"type": "turn_end", "turn_id": tid, "ts": end}]

    events = (turn("a", "fox", jobs.FABLE, 6) + turn("b", "fox", jobs.OPUS, 10)
              + turn("c", "fox", jobs.OPUS, 14))
    rows = workshop_stats.summarize(events)
    for row in rows:
        row["steps_per_minute"] = round(row["steps"] / row["minutes"], 2)
    by_model = {g["model"]: g for g in workshop_stats.split(rows, "model")}
    assert by_model[jobs.OPUS]["turns"] == 2 and by_model[jobs.OPUS]["median_minutes"] == 12.0
    assert by_model[jobs.FABLE]["median_minutes"] == 6.0
    assert workshop_stats.split(rows, "agent") == [{"agent": "fox", "turns": 3, "median_minutes": 10.0,
                                                    "median_steps_per_minute": 0.1}]


def test_the_turns_page_filters_by_agent():
    js = (STATIC / "views" / "turn.js").read_text()
    assert 'LGT.agent ? every.filter(t => (t.agent || "alfred") === LGT.agent)' in js
    src = (Path(__file__).resolve().parents[2] / "estate" / "ops" / "ledger.py").read_text()
    assert '"agent": next((e.get("agent") for e in turn["events"] if e.get("agent")), "alfred")' in src
