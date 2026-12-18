"""Context manifest: what one model call was sent, block by block.

A trace says what happened in a turn. A manifest says what the model saw:
one record per model call, listing every block of the request in the order
it was sent, with the rule (the code path) that put it there and its size in
tokens. The dashboard's context ledger is drawn from these records.

How a call is observed without changing it. The `Recorder` never builds a
request. It is handed the finished one:

  the loop's calls   `Recorder.wrap(client)` returns a client whose
                     `messages.create` and `messages.stream` pass every
                     argument straight to the real client and note the
                     request once the answer is back. estate/loop/agent.py is
                     not edited and cannot tell the difference
                     (evals/deterministic/test_manifest_payload_identical.py).
  the side calls     the gate, consolidation, triage, quick reply and report
                     check already go through `metered()` in tracing.py,
                     which hands the same request and answer to
                     `Recorder.side_call`.
  the trim rules     `Recorder.watch(rule, step)` runs the real trim step and
                     compares the tool results before and after it.

Where the "why" comes from. `Session.build_system` keeps the list of parts
it joined (`system_parts`), each with its rule; `Memory.gated_retrieve` and
`SkillLoader.ranked` keep what they found. The recorder lines those parts up
against the system text that was sent. Text no part claims becomes a block
with the rule `unattributed`, so a gap is visible rather than guessed at.
No rule is ever a model's explanation of itself.

Tokens. The provider reports one input total per call, not a count per
block. Each block is estimated at one token per CHARS_PER_TOKEN characters
and the estimates are scaled to sum exactly to the reported total
(`scale_tokens`). `residual` is how far the estimate was off before scaling.

Block text is never in a manifest. It is in the blob store (blobs.py) under
`block_id`, so a call can be rebuilt exactly (`rebuild`) and the same text
sent on every call is stored once.
"""

from __future__ import annotations

import functools
import json
import logging
import threading
from datetime import UTC, datetime
from pathlib import Path

from estate.loop.agent import LIMIT_NOTE
from estate.ops import blobs

log = logging.getLogger(__name__)

EVENT = "context_manifest"
CALL_KINDS = ("loop", "final", "gate", "consolidation", "triage", "quick", "report")
BLOCK_TYPES = ("tools", "soul", "skill", "fact", "episode", "brain", "history", "user",
               "assistant_text", "tool_use", "tool_result", "system_other")
OUTPUT_TYPES = ("text", "tool_use", "thinking")
# The kinds of call the loop makes itself; every other kind is a side call.
LOOP_KINDS = ("loop", "final")
CHARS_PER_TOKEN = 4
# Request arguments that are stored as blocks or named fields, not in `params`.
_NOT_PARAMS = ("model", "system", "messages", "tools")


class MissingBody(LookupError):
    """A block's text is no longer in the blob store (swept by retention)."""


