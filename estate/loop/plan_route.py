"""The plan route: a turn that runs on a Claude subscription, not the API.

`ESTATE_PROVIDER=claude-plan` hands each turn to the Claude Agent SDK
(`claude-agent-sdk`, the `[plan]` extra) in place of estate/loop/agent.py.
The SDK runs Claude Code as a subprocess. Its environment has
ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN set to empty, so Claude Code uses
the account `claude /login` signed in to, and the turn is billed to the plan.
Every other provider, `anthropic` included, still runs run_loop as before.

Alfred still owns everything around the model:

  - the system prompt: app.py builds it with session.build_system (gate,
    memory, skills), and the recent chat is appended to it here
  - the tools: the registry is offered as one in-process MCP server named
    `alfred`. Claude Code's own tools (Bash, Read, Edit...) are switched off,
    and no user, project or local Claude Code settings are loaded. The one
    exception is a workshop turn (estate/runtime/workshop.py), which switches
    some of them on inside a separate worktree, behind its own hook.
  - the charter guard, as a PreToolUse hook that denies a call
    (charter_guard.pre_tool_use)
  - the trace: the SDK's messages are reported as the loop's `llm` and `tool`
    events, so the receipt, the usage ledger and Interchange read a plan turn
    like any other. turn_end is written by the tracer, as for every turn.

The small-model calls around a turn (the retrieval gate, consolidation, the
report check, triage) go through PlanClient.messages.create, which answers in
the Messages API's shape, so they are on the plan too.

The SDK is imported only when a plan call runs. The evals pass PlanClient a
scripted `query` and stand-in message classes, so they need neither the SDK
nor a network.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

PROVIDER = "claude-plan"
SERVER = "alfred"
# Claude Code names a tool from an MCP server mcp__<server>__<tool>.
PREFIX = f"mcp__{SERVER}__"
# Tools on demand (2026-12-11): a turn that names its core tools keeps those
# loaded on SERVER and puts the rest on MORE, which Claude Code defers: the
# model sees their names, and loads one definition with TOOL_SEARCH when it
# reaches for it. Measured on 21 tools: 5,250 tokens a call down to 2,620.
MORE = "alfred_more"
MORE_PREFIX = f"mcp__{MORE}__"
TOOL_SEARCH = "ToolSearch"
# Blanked in the SDK's subprocess so Claude Code cannot bill an API account.
BLANKED = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
STOP_POLL = 0.25   # seconds between checks for the Stop button
INSTALL = "ESTATE_PROVIDER=claude-plan needs the plan extra: uv sync --extra plan"


def route_of(provider: str) -> str:
    """The receipt's `route`: "plan" for a turn billed to the subscription,
    "api" for every other provider."""
    return "plan" if provider == PROVIDER else "api"


def sdk_env() -> dict[str, str]:
    """What the SDK lays over this process's environment for its subprocess."""
    return {name: "" for name in BLANKED}


def available() -> bool:
    return importlib.util.find_spec("claude_agent_sdk") is not None


def tool_name(sdk_name: str) -> str:
    """The registry name for a tool name Claude Code reports."""
    return sdk_name.removeprefix(PREFIX).removeprefix(MORE_PREFIX)


def _kind(obj) -> str:
    # The SDK's message and block classes are matched by name, so this module
    # never imports the SDK to read its messages.
    return type(obj).__name__


def _text(content) -> str:
    """The text of a Messages-shaped `content`: a string or a list of blocks."""
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
        elif getattr(block, "type", None) == "text":
            parts.append(getattr(block, "text", ""))
    return "\n".join(parts)


def transcript(messages: list[dict]) -> str:
    """Earlier messages as text, for a prompt that carries only one."""
    names = {"user": "User", "assistant": "Alfred"}
    return "\n\n".join(f"{names.get(m.get('role'), m.get('role'))}: {_text(m.get('content'))}"
                       for m in messages)


