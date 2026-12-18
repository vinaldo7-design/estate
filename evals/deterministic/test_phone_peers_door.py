"""Donna's and Gordon's pages through the phone door itself: the real
handler, a real key, a fresh home. Offline and 0/1.

The page modules are tested on their own (test_phone_donna, test_phone_gordon).
This file checks the wiring between the door and them, which those cannot see:

1. every route of theirs is refused without a key
2. with a key, each GET answers from its store, and an empty home is not an error
3. each POST writes what the page module writes, and a bad one is refused
4. their files are served
"""
from __future__ import annotations

import json

import pytest

from estate.ops import phone
from estate.runtime.gordon import store as gstore
from estate.runtime.oracle import requests
from evals.deterministic.test_phone import call, door  # noqa: F401  (a fixture)

GETS = ["/phone/api/donna", "/phone/api/donna/chat", "/phone/api/donna/report/1",
        "/phone/api/gordon", "/phone/api/gordon/chat", "/phone/api/gordon/report"]
POSTS = ["/phone/api/donna/thumb", "/phone/api/donna/answer", "/phone/api/donna/cancel"]
FILES = ["/phone/peers.js", "/phone/donna.js", "/phone/donna.css", "/phone/gordon.js", "/phone/gordon.css"]


def _json(reply):
    return reply[0], json.loads(reply[1])


@pytest.mark.parametrize("method, path", [("GET", p) for p in GETS] + [("POST", p) for p in POSTS])
def test_every_route_of_theirs_is_refused_without_a_key(door, method, path):  # noqa: F811
    assert call(door["base"], method, path)[0] in (401, 403)
    assert call(door["base"], method, path, key="not-a-key")[0] in (401, 403)


def test_on_an_empty_home_each_page_answers_and_creates_no_store(door):  # noqa: F811
    key = phone.add(door["home"], "pixel")
    assert _json(call(door["base"], "GET", "/phone/api/donna", key)) == (200, {"filed": False, "requests": []})
    assert _json(call(door["base"], "GET", "/phone/api/gordon", key)) == (200, {"recorded": False})
    assert _json(call(door["base"], "GET", "/phone/api/donna/chat", key)) == (200, {"turns": []})
    assert _json(call(door["base"], "GET", "/phone/api/gordon/chat", key)) == (200, {"turns": []})
    assert call(door["base"], "GET", "/phone/api/gordon/report", key)[0] == 404
    assert call(door["base"], "GET", "/phone/api/donna/report/1", key)[0] == 404
    # nor does a refused write: asking after request 1 must not make her a store
    assert call(door["base"], "POST", "/phone/api/donna/cancel", key, {"request": 1})[0] == 404
    assert call(door["base"], "POST", "/phone/api/donna/answer", key, {"request": 1, "text": "Friday"})[0] == 404
    assert call(door["base"], "POST", "/phone/api/donna/thumb", key, {"item": 1, "verdict": "up"})[0] == 404
    assert not (door["home"] / "gordon").exists() and not (door["home"] / "oracle").exists()


def test_gordons_page_and_report_come_through_the_door(door):  # noqa: F811
    key, home = phone.add(door["home"], "pixel"), door["home"]
    gstore.record(home, "estate", "code", "fail", item="lint", reason="2 errors.", deterministic=True)
    report = gstore.path(home, "reports/estate-2026-12-11.md", writing=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("# The Estate inspection, 2026-12-11\n", encoding="utf-8")
    status, data = _json(call(door["base"], "GET", "/phone/api/gordon", key))
    assert status == 200 and data["inspection"]["failed"] == 1 and data["inspection"]["report"] == "2026-12-11"
    assert data["failing"] == [{"kind": "check", "what": "Lint", "reason": "2 errors."}]
    status, out = _json(call(door["base"], "GET", "/phone/api/gordon/report", key))
    assert status == 200 and out["report"].startswith("# The Estate inspection")
    # his page has no write: a POST to it is not a route
    assert call(door["base"], "POST", "/phone/api/gordon", key, {})[0] == 404


def test_a_stop_from_her_page_comes_through_the_door(door):  # noqa: F811
    key, home = phone.add(door["home"], "pixel"), door["home"]
    watch = requests.ask(home, "The Fed's next move", "vinay", "", "standing")
    foxs = requests.ask(home, "How do fjords form?", "fox", "", "tonight")
    rows = {r["id"]: r for r in _json(call(door["base"], "GET", "/phone/api/donna", key))[1]["requests"]}
    assert rows[watch["id"]]["stop"] and not rows[foxs["id"]]["stop"]
    assert call(door["base"], "POST", "/phone/api/donna/cancel", key, {"request": foxs["id"]})[0] == 404
    assert _json(call(door["base"], "POST", "/phone/api/donna/cancel", key, {"request": watch["id"]})) == (
        200, {"ok": True, "request": watch["id"]})
    assert requests.get(home, watch["id"])["status"] == "cancelled"
    assert requests.get(home, foxs["id"])["status"] == "queued"
    assert call(door["base"], "POST", "/phone/api/donna/thumb", key, {"item": 999, "verdict": "up"})[0] == 404
    assert call(door["base"], "POST", "/phone/api/donna/answer", key, {"request": watch["id"], "text": ""})[0] == 400


@pytest.mark.parametrize("path", FILES)
def test_their_files_are_served(door, path):  # noqa: F811
    status, body, ctype = call(door["base"], "GET", path)
    assert status == 200 and body and ("javascript" in ctype or "css" in ctype)
