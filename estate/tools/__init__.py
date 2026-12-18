"""The agent's tools. Flagship-task tools (calendar/notes/messages), memory
self-management (manage_memory/update_soul/create_skill), and opt-in adapters:
Apple ecosystem (ESTATE_APPLE_TOOLS=1) and MCP servers (.estate/mcp.json)."""

from __future__ import annotations

import sqlite3

from estate.config import Settings
from estate.tools import (
    calendar,
    disk,
    fox_desk,
    memory_admin,
    messages,
    notes,
    own_work,
    read_page,
    results,
    route_switch,
    search,
    weather,
)
from estate.tools.registry import ToolRegistry


def build_registry(conn: sqlite3.Connection, settings: Settings, memory=None) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        calendar.make_tool(
            conn,
            settings.home,
            apple_calendar=settings.apple_calendar,
            google_calendar=settings.google_calendar,
            google_calendar_id=settings.google_calendar_id,
        )
    )
    # Read side: "what's on my calendar?" — one tool across every connected
    # source (Google when signed in, plus alfred's own), so the model never has
    # to guess which calendar the user meant.
    registry.register(calendar.make_list_tool(conn, settings.home))
    registry.register(notes.make_tool(conn, memory))
    registry.register(messages.make_tool(settings.home))
    # Web search — pairs with create_event for the multi-tool loop demo
    # ("find the World Cup games left and add them to my calendar").
    registry.register(search.make_tool(settings.home))
    # Weather from Open-Meteo: no key, real numbers, no search credit spent.
    registry.register(weather.make_tool())
    # The page behind a search result; a link Alfred composed himself waits for
    # approval (estate/tools/read_page.py, approvals.LINK_TOOLS).
    registry.register(read_page.make_tool())
    # Plan or API: Alfred switches himself when Vinay asks (estate/tools/route_switch.py).
    registry.register(route_switch.make_tool())
    registry.register(route_switch.make_model_tool())
    # A tool result over 6000 characters is saved to a file; this pages
    # through it (estate/tools/results.py, decision 0010).
    registry.register(results.make_tool(settings.home))
    # Decision 0027: what Alfred built, from his journal and decisions, never
    # from the owner's memory (estate/tools/own_work.py).
    registry.register(own_work.make_tool(settings.home))
    # Decision 0078: Alfred passes a build to Fox when asked, forwards Fox's
    # report word for word and reads the job board. He never builds.
    registry.fox_turn = fox_desk.Turn()
    for t in fox_desk.make_tools(settings.home, registry.fox_turn):
        registry.register(t)
    # Decision 0105: Donna's brief, as data, and research requests to her.
    from estate.runtime.oracle import handoff, requests

    registry.register(handoff.brief_tool(settings.home, registry.fox_turn))
    for t in requests.tools(settings.home, "alfred"):
        registry.register(t)
    # Decision 0120: the Commissioner's verdicts, read only and as data.
    from estate.tools import gordon_verdicts

    registry.register(gordon_verdicts.make_tool(settings.home))
    # Decision 0215: the Estate log, read and appended as Alfred; the agent is
    # bound here, never taken from the model's arguments.
    from estate.tools import estate_log_tool

    registry.register(estate_log_tool.make_tool(settings.home, "alfred"))
    # Decision 0064: what fills the Mac (a read), and a move to the Bin (a
    # write the owner approves as one batch with its total size).
    registry.register(disk.make_report_tool(settings.home))
    registry.register(disk.make_trash_tool(settings.home))

    # Memory self-management — the agent can correct/forget memory, learn rules,
    # and author its own skills (feels like a personal agent, not a black box).
    if memory is not None:
        registry.register(memory_admin.make_manage_memory_tool(memory))
        # decision 0019: the model can look when the retrieval gate did not
        registry.register(memory_admin.make_search_memory_tool(memory))
        registry.register(memory_admin.make_update_soul_tool(settings))
        registry.register(memory_admin.make_create_skill_tool(settings, memory))
        # decision 0021: a skill changes by named bullets
        registry.register(memory_admin.make_edit_skill_tool(settings, memory))

    # Experimental tools — off by default; opt in with ESTATE_EXPERIMENTAL=1.
    # The terminal (run_command) is live; browser/cron are still skeletons
    # that report "coming soon". delegate_task went in decision 0072.
    #
    # Trust settings.experimental ALONE. load_settings() already defaults it from
    # ESTATE_EXPERIMENTAL, so re-checking the env here would let the global switch
    # override an explicit False. Once the dashboard could write
    # ESTATE_EXPERIMENTAL=1, that OR silently forced these tools into turns
    # that had asked for it to be off.
    if getattr(settings, "experimental", False):
        from estate.tools import experimental

        for t in experimental.make_tools(settings):
            registry.register(t)

    # Apple ecosystem readers/writers (opt-in; first use triggers macOS prompts).
    if settings.apple_tools:
        from estate.tools import apple

        for t in apple.make_tools():
            registry.register(t)

    # Read-only GitHub via the gh CLI (opt-in; uses gh's own auth, no token here).
    if getattr(settings, "gh_tool", False):
        from estate.tools import github

        registry.register(github.make_tool(default_repo=getattr(settings, "gh_repo", "")))

    # Gmail, read-only (decision 0007): only once `estate connect gmail` has
    # left a token.
    from estate.tools import gmail

    # Not connected: one gmail_setup tool says how (decision 0172).
    for t in (gmail.make_tools(settings.home) if gmail.is_connected(settings.home)
              else gmail.unavailable_tools()):
        registry.register(t)

    # iMessage, read-only (decision 0059): only when chat.db can be read,
    # which needs Full Disk Access.
    from estate.tools import imessage

    # Without it, one imessage_setup tool names the permission (decision 0172).
    for t in imessage.make_tools() if imessage.readable() else imessage.unavailable_tools():
        registry.register(t)

    # WhatsApp, read-only (decision 0060): only when WhatsApp Desktop's
    # ChatStorage.sqlite can be read, which also needs Full Disk Access.
    from estate.tools import whatsapp

    for t in whatsapp.make_tools() if whatsapp.readable() else whatsapp.unavailable_tools():
        registry.register(t)

    # MCP servers (opt-in via .estate/mcp.json).
    mcp_config = settings.home / "mcp.json"
    if mcp_config.exists():
        try:
            from estate.tools.mcp_client import MCPBridge

            bridge = MCPBridge(mcp_config)
            for t in bridge.start():
                registry.register(t)
            registry.mcp_bridge = bridge  # so Alfred.close() can stop the servers
        except ImportError:
            print("mcp.json found but the 'mcp' package is missing — pip install 'alfred[mcp]'")

    # Decision 0078: Alfred never holds one of Fox's tools, whoever offers it.
    for name in fox_desk.BUILDER_TOOLS:
        registry._tools.pop(name, None)
    return registry
