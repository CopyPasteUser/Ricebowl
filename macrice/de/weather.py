"""Weather for the desktop weather widget (Open-Meteo, no account, no key).

Config (owner-written by Settings): ``~/.config/ricebowl/weather.json`` =
``{"version":1,"name":"Berlin","lat":52.52,"lon":13.41,"unit":"celsius"}``.
Cache (written here, read by the shell): ``$XDG_CACHE_HOME/ricebowl/weather.json`` =
``{"version":1,"fetched":<unix>,"name":..,"temp":..,"unit":..,"code":<WMO>}``.

The shell never touches the network: it spawns ``ricebowl de weather-refresh``
(at most every 30 minutes while a weather widget is visible). Nothing is
requested until a place is configured; the city search only runs when the
owner presses Search.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .desktop_icons import notify_shell

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
TIMEOUT = 10
MAX_RESPONSE = 64 * 1024
UNITS = ("celsius", "fahrenheit")


def _home_dir(env, name, fallback):
    env = os.environ if env is None else env
    base = env.get(name) or ""
    return Path(base) if base.startswith("/") else Path(env.get("HOME", "~")).expanduser() / fallback


def config_path(env: dict | None = None) -> Path:
    return _home_dir(env, "XDG_CONFIG_HOME", ".config") / "ricebowl" / "weather.json"


def cache_path(env: dict | None = None) -> Path:
    return _home_dir(env, "XDG_CACHE_HOME", ".cache") / "ricebowl" / "weather.json"


def _clean_name(value) -> str | None:
    if not isinstance(value, str):
        return None
    text = "".join(c for c in value if c.isprintable()).strip()
    return text[:60] or None


def _coordinate(value, limit):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if abs(value) <= limit else None


def parse_config(data) -> dict | None:
    """A validated place, or None for anything malformed/unconfigured."""
    if not isinstance(data, dict) or data.get("version") != 1:
        return None
    name, lat, lon = _clean_name(data.get("name")), _coordinate(data.get("lat"), 90), \
        _coordinate(data.get("lon"), 180)
    unit = data.get("unit", "celsius")
    if name is None or lat is None or lon is None or unit not in UNITS:
        return None
    return {"name": name, "lat": lat, "lon": lon, "unit": unit}


def _read_json(path: Path):
    try:
        if path.is_symlink() or path.stat().st_size > MAX_RESPONSE:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load_config(env: dict | None = None) -> dict | None:
    return parse_config(_read_json(config_path(env)))


def _atomic_write(path: Path, data: dict, mode: int = 0o700) -> None:
    path.parent.mkdir(mode=mode, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".weather-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(data, out, indent=1, sort_keys=True)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def save_config(env, name: str, lat: float, lon: float, unit: str = "celsius",
                notify: bool = True) -> None:
    place = parse_config({"version": 1, "name": name, "lat": lat, "lon": lon, "unit": unit})
    if place is None:
        raise ValueError("Invalid place")
    _atomic_write(config_path(env), {"version": 1, **place})
    # An old cache belongs to the previous place.
    cache_path(env).unlink(missing_ok=True)
    if notify:
        notify_shell()


def parse_geocoding(raw: bytes | str) -> list[dict]:
    """Open-Meteo geocoding response -> at most five ``{label, name, lat, lon}``."""
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list):
        return []
    found = []
    for item in results:
        if not isinstance(item, dict):
            continue
        name = _clean_name(item.get("name"))
        lat, lon = _coordinate(item.get("latitude"), 90), _coordinate(item.get("longitude"), 180)
        if name is None or lat is None or lon is None:
            continue
        parts = [name] + [p for p in (_clean_name(item.get("admin1")),
                                      _clean_name(item.get("country"))) if p and p != name]
        found.append({"label": ", ".join(parts)[:90], "name": name, "lat": lat, "lon": lon})
        if len(found) == 5:
            break
    return found


def parse_forecast(raw: bytes | str, unit: str = "celsius") -> dict | None:
    """Open-Meteo ``current`` block -> ``{"temp": float, "code": int}``."""
    try:
        current = json.loads(raw).get("current")
        temp, code = current["temperature_2m"], current["weather_code"]
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
    if (isinstance(temp, bool) or not isinstance(temp, (int, float)) or not -90 <= temp <= 150
            or isinstance(code, bool) or not isinstance(code, int) or not 0 <= code <= 99):
        return None
    return {"temp": round(float(temp), 1), "code": code}


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "ricebowl-weather"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 - fixed https hosts
        return response.read(MAX_RESPONSE)


def search(query: str) -> list[dict]:
    """City search; only ever called when the owner presses Search."""
    query = query.strip()[:60]
    if not query:
        return []
    url = GEOCODING_URL + "?" + urllib.parse.urlencode(
        {"name": query, "count": 5, "language": "en", "format": "json"})
    return parse_geocoding(_get(url))


def forecast_url(place: dict) -> str:
    return FORECAST_URL + "?" + urllib.parse.urlencode({
        "latitude": f"{place['lat']:.4f}", "longitude": f"{place['lon']:.4f}",
        "current": "temperature_2m,weather_code",
        "temperature_unit": place["unit"], "timezone": "auto"})


def refresh(env: dict | None = None, notify: bool = True, now=time.time) -> int:
    """Fetch the current weather of the configured place into the cache."""
    place = load_config(env)
    if place is None:
        print("Weather: no place configured")
        return 2
    try:
        current = parse_forecast(_get(forecast_url(place)), place["unit"])
    except (OSError, ValueError) as exc:  # URLError and timeouts are OSError
        print(f"Weather: unavailable ({exc})")
        return 1
    if current is None:
        print("Weather: unexpected response")
        return 1
    _atomic_write(cache_path(env), {"version": 1, "fetched": int(now()), "name": place["name"],
                                    "unit": place["unit"], **current})
    if notify:
        notify_shell()
    return 0
