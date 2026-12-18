# 0100: Tools on demand in Alfred's chat turns

Date: 2026-12-11. Written by Claude Code, not Fox. Cut 3 of the context audit Mr Nair approved on 2026-12-10 ("yes let's build these other features and improve his context management"). The number skips ahead so it cannot collide with the Estate steps Fox is numbering the same night.

## Chosen

- **Five core tools keep their definitions in every call. Every other tool's definition loads when the model reaches for it.**
  - `app.CORE_TOOLS` names the five: `search_web`, `read_page`, `get_weather`, `search_memory`, `own_work`. They made 53 of the 66 tool calls in 104 chat turns (8 to 10 December). Twelve of the other sixteen were never called.
  - `plan_route.split_tools` puts the core on the `alfred` MCP server, which the options mark `alwaysLoad`, and the rest on a second server, `alfred_more`. Claude Code defers that server's tools: the model sees their names, and loads one definition with Claude Code's own ToolSearch tool before calling it.
  - Both servers run every call through the same registry and the same guards. `plan_route.tool_name` reads either prefix back to the registry's name, so the charter, the approval queue, the trace and the receipt see the same names as before.
  - The search itself is not asked of the hooks (`_letting_search`): it only loads a definition, and an enforced charter would refuse it as a tool outside the charter. The call that follows still passes every hook.
  - On the trace a search is its own `tool_search` event and one more `llm` call. It is not one of the turn's tool calls, so it stays out of the chat history's `[tools used: ...]` line and the receipt's tool list.
- **Workshop and Fox turns are unchanged.** They pass no core, so every definition is sent as before. The API route is unchanged.

## Measured

Live on the plan, Sonnet 5.5, the 21 tools and the system prompt of a real phone turn:

| Turn | Before | After |
|---|---|---|
| No tool ("Good evening, Alfred.") | 10,945 tokens, 1 call | 8,298 tokens, 1 call |
| A core tool (weather) | 22,034 tokens, 2 calls | 16,740 tokens, 2 calls |
| A deferred tool (calendar) | 22,011 tokens, 2 calls | 25,798 tokens, 3 calls |

A turn with no tool or a core tool sends 24% less. A turn that needs a deferred tool sends 17% more and takes about one second longer, for the extra call.

## Why

A tool definition rides on every model call of every turn, used or not. 55 of the 104 chat turns called no tool. Paying 2,650 tokens on every call to save one second on the rare turn that needs a rare tool is the wrong trade.

## Second choice

- **Defer every tool.** It saves about 4,000 tokens a call, not 2,650, but then a weather or search question also pays the extra call, and on a phone call that second is heard.
- **Mark single tools always loaded through the tool's `_meta`.** Claude Code reads `anthropic/alwaysLoad` there, but the SDK's `create_sdk_mcp_server` only writes one `_meta` key of its own, so it would need a patch to a private function. The server-level `alwaysLoad` is a config field.

## Not done

- The core is a constant. If his habits change (calendar and mail once Google is connected), read the tool counts again and move tools in or out.
- The API route could defer tools the same way with `defer_loading`. It is not his default route, so it waits.
