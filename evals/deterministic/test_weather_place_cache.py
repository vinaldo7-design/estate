"""DETERMINISTIC EVAL: a place is geocoded once per process.

Every weather ask on 2026-12-08 to 10 geocoded the same city again, 0.7 s of
a 1.7 s call. A match is now kept; a miss is asked again. Offline: no network.
"""
from __future__ import annotations

import io
import json

import pytest

from estate.tools import weather

HIT = {"results": [{"name": "Singapore", "latitude": 1.29, "longitude": 103.85,
                    "country": "Singapore"}]}


@pytest.fixture
def geo(monkeypatch):
    seen: list[str] = []
    answer = {"body": HIT}

    def fake_urlopen(req, timeout=None):
        seen.append(req.full_url)
        return io.BytesIO(json.dumps(answer["body"]).encode())

    monkeypatch.setattr(weather.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(weather, "_PLACES", {})
    return seen, answer


def test_the_same_place_is_looked_up_once(geo):
    seen, _ = geo
    first = weather.geocode("Singapore")
    again = weather.geocode("  singapore ")
    assert first == again == HIT["results"][0]
    assert len(seen) == 1


def test_a_place_with_no_match_is_asked_again(geo):
    seen, answer = geo
    answer["body"] = {"results": []}
    assert weather.geocode("Nowhere") is None
    answer["body"] = HIT
    assert weather.geocode("Nowhere") == HIT["results"][0]
    assert len(seen) == 2


def test_the_memory_is_bounded(geo):
    for i in range(weather.PLACES_KEPT + 5):
        weather.geocode(f"town {i}")
    assert len(weather._PLACES) == weather.PLACES_KEPT
    assert "town 0" not in weather._PLACES
