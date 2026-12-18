"""The training record: one episode per turn, kept whole, on this machine.

Every turn appends one JSON line to <home>/corpus/YYYY-MM.jsonl. The line is
in the chat fine-tuning format (`messages` and `tools`), with the turn's
route, model, tokens and time beside them, every model call with its whole
request and response under `calls`, and every tool call with its whole output
under `tool_calls`. docs/decisions/0002-training-record.md says why the
design is this one.

How a turn is observed. Nothing here builds a request or runs a tool. app.py
makes one `Episode` per turn and hands it four things to watch:

  the loop's calls   `Episode.wrap(client)` returns a client whose
                     `messages.create` and `messages.stream` pass every
                     argument to the real client unchanged and keep a copy
                     (evals/deterministic/test_corpus_episode.py).
  the side calls     the gate, consolidation, triage, the quick reply and the
                     report check go through `metered()` in tracing.py, which
                     reports each to `Episode.side_call`.
  the tool calls     `Episode.observe` is one of the turn's observers, so it
                     is sent the `tool` and `llm` events the loop sends.
  the prompt         `Episode.begin` is told the system prompt, the chat
                     window and the tools just before the loop starts.

On the plan route (estate/loop/plan_route.py) Claude Code makes the model
calls, so there is no request to copy. `Episode.plan_client(client)` returns
a client whose `query` hands the plan route every message the Claude Agent
SDK yields, unchanged and in order, and keeps a copy under `sdk`. The decision
record lists what the SDK does not yield, which no episode can hold.

Nothing in an episode is trimmed or redacted. The record holds the owner's
messages and whatever the tools returned, so it stays in <home>/corpus (mode
700, files 600) and this module imports nothing that can send it anywhere.

A recorder that fails must never fail a turn: every method app.py calls
during a turn catches its own errors and logs them.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
import re
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from estate.loop.plan_route import tool_name
from estate.ops.manifest import normalise, plain
from estate.ops.observability import mcp_servers, tool_source

log = logging.getLogger(__name__)

SCHEMA = 1
FOLDER = "corpus"
INDEX = "index.jsonl"
MONTH_FILE = re.compile(r"\d{4}-\d{2}\.jsonl")
# The kinds of call the loop makes itself. Every other kind is a side call.
LOOP_KINDS = ("loop", "final")
NO_RESULT = "[no result recorded]"

_lock = threading.Lock()


def folder(home: Path) -> Path:
    """<home>/corpus, made on first use and readable by the owner only."""
    path = Path(home) / FOLDER
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def _append(path: Path, record: dict) -> None:
    """One JSON line added to `path`. Lines are only ever appended."""
    line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
    with _lock:
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(line)


def _lines(path: Path) -> Iterator[dict]:
    """Each JSON object in a .jsonl file. A missing file has none, and a line
    that is not a JSON object is skipped."""
    try:
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict):
                    yield record
    except OSError:
        return


def _safe(value):
    """A copy of `value` that is plain JSON and shares nothing with it."""
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def _obj(value) -> dict:
    """A provider object (a usage count, a content block) as a plain dict."""
    if value is None:
        return {}
    if isinstance(value, dict):
        return _safe(value)
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        return _safe(dump(mode="json", exclude_none=True))
    return _safe({k: v for k, v in vars(value).items() if not k.startswith("_")})


def _response(response) -> dict:
    """One model response, whole: every content block, why it stopped and
    the usage the provider reported."""
    out = {"content": [_safe(plain(b)) for b in (getattr(response, "content", None) or [])],
           "stop_reason": getattr(response, "stop_reason", None),
           "usage": _obj(getattr(response, "usage", None))}
    for key in ("id", "model"):
        if isinstance(getattr(response, key, None), str):
            out[key] = getattr(response, key)
    return out


def _as_function(schema: dict) -> dict:
    """One tool definition in the chat fine-tuning format."""
    function = {"name": schema.get("name", "")}
    if schema.get("description"):
        function["description"] = schema["description"]
    if schema.get("input_schema") is not None:
        function["parameters"] = schema["input_schema"]
    return {"type": "function", "function": function}


def _quietly(method):
    """`method`, with any error logged and swallowed: the recorder watches a
    turn and may never break one."""
    def run(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except Exception:
            log.exception("the training record missed a step of turn %s", self.id)
            return None
    run.__name__, run.__doc__ = method.__name__, method.__doc__
    return run


# ---- where a tool result came from, and whose words it holds ------------------
#
# Every tool call on an episode is tagged with a `source` and `third_party`:
# whether its output can hold words written by someone other than the owner
# or Alfred. The rule is a closed list. A tool in OWN returns only Alfred's
# own confirmation of what the owner asked for (or, for memory, sentences
# Alfred wrote himself). Every other tool is third party, a tool nobody has
# listed included, so an export leaves a new tool's results out until someone
# decides it belongs in OWN.

OWN = {
    "create_event": "calendar",
    "save_note": "memory", "manage_memory": "memory", "search_memory": "memory",
    "update_soul": "memory",
    "create_skill": "memory", "edit_skill": "memory",
    "send_message": "outbox",
    "draft_imessage": "outbox",   # Alfred's own "opened a draft" line (decision 0059)
    "draft_whatsapp": "outbox",   # the same for WhatsApp (decision 0060)
    "send_imessage": "outbox",    # Alfred's own "sent" line (decision 0172)
    # fixed text naming the owner's setup step (decision 0172)
    "gmail_setup": "settings", "imessage_setup": "settings", "whatsapp_setup": "settings",
    "create_reminder": "apple", "create_note": "apple",
    "switch_route": "settings", "choose_model": "settings",
    "own_work": "self",   # Alfred's own journal and decisions (decision 0027)
}
# Third-party tools with a better name for their source than "local".
SOURCES = {
    "list_events": "calendar", "read_apple_calendar": "calendar",
    "read_apple_mail": "mail", "list_mail": "mail", "read_mail": "mail",
    "list_imessages": "messages", "read_imessages": "messages",   # decision 0059
    "list_whatsapp": "messages", "read_whatsapp": "messages",     # decision 0060
    "search_web": "web",
    "read_page": "web",
    "get_weather": "weather",   # Open-Meteo's numbers and place names
    # file names on this Mac, chosen by whoever sent the file (decision 0064)
    "disk_report": "files", "move_to_trash": "files",
    # a long result another tool returned, read back from <home>/results/
    "read_result": "saved result",
    # Decision 0078: a brief, a report and the job board hold Fox's words, and
    # a report may quote what he read in the logs, so none of the three is OWN
    "pass_to_fox": "fox", "forward": "fox", "builds": "fox",
    # Decision 0105: what Donna read on the web, and requests filed with her
    "oracle_brief": "oracle", "ask_oracle": "oracle", "oracle_results": "oracle",
    "gordon_verdicts": "gordon",
    # Decision 0215: every agent's rows, some from private sources
    "estate_log": "estate log",
    "github_read": "github",
    "run_command": "shell",
    "delegate_task": "subagent",
    # Claude Code's own tools, on in a workshop turn: the repository's files
    # and git history, which hold other authors' words and names
    "Read": "repo", "Glob": "repo", "Grep": "repo", "Bash": "repo", "Edit": "repo", "Write": "repo",
}


# Decision 0003: the sources that hold someone else's email or messages. A
# fact written in a turn that read one is third party: the memory write that
# turn is tagged so, and the fact keeps the source as its `origin`. `messages`
# is the iMessage reader's (decision 0059).
CORRESPONDENCE = frozenset({"mail", "messages"})
# The tools that write a fact
MEMORY_WRITES = frozenset({"save_note", "manage_memory"})


def correspondence(tool: str) -> str:
    """The correspondence source a tool reads ("mail"), or ""."""
    source = SOURCES.get(tool, "")
    return source if source in CORRESPONDENCE else ""


def correspondence_tools() -> list[str]:
    """The tools that read someone else's email or messages."""
    return [name for name in SOURCES if correspondence(name)]


