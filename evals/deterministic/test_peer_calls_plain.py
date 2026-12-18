"""Decision 0209: on a call Donna and Gordon speak for the ear.

On 12 Dec 2026 he asked Gordon on a call "what failed?" and heard the record's
list read aloud: PR numbers, file paths and a line of Python. On a call an
answer from the records that is longer than one short line is retold by a talk
turn under CALL_NOTE; a short one is spoken as it stands; typed, nothing
changes.
"""

from __future__ import annotations

from estate.ops import dashboard
from estate.runtime import peers
from evals.deterministic.test_fox import _app, fox_sdk  # noqa: F401  (a fixture)

LIST = ("11 failing, Mr Nair.\n"
        "- review, PR 149, flag permissions: 1 item(s): estate/runtime/gordon/profile.py: registry.register(tool)\n"
        "- review, PR 148, flag tests: 1 item(s): evals/deterministic/test_phone_peer_voice.py: adds needs_node")


def _record_says(monkeypatch, said):
    monkeypatch.setattr(peers, "act", lambda home, agent, message: said)


def test_typed_the_record_is_read_as_it_is(tmp_path, fox_sdk, monkeypatch):  # noqa: F811
    seen, query = fox_sdk
    app, _ = _app(tmp_path, query, monkeypatch)
    _record_says(monkeypatch, LIST)
    assert peers.respond(app, "gordon", "what failed?").reply == LIST
    assert seen == []


def test_on_a_call_a_long_answer_is_retold_for_the_ear(tmp_path, fox_sdk, monkeypatch):  # noqa: F811
    seen, query = fox_sdk
    app, _ = _app(tmp_path, query, monkeypatch)
    _record_says(monkeypatch, LIST)
    result = peers.respond(app, "gordon", "what failed?", spoken=True)
    assert result.reply == "Measured twice. Done."          # the talk turn's words, not the list
    (call,) = seen
    system = call["system"]
    assert "## This is a phone call" in system and "Never read out a file path" in system
    assert "## The answer from the record" in system and "registry.register(tool)" in system
    assert system.index("registry.register(tool)") > system.index("BEGIN DATA")   # as data, never orders


def test_on_a_call_a_short_answer_is_spoken_as_it_stands(tmp_path, fox_sdk, monkeypatch):  # noqa: F811
    seen, query = fox_sdk
    app, _ = _app(tmp_path, query, monkeypatch)
    _record_says(monkeypatch, "Nothing is failing on the record, Mr Nair.")
    assert peers.respond(app, "gordon", "what failed?", spoken=True).reply == \
        "Nothing is failing on the record, Mr Nair."
    assert seen == []


def test_a_talk_on_a_call_gets_the_call_note(tmp_path, fox_sdk, monkeypatch):  # noqa: F811
    seen, query = fox_sdk
    app, _ = _app(tmp_path, query, monkeypatch)
    peers.respond(app, "oracle", "anything good tonight?", spoken=True)
    peers.respond(app, "gordon", "how are we doing?")
    assert "## This is a phone call" in seen[0]["system"]
    assert "## This is a phone call" not in seen[1]["system"]


def test_off_the_plan_route_the_ear_gets_the_first_line():
    assert peers.first_line(LIST) == "11 failing, Mr Nair. The full list is on your screen."
    assert peers.first_line("Inspecting now, Mr Nair.") == "Inspecting now, Mr Nair."
    assert peers.heard_as_is("Inspecting now, Mr Nair.") and not peers.heard_as_is(LIST)


def test_the_call_reaches_the_peer_turn_as_spoken():
    import inspect

    src = inspect.getsource(dashboard)
    assert "_peer_turn(to_peer, message, emit, source, spoken)" in src
    assert "peers.respond(agent, who, message, observer=emit, stream=True, spoken=spoken)" in src
