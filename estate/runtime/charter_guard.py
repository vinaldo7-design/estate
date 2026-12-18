"""Charter enforcement: a turn on an enforced charter may use only its tools.

A charter (docs/interchange.md) is a route saved as a file with the tools it
may use. Most charters only audit. One with `enforce: true` in its front
matter also refuses: on a turn whose head matches it, a call to any tool
outside its allowed list is answered with a refusal the model reads, and the
tool never runs.

The head is what a turn knows before its first tool: the retrieval gate's
decision and the skills that loaded (triage is `quick` only on a turn the
loop never runs, so it is None here). When several enforced charters share a
head, the turn may use any tool any of them allows.

`guard` returns the registry itself when no enforced charter matches, so a
turn with nothing to enforce sends exactly the request it always sent
(evals/deterministic/test_manifest_payload_identical.py). The tool schemas
are never changed: the model still sees every tool, and a refused call is on
the trace as an attempt, which is what makes drift visible.

On the plan route (ESTATE_PROVIDER=claude-plan) Claude Code calls the tools,
so the same refusal is given by `pre_tool_use`, a PreToolUse hook that denies
the call before it runs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

REFUSAL = ("Refused: the charter {charters} is enforced for this kind of turn and does not "
           "allow '{tool}'. Allowed tools: {allowed}. Answer with those, or tell the user this "
           "needs a tool the charter does not allow.")


def head_of(gate: str | None, skills: list[str]) -> dict:
    """The head the audit binds a turn by (interchange.turn_head), for a turn
    that ran the loop."""
    return {"triage": None, "gate": gate, "skills": sorted(skills)}


def allowance(home: Path, head: dict) -> tuple[list[str], list[str]] | None:
    """(slugs, allowed tools) of the enforced charters with this head, or None
    when no enforced charter covers it."""
    from estate.ops import interchange  # noqa: PLC0415 -- the ops stack loads only when asked

    charters, _ = interchange.read_charters(Path(home))
    mine = [c for c in charters if c.get(interchange.ENFORCE) is True and c["head"] == head]
    if not mine:
        return None
    allowed: list[str] = []
    for charter in mine:
        allowed += [t for t in charter["allowed_tools"] if t not in allowed]
    return [c["slug"] for c in mine], allowed


class GuardedTools:
    """The registry as the loop sees it, with a charter in front of `execute`."""

    def __init__(self, registry, slugs: list[str], allowed: list[str], notify=None):
        self._registry = registry
        self.slugs = slugs
        self.allowed = allowed
        self._notify = notify or (lambda kind, ev: None)

    def __getattr__(self, name: str) -> Any:   # schemas, get, register, _tools ...
        return getattr(self._registry, name)

    def execute(self, name: str, args: dict[str, Any], notify=None) -> str:
        if name in self.allowed:
            return self._registry.execute(name, args, notify=notify)
        return self.refuse(name)

    def refuse(self, name: str) -> str:
        """Report the refused call and return what the model reads instead."""
        self._notify("charter_block", {"tool": name, "charters": list(self.slugs),
                                       "allowed": list(self.allowed)})
        return REFUSAL.format(charters=", ".join(self.slugs), tool=name,
                              allowed=", ".join(self.allowed) or "none")


def pre_tool_use(guarded: GuardedTools, name_of=lambda name: name):
    """The charter as a PreToolUse hook, for the plan route
    (estate/loop/plan_route.py), where Claude Code makes the tool calls.

    A call outside the charter is denied before it runs, with the same
    charter_block event and the same refusal text as `execute`; Claude Code
    hands the text to the model as the call's result. `name_of` turns the
    name Claude Code reports (mcp__alfred__<tool>) into the registry's."""
    async def hook(input_data: dict, tool_use_id: str | None, context) -> dict:
        name = name_of(input_data.get("tool_name", ""))
        if name in guarded.allowed:
            return {}
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                       "permissionDecision": "deny",
                                       "permissionDecisionReason": guarded.refuse(name)}}
    return hook


def guard(registry, home: Path, head: dict, notify=None):
    """The registry behind the enforced charters for `head`, or the registry
    itself when none applies. A charter file that cannot be read never stops
    a turn: it is reported on the Interchange page instead."""
    try:
        found = allowance(home, head)
    except Exception:   # a bad charters/ folder must not take the agent down
        return registry
    if found is None:
        return registry
    slugs, allowed = found
    return GuardedTools(registry, slugs, allowed, notify)
