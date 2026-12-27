"""From the desktop, or the login page, to the shutdown screen without a gap (kiteshell/farewell.py, kitelock/leaving.py,
kite-farewell.service). What it looks like was filmed in a virtual machine; here: who waits for whom, and for how long."""
import os
import re
import sys
import threading
import time

import pytest

gi = pytest.importorskip("gi")
from gi.repository import GLib  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)
from kiteshell import farewell  # noqa: E402

SYSTEMD = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "systemd", "system")


class Fds:
    def __init__(self):
        self.r, self.w = os.pipe()

    def steal_fds(self):
        return [self.w]

    def given_back(self):
        """logind sees the other end closed."""
        os.set_blocking(self.r, False)
        try:
            return os.read(self.r, 1) == b""
        except BlockingIOError:
            return False


class Bus:
    """logind, as far as it is asked."""

    def __init__(self):
        self.asked, self.fds, self.gone, self.handlers = [], [], [], {}

    def signal_subscribe(self, _sender, _iface, name, _path, _arg, _flags, handler):
        assert name == "PrepareForShutdown"
        number = 7 if threading.current_thread() is threading.main_thread() else 8
        self.handlers[number] = (handler, name)
        return number

    def tell(self, on, main=True):
        """MAIN: the main loop hears it, too. (GIO calls the thread's handler in its own context.)"""
        end = time.monotonic() + 5
        while 8 not in self.handlers and time.monotonic() < end:
            time.sleep(0.005)
        for number, (handler, name) in sorted(self.handlers.items()):
            if number == 8 or main:
                handler(self, "", "", "", name, GLib.Variant("(b)", (on,)))

    def signal_unsubscribe(self, handler):
        self.gone.append(handler)

    def call_with_unix_fd_list(self, _name, _path, _iface, method, params, _reply, _flags, _timeout, _list, _cancel, done):
        assert method == "Inhibit"
        self.asked.append(params.unpack())
        self.fds.append(Fds())
        done(self, None)

    def call_with_unix_fd_list_finish(self, _result):
        return None, self.fds[-1]


class Screen:
    def __init__(self, picture=True, after=3):
        self.picture, self.after, self.did = picture, after, []

    def show(self):
        self.did.append("show")
        return self.picture

    def covered(self):
        self.after -= 1
        return self.after <= 0

    def back(self):
        self.did.append("back")

    def again(self):
        self.did.append("again")


def turn(ms):
    loop = GLib.MainLoop()
    GLib.timeout_add(ms, loop.quit)
    loop.run()


def test_the_computer_waits_until_the_screen_is_covered():
    bus, screen = Bus(), Screen()
    farewell.Farewell(bus, screen)
    assert bus.asked[0][0] == "shutdown" and bus.asked[0][3] == "delay"       # a block would refuse the shutdown
    bus.tell(True)
    assert screen.did == ["show"] and not bus.fds[0].given_back()
    turn(150)
    assert bus.fds[0].given_back()


def test_no_picture_or_a_fault_holds_nobody_up():
    bus = Bus()
    farewell.Farewell(bus, Screen(picture=False))
    bus.tell(True)
    assert bus.fds[0].given_back()

    class Broken(Screen):
        def show(self):
            raise RuntimeError("no compositor")
    bus = Bus()
    farewell.Farewell(bus, Broken())
    bus.tell(True)
    assert bus.fds[0].given_back()


def test_a_screen_that_is_never_covered_holds_it_up_for_a_moment_only(monkeypatch):
    monkeypatch.setattr(farewell, "WAIT", 90)
    bus = Bus()
    farewell.Farewell(bus, Screen(after=10 ** 6))
    bus.tell(True)
    turn(300)
    assert bus.fds[0].given_back()
    assert farewell.WAIT < farewell.LAST <= 2000


def test_a_shell_that_stands_still_does_not_hold_the_computer_up(monkeypatch):
    """logind would wait 30 s (unattended-upgrades sets InhibitDelayMaxSec=30)."""
    monkeypatch.setattr(farewell, "LAST", 120)
    bus = Bus()
    farewell.Farewell(bus, Screen())
    bus.tell(True, main=False)                          # the main loop does not run in here
    assert not bus.fds[0].given_back()
    time.sleep(0.5)
    assert bus.fds[0].given_back()


def test_called_off_the_next_delay_is_not_given_back_by_the_last_ones_clock(monkeypatch):
    monkeypatch.setattr(farewell, "LAST", 150)
    bus = Bus()
    farewell.Farewell(bus, Screen(after=1))
    bus.tell(True)
    turn(60)
    bus.tell(False)
    time.sleep(0.4)
    assert len(bus.fds) == 2 and bus.fds[0].given_back() and not bus.fds[1].given_back()


