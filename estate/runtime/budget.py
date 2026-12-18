"""The hard turn budget: a turn that runs too long stops and says what it has.

Decision 0016. Every turn but a workshop turn has three budgets:

  steps    ESTATE_MAX_ITERATIONS, the loop's own limit; its limit reply
           already answers rather than fails (estate/loop/agent.py)
  tokens   ESTATE_TURN_TOKENS, the turn's own model calls: the largest input
           any step sent (each step resends the prompt, so input is not added
           up) plus every step's output (default 600,000; 0 switches it off)
  time     ESTATE_TURN_SECONDS, from the turn's first event (default 600;
           0 switches it off)

The token and time budgets are checked between steps: when a tool has run,
or the model has asked for one. A model call that ends the turn is never cut
off, so a finished answer is never thrown away for a budget. Once a budget
is spent the turn stops, as the Stop button stops it (estate/runtime/stop.py),
and the reply is what was written, the tools that ran with the start of what
each returned, and what is left.

On the API route `check()` raises Spent from the observer, a BaseException
like TurnStopped, so it passes through the loop's own error handling. On the
plan route `due()` is polled with the Stop button and the SDK query is
cancelled; `from_stopped` then rewrites the stopped reply.
"""

from __future__ import annotations

import os
import time

from estate.runtime import stop

TOKENS_ENV, SECONDS_ENV = "ESTATE_TURN_TOKENS", "ESTATE_TURN_SECONDS"
DEFAULT_TOKENS, DEFAULT_SECONDS = 600_000, 600
LOOP_KINDS = (None, "loop", "final")   # llm events of the turn's own model calls
SHOWN = 160                            # characters of each tool's result in the reply


class Spent(BaseException):
    """The turn reached its token or time budget."""


def _env_int(name: str, default: int) -> int:
    try:
        return max(int(os.environ.get(name, default)), 0)
    except ValueError:
        return default


class TurnBudget:
    def __init__(self, max_tokens: int | None = None, max_seconds: float | None = None,
                 notify=None, clock=time.monotonic) -> None:
        self.max_tokens = _env_int(TOKENS_ENV, DEFAULT_TOKENS) if max_tokens is None else max_tokens
        self.max_seconds = (_env_int(SECONDS_ENV, DEFAULT_SECONDS) if max_seconds is None
                            else max_seconds)
        self._notify = notify or (lambda kind, ev: None)
        self._clock = clock
        self.started = clock()
        self.tokens = self.steps = self._in = self._out = 0
        self.calls: list[dict] = []    # the tool events, as the loop sent them
        self.tripped = ""              # the reason, once a budget is spent

    def spent(self) -> str:
        if self.max_tokens and self.tokens >= self.max_tokens:
            return f"token budget ({self.tokens:,} of {self.max_tokens:,} tokens)"
        elapsed = self._clock() - self.started
        if self.max_seconds and elapsed >= self.max_seconds:
            return f"time budget ({int(elapsed)} of {int(self.max_seconds)} seconds)"
        return ""

    def observe(self, kind: str, ev) -> None:
        """Count one event; at a point between steps, trip if a budget is spent."""
        if not isinstance(ev, dict):
            return
        between = False
        if kind == "llm" and ev.get("kind") in LOOP_KINDS:
            usage = ev.get("usage") if isinstance(ev.get("usage"), dict) else {}
            # Each step resends the whole prompt, and the plan route counts
            # cache reads as input, so input is counted once at its largest
            # (the context the turn grew to), and output every step.
            self._out += max(int(usage.get("out") or 0), 0)
            self._in = max(self._in, max(int(usage.get("in") or 0), 0))
            self.tokens = self._in + self._out
            self.steps += 1
            between = ev.get("stop_reason") == "tool_use"
        elif kind == "tool":
            self.calls.append(ev)
            between = True
        if between and not self.tripped and (reason := self.spent()):
            self.tripped = reason
            self._notify("budget", {"reason": reason, "tokens": self.tokens,
                                    "steps": self.steps, "tools": len(self.calls)})

    def check(self) -> None:
        if self.tripped:
            raise Spent(self.tripped)

    def due(self) -> bool:
        """For the plan route's poll: tripped, or past the time budget even
        in the middle of a step, since no event comes while a step hangs."""
        if self.tripped:
            return True
        elapsed = self._clock() - self.started
        if self.max_seconds and elapsed >= self.max_seconds:
            self.tripped = f"time budget ({int(elapsed)} of {int(self.max_seconds)} seconds)"
            self._notify("budget", {"reason": self.tripped, "tokens": self.tokens,
                                    "steps": self.steps, "tools": len(self.calls)})
            return True
        return False

    def reply(self, partial: str) -> str:
        """What the turn says: what it wrote, what ran, and what is left."""
        lines = []
        if (partial or "").strip():
            lines += [partial.strip(), ""]
        lines.append(f"I stopped here: this turn reached its {self.tripped}.")
        if self.calls:
            lines.append(f"Done so far, in {self.steps} steps:")
            for c in self.calls:
                out = " ".join(str(c.get("output") or "").split())
                more = "..." if len(out) > SHOWN else ""
                lines.append(f"- {c.get('tool') or 'a tool'}: {out[:SHOWN]}{more}")
        else:
            lines.append(f"No tool had run yet, after {self.steps} steps.")
        lines.append("Left: whatever of your request is not answered above. "
                     "Say \"go on\" and I will carry on from here.")
        return "\n".join(lines)

    def from_stopped(self, stopped_reply: str) -> str:
        """A plan turn's stopped reply, rewritten: the Stop note goes, since
        the owner did not press Stop, and the budget's account takes its place."""
        partial = (stopped_reply or "").strip().removesuffix(stop.NOTE).strip()
        return self.reply(partial)


def for_turn(*, workshop: bool, notify=None) -> TurnBudget | None:
    """A budget for one turn, or None for a workshop turn, which has its own."""
    return None if workshop else TurnBudget(notify=notify)
