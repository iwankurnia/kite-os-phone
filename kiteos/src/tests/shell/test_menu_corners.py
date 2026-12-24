"""Menus keep their round bottom (owner, 2026-12-15: "the bottom of a pop-up
menu is not rounded like the top, it looks cut in half").

Two causes, both seen on the device:
- gtk-apps.css squares every window's bottom corners, and from GTK's user
  priority that reached the menus' own pop-up windows too: their outline and
  shadow were square under the round menu;
- a tray icon's menu opened on its first entries and could not grow on
  Wayland when the rest arrived: it stayed short, cut off by a scroll arrow.
"""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
SHELL = os.path.join(ROOT, "usr", "lib", "kite", "shell")
APPS_CSS = os.path.join(ROOT, "usr", "share", "kite", "shell", "gtk-apps.css")
sys.path.insert(0, os.path.abspath(SHELL))

import gi  # noqa: E402
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from kiteshell import tray  # noqa: E402


def rules(path):
    with open(path, encoding="utf-8") as f:
        css = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
    return [(sel.strip(), body) for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", css)]


def test_menu_popup_windows_are_round_all_round():
    found = rules(APPS_CSS)
    windows = [i for i, (sel, _) in enumerate(found) if sel == "decoration"]
    popups = [i for i, (sel, body) in enumerate(found)
              if "window.popup decoration" in sel and "border-radius: 8px;" in body]
    assert windows and popups
    assert popups[-1] > windows[-1]          # the later rule, so it wins over the windows' one


def test_menu_scroll_arrows_take_the_menus_corners():
    found = rules(APPS_CSS)
    def body_of(part):
        return " ".join(body for sel, body in found if part in sel)
    assert "background-color: transparent" in body_of("menu > arrow,")
    assert "border-radius: 7px 7px 0 0" in body_of("menu > arrow.top")
    assert "border-radius: 0 0 7px 7px" in body_of("menu > arrow.bottom")


class FakeMenu:
    def __init__(self, entries=0, want=100, have=100, mapped=False):
        self.entries = entries
        self.want, self.have = want, have
        self.mapped = mapped
        self.calls = []
        self.props = {}

    def get_children(self):
        return [object()] * self.entries

    def get_preferred_height(self):
        return (20, self.want)

    def get_allocated_height(self):
        return self.have

    def get_mapped(self):
        return self.mapped

    def set_reserve_toggle_size(self, value):
        pass

    def set_property(self, name, value):
        self.props[name] = value

    def popup_at_widget(self, *args):
        self.calls.append("popup")
        self.mapped = True

    def popdown(self):
        self.calls.append("popdown")
        self.mapped = False


class FakeButton:
    def __init__(self):
        self.unset = 0

    def unset_state_flags(self, _flags):
        self.unset += 1


def item(menu):
    it = object.__new__(tray.Item)
    it.menu = menu
    it.alive = True
    it.wanted = True
    it.wait = 0
    it.tries = 0
    it.seen = -1
    it.pending = None
    it.refit_source = 0
    it.refits = 0
    it.menu_drop = 0
    it.button = FakeButton()
    return it


def test_the_menu_opens_once_its_entries_stop_arriving():
    menu = FakeMenu(entries=1)
    it = item(menu)
    assert not it.popup_menu()               # the first entry: wait for more
    menu.entries = 4
    it.tries = 1
    assert not it.popup_menu()               # more came in the meantime
    it.tries = 2
    assert it.popup_menu()                   # none new: open, at its full height
    assert menu.calls == ["popup"]


def test_a_menu_still_changing_after_a_second_opens_anyway():
    menu = FakeMenu(entries=1)
    it = item(menu)
    it.tries = 20
    assert it.popup_menu()


def test_needs_refit():
    assert not tray.needs_refit(FakeMenu(want=200, have=200))
    assert not tray.needs_refit(FakeMenu(want=201, have=200))     # rounding
    assert tray.needs_refit(FakeMenu(want=264, have=72))          # cut off, a scroll arrow
    assert tray.needs_refit(FakeMenu(want=72, have=264))          # room left under the entries


def test_an_open_menu_that_grew_is_opened_again_at_its_size():
    from gi.repository import GLib
    menu = FakeMenu(entries=6, want=264, have=72, mapped=True)
    it = item(menu)
    it.wanted = False
    it.on_layout_updated()
    try:
        assert menu.calls == ["popdown"] and it.refit_source
        it.on_menu_hidden(menu)
        assert it.button.unset == 0 and not it.menu_drop     # closed only to open again
    finally:
        GLib.source_remove(it.refit_source)
    it.on_refit()
    assert menu.calls == ["popdown", "popup"] and not it.refit_source


def test_refits_stop_after_two_per_opening():
    from gi.repository import GLib
    menu = FakeMenu(entries=6, want=264, have=72, mapped=True)
    it = item(menu)
    it.wanted = False
    for _ in range(4):
        menu.mapped = True
        it.on_layout_updated()
        if it.refit_source:
            GLib.source_remove(it.refit_source)
            it.refit_source = 0
    assert menu.calls.count("popdown") == 2