def _usage(usage: dict | None) -> dict:
    """{"in", "out"} from the SDK's usage dict. Claude Code caches its prompt,
    so "in" counts cached and uncached input together, as the loop's does.
    "cached" is the part of "in" read back from the cache (2026-12-11: a
    long build re-reads its whole context on every call, so "in" alone made
    Fox look like 470M tokens a day when most of it was cache reads)."""
    usage = usage or {}
    n_in = sum(int(usage.get(k) or 0) for k in
               ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    out = {"in": n_in, "out": int(usage.get("output_tokens") or 0)}
    if cached := int(usage.get("cache_read_input_tokens") or 0):
        out["cached"] = cached
    return out


def _run(make_coro):
    """Run one coroutine to the end from synchronous code. A turn runs in a
    gateway's worker thread, where no event loop is running; a caller already
    inside one gets a thread of its own."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(make_coro())
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(make_coro())).result()


SUBAGENT_TOOL = "Agent"   # Claude Code's tool that hands a task to a subagent


def options(*, model: str, system: str, max_turns: int, cwd=None, server=None,
            more=None,
            allowed: tuple[str, ...] = (), hooks: dict | None = None,
            builtin: tuple[str, ...] = (), agents: dict | None = None,
            think: bool = True, env: dict[str, str] | None = None):
    """ClaudeAgentOptions for one plan call: Alfred's prompt and tools only.
    `builtin` switches on Claude Code's own tools by name, for a workshop
    turn (estate/runtime/workshop.py), whose hook checks every call.
    `agents` names subagents the turn may hand work to, as AgentDefinition
    fields; giving any switches on the Agent tool. `think=False` turns
    extended thinking off: a one-off call (the gate, consolidation) asks
    for none on the API route, and Claude Code thinks unless told not to.
    `env` is laid over the subprocess's environment after the blanked keys,
    for a setting Claude Code only reads there (workshop.desk_env).
    `more` is a second MCP server whose tools load on demand; with it,
    `server`'s tools are marked always loaded (see MORE above)."""
    from claude_agent_sdk import (  # noqa: PLC0415 -- the [plan] extra
        AgentDefinition,
        ClaudeAgentOptions,
    )

    builtin = (*builtin, SUBAGENT_TOOL) if agents else tuple(builtin)
    return ClaudeAgentOptions(
        model=model or None,
        system_prompt=system or "",
        tools=list(builtin),           # none, so no Bash, Read, Edit... except in a workshop turn
        allowed_tools=[*allowed, *builtin],   # run without a prompt; the hook can still deny
        agents={name: AgentDefinition(**spec) for name, spec in agents.items()} if agents else None,
        mcp_servers=({SERVER: {**server, "alwaysLoad": True}, MORE: more} if more is not None
                     else {SERVER: server} if server is not None else {}),
        strict_mcp_config=True,        # no MCP servers from Claude Code's own config
        setting_sources=[],            # no user/project settings, hooks or CLAUDE.md
        hooks=hooks,
        max_turns=max_turns,
        # the stream's message_delta carries each call's final output count;
        # the AssistantMessages carry only an early snapshot of it
        include_partial_messages=True,
        # 2026-12-08: left on, Haiku thought for 5,000 tokens before each
        # consolidation, and the chat waited about a minute for its `done`.
        **({} if think else {"thinking": {"type": "disabled"}}),
        env={**(env or {}), **sdk_env()},   # the keys stay blank whatever `env` holds
        cwd=str(cwd) if cwd else None,
    )


class PlanClient:
    """The model client for ESTATE_PROVIDER=claude-plan.

    `messages.create` answers a one-off call (the gate, consolidation...) in
    the Messages API's shape. A full turn goes through run_turn below, which
    app.py calls in place of run_loop. `query` is the SDK's query function;
    the evals pass a scripted one."""

    def __init__(self, query=None, cwd=None) -> None:
        self._query = query
        self.cwd = cwd
        self.messages = SimpleNamespace(create=self._create)

    @property
    def query(self):
        if self._query is None:
            from claude_agent_sdk import query  # noqa: PLC0415 -- the [plan] extra
            self._query = query
        return self._query

    def _create(self, *, model: str = "", messages: list[dict], system=None,
                max_tokens: int | None = None, **_ignored):
        # max_tokens and the API's other knobs have no Claude Code equivalent.
        *before, last = messages
        prompt = _text(last.get("content"))
        if before:
            prompt = f"{transcript(before)}\n\nUser: {prompt}"
        opts = options(model=model, system=_text(system) if system else "",
                       max_turns=1, cwd=self.cwd, think=False)

        async def call():
            texts, result = [], None
            async for message in self.query(prompt=prompt, options=opts):
                if _kind(message) == "AssistantMessage":
                    texts += [b.text for b in message.content if _kind(b) == "TextBlock"]
                elif _kind(message) == "ResultMessage":
                    result = message
            return texts, result

        texts, result = _run(call)
        _raise_on_error(result)
        text = result.result if isinstance(getattr(result, "result", None), str) else "".join(texts)
        usage = _usage(getattr(result, "usage", None))
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=text)],
            stop_reason=getattr(result, "stop_reason", None) or "end_turn",
            usage=SimpleNamespace(input_tokens=usage["in"], output_tokens=usage["out"]),
            model=model)


