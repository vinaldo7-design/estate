"""Model routing: size up each message, then pick the model that fits it.

Vinay approved this on 2026-12-08, with this table and a week in shadow mode:

    size       model               when
    quick      claude-haiku-5-5    greetings, thanks, one-line facts
    standard   claude-sonnet-5-5   everything in between
    deep       claude-opus-5-5     design, debugging, research, long or code-heavy asks
    workshop   claude-opus-5-5     a /workshop turn, where Alfred changes his own code
                                   (claude-fable-5-2 is the other choice here)

How it decides, in order:

  1. A /workshop turn is "workshop".
  2. The message is sized by plain rules (`size_up`): no model call, so the
     sizing costs nothing, adds no wait, and gives the same answer every time.
  3. It escalates once, one size up from the last turn's pick, on a hard
     signal: the message asks to try again, or the last turn hit its step
     limit or had two or more tools fail. It never escalates twice in a row.
  4. It is sticky (decision 0010): with routing on, in the same chat session
     and within STICKY_MINUTES of a turn the pick answered, a smaller size
     keeps that turn's size, so the prompt cache is kept. A bigger size
     always wins. The ledger row says `sticky`. Shadow mode never holds a
     size: it records only what the sizer would pick.

What it does with the pick depends on ESTATE_ROUTING:

  shadow (the default)  record the pick and why, and change nothing: the
                        model you chose still answers. A week of these rows
                        shows whether the table would have helped.
  on                    the pick answers the turn, unless you chose a model
                        yourself (/model <name> or "use haiku"), which always
                        wins until you type /model auto.
  off                   no sizing, nothing recorded.

A call turn (decision 0046: the dashboard or phone call, or `make voice`) is
the exception to shadow mode: it is answered by the call model,
ESTATE_CALL_MODEL (default the standard tier, Sonnet), with no thinking
budget, unless the sizer or an escalation says deep, when Opus answers with
the deep budget. It is never sticky. A model chosen by hand still wins, and
routing off still turns it off.

Routing only runs on a Claude route (the plan or the Anthropic API), because
the table names Claude models.

Every turn's pick and outcome is one line of ~/.estate/routing.jsonl, so
Alfred's self-memory can read it and propose changes to the table each week.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

MODE_ENV = "ESTATE_ROUTING"
MANUAL_ENV = "ESTATE_ROUTING_MANUAL"   # "1" while a model you chose is pinned
MODES = ("shadow", "on", "off")
CALL_ENV = "ESTATE_CALL_MODEL"   # the model a call turn runs on (decision 0046)
LEDGER = Path("routing.jsonl")   # beside state.db: ~/.estate/self is Alfred's own store
CLAUDE_PROVIDERS = ("claude-plan", "anthropic")

TABLE = {
    "quick": "claude-haiku-5-5",
    "standard": "claude-sonnet-5-5",
    "deep": "claude-opus-5-5",
    "workshop": "claude-opus-5-5",
}
ORDER = ("quick", "standard", "deep")

DEEP_WORDS = (
    "design", "architect", "architecture", "plan", "research", "refactor", "debug",
    "investigate", "analyse", "analyze", "compare", "strategy", "build", "implement",
    "prove", "review", "step by step", "essay", "write up", "write-up", "report",
    "why does", "why is", "why do", "trade-off", "tradeoff", "evaluate",
)
QUICK_START = re.compile(
    r"^\s*(hi|hello|hey|thanks|thank you|cheers|ok|okay|yes|no|yep|nope|sure|"
    r"good (morning|night|evening)|what time|what's the time|what day|what is the date)\b",
    re.IGNORECASE)
RETRY = re.compile(
    r"\b(try again|try that again|that'?s wrong|that is wrong|not right|redo|do it again|"
    r"that didn'?t work|still wrong|you'?re wrong|you are wrong|wrong answer|"
    r"that'?s incorrect|that is incorrect)\b", re.IGNORECASE)
KINDS = (
    ("code", ("code", "bug", "debug", "function", "python", "error", "test", "repo", "commit",
              "file", "script", "eval", "lint", "stack trace")),
    ("research", ("research", "find out", "look up", "search", "compare", "news",
                  "latest", "sources")),
    ("writing", ("write", "draft", "email", "essay", "rewrite", "edit", "summar")),
    ("planning", ("plan", "schedule", "calendar", "meeting", "remind", "todo", "to-do")),
)
LONG = 700          # characters: a message this long is deep work
SHORT = 6           # words: a message this short, with no deep word, is quick
FAILED_TOOLS = 2    # this many failed tools in a turn is a hard signal
STICKY_MINUTES = 30

# Decision 0016: each size's reasoning effort, as Claude Code's thinking budget,
# and its output budget, both in tokens. On the plan route they reach Claude
# Code's subprocess as environment variables, through the query's options
# (EffortClient below), and only when the pick answers the turn.
EFFORT = {
    "quick": {"level": "low", "thinking": 0, "max_output": 4096},
    "standard": {"level": "medium", "thinking": 4000, "max_output": 16000},
    "deep": {"level": "high", "thinking": 16000, "max_output": 32000},
}
EFFORT_ENV = {"thinking": "MAX_THINKING_TOKENS", "max_output": "CLAUDE_CODE_MAX_OUTPUT_TOKENS"}


@dataclass
class Decision:
    size: str
    kind: str
    pick: str
    reason: str
    mode: str
    manual: bool = False
    escalated: bool = False
    applied: bool = False     # True when the pick answered the turn
    used: str = ""            # the model that actually answered
    session: str = ""         # the chat session the turn belongs to
    sticky: bool = False      # True when the last turn's bigger size was kept
    effort_applied: bool = False   # True when the size's effort reached a plan turn
    signal: str = ""          # the signal from the last turn that fired, if any (decision 0016)
    own: str = ""             # the model set before routing: the other choice when the pick answers
    alone: str = ""           # the sizer's size alone, before escalation or stickiness
    call: bool = False        # a call turn: the call model answers unless deep (decision 0046)


def call_model() -> str:
    """The model a call turn runs on when it is not deep (decision 0046)."""
    return os.environ.get(CALL_ENV, "").strip() or TABLE["standard"]


def effort_size(decision: Decision) -> str:
    """Whose effort a turn gets: its size's, except that a call turn that is
    not deep gets the quick budget, with no thinking, so speech starts sooner."""
    return "quick" if decision.call and decision.size != "deep" else decision.size


def effort_env(size: str) -> dict[str, str]:
    """The environment a plan turn of this size gives Claude Code, or {}."""
    budget = EFFORT.get(size)
    return {var: str(budget[key]) for key, var in EFFORT_ENV.items()} if budget else {}


def with_env(options, extra: dict[str, str]):
    """`options` with `extra` laid over its environment. Options are the SDK's
    ClaudeAgentOptions, or a plain dict where the evals stand one in."""
    if isinstance(options, dict):
        return {**options, "env": {**(options.get("env") or {}), **extra}}
    options.env = {**(getattr(options, "env", None) or {}), **extra}
    return options


class EffortClient:
    """A plan client whose turn query carries one size's effort. Every other
    call (the gate, consolidation) passes through unchanged."""

    def __init__(self, client, env: dict[str, str]) -> None:
        self._client, self._env = client, env

    def query(self, *, prompt, options):
        return self._client.query(prompt=prompt, options=with_env(options, self._env))

    def __getattr__(self, name):
        return getattr(self._client, name)


def mode() -> str:
    value = os.environ.get(MODE_ENV, "shadow").strip().lower() or "shadow"
    return value if value in MODES else "shadow"


def manual() -> bool:
    return os.environ.get(MANUAL_ENV, "").strip() == "1"


def kind_of(message: str) -> str:
    """The message's kind, from the first KINDS word it holds. A word must
    start a word of the message, so "latest" is not "test" and "retrieval"
    is not "eval"; it may end inside one, so "summar" finds "summary"."""
    low = message.lower()
    for kind, words in KINDS:
        if any(re.search(rf"\b{re.escape(w)}", low) for w in words):
            return kind
    return "chat"


def size_up(message: str) -> tuple[str, str]:
    """(size, reason) for one message, by plain rules."""
    text = message.strip()
    low = text.lower()
    words = len(text.split())
    deep = next((w for w in DEEP_WORDS if re.search(rf"\b{re.escape(w)}", low)), None)
    if "```" in text:
        return "deep", "the message holds code"
    if len(text) >= LONG:
        return "deep", f"a long message ({len(text)} characters)"
    if deep:
        return "deep", f'it holds a deep-work word ("{deep}")'
    if QUICK_START.match(text) and words <= 12:
        return "quick", "a greeting, a thanks or a one-line fact"
    if words <= SHORT:
        return "quick", f"a short message ({words} word{'' if words == 1 else 's'})"
    return "standard", "an everyday ask"


def bump(size: str) -> str:
    if size not in ORDER:
        return size
    return ORDER[min(ORDER.index(size) + 1, len(ORDER) - 1)]


def last_row(home: Path) -> dict | None:
    path = Path(home) / LEDGER
    try:
        with path.open("rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(f.tell() - 8192, 0))
            lines = f.read().decode("utf-8", "replace").strip().splitlines()
        return json.loads(lines[-1]) if lines else None
    except (OSError, ValueError, IndexError):
        return None


def hard_signal(row: dict | None, thumbs: dict | None = None) -> str:
    """Why the last turn calls for a bigger model next, or "". `thumbs` is
    the owner's latest thumb per turn id (estate/ops/corpus.py thumbs)."""
    if not row:
        return ""
    if (thumbs or {}).get(row.get("turn_id") or "") == "down":
        return "you gave the last reply a thumbs down"
    if row.get("limit_reached"):
        return "the last turn hit its step limit"
    if (row.get("loop_guard") or 0) >= 1:
        return "the loop guard caught a repeated call last turn"
    if (row.get("tool_failures") or 0) >= FAILED_TOOLS:
        return f"{row['tool_failures']} tools failed last turn"
    return ""


