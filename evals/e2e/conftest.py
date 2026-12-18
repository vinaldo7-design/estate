"""The end-to-end suite's world: the real dashboard, a fake model, no network.

Decision 0023. The dashboard's own `Handler` is served from a thread on a
free loopback port, with a temp ESTATE_HOME, and the browser gateway's shared
agent is an Alfred built on `FakeModel` below. Nothing here needs a key, and
`socket.connect` refuses every address that is not loopback for the session,
so a page that reached the internet fails instead of passing on a good day.

Playwright is imported only by the test module, so a machine without the
`[e2e]` extra skips with a sentence rather than failing to collect.
"""

from __future__ import annotations

import os
import socket
import threading
from types import SimpleNamespace

import pytest

from evals.helpers import response, text_block, tool_block

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
REPLY = "Good evening. This reply comes from the fake model, word by word."


def _user_text(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    return " ".join(str(b.get("text", "")) for b in content or [] if isinstance(b, dict))


def _after_tool(message: dict) -> bool:
    content = message.get("content")
    return isinstance(content, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in content)


class _Stream:
    """The shape of `client.messages.stream(...)`: text in pieces, then the message."""

    def __init__(self, final):
        self._final = final
        self.text_stream = [w + " " for w in REPLY.split()] if final.content[0].type == "text" else []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self._final


class FakeModel:
    """A rule-based model: the same message always gets the same answer.

    A call with no tools (the retrieval gate, consolidation) gets a JSON "no".
    A message about lunch or dinner asks for create_event, which the approval
    queue holds; once the tool's result is back it says so. Anything else gets
    REPLY, streamed in words."""

    def __init__(self):
        self.messages = SimpleNamespace(create=self._create, stream=self._stream)

    def _answer(self, kwargs):
        if not kwargs.get("tools"):
            return response([text_block('{"retrieve": false}')])
        messages = kwargs.get("messages") or [{}]
        last = messages[-1]
        if _after_tool(last):
            return response([text_block("That is waiting for your approval.")])
        text = _user_text(last).lower()
        for meal, hour in (("breakfast", "08:00"), ("lunch", "12:30"), ("dinner", "19:30")):
            if meal in text:
                return response([tool_block("create_event", {
                    "title": f"{meal.title()} with Sam", "start": f"2026-12-10T{hour}"},
                    call_id=f"tu_{meal}")], stop_reason="tool_use")
        return response([text_block(REPLY)])

    def _create(self, **kwargs):
        return self._answer(kwargs)

    def _stream(self, **kwargs):
        return _Stream(self._answer(kwargs))


# Module scope, not session: a bare `pytest evals` must not carry the guard,
# the fake key or the swapped agent into the tests collected after these.
@pytest.fixture(scope="module")
def no_network():
    real_connect, real_lookup = socket.socket.connect, socket.getaddrinfo

    def connect(sock, address):
        if isinstance(address, tuple) and address[0] not in LOOPBACK:
            raise OSError(f"e2e: no network, refused {address[0]}")
        return real_connect(sock, address)

    def lookup(host, *args, **kwargs):
        # refused at once, so an offline name lookup cannot stall a page
        if host not in LOOPBACK and host is not None:
            raise socket.gaierror(f"e2e: no network, refused a lookup of {host}")
        return real_lookup(host, *args, **kwargs)

    socket.socket.connect, socket.getaddrinfo = connect, lookup
    yield
    socket.socket.connect, socket.getaddrinfo = real_connect, real_lookup


@pytest.fixture(scope="module")
def dashboard(tmp_path_factory, no_network):
    """(base URL, home) of a running dashboard with the fake model behind it."""
    home = tmp_path_factory.mktemp("e2e-home")
    saved = {k: os.environ.get(k) for k in ("ESTATE_HOME", "ANTHROPIC_API_KEY")}
    os.environ["ESTATE_HOME"] = str(home)
    # Never a real key: a .env's key would otherwise be loaded and used.
    os.environ["ANTHROPIC_API_KEY"] = "e2e-offline"

    from estate.db import connect
    from estate.ops import browser_agent
    from estate.ops import dashboard as dash
    from evals.helpers import make_alfred

    agent = make_alfred(home, client=FakeModel(), conn=connect(home, check_same_thread=False),
                        approvals=True)
    # get_client fills in the default model ids, and a fake client skips it.
    # Left empty, chat_stream reads them as a route switch and rebuilds the
    # agent on a real client after the first turn.
    from estate.loop.models import models_for

    agent.settings.model, agent.settings.small_model = models_for(
        "anthropic", agent.settings.model, agent.settings.small_model)
    agent.session.session_id = browser_agent.resume_or_new_session(agent.conn)
    browser_agent._agent = agent
    browser_agent._dashboard_session = agent.session.session_id

    server = dash.Server(("127.0.0.1", 0), dash.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", home
    server.shutdown()
    server.server_close()
    browser_agent._agent = None
    browser_agent._dashboard_session = None
    agent.close()
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