def _raise_on_error(result) -> None:
    if result is None:
        raise RuntimeError("Claude plan call ended without a result")
    if getattr(result, "is_error", False) and result.subtype != "error_max_turns":
        detail = "; ".join(getattr(result, "errors", None) or []) or result.subtype
        raise RuntimeError(f"Claude plan call failed: {detail}")


# ---- one full turn ---------------------------------------------------------

def call_tool(tools, name: str, args: dict, notify, ran: list) -> dict:
    """Run one of Alfred's tools for Claude Code, as the MCP handler does.
    `tools` is the registry, or the charter's GuardedTools in front of it,
    so a call the hook somehow let through is still refused. What ran is
    noted in `ran` for the turn's `tool` event."""
    started = time.perf_counter()
    output = tools.execute(name, args, notify=notify)
    ran.append((name, _args_key(args), output, int((time.perf_counter() - started) * 1000)))
    return {"content": [{"type": "text", "text": output}]}


def _args_key(args) -> str:
    return json.dumps(args, sort_keys=True, default=str)


class Some:
    """A registry's tools, cut to the ones `keep` says yes to, for one of
    the turn's two MCP servers. Every call still goes to the registry."""

    def __init__(self, tools, server: str, keep) -> None:
        self.tools, self.server, self.keep = tools, server, keep

    def schemas(self) -> list[dict]:
        return [s for s in self.tools.schemas() if self.keep(s["name"])]

    def execute(self, name: str, args: dict, notify=None) -> str:
        return self.tools.execute(name, args, notify=notify)


def mcp_server(tools, notify, ran: list):
    """Alfred's tools as one in-process MCP server, named SERVER unless
    `tools` names its own (Some)."""
    from claude_agent_sdk import SdkMcpTool, create_sdk_mcp_server  # noqa: PLC0415

    def wrap(schema: dict) -> SdkMcpTool:
        name = schema["name"]

        async def handler(args: dict) -> dict:
            # Synchronous on purpose: the tool runs on this turn's thread, which
            # owns the SQLite connection, and Claude Code waits for it anyway.
            return call_tool(tools, name, args, notify, ran)

        return SdkMcpTool(name=name, description=schema.get("description", ""),
                          input_schema=schema.get("input_schema") or {"type": "object"},
                          handler=handler)

    return create_sdk_mcp_server(getattr(tools, "server", SERVER),
                                 tools=[wrap(s) for s in tools.schemas()])


def split_tools(tools, core) -> tuple[object, object | None, tuple[str, ...]]:
    """The tools for SERVER, the tools for MORE (or None), and the names
    Claude Code may call. With no `core`, or nothing outside it, SERVER has
    every tool and each definition is sent on every call, as before.
    Otherwise SERVER keeps the core and MORE holds the rest, which Claude
    Code defers behind TOOL_SEARCH."""
    names = [s["name"] for s in tools.schemas()]
    core = set(names) & set(core or ())
    if not core or len(core) == len(names):
        return tools, None, tuple(PREFIX + n for n in names)
    return (Some(tools, SERVER, lambda n: n in core),
            Some(tools, MORE, lambda n: n not in core),
            tuple((PREFIX if n in core else MORE_PREFIX) + n for n in names))


def _letting_search(hook):
    """`hook`, never asked about TOOL_SEARCH. It only loads a definition;
    the call that follows still passes every hook. An enforced charter
    would refuse it as a tool outside the charter."""
    async def let(input_data: dict, tool_use_id, context) -> dict:
        if input_data.get("tool_name") == TOOL_SEARCH:
            return {}
        return await hook(input_data, tool_use_id, context)
    return let


