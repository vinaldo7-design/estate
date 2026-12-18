"""Decision 0082: the builder's records are Fox's. Alfred's prompt changes
only by losing the builder's section of SOUL.md (a golden diff), the file is
never edited, and Alfred gets one line per job that went live."""
from __future__ import annotations

import difflib

from estate.config import Settings
from estate.db import connect
from estate.memory import log_chat_row
from estate.runtime import jobs, ship
from estate.runtime.session import Session, without_builder

SOUL = """You are Alfred, a butler.

Running costs and models:
- You run on his Claude plan by default.

Workshop (/workshop turns, when you work on your own code):
- Write the plan into a decision file before you build, and wait for his yes on
  anything large.
- Run quick tests while working and the full suite once before each commit.
- End with what changed.

Manners:
- Be brief.
"""
BUILDER = SOUL[SOUL.index("Workshop ("):SOUL.index("Manners:")]


def _system(tmp_path, strip: bool, monkeypatch):
    settings = Settings(home=tmp_path, provider="claude-plan", model="claude-opus-5-5")
    settings.ensure_home()
    (tmp_path / "SOUL.md").write_text(SOUL)
    if not strip:
        monkeypatch.setattr("estate.runtime.session.without_builder", lambda s: s)
    system = Session(settings).build_system("hello")
    return system.split("\nRight now it is")[0]                # the clock differs by the minute


def test_the_prompt_diff_removes_only_the_builders_section(tmp_path, monkeypatch):
    before = _system(tmp_path, False, monkeypatch)
    monkeypatch.undo()
    after = _system(tmp_path, True, monkeypatch)
    diff = list(difflib.ndiff(before.splitlines(), after.splitlines()))
    added = [d for d in diff if d.startswith("+ ")]
    removed = "\n".join(d[2:] for d in diff if d.startswith("- "))
    assert added == []
    assert removed.strip() == BUILDER.strip()
    assert "Manners:" in after and "Running costs" in after
    assert (tmp_path / "SOUL.md").read_text() == SOUL                # the file is untouched


def test_a_soul_without_the_section_is_unchanged():
    plain = "You are Alfred.\n\nManners:\n- Be brief.\n"
    assert without_builder(plain) == plain
    assert "Workshop" not in without_builder(SOUL) and without_builder(SOUL).endswith("- Be brief.\n")


def test_a_live_job_leaves_one_line_in_alfreds_newest_session(tmp_path):
    conn = connect(tmp_path)
    jobs.ensure(conn)
    log_chat_row(conn, "What's on tomorrow?", "Your dentist.", session_id="web-7", source="dashboard")
    log_chat_row(conn, "Fox, build x", "Built.", session_id="fox-1", source="fox")
    jid = jobs.create(conn, "Mr Nair's private brief words")
    conn.execute("UPDATE jobs SET pr = 31 WHERE id = ?", (jid,))
    ship.shipped_line(conn, jobs.get(conn, jid))
    row = conn.execute("SELECT session_id, content, consolidated FROM chat_log "
                       "WHERE source = 'fox_shipped' AND role = 'assistant'").fetchone()
    assert row[0] == "web-7" and f"Fox shipped job {jid}, PR 31" in row[1]
    assert "private brief" not in row[1] and row[2] == 1           # never consolidated
