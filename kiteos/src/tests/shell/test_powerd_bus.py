"""kite-powerd on a private session bus, the way apps reach it: org.kiteos.Power1,
org.freedesktop.ScreenSaver, the impl.portal.Inhibit back end (alone, and
behind the real xdg-desktop-portal), holds dropped with their connection,
WakeAt, and idle.conf followed live. No compositor (the daemon then keeps
only its keep-alive service) and no system bus (KITE_POWERD_SYSTEM_BUS=none):
logind, UPower and the screen are left out; kite-shell-config, kite-lock and
the backlight are stand-ins."""
import os
import shutil
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
sys.path.insert(0, SHELL)
PKG = os.path.abspath(os.path.join(SHELL, "..", "..", "..", ".."))
PORTALS = os.path.join(PKG, "usr", "share", "xdg-desktop-portal")
POWERD = os.path.join(SHELL, "kite-powerd")
NAME, PATH = "org.kiteos.Power1", "/org/kiteos/Power1"

gi = pytest.importorskip("gi")
from gi.repository import Gio, GLib  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("dbus-daemon"), reason="needs dbus-daemon")


class World:
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        (tmp_path / "config" / "kite").mkdir(parents=True)
        fake = tmp_path / "fake"
        fake.mkdir()
        (fake / "kite-shell-config").write_text('#!/bin/sh\n[ "$1" = get ] && echo 300\nexit 0\n')
        (fake / "kite-lock").write_text('#!/bin/sh\necho locked >> "%s"\n' % (tmp_path / "locks"))
        for f in ("kite-shell-config", "kite-lock"):
            os.chmod(str(fake / f), 0o755)
        (tmp_path / "cmdline").write_text("root=UUID=x quiet\n")
        self.bus_proc = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"],
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.address = self.bus_proc.stdout.readline().strip()
        self.env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "DBUS_SESSION_BUS_ADDRESS": self.address,
                    "XDG_CONFIG_HOME": str(tmp_path / "config"), "XDG_RUNTIME_DIR": str(tmp_path),
                    "XDG_CACHE_HOME": str(tmp_path / "cache"), "XDG_STATE_HOME": str(tmp_path / "state"),
                    "KITE_POWERD_SYSTEM_BUS": "none", "KITE_SHELL_CONFIG": str(fake / "kite-shell-config"),
                    "KITE_LOCK": str(fake / "kite-lock"), "KITE_BACKLIGHT_DIR": str(tmp_path / "no-backlight"),
                    "KITE_SYS": str(tmp_path / "no-sys"), "KITE_CMDLINE": str(tmp_path / "cmdline"),
                    "KITE_POWER_STATE": str(tmp_path / "power"), "GIO_USE_VFS": "local", "LANG": "C.UTF-8",
                    "XDG_CURRENT_DESKTOP": "KiteOS"}
        self.procs = [self.bus_proc]
        self.daemon = self.start([sys.executable, POWERD, "--no-guard"])
        self.conns = []
        self.bus = self.connect()
        # (its last name: on a busy computer the others are there a moment earlier)
        assert self.wait(lambda: self.has_owner(NAME) and self.has_owner("org.freedesktop.impl.portal.desktop.kitepower")), \
            "kite-powerd did not come up"

    def start(self, argv):
        proc = subprocess.Popen(argv, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        self.procs.append(proc)
        return proc

    def connect(self):
        conn = Gio.DBusConnection.new_for_address_sync(
            self.address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None)
        self.conns.append(conn)
        return conn

    @staticmethod
    def wait(test, seconds=10):
        end = time.time() + seconds
        ctx = GLib.MainContext.default()
        while time.time() < end:
            while ctx.pending():
                ctx.iteration(False)
            if test():
                return True
            time.sleep(0.05)
        return False

    def has_owner(self, name):
        return self.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                         GLib.Variant("(s)", (name,)), "(b)")[0]

    def call(self, dest, path, iface, method, args=None, reply=None, conn=None):
        answer = (conn or self.bus).call_sync(dest, path, iface, method, args,
                                              GLib.VariantType.new(reply) if reply else None,
                                              Gio.DBusCallFlags.NONE, 5000, None)
        return answer.unpack() if answer is not None else None

    def power(self, method, args=None, reply=None, conn=None):
        return self.call(NAME, PATH, NAME, method, args, reply, conn)

    def prop(self, name):
        return self.call(NAME, PATH, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (NAME, name)),
                         "(v)")[0]

    def holders(self):
        return [(kind, app, reason) for _c, kind, app, reason, _d in self.prop("Holders")]

    def close(self):
        for conn in self.conns:
            try:
                conn.close_sync(None)
            except GLib.Error:
                pass
        for proc in reversed(self.procs):
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    try:
        yield w
    finally:
        w.close()