def tag(tool: str, servers: tuple[str, ...] | list[str] = ()) -> dict:
    """{"source", "third_party"} for one tool, by name. `servers` are the MCP
    server names in mcp.json, so a server's tools are tagged `mcp:<server>`."""
    if tool in OWN:
        return {"source": OWN[tool], "third_party": False}
    return {"source": SOURCES.get(tool) or tool_source(tool, servers), "third_party": True}


class Episode:
    """One turn, as it is recorded. app.py makes one per `respond()`."""

    def __init__(self, home: Path, user: str, *, source: str = "cli",
                 workshop: bool = False) -> None:
        self.home, self.user = Path(home), user
        self.source, self.workshop = source, workshop
        self.id = ""                      # the turn id, set once the tracer has made it
        self.started = datetime.now(UTC)
        self.month = datetime.now().strftime("%Y-%m")   # local, as the trace files are dated
        self._t0 = time.perf_counter()
        self.system = ""
        self.history: list[dict] = []
        self.tools: list[dict] = []
        self.context: dict[str, str] = {}
        self.calls: list[dict] = []
        self.tool_events: list[dict] = []
        self.usage: list[dict] = []
        self.reply: str | None = None
        self.error: str | None = None
        self.meta: dict = {}
        self.written = False
        # The plan route only: the query Alfred sent the SDK and every message
        # it yielded, and where in `calls` the turn's own model calls belong.
        self.sdk: dict | None = None
        self._sdk_at = 0

    # ---- what app.py tells the episode -------------------------------------

    @_quietly
    def begin(self, *, system: str, history: list[dict], tools: list[dict],
              builtin: tuple[str, ...] = ()) -> None:
        """The prompt the turn starts from: the system text, the earlier turns
        in the chat window and the tool definitions the model is offered.
        `builtin` names Claude Code's own tools, on in a workshop turn; the
        SDK does not expose their definitions, so they are listed by name."""
        self.system = system or ""
        self.history = [{"role": m.get("role"), "content": _text(m.get("content"))}
                        for m in history or []]
        self.tools = [_as_function(s) for s in tools or []]
        self.tools += [{"type": "function", "function": {"name": name}} for name in builtin]

    @_quietly
    def add_context(self, source: str, text: str) -> None:
        """Text a tagged source put into the system prompt (Shared Memory's
        pages on a research turn), kept so an export can cut it out again."""
        if text:
            self.context[source] = text

    @_quietly
    def finish(self, *, reply: str, route: str, meta: dict) -> None:
        """The reply the owner read and what the turn's chat row says of it."""
        self.reply = reply
        self.meta = {"route": route, **_safe(meta or {})}

    def failed(self, exc: BaseException) -> None:
        self.error = f"{type(exc).__name__}: {exc}"

    # ---- the observer: `tool` and `llm` events from the loop ----------------

    @_quietly
    def observe(self, kind: str, event: dict) -> None:
        if kind == "tool":
            self.tool_events.append(_safe(event))
        elif kind == "llm":
            usage = event.get("usage") or {}
            self.usage.append({"kind": event.get("kind") or "loop",
                               "model": event.get("model") or "",
                               "in": int(usage.get("in") or 0), "out": int(usage.get("out") or 0)})

    # ---- model calls --------------------------------------------------------

    def wrap(self, client):
        """The client the loop is handed: the real one, every argument passed
        through untouched, each request and response copied."""
        return _Client(client, self)

    def _open_call(self, kind: str, kwargs: dict, stream: bool = False) -> dict:
        """Note a request as it leaves, before the answer exists, so a call
        that fails is still on the record."""
        call = {"n": len(self.calls) + 1, "kind": kind, "model": kwargs.get("model") or "",
                "stream": stream, "request": normalise(kwargs), "response": None,
                "error": None, "ms": None, "_t0": time.perf_counter()}
        self.calls.append(call)
        return call

    @staticmethod
    def _close_call(call: dict, response=None, error: BaseException | None = None) -> None:
        if call.get("_t0") is None:
            return
        call["ms"] = int((time.perf_counter() - call.pop("_t0")) * 1000)
        if error is not None:
            call["error"] = f"{type(error).__name__}: {error}"
        elif response is not None:
            call["response"] = _response(response)

    @_quietly
    def side_call(self, kind: str, kwargs: dict, response) -> None:
        """One small-model call around the loop, as `metered()` reports it."""
        self._close_call(self._open_call(kind, kwargs), response)

    # ---- the plan route: what the Claude Agent SDK yields ---------------------

    def plan_client(self, client):
        """The client plan_route.run_turn is handed: its `query` yields every
        SDK message to the plan route unchanged and keeps a copy."""
        return _PlanClient(client, self)

    @_quietly
    def _sdk_query(self, prompt, options) -> None:
        def option(*names):
            for name in names:
                value = (options.get(name) if isinstance(options, dict)
                         else getattr(options, name, None))
                if value is not None:
                    return value
            return None

        servers = option("mcp_servers")
        self._sdk_at = len(self.calls)
        self.sdk = {"query": {"prompt": prompt,
                              "system_prompt": option("system_prompt", "system"),
                              "model": option("model"),
                              "max_turns": option("max_turns"),
                              "tools": _dump(option("tools", "builtin") or []),
                              "allowed_tools": _dump(option("allowed_tools", "allowed") or []),
                              "mcp_servers": sorted(servers) if isinstance(servers, dict) else [],
                              "cwd": str(option("cwd")) if option("cwd") else None},
                    "messages": [], "deltas_dropped": 0}

    @_quietly
    def _sdk_message(self, message) -> None:
        if self.sdk is None:
            return
        event = getattr(message, "event", None)
        if (type(message).__name__ == "StreamEvent" and isinstance(event, dict)
                and event.get("type") == "content_block_delta"):
            # a few characters of text the next AssistantMessage carries whole
            self.sdk["deltas_dropped"] += 1
            return
        self.sdk["messages"].append(_dump(message))

    def _plan_calls(self) -> list[dict]:
        """The plan turn's own model calls, read back from the SDK's messages:
        one per message id, with the blocks that came back. `request` is None,
        because Claude Code builds the request and the SDK never yields it.
        The stop reason and output tokens are the stream's, which the loop's
        events use too; `usage` is what the message itself carried."""
        calls: list[dict] = []
        by_id: dict = {}
        streaming, final = None, {}
        for message in (self.sdk or {}).get("messages") or []:
            kind = message.get("type")
            if kind == "StreamEvent":
                event = message.get("event") if isinstance(message.get("event"), dict) else {}
                if event.get("type") == "message_start":
                    streaming = (event.get("message") or {}).get("id")
                elif event.get("type") == "message_delta":
                    final[streaming] = {"stop_reason": (event.get("delta") or {}).get("stop_reason"),
                                        "output_tokens": (event.get("usage") or {}).get("output_tokens")}
            elif kind == "AssistantMessage" and not message.get("parent_tool_use_id"):
                key = message.get("message_id") or f"unnamed-{len(calls)}"
                call = by_id.get(key)
                if call is None:
                    call = by_id[key] = {
                        "kind": "loop", "model": message.get("model") or "", "stream": True,
                        "request": None, "error": None, "ms": None,
                        "response": {"id": message.get("message_id"), "content": [],
                                     "stop_reason": message.get("stop_reason"),
                                     "usage": message.get("usage") or {}}}
                    calls.append(call)
                call["response"]["content"] += [_block(b) for b in message.get("content") or []]
        for key, call in by_id.items():
            seen = final.get(key) or {}
            if seen.get("stop_reason"):
                call["response"]["stop_reason"] = seen["stop_reason"]
            if seen.get("output_tokens") is not None:
                call["response"]["output_tokens"] = seen["output_tokens"]
        return calls

    @_quietly
    def cache_tokens(self) -> dict[str, dict]:
        """{model id: {"read", "write"}}: the cache tokens each model's calls
        reported so far, from the raw usage this episode keeps (on the plan
        route, the SDK's own messages). For the receipt's API-equivalent
        estimate (decision 0026)."""
        out: dict[str, dict] = {}
        for call in self._all_calls():
            usage = (call.get("response") or {}).get("usage") or {}
            row = out.setdefault(str(call.get("model") or "")[:80], {"read": 0, "write": 0})
            row["read"] += int(usage.get("cache_read_input_tokens") or 0)
            row["write"] += int(usage.get("cache_creation_input_tokens") or 0)
        return out

    def _all_calls(self) -> list[dict]:
        """Every model call of the turn in order, numbered from 1."""
        for call in self.calls:           # a call the turn never closed (it raised)
            self._close_call(call)
        calls = list(self.calls)
        if self.sdk is not None:
            calls[self._sdk_at:self._sdk_at] = self._plan_calls()
        return [{**call, "n": n} for n, call in enumerate(calls, start=1)]

    # ---- the episode as one line --------------------------------------------

    @staticmethod
    def _steps(calls: list[dict]) -> list[dict]:
        """The assistant's steps that asked for tools, in order: the text it
        wrote and the calls it made."""
        steps = []
        for call in calls:
            if call["kind"] not in LOOP_KINDS or not call["response"]:
                continue
            blocks = call["response"]["content"]
            uses = [b for b in blocks if b.get("type") == "tool_use"]
            if uses:
                steps.append({"text": "".join(b.get("text", "") for b in blocks
                                              if b.get("type") == "text"),
                              # Claude Code names Alfred's tools mcp__alfred__<tool>
                              "uses": [{"id": u.get("id", ""), "name": tool_name(u.get("name", "")),
                                        "input": u.get("input") or {}} for u in uses]})
        return steps

    def _messages(self, calls: list[dict]) -> list[dict]:
        """The turn in the chat fine-tuning format. The last message is the
        reply the owner read; the model's own last text, when house style or a
        saved report changed it, is in `calls`."""
        outputs = {e.get("call_id"): e.get("output") for e in self.tool_events if e.get("call_id")}
        out: list[dict] = []
        if self.system:
            out.append({"role": "system", "content": self.system})
        out += self.history
        out.append({"role": "user", "content": self.user})
        for step in self._steps(calls):
            out.append({"role": "assistant", "content": step["text"] or None,
                        "tool_calls": [{"id": u["id"], "type": "function",
                                        "function": {"name": u["name"],
                                                     "arguments": json.dumps(u["input"],
                                                                             ensure_ascii=False,
                                                                             default=str)}}
                                       for u in step["uses"]]})
            for use in step["uses"]:
                result = outputs.get(use["id"])
                out.append({"role": "tool", "tool_call_id": use["id"],
                            "content": result if isinstance(result, str) else NO_RESULT})
        if self.reply is not None:
            out.append({"role": "assistant", "content": self.reply})
        return out

    def _tokens(self) -> dict:
        by_kind: dict[str, dict] = {}
        for row in self.usage:
            bucket = by_kind.setdefault(row["kind"], {"calls": 0, "in": 0, "out": 0})
            bucket["calls"] += 1
            bucket["in"] += row["in"]
            bucket["out"] += row["out"]
        return {"in": sum(b["in"] for b in by_kind.values()),
                "out": sum(b["out"] for b in by_kind.values()), "by_kind": by_kind}

    def _tool_calls(self) -> list[dict]:
        """Every tool call of the turn, whole, each tagged with its source and
        whether its output can hold other people's words (`tag`)."""
        servers = mcp_servers(self.home)
        out, read = [], ""
        for e in self.tool_events:
            tool = e.get("tool") or ""
            tagged = tag(tool, servers)
            if tool in MEMORY_WRITES and read:
                # a fact written after someone else's mail was read can hold
                # their words (decision 0003)
                tagged = {**tagged, "third_party": True, "from": read}
            read = read or correspondence(tool)
            out.append({"call_id": e.get("call_id") or "", "tool": tool,
                        "args": e.get("args"), "output": e.get("output"),
                        "duration_ms": e.get("duration_ms"), **tagged,
                        **({"read_first": True} if e.get("read_first") else {})})
        return out

    def record(self) -> dict:
        """The episode as the one JSON object that is written."""
        meta = self.meta
        calls = self._all_calls()
        return {
            "v": SCHEMA,
            "episode_id": self.id,
            "ts": self.started.isoformat(timespec="milliseconds"),
            "latency_ms": meta.get("latency_ms", int((time.perf_counter() - self._t0) * 1000)),
            "source": self.source,
            "workshop": self.workshop,
            "route": meta.get("route"),
            "provider": meta.get("provider"),
            "model": meta.get("model"),
            "tokens": self._tokens(),
            "iterations": meta.get("iterations"),
            "stopped": bool(meta.get("stopped")),
            "routing": meta.get("routing"),
            "receipt": meta.get("receipt"),
            "user": self.user,
            "reply": self.reply,
            "error": self.error,
            "history_len": len(self.history),
            "messages": self._messages(calls),
            "tools": self.tools,
            "calls": calls,
            "tool_calls": self._tool_calls(),
            "context": self.context,
            **({"sdk": self.sdk} if self.sdk is not None else {}),
        }

    def write(self) -> Path | None:
        """Append the episode to this month's file, once. Returns the file, or
        None when nothing was written."""
        if self.written or not self.id:
            return None
        try:
            path = folder(self.home) / f"{self.month}.jsonl"
            record = self.record()
            _append(path, record)
            _append(path.parent / INDEX, {"episode_id": self.id, "month": self.month,
                                          "ts": record["ts"]})
            self.written = True
            return path
        except Exception:
            log.exception("the training record could not write turn %s", self.id)
            return None


