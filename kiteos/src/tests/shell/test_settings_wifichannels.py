"""Settings > Network > Wi-Fi channels without a screen: reading `kite-wifi-channels
status --keys`, the country list and what the top card says."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")
sys.path.insert(0, os.path.join(ROOT, "shell"))
sys.path.insert(0, os.path.join(ROOT, "ui"))

from kitesettings import wifichannels as wc  # noqa: E402

NAMES = [("ID", "Indonesia"), ("US", "United States"), ("SG", "Singapore")]

KEYS = """setting=US
driver=kite
param=US
rules=00
channels5=36 40 44 48 52 56 60 64 100 104 108 112 116 120 124 128 132 136 140 144 149 153 157 161 165
kernel=6.12.121+deb13-amd64
built=6.12.121+deb13-amd64:installed 6.12.117+deb13-amd64:added
secureboot=off
key=n/a
"""


def state(**changes):
    data = wc.parse_keys(KEYS)
    data.update(changes)
    return data


def test_parse_keys():
    d = wc.parse_keys(KEYS)
    assert d["setting"] == "US" and d["driver"] == "kite" and d["rules"] == "00"
    assert d["channels5"][:4] == [36, 40, 44, 48] and d["channels5"][-1] == 165
    assert d["built"] == {"6.12.121+deb13-amd64": "installed", "6.12.117+deb13-amd64": "added"}


def test_parse_keys_missing_lines_read_empty():
    d = wc.parse_keys("driver=stock\n")
    assert d["setting"] == "" and d["channels5"] == [] and d["built"] == {}


def test_channel_ranges():
    assert wc.channel_ranges(wc.parse_keys(KEYS)["channels5"]) == "36–64, 100–144, 149–165"
    assert wc.channel_ranges([149, 153, 157, 161]) == "149–161"
    assert wc.channel_ranges([36, 149]) == "36, 149"
    assert wc.channel_ranges([]) == ""


def test_country_names():
    assert wc.country_name("US", NAMES) == "United States"
    assert wc.country_name("00", NAMES) == "Worldwide"
    assert wc.country_name("XX", NAMES) == "XX"
    assert wc.country_name("", NAMES) == ""


def test_choices_start_with_the_cards_own():
    rows = wc.choices(NAMES)
    assert rows[0][0] == wc.OFF
    assert ("US", "United States (US)") in rows


def test_countries_from_iso3166(tmp_path):
    (tmp_path / "iso3166.tab").write_text("# comment\nUS\tUnited States\nID\tIndonesia\nbad\tline\n")
    assert wc.countries(str(tmp_path)) == [("ID", "Indonesia"), ("US", "United States")]


def test_summary_states():
    assert wc.summary(state(), NAMES)[2] == "kite"
    assert wc.summary(state(), NAMES)[0] == "Using the channel rules of United States"
    assert wc.summary(state(setting="", param="", driver="stock"), NAMES)[2] == "own"
    assert wc.summary(state(setting="", param=""), NAMES)[2] == "own"
    assert wc.summary(state(setting="SG"), NAMES)[2] == "pending"
    assert wc.summary(state(setting="", param="US"), NAMES)[2] == "pending"
    assert wc.summary(state(driver="stock", param=""), NAMES)[2] == "pending"
    assert wc.summary(state(driver="none"), NAMES)[2] == "nocard"
    assert wc.summary(state(secureboot="on", key="no"), NAMES)[2] == "blocked"
    assert wc.summary(state(secureboot="on", key="yes"), NAMES)[2] == "kite"
    assert wc.summary(state(kernel="6.12.117+deb13-amd64"), NAMES)[2] == "unbuilt"


def test_not_installed(monkeypatch):
    monkeypatch.setenv("KITE_WIFI_CHANNELS", "/nonexistent/kite-wifi-channels")
    assert not wc.installed() and wc.status() is None
