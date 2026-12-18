"""DETERMINISTIC EVAL: get_weather answers weather questions from Open-Meteo.

Before this tool a weather question went to search_web: a search credit spent
and the forecast read out of web snippets. These checks pin what the tool
sends, what it returns, and how it fails, with Open-Meteo replaced by fakes.
Offline: no network.
"""

from __future__ import annotations

import io
import json
import urllib.parse

import pytest

from estate.tools import weather
from estate.tools.registry import DESCRIPTION_MAX, spotlight_head

GEO = {"results": [{"name": "Singapore", "latitude": 1.28967, "longitude": 103.85007,
                    "country": "Singapore", "timezone": "Asia/Singapore"}]}
FORECAST = {
    "timezone": "Asia/Singapore", "timezone_abbreviation": "GMT+8",
    "current": {"time": "2026-12-08T14:45", "temperature_2m": 29.4, "apparent_temperature": 35.8,
                "relative_humidity_2m": 73, "precipitation": 0.13, "weather_code": 53,
                "wind_speed_10m": 6.3},
    "hourly": {"time": ["2026-12-08T15:00", "2026-12-08T16:00"], "temperature_2m": [29.5, 29.9],
               "precipitation_probability": [89, 97], "weather_code": [53, 95]},
    "daily": {"time": ["2026-12-08"], "weather_code": [80], "temperature_2m_max": [31.4],
              "temperature_2m_min": [26.1], "precipitation_probability_max": [100],
              "uv_index_max": [8.45], "sunrise": ["2026-12-08T06:54"], "sunset": ["2026-12-08T18:57"]},
}


@pytest.fixture
def calls(monkeypatch):
    """Every URL the tool opens, answered from GEO and FORECAST."""
    seen: list[str] = []

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        seen.append(url)
        body = GEO if url.startswith(weather.GEOCODE_URL) else FORECAST
        return io.BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(weather.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(weather, "_PLACES", {})   # each test geocodes afresh
    return seen


def _query(url: str) -> dict:
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))


def run(**kwargs) -> str:
    return weather.make_tool().fn(**kwargs)


def test_place_is_geocoded_then_forecast(calls):
    out = run(place="Singapore")
    assert [u.split("?")[0] for u in calls] == [weather.GEOCODE_URL, weather.FORECAST_URL]
    assert _query(calls[0])["name"] == "Singapore"
    q = _query(calls[1])
    assert (q["latitude"], q["longitude"], q["timezone"]) == ("1.29", "103.85", "auto")
    assert "Weather for Singapore, Singapore (1.29, 103.85) (GMT+8)." in out
    assert "Now (14:45): 29.4°C, feels like 35.8°C, drizzle, humidity 73%, wind 6 km/h" in out
    assert "16:00 30°C, thunderstorm, rain chance 97%" in out
    assert "2026-12-08: light showers, 26°C to 31°C, rain chance up to 100%, UV 8" in out
    assert "sunrise 06:54, sunset 18:57" in out


def test_result_is_spotlighted_as_third_party_data(calls):
    assert run(place="Singapore").startswith(spotlight_head("Open-Meteo"))


def test_device_coordinates_skip_the_geocoder_and_are_rounded(calls):
    run(latitude=1.352083, longitude=103.819836)
    assert len(calls) == 1 and calls[0].startswith(weather.FORECAST_URL)
    q = _query(calls[0])
    assert (q["latitude"], q["longitude"]) == ("1.35", "103.82")   # about a kilometre


def test_days_and_hours_are_clamped(calls):
    run(place="Singapore", days=30, hours=99)
    q = _query(calls[-1])
    assert (q["forecast_days"], q["forecast_hours"]) == (str(weather.MAX_DAYS), str(weather.MAX_HOURS))


def test_no_place_asks_instead_of_calling(calls):
    out = run()
    assert calls == [] and "No place given" in out


def test_impossible_coordinates_are_refused(calls):
    out = run(latitude=200, longitude=10)
    assert calls == [] and "not a place on Earth" in out


def test_unknown_place_says_so(monkeypatch):
    monkeypatch.setattr(weather.urllib.request, "urlopen",
                        lambda req, timeout=None: io.BytesIO(b'{"generationtime_ms": 0.1}'))
    out = run(place="Nowhereville")
    assert "found no place called 'Nowhereville'" in out


def test_network_failure_is_reported_not_guessed(monkeypatch):
    def boom(req, timeout=None):
        raise OSError("offline")
    monkeypatch.setattr(weather.urllib.request, "urlopen", boom)
    out = run(place="London")
    assert "Open-Meteo did not answer (OSError: offline)" in out and "do not guess" in out


def test_unknown_weather_code_is_named_not_dropped():
    assert weather.describe(42) == "weather code 42"
    assert weather.describe(None) == "unknown"


def test_description_steers_weather_away_from_search():
    tool = weather.make_tool()
    assert "instead of search_web" in tool.description
    assert len(tool.description) <= DESCRIPTION_MAX
    assert tool.input_schema.get("required", []) == []
