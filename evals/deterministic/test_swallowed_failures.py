"""DETERMINISTIC EVAL: a caught failure leaves a log line (decision 0043).

Each of these caught `Exception` and passed, so a failure left no trace. They
still must not raise: a gateway that will not stop must not stop the others,
and closing MCP sessions must not hang shutdown. Now each says what failed.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace


def test_a_gateway_that_fails_to_stop_is_logged_and_the_rest_still_stop(caplog):
    from estate.gateway.supervisor import GatewaySupervisor

    stopped = []

    class Handle:
        def __init__(self, name, fails):
            self.name, self.fails = name, fails

        def stop(self):
            if self.fails:
                raise RuntimeError("socket already closed")
            stopped.append(self.name)

        def status(self):
            return None

    supervisor = GatewaySupervisor({}, {})
    supervisor._handles = {"discord": Handle("discord", True), "whatsapp": Handle("whatsapp", False)}
    with caplog.at_level(logging.WARNING, logger="estate.gateway.supervisor"):
        supervisor.shutdown()
    assert stopped == ["whatsapp"] and supervisor._handles == {}
    assert "discord" in caplog.text and "socket already closed" in caplog.text


def test_an_mcp_bridge_that_cannot_close_its_sessions_says_so_and_still_stops(monkeypatch, caplog):
    from estate.tools import mcp_client

    calls = []
    bridge = mcp_client.MCPBridge.__new__(mcp_client.MCPBridge)
    bridge._stack = SimpleNamespace(aclose=lambda: "a coroutine")
    bridge._loop = SimpleNamespace(call_soon_threadsafe=lambda fn: calls.append("stop"), stop=None)
    bridge._thread = SimpleNamespace(join=lambda timeout=None: calls.append("join"))

    def refuse(coro, loop):
        raise RuntimeError("event loop is closed")

    monkeypatch.setattr(mcp_client.asyncio, "run_coroutine_threadsafe", refuse)
    with caplog.at_level(logging.WARNING, logger="estate.tools.mcp_client"):
        bridge.close()
    assert "event loop is closed" in caplog.text
    assert calls == ["stop", "join"]
