"""Settings: every page builds, and keeps the page contract. Needs a display
(Wayland or X11); skipped without one. No services are needed: a page whose
service is missing must still build and say so."""
import os
import sys

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")
sys.path.insert(0, os.path.join(ROOT, "shell"))
sys.path.insert(0, os.path.join(ROOT, "ui"))

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

if not Gtk.init_check()[0]:
    pytest.skip("no display", allow_module_level=True)

from kitesettings import PAGES, search  # noqa: E402
from kitesettings.app import load_pages  # noqa: E402


@pytest.fixture(autouse=True)
def quiet_home(tmp_path, monkeypatch):
    """Pages read and write the account's files: point them at a scratch folder."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    # Storage measures the home and its caches when shown: a scratch one
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("KITE_APT_ARCHIVES", str(tmp_path / "apt-archives"))
    monkeypatch.setattr("kitesettings.storage.home", lambda: str(tmp_path))
    monkeypatch.setenv("KITE_SHELL_CONFIG", "/nonexistent/kite-shell-config")
    monkeypatch.setenv("KITE_POWER", "/nonexistent/kite-power")
    monkeypatch.setenv("KITE_DRIVERS", "/nonexistent/kite-drivers")
    monkeypatch.setenv("KITE_WIFI_CHANNELS", "/nonexistent/kite-wifi-channels")
    monkeypatch.setenv("KITE_LOGIN_THEME", "/nonexistent/kite-login-theme")


def test_every_page_loads_with_its_contract():
    pages = load_pages(None)
    assert [p.id for p in pages] == list(PAGES)
    for page in pages:
        assert page.title and page.icon.endswith("-symbolic") and page.keywords, page.id
        assert not page.__class__.__name__ == "BrokenPage", page.id


@pytest.mark.parametrize("name", PAGES)
def test_page_builds_shows_and_hides(name):
    page = next(p for p in load_pages(None) if p.id == name)
    body = page.build()
    assert isinstance(body, Gtk.Widget)
    page.on_screen = True
    page.shown()
    for _ in range(50):                      # let anything the page started finish its first round
        Gtk.main_iteration_do(False)
    page.on_screen = False
    page.hidden()
    if name == "display":                    # its rows are made when the screens have been read
        return
    # every row the search can jump to has a widget to jump to
    for row in page.rows:
        assert row[0] in page.anchors, "%s: the search row %r has no widget" % (name, row[0])


def test_search_reaches_every_page_by_title():
    pages = load_pages(None)
    index = search.build_index(pages)
    for page in pages:
        assert page.id in search.pages_of(search.search(index, page.title)), page.id


def test_network_wifi_channels_card_states():
    """Network > Wi-Fi channels (owner, 2026-12-13): hidden without the
    kite-wifi-channels extra or an Intel card; a state row only when
    something needs saying; Restart Wi-Fi only for a saved, unused setting."""
    sys.path.insert(0, os.path.dirname(__file__))
    from kitesettings import wifichannels as wc
    from test_settings_wifichannels import KEYS, NAMES

    net = [p for p in load_pages(None) if p.id == "network"][0]
    net.build()
    net.on_screen = True
    panel = net.channels
    assert "wifi-channels" in net.anchors
    panel.refresh()                                   # KITE_WIFI_CHANNELS is /nonexistent here
    assert not panel.widget.get_visible()
    for change in ({}, {"setting": "SG"}, {"secureboot": "on", "key": "no"},
                   {"kernel": "6.12.117+deb13-amd64"}, {"setting": "", "param": ""}):
        data = wc.parse_keys(KEYS)
        data.update(change)
        panel.fill(data, NAMES)
        assert panel.widget.get_visible()
        assert panel.state_row.get_visible() == bool(change.get("setting") or change.get("key")
                                                     or change.get("kernel")), change
        assert panel.apply_button.get_visible() == (change.get("setting") == "SG"), change
        assert panel.secure.get_visible() == (change.get("key") == "no"), change
    data = wc.parse_keys(KEYS)
    data["driver"] = "none"
    panel.fill(data, NAMES)
    assert not panel.widget.get_visible()
    panel.fill(None, NAMES)                           # an older kite-wifi-channels: says so
    assert panel.widget.get_visible() and not panel.rules_row.get_visible()
