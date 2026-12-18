"""Decision 0025: calls to Anthropic's own API ask for prompt caching, other
endpoints and an explicit caller choice are left alone."""

from __future__ import annotations

from types import SimpleNamespace

from estate.loop import models


class _Messages:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def create(self, **kwargs):
        self.calls.append(("create", kwargs))
        return "created"

    def stream(self, **kwargs):
        self.calls.append(("stream", kwargs))
        return "streamed"

    def count_tokens(self, **kwargs):
        return "counted"


def _wrapped():
    inner = SimpleNamespace(messages=_Messages(), models="models-api")
    return inner, models.PromptCached(inner)


def test_create_and_stream_ask_for_caching():
    inner, client = _wrapped()
    assert client.messages.create(model="m", messages=[]) == "created"
    assert client.messages.stream(model="m", messages=[]) == "streamed"
    assert [kw["cache_control"] for _, kw in inner.messages.calls] == [{"type": "ephemeral"}] * 2


def test_a_callers_own_cache_choice_wins():
    inner, client = _wrapped()
    client.messages.create(model="m", cache_control={"type": "ephemeral", "ttl": "1h"})
    assert inner.messages.calls[0][1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}


def test_everything_else_passes_through():
    _, client = _wrapped()
    assert client.messages.count_tokens(model="m") == "counted"
    assert client.models == "models-api"


def _settings(provider: str, base_url: str = ""):
    return SimpleNamespace(provider=provider, api_key="sk-test", base_url=base_url,
                           model="", small_model="", home=None)


def test_only_the_first_party_endpoint_is_wrapped(monkeypatch):
    monkeypatch.delenv("ESTATE_BASE_URL", raising=False)
    first = models.get_client(_settings("anthropic"))
    assert isinstance(first, models.PromptCached)
    proxied = models.get_client(_settings("anthropic", base_url="http://127.0.0.1:9/"))
    assert not isinstance(proxied, models.PromptCached)
