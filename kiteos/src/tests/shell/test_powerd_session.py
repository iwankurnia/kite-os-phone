"""kite-powerd with logind and UPower (stand-ins on a private "system" bus,
data/fake-logind-upower.py): the lock screen before sleep through a delay
inhibitor (never block), the delay taken again on waking, logind's Lock,
holds mirrored as logind inhibitors, the screen-off time per power source;
and, where a headless Wayfire can run, the whole idle timeline: dim, lock,
sleep (a stand-in systemctl), and no sleep while a program holds an
inhibitor. Nothing reaches the real system: the buses are private and every
command is a stand-in."""
import glob
import json
import os
import shutil
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
POWERD = os.path.join(SHELL, "kite-powerd")
FAKE = os.path.join(HERE, "data", "fake-logind-upower.py")
NAME, PATH = "org.kiteos.Power1", "/org/kiteos/Power1"
RENDER = sorted(glob.glob("/dev/dri/renderD*"))

gi = pytest.importorskip("gi")
from gi.repository import Gio, GLib  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("dbus-daemon"), reason="needs dbus-daemon")


def bus_daemon():
    proc = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    return proc, proc.stdout.readline().strip()


def connect(address):
    return Gio.DBusConnection.new_for_address_sync(
        address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
        None, None)


def wait(test, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(0.05)
    return False


class Session:
    def __init__(self, tmp_path, conf="", cmdline="root=UUID=x quiet", wayland=None, lock_takes=0, delay_usec=None):
        self.tmp = tmp_path
        self.procs = []
        (tmp_path / "config" / "kite").mkdir(parents=True)
        (tmp_path / "config" / "kite" / "idle.conf").write_text(conf)
        fake = tmp_path / "fake"
        fake.mkdir()
        self.calls = tmp_path / "calls"
        scripts = {"kite-shell-config": '[ "$1" = get ] && echo 300\necho "shell-config $*" >> "%s"\n' % self.calls,
                   "kite-lock": 'echo lock >> "%s"\nsleep %s\necho locked >> "%s"\n' % (self.calls, lock_takes,
                                                                                   self.calls),
                   "systemctl": 'echo "systemctl $*" >> "%s"\n' % self.calls}
        for name, body in scripts.items():
            (fake / name).write_text("#!/bin/sh\n" + body)
            os.chmod(str(fake / name), 0o755)
        backlight = tmp_path / "backlight" / "panel"
        backlight.mkdir(parents=True)
        (backlight / "max_brightness").write_text("1000\n")
        (backlight / "brightness").write_text("800\n")
        self.brightness = backlight / "brightness"
        (tmp_path / "cmdline").write_text(cmdline + "\n")
        (tmp_path / "power").write_text("balanced\n")
        session, self.session_address = bus_daemon()
        system, self.system_address = bus_daemon()
        self.procs += [session, system]
        self.log = tmp_path / "fake.log"
        self.env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "LANG": "C.UTF-8", "GIO_USE_VFS": "local",
                    "DBUS_SESSION_BUS_ADDRESS": self.session_address, "KITE_POWERD_SYSTEM_BUS": self.system_address,
                    "XDG_CONFIG_HOME": str(tmp_path / "config"), "XDG_RUNTIME_DIR": str(tmp_path),
                    "XDG_CACHE_HOME": str(tmp_path / "cache"), "XDG_STATE_HOME": str(tmp_path / "state"),
                    "KITE_SHELL_CONFIG": str(fake / "kite-shell-config"), "KITE_LOCK": str(fake / "kite-lock"),
                    "KITE_SYSTEMCTL": str(fake / "systemctl"), "KITE_BACKLIGHT_DIR": str(tmp_path / "backlight"),
                    "KITE_SYS": str(tmp_path / "no-sys"), "KITE_CMDLINE": str(tmp_path / "cmdline"),
                    "KITE_POWER_STATE": str(tmp_path / "power"),
                    "FAKE_LOG": str(self.log), "FAKE_SYSTEM_BUS": self.system_address}
        self.env.update(wayland or {})
        if delay_usec is not None:
            self.env["FAKE_DELAY_USEC"] = str(delay_usec)
        self.procs.append(subprocess.Popen([sys.executable, FAKE], env=self.env))
        assert wait(lambda: "ready" in self.fake_calls())
        self.daemon = subprocess.Popen([sys.executable, POWERD, "--no-guard"], env=self.env,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        self.procs.append(self.daemon)
        self.session = connect(self.session_address)
        self.system = connect(self.system_address)
        assert wait(lambda: self.owner(NAME)), "kite-powerd did not come up"

    def owner(self, name):
        return self.session.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                      "NameHasOwner", GLib.Variant("(s)", (name,)), GLib.VariantType.new("(b)"),
                                      Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]

    def fake_calls(self):
        try:
            return [json.loads(line).get("call") for line in self.log.read_text().splitlines()]
        except OSError:
            return []

    def inhibits(self):
        return [json.loads(line)["args"] for line in self.log.read_text().splitlines()
                if json.loads(line).get("call") == "Inhibit"]

    def ours(self):
        try:
            return self.calls.read_text().splitlines()
        except OSError:
            return []

    def test(self, method, args=None, reply=None):
        answer = self.system.call_sync("org.freedesktop.login1", "/test", "org.kiteos.Test", method, args,
                                       GLib.VariantType.new(reply) if reply else None, Gio.DBusCallFlags.NONE,
                                       3000, None)
        return answer.unpack()[0] if reply else None

    def held(self, what):
        return self.test("Held", GLib.Variant("(s)", (what,)), "(b)")

    def power(self, method, args, reply="(u)", conn=None):
        return (conn or self.session).call_sync(NAME, PATH, NAME, method, args, GLib.VariantType.new(reply),
                                                Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]

    def state(self):
        return self.session.call_sync(NAME, PATH, "org.freedesktop.DBus.Properties", "Get",
                                      GLib.Variant("(ss)", (NAME, "State")), GLib.VariantType.new("(v)"),
                                      Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]

    def close(self):
        for proc in reversed(self.procs):
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


