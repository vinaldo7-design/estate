"""Retry and fall back: an overloaded model call is tried again, then sent one size down.

Decision 0016. On the API route the loop's client is wrapped in `Resilient`:

  1st and 2nd overload   wait DELAYS[n] seconds and try the same call again
  3rd overload           send that one call to the next size down in the
                         routing table (Opus to Sonnet, Sonnet to Haiku); the
                         call after it goes back to the turn's own model

"Overloaded" is a 529 or a 429 (rate limited), by status code or by the
SDK's class name, so it holds for every Anthropic-shaped provider. Any other
error is raised at once. A model outside the table, or Haiku, has nothing
smaller, and its third overload is raised as before.

Each retry is a `retry` event and the fallback a `fallback` event, so the
trace has them and the receipt (estate/ops/receipt.py) counts them.

Never on the plan route: there the unit Claude Code retries is a whole turn,
and running it again would run its tools, writes included, twice. Never on a
workshop turn (`applies`).
"""

from __future__ import annotations

from estate.runtime import stop
from estate.runtime.model_router import ORDER, TABLE

DELAYS = (2.0, 8.0)          # seconds before the 1st and the 2nd retry
STATUS = (429, 529)
NAMES = ("RateLimitError", "OverloadedError")


def applies(provider: str, *, workshop: bool) -> bool:
    """Whether a turn's loop client is wrapped: the API route, not a workshop turn."""
    from estate.loop.plan_route import PROVIDER  # noqa: PLC0415 -- keeps this module light

    return provider != PROVIDER and not workshop


def overloaded(exc: BaseException) -> bool:
    if getattr(exc, "status_code", None) in STATUS:
        return True
    if type(exc).__name__ in NAMES:
        return True
    low = str(exc).lower()
    return "overloaded" in low or "rate limit" in low


def smaller(model: str) -> str | None:
    """The table's next size down from `model`, or None."""
    for i, size in enumerate(ORDER):
        if TABLE[size] == model and i > 0:
            return TABLE[ORDER[i - 1]]
    return None


class _Messages:
    def __init__(self, inner, notify) -> None:
        self._inner, self._notify = inner, notify

    def _attempt(self, call, kwargs: dict):
        model = kwargs.get("model", "")
        for n, delay in enumerate(DELAYS, start=1):
            try:
                return call(kwargs)
            except Exception as exc:
                if not overloaded(exc):
                    raise
                self._notify("retry", {"attempt": n, "model": model,
                                       "error": type(exc).__name__})
                stop.wait(delay)   # Stop pressed while waiting ends the turn now
        try:
            return call(kwargs)
        except Exception as exc:
            down = smaller(model)
            if not overloaded(exc) or down is None:
                raise
            self._notify("fallback", {"from": model, "to": down, "error": type(exc).__name__})
            return call({**kwargs, "model": down})

    def create(self, **kwargs):
        return self._attempt(lambda kw: self._inner.create(**kw), kwargs)

    def stream(self, **kwargs):
        return _Stream(self, kwargs)

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _Stream:
    """A stream retried while it opens. A failure once text has started to
    arrive is not retried here (it would repeat what was shown); it reaches
    the loop, which handles it as it did before this wrapper."""

    def __init__(self, messages: _Messages, kwargs: dict) -> None:
        self._messages, self._kwargs, self._open = messages, kwargs, None

    def __enter__(self):
        def open_one(kw):
            cm = self._messages._inner.stream(**kw)
            entered = cm.__enter__()
            self._open = cm
            return entered
        return self._messages._attempt(open_one, self._kwargs)

    def __exit__(self, *exc):
        return self._open.__exit__(*exc) if self._open is not None else False


class Resilient:
    """A model client whose calls are retried, then sent one size down."""

    def __init__(self, client, notify=None) -> None:
        self._client = client
        self.messages = _Messages(client.messages, notify or (lambda kind, ev: None))

    def __getattr__(self, name):
        return getattr(self._client, name)