def _text(content) -> str:
    """A message's content as text: a string, or the text blocks of a list."""
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        block = plain(block)
        if block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "\n".join(parts)


def _dump(value):
    """An SDK message, block or option as plain JSON: every public field, with
    the class name as `type`. The SDK's classes are read by their fields, so
    this module never imports the SDK."""
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, dict):
        return {str(k): _dump(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [_dump(v) for v in value]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        fields = {f.name: getattr(value, f.name, None) for f in dataclasses.fields(value)}
    elif hasattr(value, "__dict__"):
        fields = {k: v for k, v in vars(value).items() if not k.startswith("_")}
    else:
        return str(value)
    return {"type": type(value).__name__, **{k: _dump(v) for k, v in fields.items()}}


def _block(block: dict) -> dict:
    """One dumped SDK content block in the Messages API's shape."""
    kind = block.get("type")
    if kind == "TextBlock":
        return {"type": "text", "text": block.get("text", "")}
    if kind == "ToolUseBlock":
        return {"type": "tool_use", "id": block.get("id", ""), "name": block.get("name", ""),
                "input": block.get("input") or {}}
    if kind == "ThinkingBlock":
        return {**block, "type": "thinking"}
    return block


class _PlanClient:
    """The plan client with its `query` teed: each SDK message goes on to the
    plan route as it came, and a copy goes to the episode."""

    def __init__(self, client, episode: Episode) -> None:
        self._client, self._episode = client, episode

    def query(self, *, prompt, options):
        self._episode._sdk_query(prompt, options)
        messages = self._client.query(prompt=prompt, options=options)
        episode = self._episode

        async def tee():
            async for message in messages:
                episode._sdk_message(message)
                yield message
        return tee()

    def __getattr__(self, name: str):
        return getattr(self.__dict__["_client"], name)


class both:  # noqa: N801 -- used like a function: both(recorder, episode)
    """What `metered()` reports a side call to: the context manifest's
    recorder and the turn's episode, whichever of the two exist."""

    def __init__(self, *watchers) -> None:
        self._watchers = [w for w in watchers if w is not None]

    def side_call(self, kind: str, kwargs: dict, response) -> None:
        for watcher in self._watchers:
            watcher.side_call(kind, kwargs, response)


# ---- the client the loop is handed ------------------------------------------

def _loop_kind(kwargs: dict) -> str:
    """`final` for the one tools-off call after the step limit, else `loop`."""
    choice = kwargs.get("tool_choice")
    return "final" if isinstance(choice, dict) and choice.get("type") == "none" else "loop"


class _Stream:
    """The stream the loop reads, passed through. The response is copied when
    the loop asks for the final message; a stream that fails is noted too."""

    def __init__(self, manager, call: dict | None, episode: Episode) -> None:
        self._manager, self._call, self._episode = manager, call, episode
        self._stream = None

    def __enter__(self):
        self._stream = self._manager.__enter__()
        return self

    def __exit__(self, kind, exc, tb):
        if exc is not None and self._call is not None:
            try:
                self._episode._close_call(self._call, error=exc)
            except Exception:
                log.exception("the training record missed a failed stream")
        return self._manager.__exit__(kind, exc, tb)

    @property
    def text_stream(self):
        return self._stream.text_stream

    def get_final_message(self):
        response = self._stream.get_final_message()
        if self._call is not None:
            try:
                self._episode._close_call(self._call, response)
            except Exception:
                log.exception("the training record missed a streamed response")
        return response

    def __getattr__(self, name: str):
        stream = self.__dict__.get("_stream")
        if stream is None:
            raise AttributeError(name)
        return getattr(stream, name)


class _Messages:
    def __init__(self, inner, episode: Episode) -> None:
        self._inner, self._episode = inner, episode
        # The loop streams only when `messages` has a `stream`; offer one
        # exactly when the real client does.
        if hasattr(inner, "stream"):
            self.stream = self._stream

    def _open(self, kwargs: dict, stream: bool) -> dict | None:
        try:
            return self._episode._open_call(_loop_kind(kwargs), kwargs, stream)
        except Exception:
            log.exception("the training record missed a model call")
            return None

    def create(self, **kwargs):
        call = self._open(kwargs, False)
        try:
            response = self._inner.create(**kwargs)
        except BaseException as exc:
            if call is not None:
                self._episode._close_call(call, error=exc)
            raise
        if call is not None:
            try:
                self._episode._close_call(call, response)
            except Exception:
                log.exception("the training record missed a model response")
        return response

    def _stream(self, **kwargs):
        call = self._open(kwargs, True)
        return _Stream(self._inner.stream(**kwargs), call, self._episode)


class _Client:
    def __init__(self, client, episode: Episode) -> None:
        self._client = client
        self.messages = _Messages(client.messages, episode)

    def __getattr__(self, name: str):
        return getattr(self.__dict__["_client"], name)


# ---- the owner's verdicts ----------------------------------------------------
#
# A verdict is one line appended to <home>/corpus/labels/YYYY-MM.jsonl, naming
# its episode. It has a file of its own because it arrives after its episode,
# sometimes days later, and no line of the record is ever rewritten.

VERDICTS = ("approved", "declined", "edited", "undone", "thumbs_up", "thumbs_down")
THUMBS = {"thumbs_up": "up", "thumbs_down": "down"}
LABELS = "labels"
REPLY = "reply"                      # a label's target when it names no tool call
EPISODE_ID = re.compile(r"t_[0-9a-f]{16}")
NOTE_MAX = 2000


class Refused(ValueError):
    """A label the record does not accept; the message says why."""


def _month_of(home: Path, episode_id: str) -> str | None:
    """The month file an episode is in, from the index, or None."""
    for row in _lines(Path(home) / FOLDER / INDEX):
        if row.get("episode_id") == episode_id:
            return row.get("month")
    return None


def find(home: Path, episode_id: str) -> dict | None:
    """One episode by id, with its labels, or None."""
    month = _month_of(home, episode_id)
    if month is None:
        return None
    return next((ep for ep in episodes(home, month) if ep.get("episode_id") == episode_id), None)


def label(home: Path, episode_id: str, verdict: str, *, target: str = REPLY,
          before: str | None = None, after: str | None = None, note: str = "") -> dict:
    """Record the owner's verdict on an episode and return the line written.

    `verdict` is one of VERDICTS. `target` is "reply", or the call id of one
    of the episode's tool calls. An `edited` verdict keeps both versions:
    `before` is what Alfred proposed and `after` is what the owner made of it.
    Anything else is refused, and nothing is written."""
    if not isinstance(episode_id, str) or not EPISODE_ID.fullmatch(episode_id):
        raise Refused("A label needs the id of a turn, such as t_0123456789abcdef.")
    if verdict not in VERDICTS:
        raise Refused(f"'{verdict}' is not a verdict. Use one of: {', '.join(VERDICTS)}.")
    if not isinstance(note, str) or len(note) > NOTE_MAX:
        raise Refused(f"A label's note is text of at most {NOTE_MAX} characters.")
    record = {"episode_id": episode_id, "verdict": verdict, "target": target,
              "ts": datetime.now(UTC).isoformat(timespec="milliseconds")}
    if verdict == "edited":
        if not isinstance(before, str) or not isinstance(after, str):
            raise Refused("An edited label needs both versions: before and after.")
        if before == after:
            raise Refused("An edited label's before and after are the same text.")
        record.update(before=before, after=after)
    elif before is not None or after is not None:
        raise Refused("Only an edited label carries before and after.")
    if verdict in THUMBS and target != REPLY:
        raise Refused("A thumb is given to the reply, not to a tool call.")
    episode = find(home, episode_id)
    if episode is None:
        raise Refused(f"No turn {episode_id} is on record.")
    if target != REPLY and target not in {c.get("call_id") for c in episode.get("tool_calls") or []}:
        raise Refused(f"Turn {episode_id} has no tool call {target!r}.")
    if note:
        record["note"] = note
    path = folder(home) / LABELS
    path.mkdir(mode=0o700, exist_ok=True)
    _append(path / f"{datetime.now().strftime('%Y-%m')}.jsonl", record)
    return record


def labels(home: Path) -> dict[str, list[dict]]:
    """Every label on record, by episode id, in the order they were given."""
    out: dict[str, list[dict]] = {}
    path = Path(home) / FOLDER / LABELS
    files = sorted(p for p in path.iterdir() if MONTH_FILE.fullmatch(p.name)) if path.is_dir() else []
    for file in files:
        for row in _lines(file):
            if row.get("verdict") in VERDICTS and isinstance(row.get("episode_id"), str):
                out.setdefault(row["episode_id"], []).append(
                    {k: v for k, v in row.items() if k != "episode_id"})
    return out


def thumbs(home: Path) -> dict[str, str]:
    """The latest thumb per episode: {episode id: "up" or "down"}."""
    out = {}
    for episode_id, given in labels(home).items():
        latest = next((THUMBS[g["verdict"]] for g in reversed(given) if g["verdict"] in THUMBS), None)
        if latest:
            out[episode_id] = latest
    return out


# ---- reading the record ------------------------------------------------------

def months(home: Path) -> list[Path]:
    """The month files in <home>/corpus, oldest first."""
    path = Path(home) / FOLDER
    if not path.is_dir():
        return []
    return sorted(p for p in path.iterdir() if MONTH_FILE.fullmatch(p.name))


def episodes(home: Path, month: str | None = None) -> Iterator[dict]:
    """Every episode on record, oldest first, or one month's (`YYYY-MM`). Each
    carries the owner's verdicts on it under `labels`, oldest first."""
    given = labels(home)
    for path in months(home):
        if month is None or path.stem == month:
            for episode in _lines(path):
                yield {**episode, "labels": given.get(episode.get("episode_id"), [])}