def _noting(hook, ran: list):
    """`hook`, with each call it denies noted in `ran` with its refusal, so
    the turn's `tool` event shows the refusal text the API route's would."""
    async def noted(input_data: dict, tool_use_id, context) -> dict:
        answer = await hook(input_data, tool_use_id, context)
        reason = (answer.get("hookSpecificOutput") or {}).get("permissionDecisionReason")
        if reason:
            ran.append((tool_name(input_data.get("tool_name", "")),
                        _args_key(input_data.get("tool_input") or {}), reason, 0))
        return answer
    return noted


def pre_tool_use(hook) -> dict:
    """The `hooks` option that runs `hook` before every tool call."""
    from claude_agent_sdk import HookMatcher  # noqa: PLC0415 -- the [plan] extra

    # on_failure "block": a hook that raises denies the call rather than
    # letting it through
    return {"PreToolUse": [HookMatcher(hooks=[hook], on_failure="block")]}


def post_tool_use(hooks: dict | None, post) -> dict | None:
    """`hooks` with `post` added to run after every tool call (decision
    0080: it labels web text as data). Unchanged when there is no `post`."""
    if post is None:
        return hooks
    from claude_agent_sdk import HookMatcher  # noqa: PLC0415 -- the [plan] extra

    return {**(hooks or {}), "PostToolUse": [HookMatcher(hooks=[post])]}