@pytest.fixture
def session(tmp_path):
    s = Session(tmp_path)
    try:
        yield s
    finally:
        s.close()


def test_the_lock_screen_comes_before_sleep_and_the_delay_returns(session):
    assert wait(lambda: session.held("sleep"))
    first = session.inhibits()[0]
    assert first[0] == "sleep" and first[3] == "delay"         # never block
    session.test("EmitPrepare", GLib.Variant("(b)", (True,)))
    assert wait(lambda: "lock" in session.ours())
    assert wait(lambda: not session.held("sleep"))           # let go once kite-lock returned
    assert wait(lambda: session.state() == "asleep")
    session.test("EmitPrepare", GLib.Variant("(b)", (False,)))
    assert wait(lambda: session.held("sleep"))                # taken again on waking
    assert wait(lambda: session.state() != "asleep")


def test_a_late_lock_screen_does_not_end_the_next_delay(tmp_path):
    """kite-lock slower than logind's limit (a slow computer): the delay is
    let go at the limit; on waking a new one is taken, and kite-lock's late
    answer must not close that one."""
    s = Session(tmp_path, lock_takes=3, delay_usec=1000000)
    try:
        assert wait(lambda: s.held("sleep"))
        s.test("EmitPrepare", GLib.Variant("(b)", (True,)))
        assert wait(lambda: "lock" in s.ours())
        assert wait(lambda: not s.held("sleep"), 3)            # the 1 s limit
        s.test("EmitPrepare", GLib.Variant("(b)", (False,)))
        assert wait(lambda: s.held("sleep"))                   # taken again on waking
        assert wait(lambda: "locked" in s.ours(), 6)           # kite-lock answers late...
        time.sleep(0.5)
        assert s.held("sleep")                                 # ...and the new delay stays
        assert s.daemon.poll() is None
    finally:
        s.close()


def test_logind_lock_starts_the_lock_screen(session):
    assert wait(lambda: session.held("sleep"))
    session.test("EmitLock")
    assert wait(lambda: "lock" in session.ours())


