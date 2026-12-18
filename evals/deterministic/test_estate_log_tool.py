"""`estate_log` (decision 0215): the tool reads current facts, streams only for
the raw readers, and appends as the agent bound when it was made, never one the
model names. Donna's tool never shows a private row."""
from __future__ import annotations

import sqlite3
from types import SimpleNamespace

from estate.runtime import estate_log
from estate.tools import estate_log_tool


def test_the_tool_reads_current_facts(tmp_path):
    old = estate_log.append(tmp_path, "fox", "build", "Built the old thing.")
    estate_log.supersede(tmp_path, old, "fox", "build", "Built the new thing.")
    estate_log.append(tmp_path, "gordon", "check", "Checked the build.", origin="gordon:1")
    tool = estate_log_tool.make_tool(tmp_path)
    out = tool.fn(action="read")
    assert "Built the new thing." in out and "Checked the build." in out
    assert "Built the old thing." not in out
    filtered = tool.fn(agent_filter="gordon")
    assert "Checked the build." in filtered and "Built the new thing." not in filtered


def test_the_tool_appends_as_its_bound_agent(tmp_path):
    tool = estate_log_tool.make_tool(tmp_path)
    assert "agent" not in tool.input_schema["properties"]
    out = tool.fn(action="append", kind="fact", summary="The owner likes mornings.",
                  agent="fox")
    assert "Added" in out
    rows = estate_log.stream(tmp_path, "owner")
    assert len(rows) == 1 and rows[0]["agent"] == "alfred" and rows[0]["source"] == "tool"
    bad = tool.fn(action="append", kind="nonsense", summary="x")
    assert bad.startswith("Not added") and len(estate_log.stream(tmp_path, "owner")) == 1


def test_alfred_may_not_read_the_raw_stream(tmp_path):
    estate_log.append(tmp_path, "fox", "build", "Built a thing.")
    out = estate_log_tool.make_tool(tmp_path, "alfred").fn(action="stream")
    assert out == estate_log_tool.REFUSAL
    assert "Built a thing." not in out


def test_fox_may_read_the_raw_stream(tmp_path):
    old = estate_log.append(tmp_path, "fox", "build", "Built the old thing.")
    estate_log.supersede(tmp_path, old, "fox", "build", "Built the new thing.")
    out = estate_log_tool.make_tool(tmp_path, "fox").fn(action="stream")
    assert "Built the old thing." in out and "Built the new thing." in out


def test_oracle_tool_never_shows_a_private_row(tmp_path):
    estate_log.append(tmp_path, "alfred", "fact", "A secret from the mail.", source="mail")
    estate_log.append(tmp_path, "fox", "build", "A public build.")
    out = estate_log_tool.make_tool(tmp_path, "oracle").fn(action="read", limit=100)
    assert "A public build." in out
    assert "A secret from the mail." not in out


def test_the_tool_is_in_alfreds_registry(tmp_path):
    from estate.tools import build_registry

    settings = SimpleNamespace(home=tmp_path, apple_calendar=False, google_calendar=False,
                               google_calendar_id="primary", experimental=False,
                               apple_tools=False, gh_tool=False)
    reg = build_registry(sqlite3.connect(":memory:"), settings)
    tool = reg.get("estate_log")
    assert tool is not None and len(tool.description) < 300
    reg.execute("estate_log", {"action": "append", "kind": "fact", "summary": "Via the registry."})
    assert estate_log.read(tmp_path, "owner")[0]["agent"] == "alfred"
