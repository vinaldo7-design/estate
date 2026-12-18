"""get_weather: the forecast for a place, from Open-Meteo.

Before this tool, a weather question went to search_web, which spent a search
(a Tavily credit) and answered from web page snippets. Open-Meteo gives the
numbers themselves, needs no key and no account, and is free for
non-commercial use (https://open-meteo.com/en/terms).

Two requests, both stdlib urllib:

  geocoding  https://geocoding-api.open-meteo.com/v1/search
             a place name to coordinates. Skipped when the caller passes
             latitude and longitude (the phone's location, when it sends one).
  forecast   https://api.open-meteo.com/v1/forecast
             now, the next hours and the next days, in the place's own time zone.

What leaves the Mac: the place name, or coordinates rounded to two decimals
(about a kilometre), and nothing else. No key, no account, no user id.

The forecast numbers come from Open-Meteo and the place name from its
geocoder (GeoNames), so the result is third-party data and is spotlighted
like a web search (decision 0018).

The tool reads and never writes, so calling it twice is harmless.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

from estate.tools.registry import Tool, spotlight

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
SOURCE = "Open-Meteo"
TIMEOUT = 15
MAX_DAYS = 7
MAX_HOURS = 24
NAME_CHARS = 60

CURRENT = ("temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,"
           "weather_code,wind_speed_10m")
HOURLY = "temperature_2m,precipitation_probability,weather_code"
DAILY = ("weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
         "uv_index_max,sunrise,sunset")

# WMO weather interpretation codes, as Open-Meteo documents them.
WMO = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "light freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    66: "light freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "violent showers",
    85: "light snow showers", 86: "snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with heavy hail",
}


def describe(code) -> str:
    return WMO.get(code, f"weather code {code}") if isinstance(code, int) else "unknown"


def _get(url: str, params: dict) -> dict:
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}",
                                 headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read())


# A place does not move, so its match is kept for the life of the process.
# Every weather ask geocoded the same place again: on 2026-12-08 to 10 all
# nine asks were for one city, and the lookup is 0.7 s of a 1.7 s call.
_PLACES: dict[str, dict] = {}
PLACES_KEPT = 64


def geocode(place: str) -> dict | None:
    """The best match for a place name, or None. Open-Meteo's geocoder ranks
    by population, so "London" is London, England. A match is remembered
    (`_PLACES`); a miss is asked again next time."""
    key = " ".join(place.lower().split())
    if key in _PLACES:
        return _PLACES[key]
    data = _get(GEOCODE_URL, {"name": place, "count": 1, "language": "en", "format": "json"})
    hits = data.get("results") or []
    if not hits:
        return None
    if len(_PLACES) >= PLACES_KEPT:
        _PLACES.pop(next(iter(_PLACES)))
    _PLACES[key] = hits[0]
    return hits[0]


def forecast(lat: float, lon: float, days: int, hours: int) -> dict:
    return _get(FORECAST_URL, {
        "latitude": f"{lat:.2f}", "longitude": f"{lon:.2f}",
        "current": CURRENT, "hourly": HOURLY, "daily": DAILY,
        "timezone": "auto", "forecast_days": days, "forecast_hours": hours,
    })


def _num(value, unit: str, digits: int = 0) -> str:
    if not isinstance(value, (int, float)):
        return "n/a"
    return f"{value:.{digits}f}{unit}"


def _clock(stamp) -> str:
    """'2026-12-08T14:45' -> '14:45'."""
    return stamp[11:16] if isinstance(stamp, str) and len(stamp) >= 16 else "?"


def render(label: str, data: dict) -> str:
    """The forecast as plain lines the model can read aloud or summarise."""
    tz = data.get("timezone_abbreviation") or data.get("timezone") or "local time"
    lines = [f"Weather for {label} ({tz})."]
    now = data.get("current") or {}
    if now:
        lines.append(
            f"Now ({_clock(now.get('time'))}): {_num(now.get('temperature_2m'), '°C', 1)}, "
            f"feels like {_num(now.get('apparent_temperature'), '°C', 1)}, "
            f"{describe(now.get('weather_code'))}, humidity "
            f"{_num(now.get('relative_humidity_2m'), '%')}, wind "
            f"{_num(now.get('wind_speed_10m'), ' km/h')}, rain in the last 15 minutes "
            f"{_num(now.get('precipitation'), ' mm', 1)}.")
    hourly = data.get("hourly") or {}
    times = hourly.get("time") or []
    if times:
        lines.append("Next hours:")
        temps = hourly.get("temperature_2m") or []
        rain = hourly.get("precipitation_probability") or []
        codes = hourly.get("weather_code") or []
        for i, stamp in enumerate(times):
            lines.append(f"  {_clock(stamp)} {_num(temps[i] if i < len(temps) else None, '°C')}, "
                         f"{describe(codes[i] if i < len(codes) else None)}, rain chance "
                         f"{_num(rain[i] if i < len(rain) else None, '%')}")
    daily = data.get("daily") or {}
    days = daily.get("time") or []
    if days:
        lines.append("Days:")

        def at(key, i):
            values = daily.get(key) or []
            return values[i] if i < len(values) else None

        for i, day in enumerate(days):
            lines.append(
                f"  {day}: {describe(at('weather_code', i))}, "
                f"{_num(at('temperature_2m_min', i), '°C')} to {_num(at('temperature_2m_max', i), '°C')}, "
                f"rain chance up to {_num(at('precipitation_probability_max', i), '%')}, "
                f"UV {_num(at('uv_index_max', i), '', 0)}, sunrise {_clock(at('sunrise', i))}, "
                f"sunset {_clock(at('sunset', i))}")
    return "\n".join(lines)


def make_tool() -> Tool:
    def get_weather(place: str = "", latitude: float | None = None,
                    longitude: float | None = None, days: int = 2, hours: int = 12) -> str:
        try:
            days = max(1, min(MAX_DAYS, int(days)))
            hours = max(0, min(MAX_HOURS, int(hours)))
        except (TypeError, ValueError):
            days, hours = 2, 12
        place = (place or "").strip()
        has_coords = isinstance(latitude, (int, float)) and isinstance(longitude, (int, float))
        if has_coords and not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            return f"Latitude {latitude} and longitude {longitude} are not a place on Earth."
        if not has_coords and not place:
            return ("No place given. Pass the city the owner is in, from what you know of "
                    "him, or ask him where.")
        try:
            if has_coords:
                lat, lon = float(latitude), float(longitude)
                label = f"{place[:NAME_CHARS]} ({lat:.2f}, {lon:.2f})" if place else f"{lat:.2f}, {lon:.2f}"
            else:
                hit = geocode(place)
                if hit is None:
                    return (f"Open-Meteo's geocoder found no place called '{place[:NAME_CHARS]}'. "
                            "Try the nearest city, or add the country.")
                lat, lon = float(hit["latitude"]), float(hit["longitude"])
                where = ", ".join(str(p)[:NAME_CHARS] for p in
                                  (hit.get("name"), hit.get("admin1"), hit.get("country")) if p)
                label = f"{where} ({lat:.2f}, {lon:.2f})"
            data = forecast(lat, lon, days, hours)
        except Exception as exc:  # network, HTTP or a malformed answer
            return (f"Open-Meteo did not answer ({type(exc).__name__}: {str(exc)[:160]}). "
                    "Say the forecast is unavailable right now; do not guess it.")
        return spotlight(SOURCE, render(label, data))

    return Tool(
        name="get_weather",
        description=(
            "Current weather and forecast (temperature, rain chance, humidity, wind, UV, "
            "sunrise) for a place, from Open-Meteo. Use for every weather question instead "
            "of search_web. Pass the city the owner is in unless he names another. Pass "
            "latitude and longitude only when his device sent them."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "place": {"type": "string", "description": "city or town, e.g. 'Singapore' or 'London'"},
                "latitude": {"type": "number", "description": "from the owner's device only"},
                "longitude": {"type": "number", "description": "from the owner's device only"},
                "days": {"type": "integer", "description": f"days of forecast, 1 to {MAX_DAYS} (default 2)"},
                "hours": {"type": "integer",
                          "description": f"hourly lines from now, 0 to {MAX_HOURS} (default 12)"},
            },
        },
        fn=get_weather,
    )