def test_holds_are_logind_inhibitors_but_never_a_strong_sleep_block(session):
    app = connect(session.session_address)
    session.power("KeepScreenOn", GLib.Variant("(ss)", ("org.kiteos.Video", "Playing a video")), conn=app)
    assert wait(lambda: ["idle", "org.kiteos.Video", "Playing a video", "block"] in session.inhibits())
    portal = ("org.freedesktop.impl.portal.desktop.kitepower", "/org/freedesktop/portal/desktop",
              "org.freedesktop.impl.portal.Inhibit")
    app.call_sync(*portal, "Inhibit", GLib.Variant("(ossua{sv})", ("/org/freedesktop/portal/desktop/request/1_1/x",
                                                                    "org.example.Flat", "", 4, {})),
                  None, Gio.DBusCallFlags.NONE, 3000, None)
    assert wait(lambda: any(i[:2] == ["sleep", "org.example.Flat"] for i in session.inhibits()))
    for what, _who, _why, mode in session.inhibits():
        assert not ("sleep" in what and mode == "block") and "shutdown" not in what
    app.close_sync(None)                                      # the app goes: so do its inhibitors
    assert wait(lambda: not session.held("org.kiteos.Video") and not session.held("org.example.Flat"))


def test_screen_off_time_follows_the_charger(tmp_path):
    s = Session(tmp_path, conf="SCREEN_OFF_ON_BATTERY=120\nSCREEN_OFF_PLUGGED_IN=600\n")
    try:
        assert wait(lambda: "shell-config set idle dpms_timeout 120" in s.ours())       # UPower: on battery
        seen = len(s.ours())
        s.test("SetBattery", GLib.Variant("(b)", (False,)))
        assert wait(lambda: "shell-config set idle dpms_timeout 600" in s.ours()[seen:])
        seen = len(s.ours())
        s.test("SetBattery", GLib.Variant("(b)", (False,)))                            # no change: no write
        time.sleep(0.5)
        assert not [line for line in s.ours()[seen:] if "dpms" in line]
    finally:
        s.close()


def test_live_session_takes_no_delay_and_never_locks(tmp_path):
    s = Session(tmp_path, cmdline="boot=live components quiet")
    try:
        time.sleep(1)
        assert not s.held("sleep")
        s.test("EmitLock")
        s.test("EmitPrepare", GLib.Variant("(b)", (True,)))
        time.sleep(1)
        assert "lock" not in s.ours()
    finally:
        s.close()