def estimate(text: str) -> int:
    """Tokens in `text`, at one per CHARS_PER_TOKEN characters, rounded up."""
    return -(-len(text) // CHARS_PER_TOKEN)


def scale_tokens(estimates: list[int], total: int) -> list[int]:
    """Share `total` out over `estimates` in proportion, in whole tokens that
    sum to exactly `total` (largest remainder first). With no total reported,
    or nothing estimated, the estimates stand."""
    estimated = sum(estimates)
    if total <= 0 or estimated <= 0:
        return list(estimates)
    exact = [e * total / estimated for e in estimates]
    whole = [int(x) for x in exact]
    by_remainder = sorted(range(len(exact)), key=lambda i: (whole[i] - exact[i], i))
    for i in by_remainder[: total - sum(whole)]:
        whole[i] += 1
    return whole


def _field(block, name: str, default=None):
    if isinstance(block, dict):
        return block.get(name, default)
    return getattr(block, name, default)


def plain(block) -> dict:
    """One content block as a plain dict. The loop keeps the provider's own
    objects in `messages`; a manifest and a rebuilt request need dicts."""
    if isinstance(block, dict):
        return block
    kind = getattr(block, "type", "")
    if kind == "text":
        return {"type": "text", "text": getattr(block, "text", "")}
    if kind == "tool_use":
        out = {"type": "tool_use", "id": getattr(block, "id", ""),
               "name": getattr(block, "name", ""), "input": getattr(block, "input", {})}
        if extra := getattr(block, "extra", None):
            out["extra"] = extra
        return out
    dump = getattr(block, "model_dump", None)
    if callable(dump):
        return dump(mode="json", exclude_none=True)
    return dict(vars(block))


def normalise(kwargs: dict) -> dict:
    """A request with every content block as a plain dict and nothing shared
    with the live `messages` list: what `rebuild` is compared against."""
    out = {k: v for k, v in kwargs.items() if k != "messages"}
    out["messages"] = [
        {"role": m.get("role"),
         "content": m.get("content") if isinstance(m.get("content"), str)
         else [plain(b) for b in (m.get("content") or [])]}
        for m in kwargs.get("messages") or []
    ]
    return json.loads(json.dumps(out, default=str))


def _part(block: dict, body: str) -> dict:
    """One block of a list-shaped message, back in the shape it was sent."""
    enc = block.get("enc")
    if enc == "raw":
        return json.loads(body)
    if enc == "tool_use":
        return {"type": "tool_use", **json.loads(body)}
    if enc == "tool_result":
        return {"type": "tool_result", "tool_use_id": block.get("ref"), "content": body}
    return {"type": "text", "text": body}


def rebuild(manifest: dict, home: Path, blocks: list[dict] | None = None,
            drop_empty: bool = False) -> dict:
    """The request a manifest describes, rebuilt from the blob store.

    With `blocks` left out it is the request exactly as sent (the rebuild
    test compares it with `normalise` of the original). Ablation passes the
    block list with some removed and `drop_empty`, so a message that lost
    every block is left out. Raises MissingBody when a block's text is gone."""
    blocks = manifest.get("blocks", []) if blocks is None else blocks
    request: dict = {"model": manifest.get("model", "")}
    for key, value in (manifest.get("params") or {}).items():
        if key != "stream" and value is not None:
            request[key] = value
    messages: list[dict] = [
        {"role": m.get("role"), "content": None if m.get("shape") == "str" else []}
        for m in manifest.get("message_shapes") or []
    ]
    system: list[str] = []
    for block in blocks:
        body = blobs.get(home, block.get("block_id", ""))
        if body is None:
            raise MissingBody(block.get("block_id", ""))
        slot = block.get("slot")
        if slot == "tools":
            request["tools"] = json.loads(body)
        elif slot == "system":
            system.append(body)
        elif block.get("enc") == "text":
            messages[block["msg"]]["content"] = body
        else:
            messages[block["msg"]]["content"].append(_part(block, body))
    if manifest.get("has_system") and (system or not drop_empty):
        request["system"] = "".join(system)
    if drop_empty:
        messages = [m for m in messages if m["content"]]
    else:
        for m in messages:
            if m["content"] is None:
                m["content"] = ""
    request["messages"] = messages
    return request


def _safe(method):
    """Instrumentation must never fail a turn: a recorder method that raises
    is logged and returns None, and the turn carries on unrecorded."""
    @functools.wraps(method)
    def run(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except Exception:
            log.debug("context manifest: %s failed", method.__name__, exc_info=True)
            return None
    return run


class Recorder:
    """Records one turn's model calls as context manifests.

    app.py makes one per turn and tells it what the turn's prompt was built
    from (`begin_loop`). Each manifest leaves through `notify`, the turn's
    own observer, as a `context_manifest` event: the tracer writes it to
    traces/manifests/<date>.jsonl and the dashboard's live stream shows it.
    """

    def __init__(self, home: Path, turn_id: str, notify) -> None:
        self.home, self.turn_id, self.notify = Path(home), turn_id, notify
        self._lock = threading.Lock()
        self.calls = 0          # every model call this turn, in order
        self.loop_calls = 0     # the loop's own calls, which number `iteration`
        self.parts: list[dict] = []
        self.n_history = 0
        # tool_use_id -> what a trim step did to that result
        self.trims: dict[str, dict] = {}

    # ---- what the turn's prompt was built from ---------------------------

    @_safe
    def begin_loop(self, parts: list[dict], n_history: int) -> None:
        """`parts` is Session.system_parts, the brain's block among them
        (decision 0018); `n_history` is how many messages of the window
        come before this turn's own."""
        self.parts = list(parts or [])
        self.n_history = n_history
        self.trims = {}
        self.loop_calls = 0

    # ---- the loop's client -----------------------------------------------

    def wrap(self, client) -> _LoopClient:
        return _LoopClient(client, self)

    @_safe
    def loop_call(self, kwargs: dict, response, stream: bool) -> None:
        final = kwargs.get("tool_choice") == {"type": "none"}
        self.loop_calls += 1
        blocks, shapes = self._loop_blocks(kwargs)
        self._emit("final" if final else "loop", self.loop_calls, kwargs, response,
                   blocks, shapes, stream)

    @_safe
    def side_call(self, kind: str, kwargs: dict, response) -> None:
        blocks, shapes = self._side_blocks(kind, kwargs)
        self._emit(kind, None, kwargs, response, blocks, shapes, False)

    # ---- the trim steps ---------------------------------------------------

    def watch(self, rule: str, step):
        """`step` unchanged, with a note of every tool result it shortened."""
        def run(messages: list[dict]) -> None:
            before = self._results(messages)
            step(messages)
            self._note_trims(rule, before, messages)
        return run

    @_safe
    def _results(self, messages: list[dict]) -> dict[str, str]:
        found = {}
        for message in messages:
            content = message.get("content") if isinstance(message, dict) else None
            if not isinstance(content, list):
                continue
            for block in content:
                if (isinstance(block, dict) and block.get("type") == "tool_result"
                        and isinstance(block.get("content"), str)):
                    found[block.get("tool_use_id")] = block["content"]
        return found

    @_safe
    def _note_trims(self, rule: str, before: dict[str, str] | None,
                    messages: list[dict]) -> None:
        if not before:
            return
        for call_id, text in (self._results(messages) or {}).items():
            was = before.get(call_id)
            if was is None or was == text:
                continue
            first = self.trims.get(call_id, {})
            self.trims[call_id] = {
                "rule": rule,
                "before_chars": first.get("before_chars", len(was)),
                "after_chars": len(text),
                "original_block_id": first.get("original_block_id") or blobs.put(self.home, was),
            }

    # ---- blocks -----------------------------------------------------------

    def _block(self, body: str, type_: str, slot: str, rule: str, *, detail=None,
               msg=None, part=None, role=None, ref=None, source=None, enc="text") -> dict:
        return {"block_id": blobs.put(self.home, body), "type": type_, "slot": slot,
                "msg": msg, "part": part, "role": role, "ref": ref, "source": source,
                "rule": rule, "rule_detail": detail or {}, "enc": enc,
                "chars": len(body), "tokens_est": estimate(body)}

    def _tools_block(self, tools, rule: str, detail: dict) -> dict:
        names = [t.get("name", "") for t in tools if isinstance(t, dict)]
        return self._block(json.dumps(tools, ensure_ascii=False, default=str), "tools", "tools",
                           rule, enc="json", detail={**detail, "count": len(names), "names": names})

    def _segments(self) -> list[dict]:
        """The system prompt's parts as the pieces of text that were joined:
        each begins with the newline that joined it to the one before, so the
        pieces concatenate back to the exact string. A memory or skill part
        becomes one piece per fact, episode or skill."""
        segments = []
        for i, part in enumerate(self.parts):
            lead = "\n" if i else ""
            text = part.get("text", "")
            items = part.get("items") or []
            pieces = [
                {**item, "text": (lead + part.get("head", "") if j == 0 else part.get("sep", ""))
                 + item.get("text", "")}
                for j, item in enumerate(items)
            ]
            if pieces and "".join(p["text"] for p in pieces) == lead + text:
                segments.extend(pieces)
            else:
                segments.append({**part, "text": lead + text})
        return segments

    def _system_blocks(self, system: str) -> list[dict]:
        def unclaimed(text: str) -> dict:
            return self._block(text, "system_other", "system", "unattributed")

        blocks, pos = [], 0
        for seg in self._segments():
            text = seg.get("text", "")
            at = system.find(text, pos) if text else -1
            if at < 0:
                continue
            if at > pos:
                blocks.append(unclaimed(system[pos:at]))
            blocks.append(self._block(text, seg.get("type", "system_other"), "system",
                                      seg.get("rule", "unattributed"), detail=seg.get("detail"),
                                      ref=seg.get("ref"), source=seg.get("source")))
            pos = at + len(text)
        rest, note = system[pos:], "\n\n" + LIMIT_NOTE
        if rest.endswith(note):
            if rest[: -len(note)]:
                blocks.append(unclaimed(rest[: -len(note)]))
            blocks.append(self._block(note, "system_other", "system", "loop.limit_note"))
        elif rest:
            blocks.append(unclaimed(rest))
        return blocks

    def _message_blocks(self, messages: list[dict]) -> tuple[list[dict], list[dict]]:
        blocks, shapes, tool_names = [], [], {}
        for i, message in enumerate(messages):
            role, content = message.get("role"), message.get("content")
            after = i - self.n_history       # < 0 history, 0 this turn's message, > 0 the loop's
            window = {"window": self.n_history, "position": i + 1}
            if isinstance(content, str):
                shapes.append({"role": role, "shape": "str"})
                if after < 0:
                    type_, rule, detail = "history", "history.window", window
                elif after == 0:
                    type_, rule, detail = "user", "user.current", {}
                else:
                    type_ = "assistant_text" if role == "assistant" else "user"
                    rule, detail = "loop.assistant", {"iteration": (after + 1) // 2}
                blocks.append(self._block(content, type_, "messages", rule, detail=detail,
                                          msg=i, role=role))
                continue
            shapes.append({"role": role, "shape": "list"})
            for j, part in enumerate(content or []):
                block = self._part_block(part, role, after, tool_names)
                block.update(msg=i, part=j, role=role)
                if after < 0:
                    block.update(type="history", rule="history.window", rule_detail=window)
                blocks.append(block)
        return blocks, shapes

    def _part_block(self, part, role, after: int, tool_names: dict) -> dict:
        kind = _field(part, "type", "")
        simple = not isinstance(part, dict)
        if role == "assistant" and kind == "text" and (simple or set(part) == {"type", "text"}):
            return self._block(_field(part, "text", "") or "", "assistant_text", "messages",
                               "loop.assistant", enc="text_part",
                               detail={"iteration": (after + 1) // 2})
        if role == "assistant" and kind == "tool_use":
            call = plain(part)
            tool_names[call.get("id")] = call.get("name", "")
            body = json.dumps({k: v for k, v in call.items() if k != "type"},
                              ensure_ascii=False, default=str)
            return self._block(body, "tool_use", "messages", "loop.assistant", enc="tool_use",
                               ref=call.get("id"),
                               detail={"iteration": (after + 1) // 2, "tool": call.get("name", "")})
        if (kind == "tool_result" and isinstance(part, dict)
                and set(part) == {"type", "tool_use_id", "content"}
                and isinstance(part["content"], str)):
            call_id = part["tool_use_id"]
            detail = {"tool": tool_names.get(call_id, ""), "tool_use_id": call_id,
                      "iteration": after // 2}
            trimmed = self.trims.get(call_id)
            if trimmed:
                detail.update({k: v for k, v in trimmed.items() if k != "rule"})
            return self._block(part["content"], "tool_result", "messages",
                               trimmed["rule"] if trimmed else "loop.tool_result",
                               enc="tool_result", ref=call_id, detail=detail)
        # Anything else (a thinking block sent back, a result with extra
        # fields) is kept whole as JSON so the request still rebuilds exactly.
        if role == "assistant":
            type_, rule = "assistant_text", "loop.assistant"
        elif kind == "tool_result":
            type_, rule = "tool_result", "loop.tool_result"
        else:
            type_, rule = "system_other", "unattributed"
        return self._block(json.dumps(plain(part), ensure_ascii=False, default=str), type_,
                           "messages", rule, enc="raw", ref=kind or None)

    def _loop_blocks(self, kwargs: dict) -> tuple[list[dict], list[dict]]:
        blocks = []
        if kwargs.get("tools"):
            blocks.append(self._tools_block(kwargs["tools"], "tools.registered", {}))
        system = kwargs.get("system")
        if isinstance(system, str) and system:
            blocks.extend(self._system_blocks(system))
        message_blocks, shapes = self._message_blocks(kwargs.get("messages") or [])
        return blocks + message_blocks, shapes

    def _side_blocks(self, kind: str, kwargs: dict) -> tuple[list[dict], list[dict]]:
        """A side call is one fixed prompt with its inputs already folded
        in, so each message is one block named for the call that built it."""
        detail = {"prompt": kind}
        blocks, shapes = [], []
        if kwargs.get("tools"):
            blocks.append(self._tools_block(kwargs["tools"], "side.prompt", detail))
        system = kwargs.get("system")
        if isinstance(system, str) and system:
            blocks.append(self._block(system, "system_other", "system", "side.prompt",
                                      detail=detail))
        for i, message in enumerate(kwargs.get("messages") or []):
            role, content = message.get("role"), message.get("content")
            if isinstance(content, str):
                shapes.append({"role": role, "shape": "str"})
                blocks.append(self._block(content, "system_other", "messages", "side.prompt",
                                          detail=detail, msg=i, role=role))
                continue
            shapes.append({"role": role, "shape": "list"})
            for j, part in enumerate(content or []):
                blocks.append(self._block(
                    json.dumps(plain(part), ensure_ascii=False, default=str), "system_other",
                    "messages", "side.prompt", detail=detail, msg=i, part=j, role=role,
                    enc="raw"))
        return blocks, shapes

    # ---- outputs and the record itself ------------------------------------

    def _outputs(self, response) -> list[dict]:
        outputs = []
        for part in getattr(response, "content", None) or []:
            kind = _field(part, "type", "")
            out: dict = {}
            if kind == "text":
                body, out["type"] = _field(part, "text", "") or "", "text"
            elif kind == "tool_use":
                call = plain(part)
                body = json.dumps({k: v for k, v in call.items() if k != "type"},
                                  ensure_ascii=False, default=str)
                out.update(type="tool_use", name=call.get("name", ""),
                           tool_use_id=call.get("id", ""))
            elif kind in ("thinking", "redacted_thinking"):
                body, out["type"] = _field(part, "thinking", "") or "", "thinking"
            else:
                body = json.dumps(plain(part), ensure_ascii=False, default=str)
                out.update(type="text", ref=kind or None)
            out.update(block_id=blobs.put(self.home, body), chars=len(body),
                       tokens_est=estimate(body))
            outputs.append(out)
        return outputs

    def _emit(self, kind: str, iteration: int | None, kwargs: dict, response,
              blocks: list[dict], shapes: list[dict], stream: bool) -> None:
        usage = getattr(response, "usage", None)

        def count(name: str) -> int:
            value = getattr(usage, name, 0)
            return value if isinstance(value, int) and not isinstance(value, bool) else 0

        used = {name: count(name) for name in (
            "input_tokens", "output_tokens", "cache_read_input_tokens",
            "cache_creation_input_tokens")}
        cached = used["cache_read_input_tokens"] + used["cache_creation_input_tokens"]
        input_total = used["input_tokens"] + cached
        estimates = [b["tokens_est"] for b in blocks]
        estimated = sum(estimates)
        scaled = input_total > 0 and estimated > 0
        running = 0
        for block, tokens in zip(blocks, scale_tokens(estimates, input_total), strict=True):
            block["tokens"] = tokens
            running += tokens
            block["in_cached_prefix"] = bool(scaled and cached and running <= cached)

        outputs = self._outputs(response)
        out_estimates = [o["tokens_est"] for o in outputs]
        for out, tokens in zip(outputs, scale_tokens(out_estimates, used["output_tokens"]),
                               strict=True):
            out["tokens"] = tokens

        params = {"max_tokens": kwargs.get("max_tokens"),
                  "tool_choice": kwargs.get("tool_choice"), "stream": bool(stream)}
        for key, value in kwargs.items():
            if key not in _NOT_PARAMS and key not in params:
                params[key] = json.loads(json.dumps(value, default=str))

        with self._lock:
            self.calls += 1
            call_index = self.calls
        self.notify(EVENT, {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "turn_id": self.turn_id, "call_index": call_index, "kind": kind,
            "iteration": iteration, "model": kwargs.get("model", ""), "params": params,
            "has_system": "system" in kwargs, "message_shapes": shapes,
            "blocks": blocks, "outputs": outputs,
            # decision 0018: each capped part's cap and use, on loop calls
            "budgets": ([dict(p["budget"]) for p in self.parts if p.get("budget")]
                        if kind in LOOP_KINDS else []),
            "stop_reason": getattr(response, "stop_reason", None),
            "usage": used, "input_total": input_total, "tokens_est_total": estimated,
            "scale": round(input_total / estimated, 4) if scaled else 1.0,
            "residual": input_total - estimated if scaled else 0, "scaled": scaled,
        })


class _LoopStream:
    """The stream the loop reads, passed through. The request is noted when
    the loop asks for the final message, which it does once per stream."""

    def __init__(self, manager, kwargs: dict, recorder: Recorder) -> None:
        self._manager, self._kwargs, self._recorder = manager, kwargs, recorder
        self._stream = None

    def __enter__(self):
        self._stream = self._manager.__enter__()
        return self

    def __exit__(self, *exc):
        return self._manager.__exit__(*exc)

    @property
    def text_stream(self):
        return self._stream.text_stream

    def get_final_message(self):
        response = self._stream.get_final_message()
        self._recorder.loop_call(self._kwargs, response, stream=True)
        return response

    def __getattr__(self, name: str):
        stream = self.__dict__.get("_stream")
        if stream is None:
            raise AttributeError(name)
        return getattr(stream, name)


class _LoopMessages:
    def __init__(self, inner, recorder: Recorder) -> None:
        self._inner, self._recorder = inner, recorder
        # The loop streams only when `messages` has a `stream`; offer one
        # exactly when the real client does.
        if hasattr(inner, "stream"):
            self.stream = self._stream

    def create(self, **kwargs):
        response = self._inner.create(**kwargs)
        self._recorder.loop_call(kwargs, response, stream=False)
        return response

    def _stream(self, **kwargs):
        return _LoopStream(self._inner.stream(**kwargs), kwargs, self._recorder)


class _LoopClient:
    """The client run_loop is handed while a turn is being recorded: the real
    one, with every argument passed through untouched."""

    def __init__(self, client, recorder: Recorder) -> None:
        self._client = client
        self.messages = _LoopMessages(client.messages, recorder)

    def __getattr__(self, name: str):
        return getattr(self.__dict__["_client"], name)