def test_keep_screen_on_and_release(world):
    cookie = world.power("KeepScreenOn", GLib.Variant("(ss)", ("org.kiteos.Video", "Playing a video")), "(u)")[0]
    assert cookie > 0 and world.holders() == [("screen", "org.kiteos.Video", "Playing a video")]
    assert world.prop("State") == "active"
    other = world.connect()
    world.power("Release", GLib.Variant("(u)", (cookie,)), conn=other)       # not its own: nothing
    assert len(world.holders()) == 1
    world.power("Release", GLib.Variant("(u)", (cookie,)))
    assert world.holders() == []


def test_a_crashed_app_keeps_nothing_awake(world):
    app = world.connect()
    world.power("StayAwake", GLib.Variant("(ss)", ("org.kiteos.Files", "Copying")), "(u)", conn=app)
    world.call("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver", "Inhibit",
               GLib.Variant("(ss)", ("firefox", "video-playing")), "(u)", conn=app)
    assert sorted(world.holders()) == [("awake", "org.kiteos.Files", "Copying"),
                                       ("screen", "firefox", "video-playing")]
    app.close_sync(None)
    assert world.wait(lambda: world.holders() == [])


def test_screensaver_interface(world):
    ss = ("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver", "org.freedesktop.ScreenSaver")
    cookie = world.call(*ss, "Inhibit", GLib.Variant("(ss)", ("mpv", "")), "(u)")[0]
    assert world.holders() == [("screen", "mpv", "")]
    assert world.call(*ss, "GetActive", None, "(b)") == (False,)
    world.call(*ss, "SimulateUserActivity")
    world.call(*ss, "UnInhibit", GLib.Variant("(u)", (cookie,)))
    assert world.holders() == []


def test_portal_back_end_maps_flags_and_closes(world):
    portal = ("org.freedesktop.impl.portal.desktop.kitepower", "/org/freedesktop/portal/desktop",
              "org.freedesktop.impl.portal.Inhibit")
    handle = "/org/freedesktop/portal/desktop/request/1_9/t1"
    world.call(*portal, "Inhibit", GLib.Variant("(ossua{sv})", (handle, "org.example.Flat", "", 12 | 1,
                                                                {"reason": GLib.Variant("s", "Downloading")})))
    assert sorted(world.holders()) == [("screen", "org.example.Flat", "Downloading"),
                                       ("suspend", "org.example.Flat", "Downloading")]
    world.call(portal[0], handle, "org.freedesktop.impl.portal.Request", "Close")
    assert world.holders() == []
    session = "/org/freedesktop/portal/desktop/session/1_9/m"
    assert world.call(*portal, "CreateMonitor", GLib.Variant("(ooss)", (handle + "m", session, "app", "")),
                      "(u)") == (0,)
    version = world.call(portal[0], session, "org.freedesktop.DBus.Properties", "Get",
                         GLib.Variant("(ss)", ("org.freedesktop.impl.portal.Session", "version")), "(v)")[0]
    assert version == 1
    world.call(portal[0], session, "org.freedesktop.impl.portal.Session", "Close")


def test_wake_at_a_passed_time_comes_at_once(world):
    got = []
    world.bus.signal_subscribe(NAME, NAME, "Wake", PATH, None, Gio.DBusSignalFlags.NONE,
                               lambda *a: got.append(a[5].unpack()[0]))
    cookie = world.power("WakeAt", GLib.Variant("(stus)", ("mail", int(time.time()) - 5, 0, "check")), "(u)")[0]
    assert world.wait(lambda: got == [cookie], 5)
    assert world.holders() == []
    later = world.power("WakeAt", GLib.Variant("(stus)", ("mail", int(time.time()) + 3600, 600, "x")), "(u)")[0]
    rows = world.power("ListHolders", None, "(a(ussst))")[0]
    assert [r[0] for r in rows] == [later] and rows[0][1] == "wake" and rows[0][4] >= time.time() + 3600


