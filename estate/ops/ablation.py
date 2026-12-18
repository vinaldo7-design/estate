"""Ablation: rerun one recorded model call with one block left out.

It answers "what was this block doing in the prompt?" by experiment: the
call's request is rebuilt from its manifest and the blob store
(manifest.rebuild), the chosen block is removed, the model is called once,
and the two outputs are shown side by side with a word diff.

This is the only dashboard v2 feature that spends tokens, so it works in two
steps. `ablate` without `confirm` answers with an estimate and calls nothing.
Only `confirm: true` makes the call. The spend is written to usage.jsonl as
kind "ablation", and the result to traces/ablations/<date>.jsonl so reopening
the turn does not cost a second run.

A rerun is one model call. A tool the model asks for in it is shown and never
run, and nothing is written to memory or the chat log.
"""

from __future__ import annotations

import difflib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from estate.loop.models import OpenAICompatClient, get_client
from estate.ops import blobs, ledger, manifest
from estate.ops.pricing import price_for

_PAIRED = ("tool_use", "tool_result")
_PIECES = re.compile(r"\s+|\S+")


class Refused(ValueError):
    """The request names no recorded call or block; the message is the reason."""


def _find(home: Path, payload: dict) -> tuple[dict, int]:
    payload = payload if isinstance(payload, dict) else {}
    turn_id, call_index, index = (payload.get("turn_id"), payload.get("call_index"),
                                  payload.get("block"))
    call = next((c for c in ledger.read_manifests(home)
                 if c.get("turn_id") == turn_id and c.get("call_index") == call_index), None)
    if call is None:
        raise Refused("No recorded call matches that turn and call number.")
    if not isinstance(index, int) or isinstance(index, bool) \
            or not 0 <= index < len(call.get("blocks", [])):
        raise Refused("That call has no block at that position.")
    return call, index


def removal(call: dict, index: int) -> dict:
    """Which blocks leave with block `index`, and whether the request still
    stands without them: `{removable, reason, removed, remaining, drops_tools}`.

    A tool call and its result leave together, because the API rejects one
    without the other. The message the turn answers stays. The tool schemas
    can leave only when no tool call is left in the messages."""
    blocks = call.get("blocks", [])
    target = blocks[index]
    group = {index}
    if target.get("enc") in _PAIRED and target.get("ref"):
        group |= {i for i, b in enumerate(blocks)
                  if b.get("enc") in _PAIRED and b.get("ref") == target.get("ref")}
    remaining = [b for i, b in enumerate(blocks) if i not in group]
    out = {"removable": True, "reason": "", "removed": sorted(group), "remaining": remaining,
           "drops_tools": target.get("slot") == "tools"}

    def refuse(reason: str) -> dict:
        return {**out, "removable": False, "reason": reason}

    if target.get("rule") == "user.current":
        return refuse("This is the message the turn answers. Without it there is no question "
                      "to rerun.")
    if out["drops_tools"] and any(b.get("enc") in _PAIRED for b in remaining):
        return refuse("The messages hold tool calls, and the API rejects a tool call when no "
                      "tool is declared.")
    roles: dict[int, str] = {}
    for block in remaining:
        if block.get("slot") == "messages":
            roles.setdefault(block.get("msg"), block.get("role"))
    order = [roles[i] for i in sorted(roles)]
    if not order:
        return refuse("Without this block the request has no message left to send.")
    if order[0] != "user":
        return refuse("Without this block the conversation would open with an assistant "
                      "message, which the API rejects.")
    if order[-1] != "user":
        return refuse("Without this block the conversation would end on an assistant message, "
                      "which the model would continue rather than answer.")
    return out


def _estimate(call: dict, plan: dict, provider: str) -> dict:
    blocks = call.get("blocks", [])
    removed_tokens = sum(int(blocks[i].get("tokens") or 0) for i in plan["removed"])
    tokens_in = max(int(call.get("input_total") or 0) - removed_tokens, 0)
    tokens_out = int((call.get("usage") or {}).get("output_tokens") or 0)
    p_in, p_out = price_for(provider or "", call.get("model") or "")
    return {
        "input_tokens": tokens_in, "removed_tokens": removed_tokens,
        # the rerun's output length is not known before it runs; this assumes
        # it is as long as the original call's
        "output_tokens": tokens_out,
        "usd": round(tokens_in / 1e6 * p_in + tokens_out / 1e6 * p_out, 6),
        "price_in": p_in, "price_out": p_out,
    }


def _describe(call: dict, index: int, plan: dict, provider: str) -> dict:
    blocks = call.get("blocks", [])
    return {
        "turn_id": call.get("turn_id"), "call_index": call.get("call_index"), "block": index,
        "kind": call.get("kind"), "model": call.get("model") or "",
        "provider": call.get("provider") or provider,
        "removable": plan["removable"], "reason": plan["reason"],
        "removed": [{"index": i, "block_id": blocks[i].get("block_id"),
                     "type": blocks[i].get("type"), "rule": blocks[i].get("rule"),
                     "tokens": int(blocks[i].get("tokens") or 0)} for i in plan["removed"]],
        "estimate": _estimate(call, plan, call.get("provider") or provider),
    }


def _render(parts: list[tuple[str, str]]) -> str:
    """An output as text to diff: the reply text as it is, each tool call as
    one line. Thinking is counted by the caller, not diffed."""
    lines = []
    for kind, body in parts:
        if kind == "text":
            lines.append(body)
        elif kind == "tool_use":
            try:
                tool = json.loads(body)
            except ValueError:
                tool = {}
            lines.append(f"[tool call] {tool.get('name', '')} "
                         f"{json.dumps(tool.get('input', {}), sort_keys=True, ensure_ascii=False)}")
    return "\n".join(lines)


