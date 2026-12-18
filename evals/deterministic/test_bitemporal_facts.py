"""DETERMINISTIC EVAL: facts are bi-temporal and decided at write time (decision 0020).

A fact that changes is closed (`valid_to`, `superseded_by`) and kept, never
deleted; retrieval reads only open facts. Before a fact is stored, the same
subject's open facts decide whether it is an add, an update or a skip, and
consolidation puts that decision in the memory ledger.
"""

from __future__ import annotations

import json

from estate.db import connect
from estate.memory.consolidation import kept_if_due
from estate.memory.episodic.store import SqliteEpisodeStore
from estate.memory.semantic.store import write_decision
from estate.tools import notes
from evals.helpers import ScriptedClient, response, text_block
from evals.helpers import fact_store as _store


def test_the_columns_exist(tmp_path):
    conn, _ = _store(tmp_path)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(facts)")}
    assert {"valid_from", "valid_to", "learnt_at", "superseded_by", "used"} <= cols


def test_a_contradicting_fact_closes_the_old_one_and_never_deletes_it(tmp_path):
    conn, facts = _store(tmp_path)
    first = facts.write("alex", "Alex lives in Paris", learnt_at="2026-09-01")
    second = facts.write("alex", "Alex lives in Berlin", learnt_at="2026-11-01")
    assert first["decision"] == "add"
    assert second == {"decision": "update", "id": second["id"], "replaced": first["id"]}
    old = conn.execute("SELECT * FROM facts WHERE id = ?", (first["id"],)).fetchone()
    assert old["valid_to"] == "2026-11-01" and old["superseded_by"] == second["id"]
    assert old["valid_from"] == "2026-09-01" and old["learnt_at"] == "2026-09-01"
    assert facts.search("where does alex live", 5) == ["[alex] Alex lives in Berlin"]
    assert [r["content"] for r in facts.search_with_ids("alex lives")] == ["Alex lives in Berlin"]
    assert [r["content"] for r in facts.history(second["id"])] == ["Alex lives in Paris"]


def test_a_repeat_is_skipped_and_a_richer_version_updates(tmp_path):
    conn, facts = _store(tmp_path)
    first = facts.write("vinay", "Vinay likes green tea")
    assert facts.write("vinay", "vinay likes green tea.") == {
        "decision": "skip", "id": first["id"], "replaced": None}
    richer = facts.write("vinay", "Vinay likes green tea with honey")
    assert richer["decision"] == "update" and richer["replaced"] == first["id"]
    assert facts.write("vinay", "Vinay banks with Monzo")["decision"] == "add"
    assert conn.execute("SELECT COUNT(*) FROM facts WHERE valid_to IS NULL").fetchone()[0] == 2


def test_numbers_count_as_words_so_a_new_figure_is_an_update():
    assert write_decision("The Acme budget is 55,000 pounds",
                          [{"id": 1, "content": "The Acme budget is 40,000 pounds"}]) == ("update", 1)


def test_other_subjects_are_never_compared(tmp_path):
    _, facts = _store(tmp_path)
    facts.write("alex", "Lives in Paris")
    assert facts.write("priya", "Lives in Paris")["decision"] == "add"


def test_closed_facts_stay_out_of_the_mirror_the_fact_files_and_the_cli(tmp_path):
    from estate.config import Settings
    from estate.gateway.cli import _memory_snapshot
    from estate.memory import Memory

    settings = Settings(home=tmp_path)
    settings.ensure_home()
    memory = Memory(connect(tmp_path), settings, client=None)
    old = memory.facts.write("alex", "Alex lives in Paris")["id"]
    memory.export_markdown()
    assert (tmp_path / "memory" / f"{old}.md").exists()
    new = memory.facts.write("alex", "Alex lives in Berlin")["id"]
    memory.export_markdown()
    mirror = (tmp_path / "MEMORY.md").read_text(encoding="utf-8")
    assert "Berlin" in mirror and "Paris" not in mirror
    assert not (tmp_path / "memory" / f"{old}.md").exists()
    assert (tmp_path / "memory" / f"{new}.md").exists()
    snapshot = _memory_snapshot(memory.conn)
    assert "Berlin" in snapshot and "Paris" not in snapshot