def test_the_cover_stays_while_somebody_else_delays_the_shutdown(monkeypatch):
    monkeypatch.setattr(farewell, "AGAIN", 1)
    bus, screen = Bus(), Screen(after=1)
    held = farewell.Farewell(bus, screen)
    bus.tell(True)
    turn(3300)
    assert screen.did.count("again") >= 2
    bus.tell(False)
    count = screen.did.count("again")
    turn(2200)
    assert screen.did.count("again") == count           # nothing runs on afterwards
    held.stop()
    plug = open(os.path.join(ROOT, "compositor", "kite-wayfire", "src", "kite-cover.cpp"), encoding="utf-8").read()
    longest = int(re.search(r"LONGEST\s*= (\d+);", plug).group(1))
    monkeypatch.undo()
    assert farewell.AGAIN * 1000 + 5000 < longest       # before the cover ends by itself


def test_the_desktops_mark_and_picture(monkeypatch, tmp_path):
    from kiteshell import app, cover
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    pictures = tmp_path / "pictures"
    pictures.mkdir()
    monkeypatch.setattr("kitelock.cover.FOLDER", str(pictures))
    asked, answer = [], {"active": True, "covered": True}

    def ask(method, data=None, **_more):
        asked.append((method, data))
        return dict(answer) if method == "state" else {}
    monkeypatch.setattr(cover, "ask", ask)
    assert farewell.Desktop.show() is False and not asked       # no pictures: nobody waits
    (pictures / "boot-9x9.cover").write_bytes(b"")
    assert farewell.Desktop.show() is True and farewell.Desktop.covered()
    assert asked[0][0] == "show" and asked[0][1]["black"] is True and asked[0][1]["limit"] == 20000
    assert os.path.exists(app.ending_path())                    # the guard starts no new shell now
    farewell.Desktop.back()
    assert not os.path.exists(app.ending_path())                # but does so again after a shutdown called off
    assert asked[-1][0] == "release"
    answer["active"] = False                                    # no screen took it
    assert farewell.Desktop.show() is False


def test_the_shell_and_the_login_page_say_goodbye():
    from kiteshell import app
    assert "farewell" in app.MODULES
    page = open(os.path.join(SHELL, "kite-greeter"), encoding="utf-8").read()
    assert "farewell.Farewell(system.system_bus(), leaving.Leaving(self.view))" in page
    ends = open(os.path.join(SHELL, "kiteshell", "sessionend.py"), encoding="utf-8").read()
    assert '"systemctl", "--no-wall", action' in ends


def test_called_off_the_desktop_is_back_and_it_waits_again_next_time():
    bus, screen = Bus(), Screen(after=1)
    farewell.Farewell(bus, screen)
    bus.tell(True)
    turn(80)
    bus.tell(False)
    assert screen.did == ["show", "back"] and len(bus.asked) == 2 and not bus.fds[1].given_back()


def test_stopped_it_keeps_nothing():
    bus = Bus()
    held = farewell.Farewell(bus, Screen())
    held.stop()
    assert bus.fds[0].given_back()
    end = time.monotonic() + 5
    while len(bus.gone) < 2 and time.monotonic() < end:
        time.sleep(0.01)
    assert sorted(bus.gone) == [7, 8]                   # also when the thread had only just begun


def test_the_console_is_kept_quiet_by_a_service_of_every_way_out():
    for way in ("poweroff", "reboot", "halt", "kexec"):
        link = os.path.join(SYSTEMD, way + ".target.wants", "kite-farewell.service")
        assert os.path.islink(link) and os.path.exists(link)
    with open(os.path.join(SYSTEMD, "kite-farewell.service"), encoding="utf-8") as f:
        unit = f.read()
    assert "Before=plymouth-poweroff.service plymouth-reboot.service" in unit and "SupplementaryGroups=video" in unit
    assert "ConditionKernelCommandLine=splash" in unit          # without it somebody wants to read
    assert "DefaultDependencies=no" in unit                     # else the shutdown itself would stop it at once
    assert "--until-off" in unit and "boot-%%ux%%u.cover" in unit and "User=_greetd" in unit and "ExecStart=-" in unit


def test_the_login_page_fades_into_the_picture(tmp_path):
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, Gtk
    if not Gtk.init_check([])[0]:
        pytest.skip("no display")
    cairo = pytest.importorskip("cairo")
    from kitelock import cover, leaving
    top, page = Gtk.Window(), Gtk.Overlay()
    page.add(Gtk.Label(label="the page"))
    top.add(page)
    top.set_default_size(300, 200)
    left = leaving.Leaving(page, str(tmp_path))
    top.show_all()
    turn(120)
    assert not left.get_visible() and left.show() is False      # no picture for this screen: the page stays
    monitor = Gdk.Display.get_default().get_monitor_at_window(page.get_window()).get_geometry()
    still = cairo.ImageSurface(cairo.FORMAT_RGB24, monitor.width, monitor.height)
    ring = cairo.ImageSurface(cairo.FORMAT_RGB24, 8, 8)
    assert cover.write(cover.path("boot", monitor.width, monitor.height, str(tmp_path)), monitor.width, monitor.height, still, (1, 1, 8, 8), [ring])
    assert left.show() is True and not left.covered()
    turn(700)
    assert left.covered()
    left.back()
    assert not left.get_visible() and not left.covered()
    top.destroy()