# ------------------------------------------------------- with a compositor --
@pytest.fixture
def wayland(tmp_path):
    if not shutil.which("wayfire") or not RENDER:
        pytest.skip("needs wayfire and a render node")
    runtime = tmp_path / "wl"
    runtime.mkdir(mode=0o700)
    (tmp_path / "wayfire.ini").write_text("[core]\nplugins = ipc stipc\n[idle]\ndpms_timeout = -1\n")
    sock = tmp_path / "wf.sock"
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "XDG_RUNTIME_DIR": str(runtime),
           "_WAYFIRE_SOCKET": str(sock), "WLR_BACKENDS": "headless", "WLR_RENDERER": "pixman",
           "WLR_LIBINPUT_NO_DEVICES": "1", "WLR_RENDER_DRM_DEVICE": RENDER[0]}
    proc = subprocess.Popen(["wayfire", "-c", str(tmp_path / "wayfire.ini")], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not wait(lambda: sock.exists() and any(n.startswith("wayland-") and not n.endswith(".lock")
                                              for n in os.listdir(str(runtime)))):
        proc.kill()
        pytest.skip("the headless compositor did not start")
    display = [n for n in os.listdir(str(runtime)) if n.startswith("wayland-") and not n.endswith(".lock")][0]
    try:
        yield {"WAYLAND_DISPLAY": os.path.join(str(runtime), display), "WAYFIRE_SOCKET": str(sock)}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_the_idle_timeline_on_battery(tmp_path, wayland):
    s = Session(tmp_path / "s", conf="DIM_ON_BATTERY=1\nLOCK_AFTER=2\nSLEEP_ON_BATTERY=3\n", wayland=wayland)
    try:
        assert wait(lambda: s.brightness.read_text().strip() == "300", 5)          # 30 %
        assert wait(lambda: "lock" in s.ours(), 5)
        assert wait(lambda: "systemctl suspend" in s.ours(), 5)                     # CanHibernate: no
        sys.path.insert(0, SHELL)
        os.environ["WAYFIRE_SOCKET"] = wayland["WAYFIRE_SOCKET"]
        from kiteshell import wf
        wf.call("stipc/move_cursor", {"x": 40, "y": 40})
        assert wait(lambda: s.brightness.read_text().strip() == "800", 5)          # someone is back
    finally:
        os.environ.pop("WAYFIRE_SOCKET", None)
        s.close()


def test_no_sleep_while_a_program_holds_an_inhibitor(tmp_path, wayland):
    s = Session(tmp_path / "s", conf="DIM_ON_BATTERY=0\nLOCK_AFTER=0\nSLEEP_ON_BATTERY=2\n", wayland=wayland)
    try:
        other = connect(s.system_address)
        kept = other.call_with_unix_fd_list_sync("org.freedesktop.login1", "/org/freedesktop/login1",
                                          "org.freedesktop.login1.Manager", "Inhibit",
                                          GLib.Variant("(ssss)", ("idle", "apt", "Upgrading", "block")),
                                          GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, 3000, None, None)
        time.sleep(4)
        assert kept and not any(line.startswith("systemctl") for line in s.ours())
    finally:
        s.close()


def test_a_screen_hold_keeps_the_timeline_away(tmp_path, wayland):
    s = Session(tmp_path / "s", conf="DIM_ON_BATTERY=1\nLOCK_AFTER=2\nSLEEP_ON_BATTERY=0\n", wayland=wayland)
    try:
        s.power("KeepScreenOn", GLib.Variant("(ss)", ("org.kiteos.Video", "Playing a video")))
        time.sleep(3.5)
        assert s.brightness.read_text().strip() == "800" and "lock" not in s.ours()
    finally:
        s.close()


def test_a_restart_starts_the_timeline_afresh(tmp_path, wayland):
    """No idle stretch is carried over a restart: the new daemon starts at
    "active", puts back the dim the old one left, and locks only after a
    fresh LOCK_AFTER."""
    s = Session(tmp_path / "s", conf="DIM_ON_BATTERY=1\nLOCK_AFTER=3\nSLEEP_ON_BATTERY=0\n", wayland=wayland)
    try:
        assert wait(lambda: s.brightness.read_text().strip() == "300", 5)
        s.daemon.kill()
        s.daemon.wait(timeout=5)
        began = time.time()
        s.daemon = subprocess.Popen([sys.executable, POWERD, "--no-guard"], env=s.env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        s.procs.append(s.daemon)
        assert wait(lambda: s.brightness.read_text().strip() == "800", 3)   # the old dim put back
        assert not (tmp_path / "s" / "kite" / "powerd-idle.json").exists()
        assert wait(lambda: "lock" in s.ours(), 8)
        assert time.time() - began >= 2.5                                    # a fresh stretch: 3 s
    finally:
        s.close()


def test_a_session_daemon_takes_over_from_a_leftover(tmp_path, wayland):
    """A daemon without its compositor (left over, keep-alive only) gives way
    to the session's own, which then acts."""
    s = Session(tmp_path / "s", conf="DIM_ON_BATTERY=1\nLOCK_AFTER=0\nSLEEP_ON_BATTERY=0\n")
    try:
        old = s.daemon
        new = subprocess.Popen([sys.executable, POWERD, "--no-guard"], env=dict(s.env, **wayland),
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        s.procs.append(new)
        assert wait(lambda: old.poll() is not None, 10) and old.returncode == 3
        assert new.poll() is None
        assert wait(lambda: s.brightness.read_text().strip() == "300", 5)      # the new one dims
    finally:
        s.close()
