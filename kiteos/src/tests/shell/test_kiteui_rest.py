"""What a closed or hidden KiteOS window leaves behind: nothing. Closed windows
leave the memory with what was in them, a hidden one does not go on waking up for
its scroll bars, a pressed row in a long list lets go. The parts with widgets need
a display (without one they are skipped); run in a desk:
    desk sh NAME 'python3 /tests/shell/test_kiteui_rest.py'"""
import errno
import gc
import os
import re
import sys
import types
import weakref

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
LIB = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite")
if not os.path.isdir(LIB):
    LIB = "/usr/lib/kite"           # in a desk
for part in ("ui", "apps", "shell"):
    sys.path.insert(0, os.path.join(LIB, part))

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

HAVE_GTK = Gtk.init_check(None)[0]
import kitetouch  # noqa: E402

if HAVE_GTK:
    import kiteui  # noqa: E402


class Skip(Exception):
    pass


def need_gtk():
    if not HAVE_GTK:
        try:
            import pytest
            pytest.skip("no display")
        except ImportError:
            raise Skip()


def spin(times=60):
    for _ in range(times):
        Gtk.main_iteration_do(False)


def read(*parts):
    with open(os.path.join(LIB, *parts), encoding="utf-8") as f:
        return f.read()


class Popular:
    """A window whose menu calls it back, as the Text Editor's does."""

    def __init__(self):
        self.win = kiteui.Window(title="x")
        button = Gtk.MenuButton()
        pop = Gtk.Popover()
        switch = Gtk.Switch()
        pop.add(switch)
        pop.connect("show", lambda *_: switch.set_active(True))
        switch.connect("notify::active", lambda *_: self.done())
        kiteui.menu_of(button, pop)
        column = Gtk.Box()
        inner = Gtk.Button(label="x")
        inner.connect("clicked", self.done)
        column.add(inner)
        self.column = column
        self.win.header.pack_end(button)
        self.win.add(kiteui.let_go(Gtk.ScrolledWindow()))
        self.win.get_child().add(column)
        self.win.show_all()

    def done(self, *_):
        pass


def test_a_closed_window_leaves_the_memory():
    need_gtk()
    seen = []
    for _ in range(4):
        p = Popular()
        seen.append(weakref.ref(p))
        spin()
        p.win.destroy()
        del p
        spin()
    for _ in range(3):
        gc.collect()
    assert [r() for r in seen].count(None) == 4


def test_menus_and_settings_let_go():
    for app in ("kite-text", "kite-terminal"):
        assert "kiteui.menu_of(" in read("apps", app)
    assert "settings.disconnect(text_size)" in read("shell", "kitesettings", "app.py")


def test_scroll_bars_of_a_hidden_window_end():
    need_gtk()
    scroller = Gtk.ScrolledWindow()
    label = Gtk.Label(label="x\n" * 200)
    scroller.add(label)
    win = Gtk.Window(default_width=200, default_height=200)
    win.add(scroller)
    win.show_all()
    spin(200)
    bar = scroller.get_vscrollbar()
    bar.set_opacity(0.8)            # as it is when the last frame came in the middle of its fading
    kiteui.put_bars_away(win)
    assert bar.get_opacity() == 0 and scroller.get_overlay_scrolling()
    win.destroy()


class Thing:
    def __init__(self, *children, pressed=False):
        self.children, self.flags = list(children), 1 if pressed else 0

    def get_state_flags(self):
        return self.flags

    def unset_state_flags(self, flags):
        self.flags &= ~flags

    def get_children(self):
        return self.children


def test_a_pressed_row_of_a_long_list_lets_go():
    pressed = Thing(Thing(Thing()), pressed=True)
    rows = [pressed] + [Thing(Thing(Thing(), Thing())) for _ in range(300)]
    real = kitetouch.Gtk
    kitetouch.Gtk = types.SimpleNamespace(StateFlags=types.SimpleNamespace(ACTIVE=1), Container=Thing)      # (GTK or not)
    try:
        kitetouch._unpress(Thing(*rows))
    finally:
        kitetouch.Gtk = real
    assert pressed.flags == 0


def test_write_over(tmp_path=None):
    import tempfile
    from kiteapps import common
    folder = str(tmp_path or tempfile.mkdtemp())
    path = os.path.join(folder, "shot.png")
    with open(path, "w") as f:
        f.write("the old one")
    os.chmod(path, 0o640)

    def full(tmp):
        with open(tmp, "w") as f:
            f.write("half")
        raise OSError(errno.ENOSPC, "full")
    try:
        common.write_over(path, full)
        raise AssertionError("no error")
    except OSError:
        pass
    with open(path) as f:
        assert f.read() == "the old one" and os.listdir(folder) == ["shot.png"]

    def whole(tmp):
        with open(tmp, "w") as f:
            f.write("the new one")
    common.write_over(path, whole)
    with open(path) as f:
        assert f.read() == "the new one" and os.stat(path).st_mode & 0o777 == 0o640
    assert "common.write_over(target" in read("apps", "kite-screenshot-app")
    assert "shutil.copyfile(self.temp, target)" not in read("apps", "kite-screenshot-app")


def test_what_an_app_opens_gets_a_scope_of_its_own():
    """No launch without a context, where the app that is opened would count as a part of the one it was opened from."""
    packages = os.path.join(REPO, "packages")
    if not os.path.isdir(packages):
        return
    bare = []
    for where, _folders, files in os.walk(packages):
        for name in files:
            path = os.path.join(where, name)
            if os.path.islink(path) or name.endswith((".png", ".svg", ".pyc")):
                continue
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
            if "Gio" in text and re.search(r"(launch_default_for_uri\([^\n]*|info\.launch\(\[[^\n]*\]), None\)$", text, re.M):
                bare.append(os.path.relpath(path, packages))
    assert bare == []


if __name__ == "__main__":
    passed = skipped = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                passed += 1
            except Skip:
                skipped += 1
    print("%d passed, %d skipped" % (passed, skipped))
