"""The secrets guard: a tool call carrying something shaped like a key never runs.

Any call whose arguments hold a match for one of SHAPES (an Anthropic,
OpenAI-style, AWS, GitHub or Slack key, or a PEM private key block) is
refused before it runs and before the approval queue, so the key reaches no
tool, no outbox and no row of approvals.db (decision 0010). The refusal and
the `secret_block` event name the tool and the kind of key, never the value.

It is the outermost wrapper in front of the tools on the API route, and the
first PreToolUse hook on the plan route. The hook looks only at Alfred's own
tools: a workshop turn's builtin tools are left alone, since tests there
write fake key shapes on purpose.

Known gap: the loop's own `tool` event (sent from the protected agent.py)
still carries the arguments to the trace.
"""

from __future__ import annotations

import json
import re
from typing import Any

# (kind, pattern), most specific first. Each needs enough characters after
# its prefix that an ordinary word ("task-list") never matches.
SHAPES = (
    ("an Anthropic key", re.compile(r"(?<![A-Za-z0-9])sk-ant-[A-Za-z0-9_\-]{16,}")),
    ("an API key", re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{20,}")),
    ("a Stripe key", re.compile(r"(?<![A-Za-z0-9])[sr]k_(?:live|test)_[A-Za-z0-9]{16,}")),
    ("an AWS access key", re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Z0-9])")),
    ("a GitHub token", re.compile(r"(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{30,}"
                                  r"|github_pat_[A-Za-z0-9_]{30,})")),
    ("a Google API key", re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_\-]{35}")),
    ("a Slack token", re.compile(r"(?<![A-Za-z0-9])xox[abposre]-[A-Za-z0-9\-]{10,}")),
    ("a private key", re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----")),
)

REFUSAL = ("Refused: the arguments to '{tool}' hold something shaped like {kind}, so the call "
           "did not run and nothing was queued. Never put a key in a tool call. Tell the "
           "owner that keys belong in his .env file, and do not repeat the key.")


def found(args: Any) -> str:
    """The kind of key the arguments hold, or "" when they hold none."""
    text = json.dumps(args, ensure_ascii=False, default=str) if not isinstance(args, str) else args
    for kind, shape in SHAPES:
        if shape.search(text):
            return kind
    return ""


class SecretsGuard:
    """The tools as the loop sees them, with the secrets check in front."""

    def __init__(self, registry, notify=None):
        self._registry = registry
        self._notify = notify or (lambda kind, ev: None)

    def __getattr__(self, name: str) -> Any:   # schemas, get, register, _tools ...
        return getattr(self._registry, name)

    def check(self, name: str, args: Any) -> str:
        """The refusal for this call, or "" when it may go on."""
        kind = found(args)
        if not kind:
            return ""
        self._notify("secret_block", {"tool": name, "kind": kind})
        return REFUSAL.format(tool=name, kind=kind)

    def execute(self, name: str, args: dict[str, Any], notify=None) -> str:
        if refusal := self.check(name, args):
            return refusal
        # The outermost wrapper sees every call first, so once a call passes
        # it says the tool is starting (`tool.start` to every channel, 0017).
        # The charter and the approval gate sit inside; a call they hold still
        # started, and its approval.request or refusal follows.
        self._notify("tool_start", {"tool": name})
        return self._registry.execute(name, args, notify=notify)


def pre_tool_use(guard: SecretsGuard, name_of=lambda name: name):
    """The secrets guard as a PreToolUse hook, for the plan route: first of
    the hooks, so a refused call never reaches the charter or the queue."""
    async def hook(input_data: dict, tool_use_id: str | None, context) -> dict:
        name = name_of(input_data.get("tool_name", ""))
        if guard.get(name) is None:   # not one of Alfred's tools
            return {}
        refusal = guard.check(name, input_data.get("tool_input") or {})
        if not refusal:
            guard._notify("tool_start", {"tool": name})   # as execute() does (0017)
            return {}
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                       "permissionDecision": "deny",
                                       "permissionDecisionReason": refusal}}
    return hook
