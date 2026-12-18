"""DETERMINISTIC EVAL: an overloaded model call is retried, then falls back (decision 0016).

On the API route an overloaded (529) or rate-limited (429) answer is retried
twice with backoff; if it fails a third time, that one call goes to the next
size down in the routing table. Each retry and the fallback are trace events
and the receipt's `retry` key. Any other error is raised at once. The plan
route and workshop turns are never wrapped. No sleeping: the delays are 0.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from estate.runtime import model_retry
from estate.runtime import model_router as mr
from evals.helpers import make_alfred, response, text_block

OPUS, SONNET, HAIKU = mr.TABLE["deep"], mr.TABLE["standard"], mr.TABLE["quick"]


class Overloaded(Exception):
    status_code = 529


class RateLimited(Exception):
    status_code = 429


class Flaky:
    """A client that plays back a script; an exception in it is raised."""

    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        item = self.script.pop(0) if self.script else response([text_block("ok")])
        if isinstance(item, BaseException):
            raise item
        return item


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(model_retry, "DELAYS", (0, 0))


def _wrapped(script):
    events = []
    inner = Flaky(script)
    return inner, model_retry.Resilient(inner, lambda k, e: events.append((k, e))), events


def test_two_overloads_then_an_answer_is_two_retries_and_no_fallback():
    inner, client, events = _wrapped([Overloaded(), RateLimited(), response([text_block("hi")])])
    out = client.messages.create(model=OPUS, max_tokens=10, messages=[])
    assert out.content[0].text == "hi"
    assert [k for k, _ in events] == ["retry", "retry"]
    assert [c["model"] for c in inner.calls] == [OPUS, OPUS, OPUS]


def test_a_third_overload_falls_back_one_size_for_that_call_only():
    inner, client, events = _wrapped([Overloaded()] * 3 + [response([text_block("a")]),
                                                           response([text_block("b")])])
    client.messages.create(model=OPUS, messages=[])
    client.messages.create(model=OPUS, messages=[])
    assert [c["model"] for c in inner.calls] == [OPUS, OPUS, OPUS, SONNET, OPUS]
    (fallback,) = [e for k, e in events if k == "fallback"]
    assert fallback == {"from": OPUS, "to": SONNET, "error": "Overloaded"}


def test_another_error_is_raised_at_once():
    inner, client, events = _wrapped([ValueError("bad request")])
    with pytest.raises(ValueError):
        client.messages.create(model=OPUS, messages=[])
    assert len(inner.calls) == 1 and events == []


@pytest.mark.parametrize("model", [HAIKU, "gpt-5"])
def test_with_nothing_smaller_the_third_overload_is_raised(model):
    _, client, events = _wrapped([Overloaded()] * 3)
    with pytest.raises(Overloaded):
        client.messages.create(model=model, messages=[])
    assert [k for k, _ in events] == ["retry", "retry"]


def test_a_stream_is_retried_when_it_opens():
    opened = []

    class Stream:
        def __init__(self, fail):
            self.fail = fail

        def __enter__(self):
            if self.fail:
                raise Overloaded()
            return "stream"

        def __exit__(self, *exc):
            opened.append("closed")

    fails = [True, False]
    inner = SimpleNamespace(messages=SimpleNamespace(stream=lambda **kw: Stream(fails.pop(0))))
    client = model_retry.Resilient(inner, lambda k, e: None)
    with client.messages.stream(model=OPUS) as s:
        assert s == "stream"
    assert opened == ["closed"]


def test_stop_pressed_during_the_backoff_ends_the_turn_at_once(monkeypatch):
    from estate.runtime import stop
    monkeypatch.setattr(model_retry, "DELAYS", (30, 30))   # would hang if not honoured
    inner, client, _ = _wrapped([Overloaded(), response([text_block("late")])])
    stop.request()
    try:
        with pytest.raises(stop.TurnStopped):
            client.messages.create(model=OPUS, messages=[])
    finally:
        stop.clear()
    assert len(inner.calls) == 1


def test_never_on_the_plan_route_or_a_workshop_turn():
    assert model_retry.applies("anthropic", workshop=False)
    assert not model_retry.applies("claude-plan", workshop=False)
    assert not model_retry.applies("anthropic", workshop=True)


def test_a_whole_turn_recovers_and_the_receipt_and_trace_say_so(tmp_path):
    client = Flaky([response([text_block('{"retrieve": false}')]),
                    Overloaded(), Overloaded(), Overloaded(),
                    response([text_block("Hello.")])])
    app = make_alfred(tmp_path / "home", client=client, model=OPUS)
    result = app.respond("hello there, how are you doing today then")
    assert result.reply == "Hello."
    assert result.receipt["retry"] == {"retries": 2, "fallback": {"from": OPUS, "to": SONNET}}
    kinds = [json.loads(line)["type"] for f in (tmp_path / "home" / "traces").glob("*.jsonl")
             for line in f.read_text().splitlines()]
    assert kinds.count("retry") == 2 and kinds.count("fallback") == 1


def test_a_calm_turn_has_an_empty_retry_record(tmp_path):
    client = Flaky([response([text_block('{"retrieve": false}')]), response([text_block("Hi.")])])
    result = make_alfred(tmp_path / "home", client=client, model=OPUS).respond("hi")
    assert result.receipt["retry"] == {"retries": 0, "fallback": None}
