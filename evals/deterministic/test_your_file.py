"""DETERMINISTIC EVAL: "Your file" on the Memory page (decision 0056).

Everything Alfred knows, grouped by topic, each fact with where it came from;
and the page's three buttons: confirm marks a fact confirmed, correct writes a
new fact that supersedes the old, forget closes a fact and never deletes it.
"""

from __future__ import annotations

import json
from pathlib import Path

from estate.ops import dashboard
from evals.helpers import fact_store as _store

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "estate" / "ops" / "static"


def _episode(conn, day: str, channel: str) -> int:
    cur = conn.execute("INSERT INTO episodes (happened_at, summary, channel) VALUES (?,?,?)",
                       (day, "Talked about tea.", channel))
    conn.commit()
    return cur.lastrowid


def test_the_file_groups_open_facts_by_topic_with_their_sources(tmp_path):
    conn, facts = _store(tmp_path)
    ep = _episode(conn, "2026-12-01", "whatsapp")
    facts.write("tea", "The owner likes green tea", source="consolidation",
                learnt_at="2026-12-01 10:00:00", episode_ids=[ep])
    facts.write("alex", "Alex lives in Paris", learnt_at="2026-12-05 10:00:00", confirmed=True)
    facts.write("alex", "Alex is a designer", source="consolidation", origin="mail",
                learnt_at="2026-12-03 10:00:00")
    gone = facts.write("tea", "The owner hates coffee", learnt_at="2026-11-01 10:00:00")["id"]
    facts.forget(gone)

    topics = facts.file()
    assert [t["topic"] for t in topics] == ["alex", "tea"]   # newest fact first
    alex, tea = topics
    assert [f["content"] for f in alex["facts"]] == ["Alex lives in Paris", "Alex is a designer"]
    assert alex["facts"][0]["confirmed"] is True and alex["facts"][0]["source"] == "user"
    assert alex["facts"][1]["origin"] == "mail" and alex["facts"][1]["confirmed"] is False
    # a closed fact is not in the file
    assert [f["content"] for f in tea["facts"]] == ["The owner likes green tea"]
    assert tea["facts"][0]["episodes"] == [{"id": ep, "happened_at": "2026-12-01", "channel": "whatsapp"}]


def test_an_episode_that_is_gone_is_left_out_not_an_error(tmp_path):
    _, facts = _store(tmp_path)
    facts.write("tea", "The owner likes green tea", episode_ids=[999])
    assert facts.file()[0]["facts"][0]["episodes"] == []


def test_a_damaged_episode_list_reads_as_none(tmp_path):
    """The reviewer's case: one bad old row must not break the whole page."""
    conn, facts = _store(tmp_path)
    ep = _episode(conn, "2026-12-01", "cli")
    cases = {"Alpha likes tea": None, "Bravo drives vans": "not json",
             "Charlie sings opera": "{}", "Delta rows boats": f'["x", {ep}]'}
    for content, raw in cases.items():
        fid = facts.write("t", content)["id"]
        conn.execute("UPDATE facts SET episode_ids = ? WHERE id = ?", (raw, fid))
    conn.commit()
    got = {f["content"]: [e["id"] for e in f["episodes"]] for f in facts.file()[0]["facts"]}
    assert got == {"Alpha likes tea": [], "Bravo drives vans": [], "Charlie sings opera": [],
                   "Delta rows boats": [ep]}


def test_confirm_marks_the_fact_confirmed(tmp_path):
    conn, facts = _store(tmp_path)
    fid = facts.write("tea", "The owner likes green tea", source="consolidation")["id"]
    assert facts.confirm(fid) is True
    assert conn.execute("SELECT confirmed FROM facts WHERE id = ?", (fid,)).fetchone()[0] == 1
    assert facts.confirm(9999) is False