def _original(home: Path, call: dict) -> str:
    parts = []
    for out in call.get("outputs", []):
        body = blobs.get(home, out.get("block_id", ""))
        if body is None:
            raise manifest.MissingBody(out.get("block_id", ""))
        parts.append((out.get("type"), body))
    return _render(parts)


def _response_parts(response) -> list[tuple[str, str]]:
    parts = []
    for part in getattr(response, "content", None) or []:
        block = manifest.plain(part)
        if block.get("type") == "text":
            parts.append(("text", block.get("text") or ""))
        elif block.get("type") == "tool_use":
            parts.append(("tool_use", json.dumps({k: v for k, v in block.items() if k != "type"},
                                                 ensure_ascii=False, default=str)))
        elif block.get("type") in ("thinking", "redacted_thinking"):
            parts.append(("thinking", block.get("thinking") or ""))
    return parts


def word_diff(before: str, after: str) -> list[dict]:
    """`before` to `after` as `{op, text}` pieces, op being equal, delete or
    insert, compared word by word."""
    a, b = _PIECES.findall(before), _PIECES.findall(after)
    out: list[dict] = []

    def add(op: str, words: list[str]) -> None:
        if not words:
            return
        if out and out[-1]["op"] == op:
            out[-1]["text"] += "".join(words)
        else:
            out.append({"op": op, "text": "".join(words)})

    for op, a0, a1, b0, b1 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op == "equal":
            add("equal", a[a0:a1])
        else:
            add("delete", a[a0:a1])
            add("insert", b[b0:b1])
    return out


def _for_client(client, request: dict) -> dict:
    """The rebuilt request in the shape this client reads. The OpenAI-style
    adapter reads an assistant message's blocks by attribute, as the loop
    hands them over; the Anthropic client takes the plain dicts."""
    if not isinstance(client, OpenAICompatClient):
        return request
    messages = []
    for message in request["messages"]:
        content = message["content"]
        if message["role"] == "assistant" and isinstance(content, list):
            content = [SimpleNamespace(**part) for part in content]
        messages.append({"role": message["role"], "content": content})
    return {**request, "messages": messages}


def _call(client, request: dict):
    if hasattr(client.messages, "stream"):
        with client.messages.stream(**request) as stream:
            for _ in stream.text_stream:
                pass
            return stream.get_final_message()
    return client.messages.create(**request)


def _usage(response) -> tuple[int, int]:
    usage = getattr(response, "usage", None)

    def count(name: str) -> int:
        value = getattr(usage, name, 0)
        return value if isinstance(value, int) and not isinstance(value, bool) else 0

    return (count("input_tokens") + count("cache_read_input_tokens")
            + count("cache_creation_input_tokens"), count("output_tokens"))


def _append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def ablate(settings, payload: dict) -> dict:
    """POST /api/ablation {turn_id, call_index, block, confirm}.

    Without `confirm` the answer is the estimate and no model is called. With
    `confirm: true` the call runs once and the answer adds both outputs and
    their diff. A sentence under "error" says why a rerun was refused."""
    home = Path(settings.home)
    try:
        call, index = _find(home, payload)
    except Refused as exc:
        return {"error": str(exc)}
    plan = removal(call, index)
    out = _describe(call, index, plan, settings.provider)
    out["ran"] = False
    if not (isinstance(payload, dict) and payload.get("confirm") is True) or not plan["removable"]:
        return out
    if call.get("provider") and call["provider"] != settings.provider:
        return {**out, "error": f"This call ran on {call['provider']} and the dashboard is now "
                                f"on {settings.provider}. Switch back to rerun it."}
    try:
        request = manifest.rebuild(call, home, blocks=plan["remaining"], drop_empty=True)
        original = _original(home, call)
        if plan["drops_tools"]:
            request.pop("tool_choice", None)
        client = get_client(settings)
        request["model"] = request.get("model") or settings.model
        response = _call(client, _for_client(client, request))
    except manifest.MissingBody:
        return {**out, "error": "A block of this call is no longer in the blob store "
                                "(ESTATE_BLOB_RETENTION_DAYS swept it), so the call cannot be "
                                "rebuilt."}
    except SystemExit as exc:    # get_client's "no key" and "unknown provider" sentences
        return {**out, "error": str(exc)}
    except Exception as exc:
        return {**out, "error": f"The rerun failed: {type(exc).__name__}: {exc}"[:400]}

    parts = _response_parts(response)
    ablated = _render(parts)
    tokens_in, tokens_out = _usage(response)
    p_in, p_out = price_for(settings.provider, request["model"] or "")
    now = datetime.now(UTC)
    result = {
        **out, "ran": True, "ts": now.isoformat(timespec="milliseconds"),
        "model": request["model"] or "",
        "original": original, "ablated": ablated,
        "diff": word_diff(original, ablated), "same": original == ablated,
        "stop_reason": getattr(response, "stop_reason", None),
        "original_stop_reason": call.get("stop_reason"),
        "thinking_chars": sum(len(body) for kind, body in parts if kind == "thinking"),
        "tool_calls": sum(1 for kind, _ in parts if kind == "tool_use"),
        "usage": {"input_tokens": tokens_in, "output_tokens": tokens_out},
        "usd": round(tokens_in / 1e6 * p_in + tokens_out / 1e6 * p_out, 6),
    }
    _append(home / "usage.jsonl", {
        "ts": result["ts"], "provider": settings.provider, "model": result["model"],
        "kind": "ablation", "turn_id": call.get("turn_id"), "in": tokens_in, "out": tokens_out})
    _append(home / "traces" / "ablations" / f"{now.date().isoformat()}.jsonl", result)
    return result