class Trace:
    """Reads the SDK's messages as the loop's events, in the order they come.

    Claude Code sends one AssistantMessage per content block, all with the
    model call's message id, so one `llm` event is sent per id, when the next
    message arrives. Its input tokens are the message's; its output tokens
    are the stream's message_delta count, since the messages carry only an
    early snapshot. A `tool` event is sent when the tool's result arrives,
    with the output the registry (or the charter's refusal) returned."""

    def __init__(self, notify, ran: list, stream: bool = False, cap: int = 0) -> None:
        from estate.loop.agent import LoopResult  # noqa: PLC0415 -- avoids a cycle

        self.notify, self.ran, self.stream = notify, ran, stream
        self.cap = cap             # the turn's step limit, shown with each step
        self.result = LoopResult(reply="")
        self.final = None          # the ResultMessage
        self._call = None          # the model call not yet reported
        self._uses: dict[str, dict] = {}
        self._text: list[str] = []
        self._streaming = None     # the message id the stream is on
        self._out: dict[str, int] = {}
        self._stop: dict[str, str] = {}
        self._partial: list[str] = []   # the streamed text of the call in progress
        self._subagents: dict[str, str] = {}   # Agent tool-use id -> subagent name
        self._sub_seen: set = set()            # subagent message ids already counted
        self._sub_last: dict[str, int] = {}    # Agent tool-use id -> out of its last counted call
        self._reported: set = set()            # model calls whose llm event is sent

    def read(self, message) -> None:
        kind = _kind(message)
        if kind == "StreamEvent":
            self._delta(message.event)
        elif kind == "AssistantMessage":
            if getattr(message, "parent_tool_use_id", None):
                self._subagent_call(message)
                return
            key = getattr(message, "message_id", None) or id(message)
            if key in self._reported:
                # The rest of a model call already reported: a tool result
                # arrived between its blocks (Claude Code runs a tool while
                # the call is still writing). Its blocks count; the call
                # does not count again (2026-12-11: one job logged 122 calls
                # for 48, and the ledger read 2.5 times too high).
                self._blocks(message, late=True)
                return
            if self._call is not None and self._call["id"] != key:
                self._flush()
            if self._call is None:
                self._text = []
            self._call = {"id": key, "model": message.model, "usage": message.usage,
                          "stop_reason": getattr(message, "stop_reason", None)}
            self._blocks(message)
        elif kind == "UserMessage":
            if getattr(message, "parent_tool_use_id", None):
                return   # a subagent's tool result: its own steps, not the turn's
            self._flush()
            if isinstance(message.content, list):
                for block in message.content:
                    if _kind(block) == "ToolResultBlock":
                        self._subagent_final(block, getattr(message, "tool_use_result", None))
                        self._tool(block)
        elif kind == "SystemMessage":
            # Claude Code tidied the conversation into a summary (a build
            # turn past workshop.DESK_TOKENS). The summary is a model call
            # of its own that no AssistantMessage reports: `pre_tokens` is
            # what it read, and the ledger counts that.
            if getattr(message, "subtype", "") == "compact_boundary":
                meta = (getattr(message, "data", None) or {}).get("compact_metadata") or {}
                self.notify("compact", {"pre_tokens": int(meta.get("pre_tokens") or 0),
                                        "trigger": meta.get("trigger") or "",
                                        "iteration": self.result.iterations})
        elif kind == "ResultMessage":
            self._flush()
            self.final = message

    def _blocks(self, message, late: bool = False) -> None:
        """The text and tool calls of one AssistantMessage. `late` blocks
        belong to a call already reported, so their step is that call's."""
        for block in message.content:
            if _kind(block) == "TextBlock":
                self._text.append(block.text)
            elif _kind(block) == "ToolUseBlock":
                self._uses[block.id] = {"tool": tool_name(block.name), "args": block.input,
                                        "at": time.perf_counter()}
                if block.name == SUBAGENT_TOOL or block.name == "Task":
                    self._subagents[block.id] = str((block.input or {}).get("subagent_type")
                                                    or "subagent")
                # The tool starts now and its "tool" event comes when it
                # ends, which for a test run can be minutes. "step" lets
                # the chat say what is running meanwhile.
                if block.name != TOOL_SEARCH:   # not a step the chat names
                    self.notify("step", {"tool": tool_name(block.name), "args": block.input,
                                         "iteration": self.result.iterations + (0 if late else 1),
                                         "max_iterations": self.cap})

    def _subagent_call(self, message) -> None:
        """Decision 0080: a subagent's model call is not one of the turn's
        steps, but its tokens are spent: a "subagent_llm" event carries them
        to usage.jsonl under the subagent's name. Each message id counts once."""
        key = getattr(message, "message_id", None) or id(message)
        if key in self._sub_seen or not getattr(message, "usage", None):
            return
        self._sub_seen.add(key)
        usage = _usage(message.usage)
        self._sub_last[message.parent_tool_use_id] = usage["out"]
        self.notify("subagent_llm", {
            "model": getattr(message, "model", ""), "usage": usage,
            "subagent": self._subagents.get(message.parent_tool_use_id, "subagent")})

    def _subagent_final(self, block, result) -> None:
        """A subagent's AssistantMessage carries its usage as the call began,
        so its output tokens read as a handful (about 8 a call on 55k in). The
        Agent tool's result holds the true usage of the subagent's last call;
        the difference is sent as one more "subagent_llm" with no input, so
        the ledger counts the summary it wrote."""
        tool_id = getattr(block, "tool_use_id", None)
        if tool_id not in self._sub_last or not isinstance(result, dict) \
                or not isinstance(result.get("usage"), dict):
            return
        final = int(result["usage"].get("output_tokens") or 0)
        missing = final - self._sub_last.pop(tool_id)
        if missing > 0:
            self.notify("subagent_llm", {
                "model": str(result.get("resolvedModel") or ""), "usage": {"in": 0, "out": missing},
                "subagent": self._subagents.get(tool_id, "subagent")})

    def _delta(self, event: dict) -> None:
        if not isinstance(event, dict):
            return
        kind = event.get("type")
        if kind == "message_start" and isinstance(event.get("message"), dict):
            self._streaming = event["message"].get("id")
            self._partial = []
        elif kind == "message_delta" and isinstance(event.get("usage"), dict):
            self._out[self._streaming] = int(event["usage"].get("output_tokens") or 0)
            delta = event.get("delta") if isinstance(event.get("delta"), dict) else {}
            if delta.get("stop_reason"):
                self._stop[self._streaming] = delta["stop_reason"]
        elif kind == "content_block_delta" and self.stream:
            delta = event.get("delta")
            if isinstance(delta, dict) and delta.get("type") == "text_delta":
                self._partial.append(delta.get("text", ""))
                self.notify("text", {"delta": delta.get("text", "")})

    def _flush(self) -> None:
        if self._call is None:
            return
        call, self._call = self._call, None
        self._reported.add(call["id"])
        self.result.iterations += 1
        usage = _usage(call["usage"])
        usage["out"] = self._out.get(call["id"], usage["out"])
        self.notify("llm", {"iteration": self.result.iterations, "model": call["model"],
                            "stop_reason": (self._stop.get(call["id"]) or call["stop_reason"]
                                            or "end_turn"),
                            "usage": usage})

    def _tool(self, block) -> None:
        use = self._uses.pop(block.tool_use_id, {"tool": "?", "args": {}})
        if use["tool"] == TOOL_SEARCH:
            # Loading a definition is on the trace as its own event, with
            # what was asked for. It is not one of the turn's tool calls:
            # those go into the chat history and the receipt.
            self.notify("tool_search", {"args": use["args"], "call_id": block.tool_use_id})
            return
        output, ms = None, 0
        key = (use["tool"], _args_key(use["args"]))
        for i, (name, args, out, took) in enumerate(self.ran):
            if (name, args) == key:
                output, ms = out, took
                del self.ran[i]
                break
        if output is None:   # neither ran nor refused by the charter
            # Claude Code ran it (Read, Bash, a subagent), so no handler of
            # ours timed it: the time from the model asking to the result
            # coming back is what the trace shows. It was 0 before, which
            # hid where a build's minutes went.
            if "at" in use:
                ms = int((time.perf_counter() - use["at"]) * 1000)
            content = block.content
            output = content if isinstance(content, str) else _text(content)
        event = {"tool": use["tool"], "args": use["args"], "output": output,
                 "call_id": block.tool_use_id, "duration_ms": ms}
        self.result.tool_calls.append(event)
        self.notify("tool", event)

    def finish(self):
        """The turn's LoopResult. A failed call raises, as a failed API call
        does in run_loop; hitting max_turns keeps what was written, like the
        loop's guardrail 2."""
        from estate.loop.agent import LIMIT_REPLY  # noqa: PLC0415

        self._flush()
        _raise_on_error(self.final)
        result, final = self.result, self.final
        if final.subtype == "error_max_turns":
            result.limit_reached = True
            result.reply = "".join(self._text) or LIMIT_REPLY
        else:
            result.reply = final.result if isinstance(final.result, str) else "".join(self._text)
        return result

    def stopped(self):
        """The turn's LoopResult when the person pressed Stop: what it wrote
        and ran before the stop, and a note saying it was stopped."""
        from estate.runtime import stop  # noqa: PLC0415

        self._flush()
        written = "".join(self._text)
        streamed = "".join(self._partial)   # a reply cut off mid-stream
        self.result.reply = stop.reply(streamed if len(streamed) > len(written) else written)
        self.notify("stopped", {"iterations": self.result.iterations,
                                "tools": len(self.result.tool_calls)})
        return self.result


