"""The loop guard: a model asking the same thing over and over is told, then stopped.

Each tool call is hashed (the tool's name and its arguments, keys sorted) into
a window of the turn's last WINDOW calls (decision 0010):

  3rd identical call   it runs, and its result ends with REPEAT_NOTE
  5th identical call   refused with REFUSAL; the tool does not run

A refused call stays in the window, so the 6th is refused too. Tools in
POLLING are read-only tools that may be asked the same thing again on
purpose; they are never counted.

One guard lives for one turn (app.py builds it in `_run_full_turn`).

On the API route the guard wraps `execute`, like the charter does. On the
plan route Claude Code calls the tools, so `pre_tool_use` is a PreToolUse
hook that counts and refuses; the hook leaves the note for a 3rd call, and
`execute` only adds that note, so a call is never counted twice. The hook
counts only Alfred's own tools (the registry's), never a workshop turn's
builtin Bash or Read.
"""

from __future__ import annotations

import hashlib
import json
from collections import deque
from typing import Any

WINDOW = 20
WARN_AT = 3
REFUSE_AT = 5
POLLING = frozenset({"list_mail", "list_events", "github_read"})

REPEAT_NOTE = ("\n\n[Loop guard: this is call {n} of '{tool}' with exactly these arguments "
               "this turn. You are repeating yourself. Use the result you have, or change "
               "the arguments.]")
REFUSAL = ("Refused by the loop guard: '{tool}' was already called {n} times this turn "
           "with exactly these arguments, so it did not run again. Answer with what you "
           "have, or tell the user what is stuck.")


def key_of(name: str, args: dict | None) -> str:
    """One call as a hash: the tool and its arguments, keys sorted."""
    raw = json.dumps({"tool": name, "args": args or {}}, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


class LoopGuard:
    """The tools as the loop sees them, with the repeat counter in front."""

    def __init__(self, registry, notify=None):
        self._registry = registry
        self._notify = notify or (lambda kind, ev: None)
        self.window: deque[str] = deque(maxlen=WINDOW)
        self.hooked = False            # True once a plan-route hook does the counting
        self._notes: dict[str, list[str]] = {}   # notes the hook left, by call key

    def __getattr__(self, name: str) -> Any:   # schemas, get, register, _tools ...
        return getattr(self._registry, name)

    def check(self, name: str, args: dict | None) -> tuple[str, str]:
        """Count one call: ("run", ""), ("warn", note) or ("stop", refusal)."""
        if name in POLLING:
            return "run", ""
        key = key_of(name, args)
        self.window.append(key)
        n = sum(1 for k in self.window if k == key)
        if n >= REFUSE_AT:
            self._notify("loop_guard", {"tool": name, "count": n, "action": "refused"})
            return "stop", REFUSAL.format(tool=name, n=n - 1)
        if n >= WARN_AT:
            self._notify("loop_guard", {"tool": name, "count": n, "action": "warned"})
            return "warn", REPEAT_NOTE.format(tool=name, n=n)
        return "run", ""

    def execute(self, name: str, args: dict[str, Any], notify=None) -> str:
        if self.hooked:   # the hook already counted this call
            pending = self._notes.get(key_of(name, args))
            note = pending.pop(0) if pending else ""
            return str(self._registry.execute(name, args, notify=notify)) + note
        action, text = self.check(name, args)
        if action == "stop":
            return text
        result = self._registry.execute(name, args, notify=notify)
        return str(result) + text if action == "warn" else result


def pre_tool_use(guard: LoopGuard, name_of=lambda name: name, then=None):
    """The loop guard as a PreToolUse hook, for the plan route. A 5th
    identical call is denied with the refusal; a 3rd leaves its note for
    `execute` to add to the result.

    `then` is the hook after this one (the approval queue). It runs here, so
    a note is left only for a call that will run: a call the queue denies
    never reaches `execute`, and its note would end up on a later call."""
    guard.hooked = True

    async def hook(input_data: dict, tool_use_id: str | None, context) -> dict:
        name = name_of(input_data.get("tool_name", ""))
        mine = guard.get(name) is not None   # one of Alfred's tools, not a builtin
        args = input_data.get("tool_input") or {}
        action, text = guard.check(name, args) if mine else ("run", "")
        if action == "stop":
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                           "permissionDecision": "deny",
                                           "permissionDecisionReason": text}}
        answer = await then(input_data, tool_use_id, context) if then is not None else {}
        if action == "warn" and not answer:
            guard._notes.setdefault(key_of(name, args), []).append(text)
        return answer
    return hook