def _thumbs(home: Path, row: dict | None) -> dict:
    """The owner's thumbs, read only when the last turn has an id. A record
    that cannot be read gives none, never a failed turn."""
    if not (row and row.get("turn_id")):
        return {}
    try:
        from estate.ops import corpus  # noqa: PLC0415 -- read only when needed
        return corpus.thumbs(Path(home))
    except Exception:
        return {}


def minutes_since(row: dict, now: float | None = None) -> float | None:
    """How long ago a ledger row was written, or None when its time is unreadable."""
    try:
        then = datetime.strptime(row["ts"], "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except (KeyError, TypeError, ValueError):
        return None
    return ((time.time() if now is None else now) - then) / 60


def holds(last: dict | None, size: str, *, session: str, now: float | None = None) -> bool:
    """Whether the last turn's size is kept in place of a smaller `size`:
    the same session, the pick answered it, and it was under STICKY_MINUTES ago."""
    if not (last and session and last.get("session") == session and last.get("applied")):
        return False
    if last.get("size") not in ORDER or size not in ORDER:
        return False
    if ORDER.index(size) >= ORDER.index(last["size"]):
        return False
    age = minutes_since(last, now)
    return age is not None and 0 <= age <= STICKY_MINUTES


def decide(message: str, *, home: Path, provider: str, workshop: bool = False,
           session: str = "", now: float | None = None,
           call: bool = False) -> Decision | None:
    """The pick for this turn, or None when routing is off or the route is
    not a Claude one. `now` is for evals: a fake clock, in epoch seconds.
    `call` marks a call turn (decision 0046)."""
    current = mode()
    if current == "off" or provider not in CLAUDE_PROVIDERS:
        return None
    kind = kind_of(message)
    if workshop:
        return Decision("workshop", "code", TABLE["workshop"], "a workshop turn",
                        current, manual=manual(), session=session)
    size, reason = size_up(message)
    alone = size
    escalated = sticky = False
    last = last_row(home)
    why = ("you asked to try again" if RETRY.search(message)
           else hard_signal(last, _thumbs(home, last)))
    if why and last and not last.get("escalated") and last.get("size") in ORDER:
        up = bump(last["size"])
        if ORDER.index(up) > ORDER.index(size):
            size, reason, escalated = up, f"one size up from the last turn: {why}", True
    if call:   # decision 0046: never sticky, and the call model unless deep
        pick = TABLE["deep"] if size == "deep" else call_model()
        return Decision(size, kind, pick, f"a call: {reason}", current,
                        manual=manual(), escalated=escalated, session=session,
                        signal=why, alone=alone, call=True)
    if current == "on" and holds(last, size, session=session, now=now):
        size, sticky = last["size"], True
        reason = f"kept the last turn's model for the prompt cache (alone: {reason})"
    return Decision(size, kind, TABLE[size], reason, current,
                    manual=manual(), escalated=escalated, session=session, sticky=sticky,
                    signal=why, alone=alone)


def applies(decision: Decision | None) -> bool:
    """Whether the pick answers the turn: with routing on, or on a call turn
    in shadow mode too (decision 0046), and never with a model pinned by hand."""
    return (bool(decision) and not decision.manual
            and (decision.mode == "on" or decision.call))


def record(home: Path, decision: Decision, *, turn_id: str = "", latency_ms: int = 0,
           iterations: int = 0, tool_failures: int = 0, limit_reached: bool = False,
           retries: int = 0, loop_guard: int = 0) -> dict:
    """Append this turn's pick and outcome to the routing ledger. Never
    rewrites a line; a ledger that cannot be written is skipped.
    `loop_guard` counts the turn's loop-guard warnings and refusals."""
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "turn_id": turn_id,
           **asdict(decision), "latency_ms": latency_ms, "iterations": iterations,
           "tool_failures": tool_failures, "limit_reached": limit_reached,
           "loop_guard": loop_guard,
           "retries": retries, "thumbs": None}
    path = Path(home) / LEDGER
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass
    return row


