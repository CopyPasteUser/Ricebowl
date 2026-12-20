import json
from unittest import mock

import pytest

from ricebowl.de import weather


def env(tmp_path):
    return {"XDG_CONFIG_HOME": str(tmp_path / "cfg"), "XDG_CACHE_HOME": str(tmp_path / "cache")}


GEOCODING = json.dumps({"results": [
    {"name": "Berlin", "latitude": 52.52, "longitude": 13.41, "admin1": "Berlin", "country": "Germany"},
    {"name": "Berlin", "latitude": 44.47, "longitude": -71.18, "admin1": "New Hampshire",
     "country": "United States"},
    {"name": "Bad", "latitude": 999, "longitude": 1},
    "junk",
    {"name": "", "latitude": 1, "longitude": 1},
]})


def test_geocoding_parse_keeps_valid_places_only():
    found = weather.parse_geocoding(GEOCODING)
    assert [f["label"] for f in found] == ["Berlin, Germany", "Berlin, New Hampshire, United States"]
    assert found[0]["lat"] == 52.52 and found[0]["lon"] == 13.41
    assert weather.parse_geocoding("nope") == []
    assert weather.parse_geocoding(json.dumps({"generationtime_ms": 1})) == []
    assert weather.parse_geocoding(json.dumps({"results": "x"})) == []


def test_forecast_parse_bounds():
    ok = json.dumps({"current": {"temperature_2m": 12.34, "weather_code": 61}})
    assert weather.parse_forecast(ok) == {"temp": 12.3, "code": 61}
    for bad in ('{"current": {"temperature_2m": "x", "weather_code": 1}}',
                '{"current": {"temperature_2m": 1, "weather_code": 500}}',
                '{"current": {"temperature_2m": 900, "weather_code": 1}}',
                '{"nothing": 1}', "[]", "nope"):
        assert weather.parse_forecast(bad) is None


def test_config_validation_and_save_clears_cache(tmp_path):
    e = env(tmp_path)
    assert weather.load_config(e) is None
    with mock.patch.object(weather, "notify_shell") as notify:
        weather.cache_path(e).parent.mkdir(parents=True)
        weather.cache_path(e).write_text("{}")
        weather.save_config(e, "Berlin", 52.52, 13.41)
        notify.assert_called_once()
    assert weather.load_config(e) == {"name": "Berlin", "lat": 52.52, "lon": 13.41, "unit": "celsius"}
    assert not weather.cache_path(e).exists()
    with pytest.raises(ValueError):
        weather.save_config(e, "X", 100, 0)
    weather.config_path(e).write_text(json.dumps({"version": 2, "name": "A", "lat": 1, "lon": 1}))
    assert weather.load_config(e) is None


def test_refresh_without_place_does_no_request(tmp_path):
    with mock.patch.object(weather, "_get") as get:
        assert weather.refresh(env(tmp_path), notify=False) == 2
        get.assert_not_called()


def test_refresh_writes_cache_and_reports_offline(tmp_path):
    e = env(tmp_path)
    with mock.patch.object(weather, "notify_shell"):
        weather.save_config(e, "Berlin", 52.52, 13.41, "fahrenheit")
    reply = json.dumps({"current": {"temperature_2m": 50.0, "weather_code": 3}})
    with mock.patch.object(weather, "_get", return_value=reply.encode()) as get:
        assert weather.refresh(e, notify=False, now=lambda: 1000) == 0
        url = get.call_args[0][0]
    assert "temperature_unit=fahrenheit" in url and "latitude=52.5200" in url
    cache = json.loads(weather.cache_path(e).read_text())
    assert cache == {"version": 1, "fetched": 1000, "name": "Berlin", "unit": "fahrenheit",
                     "temp": 50.0, "code": 3}
    with mock.patch.object(weather, "_get", side_effect=OSError("offline")):
        assert weather.refresh(e, notify=False) == 1
    assert json.loads(weather.cache_path(e).read_text())["fetched"] == 1000  # kept


def test_search_empty_query_makes_no_request():
    with mock.patch.object(weather, "_get") as get:
        assert weather.search("  ") == []
        get.assert_not_called()