def test_a_bare_date_never_outranks_a_later_time_that_day(tmp_path):
    _, facts = _store(tmp_path)
    facts.write("a-one", "Takes oolong tea", learnt_at="2026-12-08")
    facts.write("b-two", "Takes oolong tea", learnt_at="2026-12-08 09:00:00")
    assert facts.search("oolong", 1) == ["[b-two] Takes oolong tea"]


def test_the_index_is_rebuilt_only_when_the_text_changes(tmp_path):
    conn, facts = _store(tmp_path)
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'facts_au'").fetchone()[0]
    assert "UPDATE OF subject, content" in sql
    fid = facts.write("alex", "Alex likes jazz")["id"]
    facts.mark_used(["[alex] Alex likes jazz"])
    assert facts.search("jazz", 1) == ["[alex] Alex likes jazz"]
    facts.update(fid, "Alex likes opera")
    assert facts.search("opera", 1) == ["[alex] Alex likes opera"] and facts.search("jazz", 1) == []


def test_an_older_database_gets_the_narrower_trigger(tmp_path):
    conn = connect(tmp_path)
    conn.execute("DROP TRIGGER facts_au")
    conn.execute("CREATE TRIGGER facts_au AFTER UPDATE ON facts BEGIN "
                 "INSERT INTO facts_fts(facts_fts, rowid, subject, content) VALUES "
                 "('delete', old.id, old.subject, old.content); INSERT INTO facts_fts(rowid, "
                 "subject, content) VALUES (new.id, new.subject, new.content); END")
    conn.commit()
    conn.close()
    again = connect(tmp_path)
    sql = again.execute("SELECT sql FROM sqlite_master WHERE name = 'facts_au'").fetchone()[0]
    assert "UPDATE OF subject, content" in sql


def test_save_note_goes_through_the_write_decision(tmp_path):
    conn, _ = _store(tmp_path)
    save = notes.make_tool(conn).fn
    assert save("alex", "Alex lives in Paris") == "Saved here. Shared Memory is not connected."
    assert save("alex", "Alex lives in Paris").startswith("Already in memory here as fact ")
    assert "It replaces fact 1, which is kept as history." in save("alex", "Alex lives in Berlin")
    assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 2


def test_consolidation_records_the_write_decision_in_the_ledger(tmp_path):
    conn, facts = _store(tmp_path)
    paris = facts.write("alex", "Alex lives in Paris")["id"]
    jazz = facts.write("alex", "Alex likes jazz")["id"]
    conn.execute("INSERT INTO chat_log (role, content) VALUES ('user', 'News about Alex. "
                 "Alex lives in Berlin. Alex likes jazz. Alex works at Acme.')")
    conn.execute("INSERT INTO chat_log (role, content) VALUES ('assistant', 'ok')")
    conn.commit()
    distilled = json.dumps({"facts": [{"subject": "alex", "content": "Alex lives in Berlin"},
                                      {"subject": "alex", "content": "Alex likes jazz"},
                                      {"subject": "alex", "content": "Alex works at Acme"}],
                            "episode": "Talked about Alex."})
    detail: dict = {}
    kept = kept_if_due(conn, ScriptedClient([response([text_block(distilled)])]), "small", 1,
                       facts, SqliteEpisodeStore(conn), detail=detail)
    writes = [(r["content"], r["write"], r["replaced"]) for r in detail["proposed"]]
    assert writes == [("Alex lives in Berlin", "update", paris),
                      ("Alex likes jazz", "skip", None),
                      ("Alex works at Acme", "add", None)]
    assert detail["proposed"][1]["fact_id"] == jazz
    # a skipped repeat is not new, so it is not counted or sent again
    assert [k["content"] for k in kept] == ["Alex lives in Berlin", "Alex works at Acme"]
