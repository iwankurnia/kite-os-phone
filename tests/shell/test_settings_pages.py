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


def settle(rounds=60):
    import time
    for _ in range(rounds):
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.005)


def in_window(widget):
    window = Gtk.Window()
    window.add(widget)
    window.show_all()
    settle(10)
    return window


def test_rows_that_look_the_same_are_left_alone():
    """A click is lost when its row is made again by a signal that changed
    nothing to see (Bluetooth's signal strength)."""
    import kiteui
    from kitesettings import widgets
    card, made = kiteui.Card(), []

    def wanted(*rows):
        def make(key):
            made.append(key)
            return kiteui.Row(key, control=Gtk.Button(label=key))
        widgets.sync_rows(card, [(key, looks, lambda k=key: make(k)) for key, looks in rows])
    window = in_window(card)
    wanted(("a", 1), ("b", 1), ("c", 1))
    rows = card.get_children()
    wanted(("a", 1), ("b", 1), ("c", 1))
    assert card.get_children() == rows and made == ["a", "b", "c"]
    rows[1].control.grab_focus()
    wanted(("c", 1), ("b", 2), ("d", 1))                    # moved, changed, new; "a" is gone
    now = card.get_children()
    assert [r.kite_key for r in now] == ["c", "b", "d"] and now[0] is rows[2] and made[3:] == ["b", "d"]
    assert window.get_focus() is now[1].control              # the keyboard stays on the same button
    settle(10)
    lines = [r.get_style_context().get_border(r.get_state_flags()).bottom for r in now]
    assert lines[0] == lines[1]                              # no row is still taken for the last one
    window.destroy()


def test_drop_down_keeps_an_open_list_and_shows_the_truth():
    from kitesettings import widgets
    told = []
    drop = widgets.dropdown([("a", "A"), ("b", "B")], "a", told.append)
    model = drop.get_model().get_iter_first()
    drop.set_items([("a", "A"), ("b", "B")], "b")
    assert drop.get_active_id() == "b" and drop.get_model().iter_is_valid(model) if hasattr(
        drop.get_model(), "iter_is_valid") else drop.get_active_id() == "b"
    drop.set_items([("a", "A"), ("b", "B")], "gone")          # no longer offered: nothing is chosen
    assert drop.get_active_id() is None and told == []


def test_button_words_keep_the_icon():
    import kiteui
    from kitesettings import widgets
    button = kiteui.pill_button("Choose a folder…", icon="folder-symbolic")
    widgets.button_words(button, "Holiday " * 12)
    words = [w for w in button.get_child().get_children() if isinstance(w, Gtk.Label)]
    assert len(button.get_child().get_children()) == 2 and words[0].get_text().startswith("Holiday")
    assert words[0].get_ellipsize().value_nick == "end"
    plain = widgets.shrinkable(kiteui.pill_button("Inter"))
    for text in ("A font with a name that is far longer than a button should be", "Noto Sans"):
        widgets.button_words(plain, text)
        assert plain.get_child().get_text() == text
        assert plain.get_child().get_ellipsize().value_nick == "end"


def test_a_page_whose_work_fails_says_so(monkeypatch):
    """It kept its spinner for ever."""
    import kiteui
    from kitesettings import app, page
    monkeypatch.setattr(app, "PAGES", ("about",))
    window = app.SettingsWindow(None)
    fails, seen = [True], []

    class Broken(page.BasePage):
        id, title = "about", "About"

        def build(self):
            return Gtk.Box()

        def shown(self):
            self.later(lambda: 1 / 0 if fails[0] else 7, seen.append)
    broken = window.pages["about"] = Broken(window)
    window.show_page("about")
    settle()
    scroller = window.built["about"]
    assert scroller.trouble is not None and not scroller.body.get_visible() and not seen
    fails[0] = False
    window.try_again(broken)
    settle()
    assert scroller.trouble is None and scroller.body.get_visible() and seen == [7]

    # a change that did not happen: told once, and shown as it is
    told, again = [], []
    monkeypatch.setattr(kiteui, "message", lambda *a, **k: told.append(a[1]))
    broken.reread = lambda: again.append(True)
    broken.save(lambda: False)
    broken.save(lambda: True, then=lambda: again.append("then"))
    settle()
    assert told == ["The setting could not be saved"] and sorted(again, key=str) == [True, "then"]
    window.destroy()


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