def model_name(model_id: str) -> str:
    """A model id as a person says it: claude-opus-5-5 is "Opus 5.5". A dated
    id keeps its version and drops the date."""
    parts = (model_id or "").removeprefix("claude-").split("-")
    family, version = parts[0], [p for p in parts[1:] if p.isdigit() and len(p) < 4]
    return f"{family.capitalize()} {'.'.join(version)}".strip() if family else ""


def summary(decision: Decision) -> str:
    """The receipt's short line: the model, then the size and the kind."""
    head = "routed to" if decision.applied else "would pick"
    return f"{head} {model_name(decision.pick)} · {decision.size} · {decision.kind}"


def receipt(decision: Decision) -> dict:
    """The routing part of a turn's receipt: what it would pick and why."""
    return {"summary": summary(decision), "name": model_name(decision.pick),
            "size": decision.size, "kind": decision.kind, "pick": decision.pick,
            "reason": decision.reason, "mode": decision.mode, "manual": decision.manual,
            "escalated": decision.escalated, "applied": decision.applied,
            "used": decision.used, "sticky": decision.sticky, "call": decision.call,
            # what the size asks of a plan turn, and whether it reached one
            "effort": ({**EFFORT[effort_size(decision)], "applied": decision.effort_applied}
                       if effort_size(decision) in EFFORT else None)}


def describe() -> str:
    """The table and the mode, as a short reply for /model auto and /routing."""
    rows = "\n".join(f"- {size}: {model}" for size, model in TABLE.items())
    state = {"shadow": "shadow mode: I record what I would pick, and your model still answers",
             "on": "on: the pick answers each turn",
             "off": "off"}[mode()]
    pinned = (" You chose a model by hand, so it wins until you type `/model auto`."
              if manual() else "")
    return f"Model routing is {state}.{pinned}\n\n{rows}"
