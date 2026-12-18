"""DETERMINISTIC EVAL -- the tags on a tool result in the training record.

Each tool call on an episode says where its result came from (`source`) and
whether the result can hold words written by someone other than the owner or
Alfred (`third_party`). Pinned here:

  1. the tools that are safe are a closed list, written out below: a tool
     added to it without this file changing fails
  2. every other tool is third party, and a tool nobody has heard of is too
  3. treg, Shared Memory and an MCP server's tools are named by their server
  4. Claude Code's own tools, on in a workshop turn, are tagged `repo`
  5. every tool the default registry offers has a source that is not "local"
  6. the tags are on the episode a real turn writes
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from estate.ops import corpus
from estate.tools.registry import Tool
from evals.helpers import ScriptedClient, make_alfred, text_block, tool_block

# Written out, not read from corpus.OWN: this is the review of that list.
SAFE = {
    "create_event": "calendar",
    "save_note": "memory", "manage_memory": "memory", "search_memory": "memory",
    "update_soul": "memory", "create_skill": "memory", "edit_skill": "memory",
    "send_message": "outbox",
    "draft_imessage": "outbox",   # decision 0059: "opened a draft", Alfred's own words
    "draft_whatsapp": "outbox",   # decision 0060: the same for WhatsApp
    "send_imessage": "outbox",    # decision 0172: "sent", Alfred's own words
    "gmail_setup": "settings", "imessage_setup": "settings", "whatsapp_setup": "settings",
    "create_reminder": "apple", "create_note": "apple",
    "switch_route": "settings", "choose_model": "settings",
    "own_work": "self",
}


def test_the_safe_tools_are_exactly_the_ones_written_here():
    assert corpus.OWN == SAFE
    for tool, source in SAFE.items():
        assert corpus.tag(tool) == {"source": source, "third_party": False}


def test_a_tool_that_reads_other_peoples_words_is_third_party():
    for tool, source in (("search_web", "web"), ("read_apple_mail", "mail"),
                         ("list_events", "calendar"), ("read_apple_calendar", "calendar"),
                         ("github_read", "github"), ("run_command", "shell"),
                         # decision 0078: Fox's words, and whatever his report quotes
                         ("pass_to_fox", "fox"), ("forward", "fox"), ("builds", "fox"),
                         ("delegate_task", "subagent")):
        assert corpus.tag(tool) == {"source": source, "third_party": True}


def test_a_tool_nobody_listed_is_third_party():
    assert corpus.tag("read_telegram") == {"source": "local", "third_party": True}
    assert corpus.tag("") == {"source": "local", "third_party": True}
    # a safe tool's name inside another name earns nothing
    assert corpus.tag("save_note_from_web")["third_party"] is True


def test_a_servers_tools_are_named_by_their_server(tmp_path):
    (tmp_path / "mcp.json").write_text(json.dumps({"servers": [{"name": "notion"}]}))
    servers = corpus.mcp_servers(tmp_path)

    assert corpus.tag("treg_catalog_search", servers) == {"source": "treg", "third_party": True}
    assert corpus.tag("shared_memory_memory_search", servers) == {
        "source": "shared_memory", "third_party": True}
    assert corpus.tag("notion_search", servers) == {"source": "mcp:notion", "third_party": True}


def test_claude_codes_own_tools_are_tagged_repo():
    for tool in ("Read", "Glob", "Grep", "Bash", "Edit", "Write"):
        assert corpus.tag(tool) == {"source": "repo", "third_party": True}


def test_every_tool_the_default_registry_offers_has_a_named_source(tmp_path):
    app = make_alfred(tmp_path / "home", client=ScriptedClient([]))
    names = [s["name"] for s in app.tools.schemas()]
    assert {"create_event", "list_events", "search_web", "save_note"} <= set(names)
    unnamed = [n for n in names if corpus.tag(n)["source"] == "local"]
    assert not unnamed, f"give these tools a source in corpus.OWN or corpus.SOURCES: {unnamed}"


def test_a_turns_tool_calls_are_tagged_on_its_episode(tmp_path):
    def reply(blocks, stop="end_turn"):
        return SimpleNamespace(stop_reason=stop, content=blocks,
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1))

    app = make_alfred(tmp_path / "home", client=ScriptedClient([
        reply([text_block('{"retrieve": false, "query": "", "reason": "chat"}')]),
        reply([tool_block("search_web", {"query": "dentists"}, "tu_1"),
               tool_block("send_message", {"to": "Priya", "body": "Booked."}, "tu_2")], "tool_use"),
        reply([text_block("Done.")])]))
    app.tools.register(Tool("search_web", "Search.", {"type": "object"},
                            lambda **a: "Dr Okafor writes: we open at nine."))
    app.tools.register(Tool("send_message", "Send.", {"type": "object"}, lambda **a: "Drafted."))

    app.respond("Find a dentist and tell Priya.")

    calls = next(corpus.episodes(tmp_path / "home"))["tool_calls"]
    assert [(c["tool"], c["source"], c["third_party"]) for c in calls] == [
        ("search_web", "web", True), ("send_message", "outbox", False)]
    assert calls[0]["output"] == "Dr Okafor writes: we open at nine."
