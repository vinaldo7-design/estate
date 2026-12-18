"""One model turn for Donna, on the Claude plan, in her own lane (decision 0103).

Readers and the editor both run through `run`. It takes the turn's system
prompt, its message, the built-in tools it may switch on (the readers' two
web tools, or none for the editor) and the PreToolUse hook that guards them.
It returns a Turn: the reply, the tokens the turn used, and the tools it
called. The evals pass their own `runner` in place of the plan, so no test
needs a network or a key.

Her turns are traced by her own tracer under the agent key `oracle`, with
the message labelled `[Donna <label>]` (decision 0217), and her Stop request
ends one.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from estate.runtime import jobs, stop

# Every turn of hers starts on Opus: readers, the editor and the wildcards alike.
# Fable is never a starting tier (Mr Nair, 2026-12-12); she has no step-up.
MODEL = jobs.OPUS
MATERIAL_CHARS = 4000     # of one search or page, kept for a write-up


@dataclass
class Turn:
    reply: str
    tokens: int = 0
    tools: list[str] = field(default_factory=list)
    # what the web tools gave back, so a turn stopped at its cap can still be
    # written up (reader.read_in_steps), and whether the cap stopped it
    material: list[str] = field(default_factory=list)
    capped: bool = False


Runner = Callable[..., Turn]


def plan(home: Path, *, system: str, prompt: str, model: str, builtin: tuple[str, ...],
         hook, max_iterations: int, label: str, token_cap: int | None = None) -> Turn:
    """The real runner: plan_route.run_turn on the plan, with no MCP tools.
    With a `token_cap`, the turn stops at the first model call that reaches it."""
    from estate.loop import plan_route  # noqa: PLC0415
    from estate.ops.tracing import compose  # noqa: PLC0415
    from estate.runtime.oracle import lane, store  # noqa: PLC0415
    from estate.tools.registry import ToolRegistry  # noqa: PLC0415

    tracer = lane.tracer()
    tracer.asker = lane.asker
    used = {"tokens": 0}
    called: list[str] = []
    material: list[str] = []

    def count(kind, ev):
        if kind == "llm":
            usage = ev.get("usage") or {}
            used["tokens"] += int(usage.get("in") or 0) + int(usage.get("out") or 0)
        elif kind == "step":
            called.append(str(ev.get("tool") or ""))
        elif kind == "tool" and ev.get("output"):
            material.append(f"{ev.get('tool')} {ev.get('args')}:\n{str(ev['output'])[:MATERIAL_CHARS]}")

    cwd = store.folder(home)
    cwd.mkdir(parents=True, exist_ok=True)
    with tracer.turn(f"[Donna {label}] {prompt[:200]}", {"model": model, "oracle": label}):
        try:
            result = plan_route.run_turn(
                plan_route.PlanClient(cwd=cwd), model=model, system=system, history=[],
                user_message=prompt, tools=ToolRegistry(), max_iterations=max_iterations,
                notify=compose(count, tracer.event), hook=hook, cwd=cwd, builtin=builtin,
                should_stop=lambda: stop.requested(stop.ORACLE)
                or (token_cap is not None and used["tokens"] >= token_cap))
        except Exception as exc:
            tracer.end_turn(f"error: {type(exc).__name__}: {exc}", 0)
            raise
        tracer.end_turn(result.reply, result.iterations)
    capped = token_cap is not None and used["tokens"] >= token_cap
    return Turn(result.reply, used["tokens"], called, material, capped)
