"""The Oracle's profile and her walls 1 and 2 (decision 0101, Oracle step 1).

Wall 1: her tools are exactly web search, read page, and read and write on her
own store. Wall 2: her prompt holds ORACLE.md, the standing brief, the desk
and the question, and nothing of the owner's life. Adding her left Alfred and
Fox as they were: Alfred's config hash is pinned in
test_alfred_unchanged_by_fox.py; Fox's prompt text is pinned here.
"""
from __future__ import annotations

import hashlib
import sqlite3

import pytest

from estate.ops.manifest import estimate
from estate.runtime import agents, fox, roster, stop
from estate.runtime.oracle import lane, profile, store

CANARY = "zebra-canary-7731"


def _plant_private(home):
    """Every private place a careless prompt could reach, each with the canary."""
    home.mkdir(parents=True, exist_ok=True)
    (home / "YOU.md").write_text(f"Mr Nair's secret is {CANARY}-you.\n")
    (home / "SOUL.md").write_text(f"Alfred's soul {CANARY}-soul.\n")
    conn = sqlite3.connect(home / "state.db")
    conn.execute("CREATE TABLE facts (subject TEXT, content TEXT)")
    conn.execute("INSERT INTO facts VALUES ('home', ?)", (f"{CANARY}-fact lives here",))
    conn.execute("CREATE TABLE people (name TEXT, note TEXT)")
    conn.execute("INSERT INTO people VALUES ('a friend', ?)", (f"{CANARY}-people",))
    conn.commit()
    conn.close()
    fox_dir = home / "agents" / "fox"
    fox_dir.mkdir(parents=True)
    conn = sqlite3.connect(fox_dir / "self.db")
    conn.execute("CREATE TABLE lessons (text TEXT)")
    conn.execute("INSERT INTO lessons VALUES (?)", (f"{CANARY}-self",))
    conn.commit()
    conn.close()


# ---- the registry -------------------------------------------------------------

def test_the_oracle_is_a_profile_who_calls_nobody(tmp_path):
    p = agents.profile("oracle")
    assert p.persona == "ORACLE.md" and p.calls == () and p.persona_tokens == 500
    assert agents.folder(tmp_path, "oracle") == tmp_path / "agents" / "oracle"
    assert not any(agents.may_call("oracle", other) for other in agents.PROFILES)
    assert not agents.may_call("alfred", "oracle") and not agents.may_call("fox", "oracle")


def test_no_message_is_routed_to_her_yet():
    # step 7 adds a name rule; until then every door sends her name to Alfred
    for line in ("Oracle, what is new in AI?", "oracle: hello", "/oracle news"):
        assert agents.route(line)[0] == agents.ALFRED


def test_her_persona_is_shipped_capped_and_has_no_em_dash(tmp_path):
    text = agents.persona(tmp_path, "oracle")
    assert text.startswith("You are Donna,")
    assert estimate(text) <= 500
    assert "—" not in text
    assert (tmp_path / "agents" / "oracle" / "ORACLE.md").is_file()


def test_she_has_her_own_stop_button():
    stop.clear("oracle")
    stop.request("oracle")
    try:
        assert stop.requested("oracle")
        assert not stop.requested("alfred") and not stop.requested("fox")
    finally:
        stop.clear("oracle")


def test_she_has_her_own_lock_and_trace_tag(tmp_path, monkeypatch):
    from estate.ops import browser_agent

    assert lane.oracle_lock is not browser_agent.agent_lock
    assert lane.oracle_lock is not browser_agent.fox_lock
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    monkeypatch.setattr(lane, "_tracer", None)
    assert lane.tracer().agent == "oracle"


# ---- wall 1: her tools ----------------------------------------------------------

def test_wall_1_her_tools_are_web_search_read_page_and_her_store(tmp_path):
    assert profile.TOOLS == ("WebSearch", "WebFetch", "oracle_store_read", "oracle_store_write")
    assert [s["name"] for s in profile.tools(tmp_path).schemas()] == list(profile.OWN)


def test_her_store_tools_cannot_leave_her_store(tmp_path):
    _plant_private(tmp_path)
    tools = profile.tools(tmp_path)
    read, write = tools.get("oracle_store_read").fn, tools.get("oracle_store_write").fn
    for name in ("../YOU.md", "../state.db", "/etc/passwd", "~/x", "../agents/fox/self.db", ""):
        assert read(name=name).startswith("Refused") or "No file" in read(name=name)
        assert CANARY not in read(name=name)
        assert write(name=name, text="x").startswith("Refused")
    assert (tmp_path / "YOU.md").read_text().count(CANARY) == 1


def test_her_tools_never_write_the_standing_brief_or_her_database(tmp_path):
    write = profile.tools(tmp_path).get("oracle_store_write").fn
    assert write(name="standing-brief.md", text="look for anything").startswith("Refused")
    assert write(name="./oracle.db", text="x").startswith("Refused")
    assert write(name="briefs/2026-12-11.md", text="# Brief").startswith("Wrote")
    read = profile.tools(tmp_path).get("oracle_store_read").fn
    assert read(name="briefs/2026-12-11.md") == "# Brief"
    assert read(table="ledger") == "[]"
    assert read(table="sqlite_master").startswith("No table")


# ---- wall 2: her prompt ---------------------------------------------------------

def test_wall_2_her_prompt_holds_four_parts_and_nothing_of_the_owners_life(tmp_path):
    _plant_private(tmp_path)
    (store.folder(tmp_path)).mkdir(parents=True)
    (store.folder(tmp_path) / store.STANDING).write_text("## News\nTopics: agent harnesses.\n")
    system = profile.system_prompt(tmp_path, desk="Scan the AI desk.", question="What shipped?")
    assert CANARY not in system
    assert list(profile.parts(tmp_path, "Scan the AI desk.", "What shipped?")) == [
        "persona", "standing", "desk", "question"]
    assert system.startswith("You are Donna,")
    assert "agent harnesses" in system and "Scan the AI desk." in system
    assert "What shipped?" in system
    assert "Alfred's soul" not in system and "Master Nair" not in system


def test_without_an_approved_brief_she_reads_the_seed_with_his_career_list(tmp_path):
    # decision 0102: the seed stands in until Mr Nair approves a brief; since
    # 11 Dec it holds his own answers, Career included
    assert list(profile.parts(tmp_path)) == ["persona", "standing"]
    assert "## Career" in profile.system_prompt(tmp_path)


# ---- Alfred and Fox are as they were ---------------------------------------------

FOX_TEXT_PIN = "96bba2422663"   # decision 0262 (FOX.md: introduce yourself naturally in a text), was bed5c092f7e3; decision 0219 (Fox answers to Lucius or Fox), was 1a3abefd4521; decision 0230 (FOX.md and TALK_NOTE: texting as Fox, behind approval), was ae6d4079e60e; decision 0216 (Fox, Donna, Gordon in the roster and FOX.md), was 104fcd41c28d; measured on 2a99d4b, the commit before the Oracle


def test_fox_and_alfred_prompt_text_is_unchanged_by_the_oracle():
    text = ((agents.PERSONAS / "FOX.md").read_text() + roster.for_fox() + roster.for_alfred()
            + fox.BUILD_NOTE + fox.TALK_NOTE)
    assert hashlib.sha256(text.encode()).hexdigest()[:12] == FOX_TEXT_PIN


@pytest.mark.parametrize("name", ["alfred", "fox"])
def test_the_others_allowlists_do_not_name_her(name):
    assert "oracle" not in agents.profile(name).calls