def split_prompt(system: str, stable: int, history: list[dict], user_message: str) -> tuple[str, str]:
    """Decision 0081: the first `stable` characters of `system` stay the
    system prompt, the same every turn, so Claude Code's prompt cache reads
    it. The rest (memory, the clock...) and the conversation go before the
    message in the prompt. Measured on Opus 5.5: cache reads 0 -> 3,753
    tokens a turn, first word 2.1 s -> 1.8 s."""
    head, rest = system[:stable].rstrip(), system[stable:].strip()
    parts = []
    if history:
        parts.append(f"## The conversation so far\n\n{transcript(history)}")
    if rest:
        parts.append(f"## This turn's context\n\n{rest}")
    parts.append(f"## The message\n\n{user_message}")
    return head, "\n\n".join(parts)


def run_turn(client: PlanClient, *, model: str, system: str, history: list[dict],
             user_message: str, tools, max_iterations: int, notify, stream: bool = False,
             hook=None, cwd=None, builtin: tuple[str, ...] = (), should_stop=None,
             agents: dict | None = None, post_hook=None, stable: int | None = None,
             env: dict[str, str] | None = None, core: tuple[str, ...] = ()):
    """One turn on the plan: what run_loop does for the API route.

    `history` is the bounded chat window app.py would send the loop; it goes
    into the system prompt, since the SDK takes one prompt. `hook` is the
    charter's PreToolUse hook, or None when no enforced charter applies.
    `builtin` names Claude Code tools to switch on (a workshop turn only),
    and `agents` the read-only subagents it may hand work to.
    `should_stop`, when given, is polled while the turn runs; once it says
    yes the SDK query is cancelled, which ends Claude Code's subprocess, and
    the turn returns what it had (estate/runtime/stop.py).
    `core` names the tools whose definitions are sent on every call; the
    rest are loaded when the model asks for one (see MORE above)."""
    if stable is not None and 0 < stable <= len(system):
        system, user_message = split_prompt(system, stable, history, user_message)
    elif history:
        system = f"{system}\n\n## The conversation so far\n\n{transcript(history)}"
    ran: list = []
    first, rest, names = split_tools(tools, core)
    more = {}
    if rest is not None:
        more = {"more": mcp_server(rest, notify, ran)}
        builtin = (*builtin, TOOL_SEARCH)
        hook = _letting_search(hook) if hook is not None else None
    opts = options(model=model, system=system, max_turns=max_iterations, cwd=cwd,
                   server=mcp_server(first, notify, ran), allowed=names, **more,
                   hooks=post_tool_use(pre_tool_use(_noting(hook, ran)) if hook is not None else None,
                                       post_hook),
                   builtin=builtin, agents=agents, **({"env": env} if env else {}))
    trace = Trace(notify, ran, stream=stream, cap=max_iterations)

    async def read():
        async for message in client.query(prompt=user_message, options=opts):
            trace.read(message)

    async def turn() -> bool:
        if should_stop is None:
            await read()
            return False
        task = asyncio.ensure_future(read())
        while not task.done():
            await asyncio.wait({task}, timeout=STOP_POLL)
            if not task.done() and should_stop():
                # Cancelling the read closes the SDK's query, and with it the
                # transport, which terminates the Claude Code subprocess.
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                return True
        task.result()   # a failed read raises here, as it would unwatched
        return False

    if _run(turn):
        return trace.stopped()
    return trace.finish()


