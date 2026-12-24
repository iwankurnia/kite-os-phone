"""Quick settings' Mobile hotspot tile and page (kiteshell/quick.py) with a
fake hotspot Controller: the tile shows only with a card that can be an
access point, says what it is doing, a click switches it (or opens the page
to say why it cannot), the page asks before Wi-Fi is left and shows the
password only on request. Needs a screen (a headless cage will do)."""
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

if Gdk.Display.get_default() is None:
    pytest.skip("no screen", allow_module_level=True)

from kiteshell import hotspot as H, quick  # noqa: E402

BASE = {"available": True, "phase": H.OFF, "error": "", "reason": "", "warn": "", "ask": "",
        "ssid": "eyvan-farq27011", "saved": True, "band": "bg", "channel": 1, "mode": "share",
        "source": "Wi-Fi (Residence4)", "devices": None, "bands": ["bg"], "chosen_band": "bg"}


class FakeHotspot:
    def __init__(self, **view):
        self.v = dict(BASE, **view)
        self.calls = []
        self.listeners = []
        self.viewers = 0
        self.can = True

    def available(self):
        return self.can

    def view(self):
        return dict(self.v)

    def listen(self, fn):
        self.listeners.append(fn)

    def unlisten(self, fn):
        self.listeners.remove(fn)

    def add_viewer(self):
        self.viewers += 1

    def remove_viewer(self):
        self.viewers -= 1

    def password(self, done):
        self.calls.append("password")
        done("k7mq3xw9pht4")

    def toggle(self, confirmed=False):
        self.calls.append("toggle")

    def start(self, confirmed=False):
        self.calls.append("start")

    def stop(self):
        self.calls.append("stop")

    def answer(self, yes):
        self.calls.append(("answer", yes))

    def change(self, **view):
        self.v.update(view)
        for fn in list(self.listeners):
            fn()


@pytest.fixture
def card(monkeypatch):
    status = types.SimpleNamespace(
        network={"wifi": True, "wifi_on": True, "icon": "network-wireless-signal-excellent-symbolic",
                 "detail": "Residence4", "tooltip": "Wi-Fi: Residence4"},
        battery=None, volume=None, level=None, client=None, hotspot=FakeHotspot(),
        listen=lambda fn: None, unlisten=lambda fn: None)
    monkeypatch.setattr(quick, "status", lambda: status)
    app = types.SimpleNamespace(lookup_action=lambda name: None)
    c = quick._make_card(app)
    c.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    c.card.pack_start(c.build(), True, True, 0)
    c.mode_usable = lambda: False
    c.launch = lambda argv: None
    c.is_open = True
    c.refresh_tiles()
    return c


def test_tile_follows_the_hotspot(card):
    hs = card.status.hotspot
    assert card.hotspot in card.laid_out and hs.viewers == 1         # counted while the card is open
    assert card.hotspot.label.get_text() == "Mobile hotspot"
    assert not card.hotspot.face.get_style_context().has_class("on")
    hs.change(phase=H.STARTING)
    assert card.hotspot.label.get_text() == "Starting…" and card.hotspot.face.get_style_context().has_class("on")
    hs.change(phase=H.ON, devices=2)
    assert card.hotspot.label.get_text() == "Hotspot: 2 devices"
    hs.change(phase=H.OFF, devices=None, error="Permission to start the hotspot was refused.")
    assert card.hotspot.get_tooltip_text() == "Permission to start the hotspot was refused."
    hs.can = False
    card.refresh_tiles()
    assert card.hotspot not in card.laid_out


def test_click_switches_or_says_why(card):
    hs = card.status.hotspot
    card.toggle_hotspot()
    assert hs.calls == ["toggle"] and card.page == "main"
    hs.v["reason"] = "There is no internet connection to share."
    card.toggle_hotspot()
    assert hs.calls == ["toggle", "password"] and card.page == "hotspot"     # no toggle: the page says why
    assert card.hotspot_page.state.get_text() == "There is no internet connection to share."


def test_page_shows_the_password_only_when_asked(card):
    hs = card.status.hotspot
    hs.change(phase=H.ON, devices=1)
    card.show_page("hotspot", animate=False)
    page = card.hotspot_page
    assert "password" in hs.calls
    assert page.name.get_text() == "eyvan-farq27011"
    assert page.secret_label.get_text() == "•" * 12
    assert page.band.get_text() == "2.4 GHz, channel 1"
    assert page.devices.get_text() == "1 connected" and page.devices.get_visible()
    page.show_secret(True)
    assert page.secret_label.get_text() == "k7mq3xw9pht4"
    page.copy_secret()
    assert page.copied
    card.show_page("main", animate=False)
    assert page.secret is None and not page.reveal                 # not kept once the page is left
    assert not page.copied


def test_page_asks_before_wifi_is_left(card):
    hs = card.status.hotspot
    hs.change(ask="Turning the hotspot on disconnects Wi-Fi from “Residence4”.")
    assert card.page == "hotspot" and card.hotspot_page.ask.get_visible()
    card.hotspot_page.answer(True)
    assert hs.calls[-1] == ("answer", True)
    hs.change(ask="")
    assert not card.hotspot_page.ask.get_visible()


def test_switch_and_long_press(card):
    hs = card.status.hotspot
    card.show_page("hotspot", animate=False)
    card.hotspot_page.switch.set_active(True)
    assert hs.calls[-1] == "start", hs.calls
    hs.v["phase"] = H.ON
    card.hotspot_page.refresh()
    card.hotspot_page.switch.set_active(False)
    assert hs.calls[-1] == "stop"
    card.show_page("main", animate=False)
    tile = card.hotspot
    assert isinstance(tile.long_press, Gtk.GestureLongPress)
    tile.on_long_press(tile.long_press, 0, 0, lambda: card.show_page("hotspot", animate=False))
    assert card.page == "hotspot"


def test_closing_the_card_stops_counting(card):
    hs = card.status.hotspot
    card.view_hotspot(False)
    assert hs.viewers == 0 and hs.listeners == []
