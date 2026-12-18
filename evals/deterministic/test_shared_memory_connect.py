"""DETERMINISTIC EVAL — `estate connect shared-memory` sets up Shared Memory safely.

Before this command, connecting meant hand-writing .estate/mcp.json from the
README, and the README showed an address that Shared Memory had retired: anyone
who followed it got a server that refused them. These tests pin what the
command does to that file (add, keep what is there, repair the retired
address, never overwrite a deliberate one) and that both doors reach it. No
browser opens: the sign-in is replaced by a stub.
"""

from __future__ import annotations

import json
import sys

import pytest

from estate.tools import mcp_cli, shared_memory


def _config(home):
    return json.loads((home / "mcp.json").read_text(encoding="utf-8"))


def _write(home, servers):
    home.mkdir(parents=True, exist_ok=True)
    (home / "mcp.json").write_text(json.dumps({"servers": servers}), encoding="utf-8")


def test_adds_shared_memory_to_a_fresh_config(tmp_path):
    status, spec = shared_memory.add_server(tmp_path)
    assert status == "added"
    assert _config(tmp_path)["servers"] == [
        {"name": "shared_memory", "url": "https://api.shared-memory.example/mcp", "oauth": True}]
    assert spec["name"] == "shared_memory"


def test_keeps_the_servers_already_there(tmp_path):
    _write(tmp_path, [{"name": "fs", "command": "npx", "args": ["x"]}])
    shared_memory.add_server(tmp_path)
    servers = _config(tmp_path)["servers"]
    assert servers[0] == {"name": "fs", "command": "npx", "args": ["x"]}
    assert [s["name"] for s in servers] == ["fs", "shared_memory"]


def test_running_it_twice_adds_nothing(tmp_path):
    shared_memory.add_server(tmp_path)
    status, _ = shared_memory.add_server(tmp_path)
    assert status == "present"
    assert len(_config(tmp_path)["servers"]) == 1


def test_a_config_copied_from_the_old_readme_is_moved_to_the_current_address(tmp_path):
    _write(tmp_path, [{"name": "shared_memory", "url": "https://d1o2fv4416yi84.cloudfront.net/mcp",
                       "oauth": True}])
    status, _ = shared_memory.add_server(tmp_path)
    assert status == "moved"
    assert _config(tmp_path)["servers"][0]["url"] == "https://api.shared-memory.example/mcp"


def test_a_deliberate_other_address_is_left_alone(tmp_path):
    _write(tmp_path, [{"name": "shared_memory", "url": "http://127.0.0.1:9000/mcp", "oauth": True}])
    status, _ = shared_memory.add_server(tmp_path)
    assert status == "conflict"
    assert _config(tmp_path)["servers"][0]["url"] == "http://127.0.0.1:9000/mcp"


def test_without_the_mcp_extra_it_says_how_to_install_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(shared_memory, "_has_mcp", lambda: False)
    reply = shared_memory.connect(tmp_path)
    assert "alfred[mcp]" in reply
    assert not (tmp_path / "mcp.json").exists()


@pytest.fixture
def signing(monkeypatch, tmp_path):
    """The mcp extra present, the token file in tmp_path, sign-in stubbed."""
    monkeypatch.setattr(shared_memory, "_has_mcp", lambda: True)
    token = tmp_path / "token.json"
    monkeypatch.setattr(mcp_cli, "_auth_file", lambda home, name: token)
    calls = []

    def stub(home, name, ok=True):
        calls.append(name)
        token.write_text(json.dumps({"tokens": {"access_token": "x"}}), encoding="utf-8")
        return True, f"\n  {name} — someone"

    monkeypatch.setattr(mcp_cli, "sign_in", stub)
    return calls, token


def test_connect_signs_in_once_and_says_what_happened(signing, tmp_path):
    calls, _ = signing
    reply = shared_memory.connect(tmp_path)
    assert calls == ["shared_memory"]
    assert reply.startswith("Added Shared Memory") and "Connected to Shared Memory" in reply
    assert "https://www.shared-memory.example/docs" in reply


def test_already_signed_in_opens_no_browser(signing, tmp_path):
    calls, token = signing
    shared_memory.add_server(tmp_path)
    token.write_text(json.dumps({"tokens": {"access_token": "x"}}), encoding="utf-8")
    reply = shared_memory.connect(tmp_path)
    assert calls == [], "a signed-in server must not send the user to the browser again"
    assert "already connected" in reply


def test_a_failed_sign_in_is_reported_not_hidden(monkeypatch, tmp_path):
    monkeypatch.setattr(shared_memory, "_has_mcp", lambda: True)
    monkeypatch.setattr(mcp_cli, "_auth_file", lambda home, name: tmp_path / "none.json")
    monkeypatch.setattr(mcp_cli, "sign_in",
                        lambda home, name: (False, "\n  Sign-in did not complete — 'shared_memory' has no token."))
    reply = shared_memory.connect(tmp_path)
    assert "Sign-in did not complete" in reply and "Connected" not in reply


def test_an_api_key_setup_needs_no_browser(signing, tmp_path):
    calls, _ = signing
    _write(tmp_path, [{"name": "shared_memory", "url": "https://api.shared-memory.example/mcp",
                       "auth_env": "ESTATE_MEMORY_API_KEY"}])
    reply = shared_memory.connect(tmp_path)
    assert calls == []
    assert "$ESTATE_MEMORY_API_KEY" in reply


def test_status_says_how_to_connect_when_nothing_is_set_up(tmp_path):
    assert shared_memory.status(tmp_path) == "not connected · run: estate connect shared-memory"


def test_status_names_the_account_once_signed_in(signing, tmp_path):
    _, token = signing
    shared_memory.add_server(tmp_path)
    assert shared_memory.status(tmp_path).startswith("configured · not signed in")
    token.write_text(json.dumps({"tokens": {"access_token": "x"}}), encoding="utf-8")
    assert shared_memory.status(tmp_path).startswith("connected · ")


def test_alfred_connections_lists_shared_memory(monkeypatch, tmp_path, capsys):
    from estate import integrations

    monkeypatch.setenv("ESTATE_HOME", str(tmp_path))
    integrations._HEALTH = None
    integrations.cli_main()
    out = capsys.readouterr().out
    assert "Shared Memory" in out and "estate connect shared-memory" in out


@pytest.fixture
def connector(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(shared_memory, "connect", lambda home: calls.append(home) or "stub: connected")
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "home"))
    return calls


def test_cli_door_reaches_the_connector(connector, monkeypatch, capsys):
    from estate.__main__ import main

    monkeypatch.setattr(sys, "argv", ["alfred", "connect", "shared-memory"])
    with pytest.raises(SystemExit) as exit_:
        main()
    assert exit_.value.code == 0 and connector
    assert "stub: connected" in capsys.readouterr().out


def test_chat_door_reaches_the_connector(connector):
    from estate.ops import commands, dashboard

    events = []
    dashboard._run_command(commands.parse("/connect shared-memory"), lambda kind, ev: events.append((kind, ev)))
    assert connector, "`/connect shared-memory` in the chat never reached the connector"
    assert events[-1][1]["reply"] == "stub: connected"
