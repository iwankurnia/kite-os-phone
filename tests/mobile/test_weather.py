"""Weather's data (kiteweather/data.py), without GTK and without the internet."""
import gzip
import http.server
import json
import os
import sys
import threading
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "kiteos", "src", "packages", "kite-mobile", "usr", "lib", "kite", "mobile"))
from kiteweather import data  # noqa: E402

NOW = 1798340400                        # 27 December 2026, 10:00 in Jakarta
BOGOR = {"name": "Bogor", "about": "West Java, Indonesia", "lat": -6.6, "lon": 106.8}


def answer(now=NOW, wet=(16, 17), temp=28.4):
    """As Open-Meteo answers; WET: the hours of today with rain."""
    begin = now - 10 * 3600
    hours = [begin + 3600 * i for i in range(192)]
    rains = [i in wet for i in range(192)]
    return {"utc_offset_seconds": 25200, "current": {"time": now, "temperature_2m": temp, "apparent_temperature": 33.3, "relative_humidity_2m": 79,
                                                     "is_day": 1, "weather_code": 3, "wind_speed_10m": 10.8},
            "hourly": {"time": hours, "temperature_2m": [26.0 + i % 24 / 4 for i in range(192)], "precipitation_probability": [80 if r else 5 for r in rains],
                       "precipitation": [2.0 if r else 0.0 for r in rains], "weather_code": [63 if r else 2 for r in rains],
                       "is_day": [int(6 <= i % 24 < 18) for i in range(192)]},
            "daily": {"time": [begin + 86400 * i for i in range(8)], "weather_code": [95, 81, 51, 3, 2, 1, 0, 61], "temperature_2m_max": [31.8] * 8,
                      "temperature_2m_min": [24.2] * 8, "precipitation_probability_max": [98, 79, 71, 10, 5, 5, 0, None], "precipitation_sum": [12.5] * 8,
                      "sunrise": [begin + 20400] * 8, "sunset": [begin + 65400] * 8, "uv_index_max": [8.9] * 8}}


def hhmm(at):
    return time.strftime("%H:%M", time.gmtime(at + 25200))


@pytest.fixture(autouse=True)
def place(tmp_path, monkeypatch):
    for name in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setenv("KITE_POWER_STATE", str(tmp_path / "power"))
    return tmp_path


def test_the_place_is_rounded_before_it_is_written_or_sent(monkeypatch):
    asked = []
    monkeypatch.setattr(data, "ask", lambda url, **what: asked.append(what) or answer())
    place = data.make_place(" Kota  Bogor ", "West Java", -6.59444, 106.78917)
    assert (place["name"], place["lat"], place["lon"]) == ("Kota Bogor", -6.6, 106.8)
    data.fetch(place, NOW)
    assert asked[0]["latitude"] == -6.6 and asked[0]["longitude"] == 106.8 and "Bogor" not in json.dumps(asked)
    for bad in ((None, 1, 1), ("x", None, 1), ("x", 91, 1), ("x", 1, float("nan")), ("", 1, 1)):
        assert data.make_place(bad[0], "", bad[1], bad[2]) is None


def test_what_comes():
    w = data.Weather(BOGOR, NOW, answer())
    assert w.rain(NOW) == (NOW + 6 * 3600, NOW + 8 * 3600) and data.rain_words(w, NOW, hhmm) == "Rain from 16:00 to 18:00"
    assert data.rain_words(w, NOW + 6.5 * 3600, hhmm) == "Rain until 18:00" and w.rain(NOW + 9 * 3600) is None
    assert data.rain_words(data.Weather(BOGOR, NOW, answer(wet=range(10, 190))), NOW, hhmm) == "Rain all day"
    assert w.current(NOW)["temp"] == 28.4 and w.current(NOW + 7200)["temp"] == 29.0       # two hours later the hour's forecast is nearer
    assert len(w.coming(NOW)) == 24 and len(w.days) == 8


def test_the_line_on_home(place):
    w = data.Weather(BOGOR, NOW, answer())
    said = {hhmm(x["from"]): x["text"] for x in reversed(data.lines(w, hhmm))}
    assert said["10:00"] == "28° · rain at 16:00" and said["16:00"] == "30° · rain until 18:00" and said["18:00"].endswith("partly cloudy")
    data.save({"places": [BOGOR], "units": ""})
    data.write_line(w, clock=lambda at: "x")
    from phoneshell import glance
    folder = str(place / "XDG_CACHE_HOME" / "kite" / "glance")
    assert glance.read("weather", NOW + 60, folder)["text"] == "28° · rain at x"
    assert glance.read("weather", NOW + 2 * 86400, folder) is None                          # a day old: nothing is better
    assert glance.old(NOW + 60, folder) is None and glance.old(NOW + 4 * 3600, folder) == ["kite-weather", "--fetch"]
    data.write_line(w, clock=lambda at: "x", saving=True)
    assert glance.old(NOW + 4 * 3600, folder) is None                                       # Battery saver asks half as often


