"""The window "Web Apps" (kite-webapps), built for real: adding an app by its
address, its settings, removing it. A server on 127.0.0.1 and a pretended
Brave. Needs a display; skipped without one."""
import importlib.machinery
import importlib.util
import os
import sys
import time

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

if not Gtk.init_check()[0]:
    pytest.skip("no display", allow_module_level=True)

from webapps_common import BRAVE, KITE, PROGRAM, home, record  # noqa: E402
from webapps_site import Site  # noqa: E402
from kitewebapps import lock, store, words  # noqa: E402

SHARE = os.path.join(os.path.dirname(os.path.dirname(KITE)), "share", "kite")


@pytest.fixture(scope="module")
def site():
    s = Site()
    yield s
    s.close()


@pytest.fixture
def window(tmp_path, monkeypatch):
    home(tmp_path, monkeypatch)
    for k, v in (("KITE_UI_LIB", os.path.join(KITE, "ui")), ("KITE_UI_DIR", os.path.join(KITE, "ui")), ("KITE_UI_CSS", SHARE + "/ui/kite-ui.css"),
                 ("KITE_UI_SHARE", SHARE + "/ui"), ("KITE_APPS_CSS", SHARE + "/apps/apps.css"), ("KITE_WEBAPPS_LIB", os.path.join(KITE, "webapps")),
                 ("KITE_WEBAPPS_BROWSER", BRAVE), ("KITE_APPHOST", "0")):
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(store, "PROGRAM", PROGRAM)
    loader = importlib.machinery.SourceFileLoader("kite_webapps_window", os.path.join(KITE, "apps", "kite-webapps"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    app = module.make_app()
    import kiteui
    answers = []
    monkeypatch.setattr(kiteui, "confirm", lambda *a, **k: answers.append(a[1]) or True)
    monkeypatch.setattr(kiteui, "message", lambda *a, **k: answers.append(a[1:]))
    wins = []

    def make():
        win = app.window_class(None)
        win.answers = answers
        win.show_all()
        wins.append(win)
        turn(0.05)
        return win
    yield make
    for win in wins:
        win.destroy()
    turn(0.3)


def turn(seconds=0.05, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not (until and until()):
        while GLib.MainContext.default().iteration(False):
            pass
        time.sleep(0.005)
    return until() if until else None


def shown(widget):
    """The words that can be seen in WIDGET."""
    out = []

    def walk(w):
        if not w.get_visible():
            return
        if isinstance(w, Gtk.Label):
            out.append(w.get_text())
        if isinstance(w, Gtk.Container):
            w.forall(walk)
    walk(widget)
    return "\n".join(out)


def test_empty_then_an_app_by_its_address(window, site):
    win = window()
    assert "Turn a website into an app" in shown(win) and not win.plus.get_visible()
    win.show_add()
    page = win.page
    page.address.set_text("not an address")
    page.look()
    assert words.LOOK_UP["address"] in shown(page) and not page.rest.get_visible()
    page.address.set_text(site.url("/"))
    page.look()
    assert win.answers == ["Use an address without a safe connection?"]         # (http, and no other word about it)
    assert turn(20, page.rest.get_visible)
    assert page.name.get_text() == "Chat Example" and page.icon.chosen == "site0" and len(page.icon.items) == 6
    assert [a for _b, a in page.at] == [site.url("/app?from=manifest"), site.url("/")] and page.at[0][0].get_active()
    assert "The site's own start: " + site.url("/app?from=manifest") in shown(page)
    page.background.group.foreach(lambda b: b.set_active(True) if b.kite_item == "times" else None)
    assert words.EXPLAINED["times"] in shown(page)
    page.name.set_text("  Chat\tof mine ")
    page.add_it()
    turn(0.3)
    app, = store.every_app()
    assert (app["name"], app["background"], app["icon_kind"]) == ("Chat of mine", "times", "site")
    assert win.shown == ("app", app["id"]) and os.path.exists(store.launcher_path(app["id"]))
    folder = page.folder
    turn(0.3)
    assert not os.path.exists(folder)                                               # nothing of the look-up stays


def test_the_page_that_was_typed_can_be_the_start(window, site):
    win = window()
    win.show_add()
    page = win.page
    page.look_at(site.url("/room/7#/x"))
    assert turn(20, page.rest.get_visible)
    assert page.start_address() == site.url("/room/7#/x") and "The page you typed" in shown(page)
    page.at[1][0].set_active(True)
    assert page.start_address() == site.url("/app?from=manifest")
    page.at[0][0].set_active(True)
    page.add_it()
    assert store.every_app()[0]["url"] == site.url("/room/7#/x")


def test_another_address_while_one_is_looked_at(window, site):
    win = window()
    win.show_add()
    page = win.page
    page.look_at(site.url("/slow?20"))
    getter = page.getter
    page.address.set_text("https://other.example.org")
    assert getter.end == 0 and page.getter is None and "Looking at" not in shown(page)


def test_a_site_that_says_nothing_can_still_be_an_app(window, site):
    win = window()
    win.show_add()
    page = win.page
    page.look_at(site.url("/refused"))
    assert turn(20, page.rest.get_visible)
    assert page.icon.chosen == "letter" and page.icon.get()[0] == "letter" and page.name.get_text() == "localhost"
    page.name.set_text("")
    assert not page.ok.get_sensitive()
    page.add_it()
    assert store.ids() == []


def test_the_settings_follow_the_choice_and_the_last_check(window):
    record(store)
    win = window()
    assert "Chat" in shown(win) and win.plus.get_visible()
    win.show_app("chat1")
    page = win.page
    assert not page.card.get_visible()
    page.set(background="times")
    turn()
    assert page.card.get_visible() and "Not checked yet" in shown(page) and "Look for messages every" in shown(page)
    store.note("chat1", when=store.now(), took=25, bytes=1_200_000, result="ok")
    assert turn(5, lambda: "25 seconds, 1.2 MB" in shown(page))                    # the file says it, nobody asks
    page.set(every=60, saver="off", metered=True)
    app = store.load("chat1")
    assert (app["every"], app["saver"], app["metered"]) == (60, "off", True)
    page.set(background="always")
    turn()
    assert "Look for messages every" not in shown(page) and page.saver.control.get_active_text() == "Disconnect"
    assert store.load("chat1")["saver"] == ""                                       # what was chosen for the other way does not count
    assert "Not connected now" in shown(page)
    store.note("chat1", running="stay", started=store.now(), result="ok")
    fd = lock.take("chat1", "stay")
    page.refresh()
    assert "Connected since" in shown(page)
    os.close(fd)
    page.refresh()
    assert "Not connected now" in shown(page)                                      # it was cut off: the file still says it runs


def test_the_page_says_what_the_times_come_to(window):
    """Four chats every five minutes: that cannot be kept, and a connection costs no more."""
    for n in range(1, 5):
        record(store, "chat%d" % n, name="Chat %d" % n, background="times", every=5)
        store.note("chat%d" % n, usual=70, when=store.now(), took=70, result="ok")
    win = window()
    win.show_app("chat1")
    page = win.page
    turn(0.1)
    assert "about every 19 minutes on battery" in shown(page) and "little power" not in shown(page)
    assert page.better.get_visible() and "MB of memory" in shown(page)
    page.connect_instead()
    assert store.load("chat1")["background"] == "always" and not page.better.get_visible() and page.background.get_active_id() == "always"
    win.show_app("chat2")
    win.page.set(every=60)
    assert "With these apps" not in shown(win.page) and not win.page.better.get_visible()


def test_the_choices_are_large_enough_for_a_finger(window, site):
    win = window()
    win.show_add()
    win.page.look_at(site.url("/room/7"))
    assert turn(20, win.page.rest.get_visible)
    turn(0.2)
    assert all(b.get_allocated_height() >= 32 for b, _a in win.page.at)


def test_a_choice_not_taken_has_an_edge_in_high_contrast(window, monkeypatch):
    """gtk-apps.css, the style sheet of all GTK apps, draws it as a pale disc, and is above an app's own."""
    from gi.repository import Gdk
    window()
    apps = Gtk.CssProvider()
    apps.load_from_path(os.path.join(SHARE, "shell", "gtk-apps.css"))
    screen, settings = Gdk.Screen.get_default(), Gtk.Settings.get_default()
    import kiteui
    if not os.path.isfile(kiteui.CONTRAST_CSS):         # (not installed here: it has not looked yet)
        monkeypatch.setattr(kiteui, "CONTRAST_CSS", os.path.join(SHARE, "ui", "kite-ui-contrast.css"))
        kiteui._follow_contrast(screen)
    was = settings.get_property("gtk-theme-name")

    def edge():
        off = Gtk.OffscreenWindow()
        first = Gtk.RadioButton()
        off.add(Gtk.RadioButton.new_from_widget(first))
        off.show_all()
        turn(0.3)
        picture = off.get_pixbuf()
        off.destroy()
        data = picture.get_pixels()
        return min(sum(data[i:i + 3]) for i in range(0, len(data) - 3, picture.get_n_channels()))
    Gtk.StyleContext.add_provider_for_screen(screen, apps, Gtk.STYLE_PROVIDER_PRIORITY_USER)
    try:
        settings.set_property("gtk-theme-name", "HighContrast")
        turn(0.2)
        assert edge() < 200                     # nearly black somewhere
    finally:
        settings.set_property("gtk-theme-name", was)
        Gtk.StyleContext.remove_provider_for_screen(screen, apps)
        turn(0.1)


def test_looking_is_no_news(window):
    """What the page reads to show its state must not wake it up again, for ever."""
    record(store, background="times")
    os.close(lock.take("chat1", "check"))
    win = window()
    win.show_app("chat1")
    turn(0.6)
    count, real = [], win.page.refresh
    win.page.refresh = lambda: (count.append(1), real())
    win.page.refresh()
    turn(1.5)
    assert len(count) <= 2


def test_a_long_name_and_address_do_not_widen_the_window(window):
    record(store, name="W" * 60, url="https://chat.example.org/" + "long/" * 300)
    win = window()
    assert win.get_preferred_width()[0] <= 360
    win.show_app("chat1")
    win.page.set(background="times")
    turn(0.3)
    assert win.get_preferred_width()[0] <= 360 and win.get_preferred_height()[0] <= 400
    win.show_add("chat.example.org/" + "x" * 500)
    turn(0.1)
    win.page.fill(type("Found", (), {"url": store.load("chat1")["url"], "name": "W" * 60, "colour": "",
                                    "start": "https://chat.example.org/" + "y" * 900})(), [])
    turn(0.1)
    assert win.get_preferred_width()[0] <= 360


def test_removing_asks_and_leaves_nothing(window):
    record(store)
    win = window()
    win.show_app("chat1")
    win.page.remove_app()
    assert win.answers == ["Remove “Chat”?"]
    assert turn(15, lambda: store.ids() == [] and win.shown[0] == "list")
    assert not os.path.exists(store.launcher_path("chat1")) and not os.path.exists(store.data_dir("chat1"))


def test_removed_somewhere_else_the_page_goes(window):
    record(store)
    win = window()
    win.show_app("chat1")
    store.remove("chat1")
    assert turn(5, lambda: win.shown[0] == "list")


def test_without_a_browser_it_says_so(window, monkeypatch):
    monkeypatch.setenv("KITE_WEBAPPS_BROWSER", "/nonexistent")
    record(store)
    win = window()
    assert "Brave browser, which is not installed" in shown(win)
    win.show_app("chat1")
    assert not win.page.open.get_sensitive()


def test_a_picture_of_ones_own(window, tmp_path):
    from webapps_site import png
    record(store)
    win = window()
    win.show_app("chat1")
    page = win.page
    (tmp_path / "my <b>picture.png").write_bytes(png(300, 200))
    (tmp_path / "words.png").write_text("not a picture")
    page.icons.take_file(str(tmp_path / "words.png"))
    assert turn(15, page.icons.error.get_visible) and "words.png" in page.icons.error.get_text()
    page.icons.take_file(str(tmp_path / "my <b>picture.png"))
    assert turn(15, lambda: store.load("chat1")["icon_kind"] == "own")
    assert os.path.isfile(store.icon_of(store.load("chat1"))) and page.icons.chosen == "own"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__]))