# ---- which models the plan offers -----------------------------------------
#
# Claude Code reports the models a signed-in account may use in its
# initialize reply (ClaudeSDKClient.get_server_info()["models"]), so the list
# is read from it rather than written down here. It costs no tokens. The last
# good list is kept in <home>/plan_models.json, so the dashboard has it at
# once after a restart, and a failed read still shows something.

MODELS_FILE = "plan_models.json"
MODELS_TTL = 600            # seconds a read list is reused
_models: dict = {"at": 0.0, "models": None, "error": None}


def _fetch_models() -> list[dict]:
    """The raw model entries Claude Code reports for this account."""
    from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient  # noqa: PLC0415

    opts = ClaudeAgentOptions(tools=[], setting_sources=[], env=sdk_env())

    async def read():
        async with ClaudeSDKClient(options=opts) as client:
            info = await client.get_server_info()
        return (info or {}).get("models") or []

    return _run(read)


def parse_models(raw: list[dict]) -> list[dict]:
    """One entry per model id, in Claude Code's order. `main` marks the models
    it offers up front (the rest it lists under "more"); `alias` is its short
    name for one, such as opus."""
    out: dict[str, dict] = {}
    for m in raw or []:
        mid = m.get("resolvedModel") or m.get("value") or ""
        if not mid:
            continue
        alias = m.get("value") if m.get("value") not in (mid, "default") else ""
        if mid in out:
            out[mid]["alias"] = out[mid]["alias"] or alias
            if m.get("value") != "default" and out[mid].get("from_default"):
                out[mid]["name"] = m.get("displayName") or mid   # "Opus 5.5", not "Default"
                out[mid].pop("from_default")
            continue
        out[mid] = {"id": mid, "name": m.get("displayName") or mid, "alias": alias,
                    "main": not m.get("overflow"), "plan": True,
                    "description": m.get("description") or ""}
        if m.get("value") == "default":
            out[mid]["from_default"] = True
    return list(out.values())


def cached_models(home) -> list[dict] | None:
    """The last list read, without asking Claude Code: from memory, else from
    the file a previous read left. None when nothing was ever read."""
    if _models["models"] is not None:
        return _models["models"]
    try:
        return json.loads((home / MODELS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def list_models(home, *, use_cache: bool = True, fetch=None) -> dict:
    """{"models", "listed", "error"}: the models this plan can use."""
    if use_cache and _models["models"] is not None and time.time() - _models["at"] < MODELS_TTL:
        return {"models": _models["models"], "listed": True, "error": None}
    try:
        models = parse_models((fetch or _fetch_models)())
        if not models:
            raise RuntimeError("Claude Code listed no models")
    except Exception as exc:   # not signed in, not installed, timed out...
        saved = cached_models(home) or []
        return {"models": saved, "listed": False, "error": f"{type(exc).__name__}: {exc}"}
    _models.update(at=time.time(), models=models, error=None)
    try:
        (home / MODELS_FILE).write_text(json.dumps(models, indent=1), encoding="utf-8")
    except OSError:
        pass
    return {"models": models, "listed": True, "error": None}