def test_settings_changes_count_without_a_restart(world):
    assert world.prop("Plan")["lock"] == 600 and world.prop("Plan")["dim"] == 120
    (world.tmp / "config" / "kite" / "idle.conf").write_text("LOCK_AFTER=120\nDIM_ON_BATTERY=0\n")
    assert world.wait(lambda: world.prop("Plan")["lock"] == 120 and world.prop("Plan")["dim"] == 0)
    (world.tmp / "power").write_text("saving\n")
    (world.tmp / "config" / "kite" / "idle.conf").write_text("DIM_ON_BATTERY=0\n")
    world.power("Reload")
    assert world.prop("Plan")["lock"] == 300                 # Battery saver's default
    assert world.daemon.poll() is None


def test_a_daemon_without_a_compositor_never_takes_over(world):
    """Only a session's own daemon (with its compositor) replaces another; a
    keep-alive-only one (no Wayland) leaves the first alone."""
    second = subprocess.run([sys.executable, POWERD, "--no-guard"], env=world.env, timeout=30,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    assert second.returncode == 3 and "another kite-powerd" in second.stderr
    assert world.daemon.poll() is None and world.prop("State") == "active"


def holds_file(world):
    return world.tmp / "kite" / "powerd-holds.json"


def crash_and_restart(world, edit=None):
    world.daemon.kill()                                       # a crash: no clean end
    world.daemon.wait(timeout=5)
    if edit is not None:
        edit()
    world.daemon = world.start([sys.executable, POWERD, "--no-guard"])
    assert world.wait(lambda: world.has_owner(NAME))


def test_a_crashed_daemon_hands_its_holds_to_the_next(world):
    app = world.connect()
    cookie = world.power("KeepScreenOn", GLib.Variant("(ss)", ("org.kiteos.Video", "Playing a video")), "(u)",
                         conn=app)[0]
    world.power("WakeAt", GLib.Variant("(stus)", ("mail", int(time.time()) + 3600, 0, "check")), "(u)", conn=app)
    gone = world.connect()
    world.power("StayAwake", GLib.Variant("(ss)", ("org.kiteos.Files", "Copying")), "(u)", conn=gone)
    changes = []
    watcher = world.connect()
    watcher.signal_subscribe(None, "org.freedesktop.DBus.Properties", "PropertiesChanged", PATH, None,
                             Gio.DBusSignalFlags.NONE,
                             lambda *a: "Holders" in a[5].unpack()[1] and changes.append(a[5].unpack()[1]["Holders"]))

    def leave():
        gone.close_sync(None)                                 # this app left meanwhile
    crash_and_restart(world, leave)
    assert world.wait(lambda: sorted(h[0] for h in world.holders()) == ["screen", "wake"])
    world.wait(lambda: False, 1)
    assert len(changes) == 1 and len(changes[0]) == 2         # one change, with both holds
    world.power("Release", GLib.Variant("(u)", (cookie,)), conn=app)      # the old cookie still works
    assert [h[0] for h in world.holders()] == ["wake"]


def test_holds_come_back_only_after_a_short_gap(world):
    app = world.connect()
    world.power("KeepScreenOn", GLib.Variant("(ss)", ("video", "")), "(u)", conn=app)
    import json

    def age():
        data = json.loads(holds_file(world).read_text())
        data["saved_at"] -= 60                                # saved a minute before the restart
        holds_file(world).write_text(json.dumps(data))
    crash_and_restart(world, age)
    world.wait(lambda: False, 1)
    assert world.holders() == [] and not holds_file(world).exists()


def test_portal_holds_are_not_carried_over(world):
    portal = ("org.freedesktop.impl.portal.desktop.kitepower", "/org/freedesktop/portal/desktop",
              "org.freedesktop.impl.portal.Inhibit")
    frontend = world.connect()
    frontend.call_sync(*portal, "Inhibit", GLib.Variant("(ossua{sv})", ("/org/freedesktop/portal/desktop/request/1_1/k",
                                                                         "org.example.Flat", "", 8, {})),
                       None, Gio.DBusCallFlags.NONE, 3000, None)
    assert len(world.holders()) == 1
    crash_and_restart(world)
    world.wait(lambda: False, 1)
    assert world.holders() == []


@pytest.mark.parametrize("text", [
    '{"boot_id": "%(boot)s", "saved_at": NaN, "holds": [], "requests": {}}',
    '{"boot_id": "%(boot)s", "saved_at": %(now)s, "holds": null, "requests": {}}',
    '[1, 2, 3]',
    '{"boot_id": "%(boot)s", "saved_at": %(now)s, "holds": [{"cookie": 1, "kind": "screen", "app_id": "a",'
    ' "reason": "", "sender": ":1.1", "due": Infinity, "window": 0}], "requests": {}}',
    'not json at all {'])
def test_a_bad_holds_file_is_removed_and_never_stops_the_daemon(world, text):
    boot = open("/proc/sys/kernel/random/boot_id").read().strip()

    def spoil():
        holds_file(world).parent.mkdir(exist_ok=True)
        holds_file(world).write_text(text % {"boot": boot, "now": time.monotonic()})
    crash_and_restart(world, spoil)
    world.wait(lambda: False, 1)
    assert world.daemon.poll() is None and world.holders() == [] and not holds_file(world).exists()


def test_wake_at_in_milliseconds_is_refused_not_kept(world):
    millis = int(time.time() * 1000)
    with pytest.raises(GLib.Error) as err:
        world.power("WakeAt", GLib.Variant("(stus)", ("mail", millis, 0, "check")), "(u)")
    assert "InvalidArgs" in str(err.value)
    with pytest.raises(GLib.Error):
        world.power("WakeAt", GLib.Variant("(stus)", ("mail", int(time.time()), 10 ** 9, "x")), "(u)")
    assert world.holders() == [] and world.daemon.poll() is None
    assert world.power("ListHolders", None, "(a(ussst))")[0] == []


def test_portal_holds_are_all_or_none_and_limited_per_app(world):
    portal = ("org.freedesktop.impl.portal.desktop.kitepower", "/org/freedesktop/portal/desktop",
              "org.freedesktop.impl.portal.Inhibit")
    from kiteshell import keepalive
    for n in range(keepalive.MAX_PER_APP - 1):
        world.call(*portal, "Inhibit", GLib.Variant("(ossua{sv})", ("/org/freedesktop/portal/desktop/request/1_1/a%d" % n,
                                                                    "org.example.Loop", "", 8, {})))
    assert len(world.holders()) == keepalive.MAX_PER_APP - 1
    with pytest.raises(GLib.Error) as err:                    # screen + suspend: one would fit, so neither
        world.call(*portal, "Inhibit", GLib.Variant("(ossua{sv})", ("/org/freedesktop/portal/desktop/request/1_1/z",
                                                                    "org.example.Loop", "", 12, {})))
    assert "LimitsExceeded" in str(err.value)
    assert len(world.holders()) == keepalive.MAX_PER_APP - 1
    world.call(*portal, "Inhibit", GLib.Variant("(ossua{sv})", ("/org/freedesktop/portal/desktop/request/1_1/o",
                                                                "org.example.Other", "", 12, {})))
    assert len(world.holders()) == keepalive.MAX_PER_APP + 1    # another app still can


@pytest.mark.skipif(not os.path.exists("/usr/libexec/xdg-desktop-portal"), reason="needs xdg-desktop-portal")
def test_the_real_portal_reaches_the_back_end(world, tmp_path):
    portals = tmp_path / "portals"
    portals.mkdir()
    shutil.copy(os.path.join(PORTALS, "portals", "kite-power.portal"), str(portals))
    shutil.copy(os.path.join(PORTALS, "kiteos-portals.conf"), str(portals))
    env = dict(world.env, XDG_DESKTOP_PORTAL_DIR=str(portals))
    proc = subprocess.Popen(["/usr/libexec/xdg-desktop-portal", "-r"], env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    world.procs.append(proc)
    assert world.wait(lambda: world.has_owner("org.freedesktop.portal.Desktop"))
    app = world.connect()
    handle = world.call("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                        "org.freedesktop.portal.Inhibit", "Inhibit",
                        GLib.Variant("(sua{sv})", ("", 8, {"reason": GLib.Variant("s", "Presenting")})), "(o)",
                        conn=app)[0]
    assert handle and world.wait(lambda: [h[0] for h in world.holders()] == ["screen"])
    assert world.holders()[0][2] == "Presenting"
    app.close_sync(None)                                      # the app goes: the portal closes the request
    assert world.wait(lambda: world.holders() == [])


# ------------------------------------------- a session that is ending --
class SilentCompositor:
    """A Wayland socket that accepts and never answers (a compositor busy
    shutting down), its lock file held as a live one holds it."""

    def __init__(self, runtime, name="wayland-silent"):
        import fcntl
        import socket
        self.name = name
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(os.path.join(str(runtime), name))
        self.sock.listen(4)
        self.lock = os.open(os.path.join(str(runtime), name + ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(self.lock, fcntl.LOCK_EX)

    def close(self):
        os.close(self.lock)
        self.sock.close()


def test_no_daemon_without_its_compositor(tmp_path):
    """The compositor gone (sign-out): end at once, take no name. One that
    does not answer: end within the time limit (status 4, the guard waits and looks
    again), take no name either."""
    w = World(tmp_path)
    try:
        env = dict(w.env, WAYLAND_DISPLAY="wayland-gone")
        gone = subprocess.run([sys.executable, POWERD, "--no-guard"], env=env, timeout=30,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        assert gone.returncode == 0 and "has gone" in gone.stderr
        silent = SilentCompositor(tmp_path)
        try:
            began = time.time()
            stuck = subprocess.run([sys.executable, POWERD, "--no-guard"], env=dict(w.env, WAYLAND_DISPLAY=silent.name),
                                   timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            assert stuck.returncode == 4 and time.time() - began < 15, stuck.stderr      # the guard waits for it
        finally:
            silent.close()
        assert w.daemon.poll() is None                        # the first one (no Wayland) kept its names
    finally:
        w.close()


def test_a_daemon_for_another_compositor_ends_at_once(tmp_path):
    """The guard passes the id of its compositor (socket inode and ctime): a
    daemon started after that session ended, with a new compositor on the same
    name, ends instead of serving the new session."""
    w = World(tmp_path)
    try:
        silent = SilentCompositor(tmp_path)
        try:
            env = dict(w.env, WAYLAND_DISPLAY=silent.name, KITE_POWERD_COMPOSITOR=silent.name + ":1:1")
            done = subprocess.run([sys.executable, POWERD, "--no-guard"], env=env, timeout=30,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            assert done.returncode == 0 and "not the one" in done.stderr
        finally:
            silent.close()
    finally:
        w.close()


def test_a_bus_that_refuses_the_name_is_not_another_daemon(tmp_path):
    """RequestName failing (here: the bus policy denies it) is status 1, a
    fault the guard retries and counts, not 3 ("another daemon runs")."""
    conf = tmp_path / "bus.conf"
    conf.write_text("""<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:dir=%s</listen><auth>EXTERNAL</auth>
<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/>
<allow own="*"/><deny own="org.kiteos.Power1"/></policy></busconfig>""" % tmp_path)
    bus = subprocess.Popen(["dbus-daemon", "--config-file", str(conf), "--nofork", "--print-address"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        address = bus.stdout.readline().strip()
        env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "DBUS_SESSION_BUS_ADDRESS": address,
               "XDG_RUNTIME_DIR": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "config"),
               "KITE_POWERD_SYSTEM_BUS": "none", "KITE_SHELL_CONFIG": "/nonexistent", "GIO_USE_VFS": "local",
               "KITE_CMDLINE": "/nonexistent", "KITE_POWER_STATE": "/nonexistent", "LANG": "C.UTF-8"}
        done = subprocess.run([sys.executable, POWERD, "--no-guard"], env=env, timeout=30,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        assert done.returncode == 1, done.stderr
    finally:
        bus.terminate()
        bus.wait(timeout=5)


def test_lock_screen_backstop():
    from kiteshell import powerd
    assert powerd.backstop_ms(5000000) == 4500                 # logind's limit less half a second
    assert powerd.backstop_ms(30000000) == 15000               # never more than 15 s
    assert powerd.backstop_ms(200000) == 1000 and powerd.backstop_ms(None) == 5000


def test_a_daemon_that_lost_its_names_does_nothing_more(tmp_path, monkeypatch):
    monkeypatch.setenv("KITE_CMDLINE", "/nonexistent")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    from kiteshell import powerd, powerpolicy
    d = powerd.Daemon(session=object(), system=None, wayland=False)
    d.machine = powerpolicy.Machine(powerpolicy.Plan(), on_battery=True)
    done = []
    monkeypatch.setattr(d, "do_dim", lambda: done.append("dim"))
    monkeypatch.setattr(d, "do_lock", lambda: done.append("lock"))
    d.feed([("dim",)])
    assert done == ["dim"]
    d.stopping = True                                         # NameLost
    d.feed([("dim",), ("lock",)])
    assert d.on_timer() is False and done == ["dim"]