def test_correct_writes_a_new_fact_that_supersedes_the_old(tmp_path):
    conn, facts = _store(tmp_path)
    ep = _episode(conn, "2026-12-01", "dashboard")
    old = facts.write("alex", "Alex lives in Paris", source="consolidation", origin="mail",
                      episode_ids=[ep])["id"]
    out = facts.correct(old, "Alex lives in Lyon")
    assert out["ok"] is True and out["replaced"] == old
    new = conn.execute("SELECT * FROM facts WHERE id = ?", (out["id"],)).fetchone()
    assert new["content"] == "Alex lives in Lyon" and new["subject"] == "alex"
    assert new["valid_to"] is None and new["confirmed"] == 1
    assert new["source"] == "owner-corrected" and new["origin"] == ""
    assert json.loads(new["episode_ids"]) == [ep]
    assert new["synced"] == 1   # not sent to Shared Memory
    closed = conn.execute("SELECT * FROM facts WHERE id = ?", (old,)).fetchone()
    assert closed["content"] == "Alex lives in Paris"   # kept, not edited in place
    assert closed["valid_to"] is not None and closed["superseded_by"] == out["id"]
    assert facts.search("alex lives", 5) == ["[alex] Alex lives in Lyon"]
    assert [r["content"] for r in facts.history(out["id"])] == ["Alex lives in Paris"]


def test_correct_can_move_a_fact_to_another_topic(tmp_path):
    conn, facts = _store(tmp_path)
    old = facts.write("tea", "Alex likes tea")["id"]
    out = facts.correct(old, "Alex likes tea", subject="Alex")
    assert conn.execute("SELECT subject FROM facts WHERE id = ?", (out["id"],)).fetchone()[0] == "alex"


def test_correct_refuses_an_empty_text_a_closed_fact_and_a_missing_one(tmp_path):
    _, facts = _store(tmp_path)
    fid = facts.write("tea", "The owner likes green tea")["id"]
    assert facts.correct(fid, "   ")["ok"] is False
    assert facts.correct(9999, "x")["ok"] is False
    facts.forget(fid)
    assert facts.correct(fid, "The owner likes black tea")["ok"] is False


def test_forget_closes_the_fact_and_never_deletes_it(tmp_path):
    conn, facts = _store(tmp_path)
    fid = facts.write("tea", "The owner likes green tea")["id"]
    assert facts.forget(fid) is True
    row = conn.execute("SELECT * FROM facts WHERE id = ?", (fid,)).fetchone()
    assert row is not None and row["valid_to"] is not None and row["superseded_by"] is None
    assert facts.search("green tea", 5) == [] and facts.list() == []
    assert facts.forget(fid) is False   # already closed


def test_the_dashboard_actions_go_through_the_store(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    conn, facts = _store(tmp_path)
    fid = facts.write("tea", "The owner likes green tea", source="consolidation")["id"]

    assert dashboard.memory_action({"action": "confirm_fact", "id": fid}) == {"ok": True}
    fixed = dashboard.memory_action({"action": "correct_fact", "id": fid, "content": "The owner likes oolong"})
    assert fixed["ok"] is True and fixed["replaced"] == fid
    assert dashboard.memory_action({"action": "forget_fact", "id": fixed["id"]}) == {"ok": True}
    assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 2   # nothing deleted
    assert conn.execute("SELECT COUNT(*) FROM facts WHERE valid_to IS NULL").fetchone()[0] == 0
    # the old in-place edit and hard delete are gone
    for old in ("update_fact", "delete_fact"):
        assert "unknown action" in dashboard.memory_action({"action": old, "id": fid})["error"]


def test_collect_carries_the_file(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    _, facts = _store(tmp_path)
    facts.write("tea", "The owner likes green tea")
    payload = dashboard.collect()
    assert [t["topic"] for t in payload["your_file"]] == ["tea"]


def test_the_page_offers_confirm_correct_and_forget_and_no_hard_delete():
    views = (STATIC / "js" / "views.js").read_text(encoding="utf-8")
    memory = (STATIC / "js" / "memory.js").read_text(encoding="utf-8")
    assert '"Your file"' in views and "d.your_file" in views
    for call in ("confirmFact(", "correctFact(", "forgetFact("):
        assert call in views, call
    for action in ('"confirm_fact"', '"correct_fact"', '"forget_fact"'):
        assert action in memory, action
    assert "delete_fact" not in views + memory and "update_fact" not in memory