def test_home_asks_only_when_it_is_old(monkeypatch):
    asked = []
    monkeypatch.setattr(data, "ask", lambda url, **what: asked.append(url) or answer())
    assert not data.refresh(NOW) and not asked                                              # nobody has chosen a place
    data.save({"places": [BOGOR], "units": "C"})
    assert data.refresh(NOW) and data.refresh(NOW + 3600) and len(asked) == 1
    assert data.refresh(NOW + 4 * 3600) and len(asked) == 2

    def no_network(url, **what):
        raise data.Trouble("no")
    monkeypatch.setattr(data, "ask", no_network)
    assert not data.refresh(NOW + 9 * 3600) and data.kept(BOGOR) is not None                # what is known stays


@pytest.mark.parametrize("said", [{}, [], None, {"current": {}}, {"current": {"temperature_2m": None}, "hourly": {"time": []}, "daily": {"time": []}},
                                  dict(answer(), hourly={"time": "x"}), {"error": True, "reason": "x"}])
def test_nonsense_is_said_to_be_no_weather(said):
    with pytest.raises(data.Trouble):
        data.Weather(BOGOR, NOW, said)


def test_gaps_are_no_reason_to_fail():
    said = answer()
    said["hourly"]["precipitation_probability"] = [None] * 192
    said["hourly"]["weather_code"][3] = None
    del said["daily"]["uv_index_max"]
    said["current"]["apparent_temperature"] = None
    w = data.Weather(BOGOR, NOW, said)
    assert w.rain(NOW) is None and w.days[0]["uv"] is None and data.lines(w, hhmm)


def test_words():
    assert data.means(0, True) == ("Clear", "weather-clear-symbolic") and data.means(0, False)[1] == "weather-clear-night-symbolic"
    assert data.means(62)[0] == "Light rain" and data.means(99)[0] == "Thunderstorm with hail" and data.means(None)[0] == "Unknown"
    assert data.degrees(-0.4) == "0°" and data.degrees(27.5) == "28°" and data.degrees(20, True) == "68°" and data.degrees(None) == "–"
    assert data.speed(10.8) == "11 km/h" and data.speed(16.09, True) == "10 mph"


class Server(http.server.BaseHTTPRequestHandler):
    said, code, zipped = b"{}", 200, False
    seen = []

    def do_GET(self):               # noqa: N802
        Server.seen.append((self.path, dict(self.headers)))
        body = gzip.compress(self.said) if self.zipped else self.said
        self.send_response(self.code)
        if self.zipped:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_a):
        pass


def test_asking(monkeypatch):
    server = http.server.HTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/x" % server.server_port
    try:
        Server.said, Server.zipped = b'{"a": 1}', True
        assert data.ask(url, name="Bogor & x") == {"a": 1}
        path, headers = Server.seen[-1]
        assert path == "/x?name=Bogor+%26+x" and headers["User-Agent"] == "KiteOS-Weather" and "Cookie" not in headers
        for said, code, zipped in ((b"<html>sign in</html>", 200, False), (b"x" * (data.LARGEST + 5), 200, True), (b"", 500, False), (b"", 429, False)):
            Server.said, Server.code, Server.zipped = said, code, zipped
            with pytest.raises(data.Trouble):
                data.ask(url)
    finally:
        server.shutdown()
        server.server_close()
    with pytest.raises(data.Trouble):
        data.ask(url)                                                                       # nobody there


def test_places_found(monkeypatch):
    monkeypatch.setattr(data, "ask", lambda url, **what: {"results": [
        {"name": "Bogor", "latitude": -6.59444, "longitude": 106.78917, "country": "Indonesia", "admin1": "West Java", "admin2": "Kota Bogor"},
        {"name": "Bogor", "latitude": "x", "longitude": 1}, 5]})
    assert data.search("bogor") == [{"name": "Bogor", "about": "Kota Bogor, West Java, Indonesia", "lat": -6.6, "lon": 106.8}]
    monkeypatch.setattr(data, "ask", lambda url, **what: {})
    assert data.search("nowhere") == []


def test_forgotten_places_leave_nothing(monkeypatch, place):
    monkeypatch.setattr(data, "ask", lambda url, **what: answer())
    data.fetch(BOGOR, NOW)
    assert data.kept(BOGOR).now["temp"] == 28.4
    data.tidy([])
    assert data.kept(BOGOR) is None
