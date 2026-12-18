"""DETERMINISTIC EVAL: the WhatsApp webhook, offline.

The gateway had no tests. These pin the parts that guard the agent: a
payload without Meta's signature is refused, a sender outside
WHATSAPP_ALLOWED_PHONE is ignored, and a message's sender reaches the turn
as its `handle`, so `/pair <code>` from WhatsApp can link the phone to its
owner (decision 0017). That last one was a bug: the gateway never passed the
sender, so pairing from WhatsApp always answered "wrong or expired".
"""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.error
import urllib.request
from types import SimpleNamespace

import pytest

from estate.gateway import whatsapp
from evals.helpers import serve

SECRET = "app-secret"


class FakeAlfred:
    def __init__(self, *args, **kwargs):
        self.session = SimpleNamespace(session_id="")
        self.turns: list[dict] = []

    def respond(self, text, **kwargs):
        self.turns.append({"text": text, **kwargs})
        return SimpleNamespace(reply="noted")


@pytest.fixture
def webhook(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTATE_HOME", str(tmp_path / "home"))
    made: list[FakeAlfred] = []
    monkeypatch.setattr(whatsapp, "Alfred", lambda *a, **k: made.append(FakeAlfred()) or made[-1])
    sent: list[tuple] = []
    monkeypatch.setattr(whatsapp, "_send_message", lambda *a: sent.append(a) or True)
    handler = whatsapp._build_handler("token", "pnid", "verify", SECRET, allowed="15550001111")
    httpd = serve(handler)
    try:
        yield SimpleNamespace(url=f"http://127.0.0.1:{httpd.server_address[1]}/webhook",
                              alfred=made[0], sent=sent)
    finally:
        httpd.shutdown()
        httpd.server_close()


def _post(url: str, sender: str, text: str, secret: str = SECRET) -> int:
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": [
        {"from": sender, "text": {"body": text}}]}}]}]}).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    request = urllib.request.Request(url, body, {"X-Hub-Signature-256": sig,
                                                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as reply:
            # The gateway answers 200 before it runs the turn, and closes the
            # connection only once the turn is done: read to the end.
            reply.read()
            return reply.status
    except urllib.error.HTTPError as exc:
        return exc.code


def test_the_sender_reaches_the_turn_as_its_handle(webhook):
    assert _post(webhook.url, "15550001111", "/pair 123456") == 200
    [turn] = webhook.alfred.turns
    assert turn["text"] == "/pair 123456"
    assert turn["source"] == "whatsapp"
    assert turn["handle"] == "15550001111"
    assert webhook.sent == [("token", "pnid", "15550001111", "noted")]


def test_a_forged_signature_is_refused_and_runs_nothing(webhook):
    assert _post(webhook.url, "15550001111", "hello", secret="guess") == 403
    assert webhook.alfred.turns == []


def test_a_sender_who_is_not_allowed_is_ignored(webhook):
    assert _post(webhook.url, "15559999999", "hello") == 200
    assert webhook.alfred.turns == []
