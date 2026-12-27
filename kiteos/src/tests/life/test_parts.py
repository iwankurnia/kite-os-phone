"""kitelife's parts against stand-ins: a control group tree and a /sys in a
folder, a private message bus, sockets of this process."""
import importlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MOBILE = os.path.join(HERE, "../../packages/kite-mobile")
sys.path.insert(0, os.path.join(MOBILE, "usr/lib/kite/mobile"))
from kitelife import activity, buswatch, cgroups, device, names  # noqa: E402

FILES = "app-kite-kite\\x2dfiles-12.scope"


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


class Tree(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.addCleanup(importlib.reload, cgroups)
        os.environ.update(KITE_CGROUP=self.root + "/cg", KITE_PROC=self.root + "/proc")
        importlib.reload(cgroups)
        for name in ("KITE_CGROUP", "KITE_PROC"):
            del os.environ[name]
        self.base = cgroups.app_slice(1000)

    def unit(self, key, **files):
        for name, text in dict({"cgroup.freeze": "0\n", "cgroup.procs": "", "cgroup.events": "populated 1\nfrozen 0\n"},
                               **files).items():
            put(os.path.join(self.base, key, name), text)
        return cgroups.Group(key, self.base)

    def test_names_of_units(self):
        for unit, app in ((FILES, "kite-files"), ("app-flatpak-org.x.Y-99.scope", "org.x.Y"),
                          ("app-org.x.Y-1.scope", "org.x.Y"), ("app-org.kde.Foo@autostart.service", "org.kde.Foo"),
                          ("dbus-:1.7-org.x.Y@0.service", "org.x.Y"), ("session-2.scope", None),
                          ("kite-server-4.scope", None), ("dconf.service", None)):
            self.assertEqual(cgroups.app_id(unit), app, unit)

    def test_only_the_app_slice(self):
        for path, key in ((self.base + "/" + FILES, FILES), (self.base + "/app-a.slice/app-a-1.scope/in",
                                                             "app-a.slice/app-a-1.scope"), (self.base, None),
                          (self.base.replace("app.slice", "session.slice") + "/pipewire.service", None)):
            put(self.root + "/proc/7/cgroup", "0::%s\n" % path[len(self.root) + 3:])
            self.assertEqual(cgroups.key_of_pid(7, self.base), key)
        self.assertIsNone(cgroups.key_of_pid(8, self.base))

    def test_counters(self):
        g = self.unit(FILES, **{"cgroup.procs": "3\n4\n", "cpu.stat": "usage_usec 2500000\nuser_usec 1\n",
                                "memory.stat": "anon 100\nfile 5000\nkernel 7\nshmem 3\n", "memory.swap.current": "40\n",
                                "memory.events": "low 0\noom 2\noom_kill 1\n"})
        put(os.path.join(g.paths[0], "inner/cgroup.procs"), "5\n")
        self.assertEqual((sorted(g.pids()), g.cpu_seconds(), g.memory(), g.oom_kills()), ([3, 4, 5], 2.5, 150, 1))

    def process(self, pid, name, above=1, **files):
        put("%s/proc/%d/status" % (self.root, pid), "Name:\t%s\nPPid:\t%d\nUid:\t%d\t%d\t0\t0\n" % (
            name, above, files.get("uid", 1000), files.get("uid", 1000)))
        put("%s/proc/%d/stat" % (self.root, pid), "%d (%s) S %d %d %d %d -1" % (
            pid, name, above, pid, files.get("session", pid), files.get("tty", 0)))

    def test_one_app_in_two_scopes(self):
        """What Brave (a shell script starts it) and every Electron app do."""
        brave, chromium = "app-kite-brave\\x2dbrowser-3788.scope", "app-org.chromium.Chromium-3797.scope"
        self.process(3788, "brave-browser-s", 1)
        self.process(3797, "brave", 3788)
        self.assertIsNone(cgroups.same_app(chromium, [brave]))              # not a shell: some other program's child
        self.process(3788, "bash", 1)
        self.assertEqual(cgroups.same_app(chromium, [FILES, brave]), brave)
        self.assertIsNone(cgroups.same_app(brave, [chromium]))
        self.assertEqual(cgroups.same_app("app-com.x.Y-309.scope", [FILES, "app-kite-com.x.Y-309.scope"]), "app-kite-com.x.Y-309.scope")
        self.assertIsNone(cgroups.same_app("dconf.service", [FILES]))

    def test_a_group_of_two(self):
        a, b = self.unit(FILES, **{"cgroup.procs": "3\n", "cpu.stat": "usage_usec 2000000\n"}), self.unit(
            "app-x-13.scope", **{"cgroup.procs": "4\n", "cpu.stat": "usage_usec 1000000\n"})
        both = cgroups.Group(FILES, self.base)
        both.keys.append("app-x-13.scope")
        self.assertTrue(both.freeze())
        self.assertEqual((a.asked_to_freeze(), b.asked_to_freeze(), both.asked_to_freeze()), (True, True, True))
        b.thaw()                                                            # as the compositor does, for the window's process
        self.assertFalse(both.asked_to_freeze())
        both.thaw()
        self.assertFalse(a.asked_to_freeze())
        self.assertEqual((sorted(both.pids()), both.cpu_seconds()), ([3, 4], 3.0))
        shutil.rmtree(b.paths[0])
        self.assertTrue(both.freeze() and both.asked_to_freeze())

    def test_what_runs_in_a_terminal(self):
        """VTE gives each shell a scope of its own."""
        self.unit("vte-spawn-a.scope", **{"cgroup.procs": "50\n51\n"})
        self.unit("vte-spawn-b.scope", **{"cgroup.procs": "60\n"})
        self.process(50, "bash", 12, session=50, tty=1)
        self.process(51, "sleep", 50, session=50, tty=1)
        self.process(60, "bash", 13, session=60, tty=2)
        found = cgroups.terminal_scopes({12}, self.base)
        self.assertEqual([g.keys for g in found], [["vte-spawn-a.scope"]])
        self.assertEqual(activity.look(found[0].pids(), 1000), ({"command": [51]}, []))

    def test_a_root_shell_left_open_is_no_installation(self):
        self.process(70, "sudo", 50, session=50, tty=1, uid=0)
        self.process(71, "apt", 70, session=71, tty=3, uid=0)
        self.process(72, "dpkg", 1, uid=0)
        self.assertEqual(activity.look([70], 1000)[0], {"command": [70]})
        self.assertEqual(activity.look([71], 1000)[0], {"system": [71]})
        self.assertEqual(activity.look([72], 1000)[0], {"system": [72]})

    def test_a_slow_download(self):
        folder = self.root + "/proc/80/fd"
        os.makedirs(folder)
        os.symlink("/home/x/Downloads/big.iso.crdownload", folder + "/5")
        self.assertTrue(activity.unfinished([79, 80]))
        self.assertFalse(activity.unfinished([79]))
        os.unlink(folder + "/5")                # KiteOS's own browser: WebKit calls it so
        os.symlink("/home/x/Downloads/big.iso.wkdownload", folder + "/5")
        self.assertTrue(activity.unfinished([80]))
        self.assertFalse(activity.transferring((0, 0), (0, 9000), 3))
        self.assertTrue(activity.transferring((0, 0), (0, 9000), 3, slowly=True))
        self.assertFalse(activity.transferring((0, 0), (0, 900), 3, slowly=True))

    def test_thaw_all_by_python_and_by_shell(self):
        units = [FILES, "app-a.slice/app-a-1.scope", "x.service", "a.slice/a-b.slice/a-b-1.scope"]
        for how in ("python", "shell"):
            groups = [self.unit(u, **{"cgroup.freeze": "1\n"}) for u in units]
            if how == "python":
                self.assertEqual(cgroups.thaw_all(self.base), 4)
            else:
                subprocess.run(["sh", MOBILE + "/usr/bin/kite-life", "thaw-all"], check=True,
                               env={"PATH": os.environ["PATH"], "KITE_CGROUP": self.root + "/cg", "KITE_LIFE_UID": "1000"})
            self.assertFalse(any(g.asked_to_freeze() for g in groups), how)

    def test_wake_one(self):
        files, other = self.unit(FILES, **{"cgroup.freeze": "1\n"}), self.unit("app-kite-files-9.scope",
                                                                             **{"cgroup.freeze": "1\n"})
        subprocess.run(["sh", MOBILE + "/usr/bin/kite-life", "wake", "kite-files"], check=True,
                       env={"PATH": os.environ["PATH"], "KITE_CGROUP": self.root + "/cg", "KITE_LIFE_UID": "1000"})
        self.assertEqual((files.asked_to_freeze(), other.asked_to_freeze()), (False, True))
        brave = self.unit("app-org.chromium.Chromium-3797.scope", **{"cgroup.freeze": "1\n"})
        subprocess.run(["sh", MOBILE + "/usr/bin/kite-life", "wake", "brave-browser"], check=True,
                       env={"PATH": os.environ["PATH"], "KITE_CGROUP": self.root + "/cg", "KITE_LIFE_UID": "1000"})
        self.assertEqual((brave.asked_to_freeze(), other.asked_to_freeze()), (False, True))

    def test_watcher(self):
        os.makedirs(self.base)
        units, events = [], []
        w = cgroups.Watcher(self.base, lambda: units.append(1), events.append)
        self.addCleanup(w.close)
        g = self.unit(FILES)
        w.ready()
        self.assertEqual((units, events), ([1], []))
        w.follow(FILES)
        put(g.paths[0] + "/cgroup.events", "populated 0\nfrozen 0\n")
        w.ready()
        self.assertEqual(events, [FILES])
        w.ready()
        self.assertEqual(events, [FILES])
        lost, there = os.pipe()                         # the kernel's queue was full
        self.addCleanup(os.close, there)
        os.write(there, struct.pack("iIII", -1, 0x4000, 0, 0))
        real, w.fd = w.fd, lost
        w.ready()
        os.close(lost)
        w.fd = real
        self.assertEqual((units, events), ([1, 1], [FILES, FILES]))

    def test_who_waits_for_a_lock(self):
        put(self.root + "/proc/locks", "1: POSIX  ADVISORY  WRITE 812 fe:01:393 0 EOF\n"
                                       "1: -> POSIX  ADVISORY  WRITE 990 fe:01:393 0 EOF\n"
                                       "2: FLOCK  ADVISORY  WRITE 813 fe:01:400 0 EOF\n"
                                       "3: OFDLCK ADVISORY  READ -1 fe:01:401 0 EOF\n")
        self.assertEqual(activity.lock_holders({812: 0, 813: 0}), {812})
        self.assertEqual(activity.lock_holders({812: 0, 990: 0}), set())


class Activity(unittest.TestCase):
    def test_streams(self):
        def node(n, **props):
            state = props.pop("state", "running")
            return {"id": n, "type": "PipeWire:Interface:Node", "info": {"state": state, "props": props}}
        dump = json.dumps([
            {"id": 30, "type": "PipeWire:Interface:Client", "info": {"props": {"client.api": "pipewire-pulse",
                                                                             "pipewire.sec.pid": 9}}},
            {"id": 31, "type": "PipeWire:Interface:Client", "info": {"props": {"pipewire.sec.pid": 77}}},
            {"id": 1, "type": "PipeWire:Interface:Core", "info": None},
            node(40, **{"media.class": "Stream/Output/Audio", "application.process.id": "55", "client.id": 30,
                        "application.name": "Brave"}),
            node(41, **{"media.class": "Stream/Output/Audio", "state": "idle", "application.process.id": 56}),
            node(42, **{"media.class": "Stream/Input/Audio", "client.id": 31, "node.name": "rec"}),
            node(43, **{"media.class": "Stream/Output/Audio", "client.id": 30}),
            node(44, **{"media.class": "Stream/Output/Audio", "node.name": "kite.speaker.output"}),
            node(45, **{"media.class": "Audio/Sink"})])
        self.assertEqual(activity.streams(dump), [("sound", 55, "", "Brave"), ("record", 77, "", "rec"),
                                                  ("sound", None, "", "")])
        self.assertIsNone(activity.streams("[{"))

    def test_tcp_counts(self):
        server = socket.create_server(("127.0.0.1", 0))
        a = socket.create_connection(server.getsockname())
        b, _ = server.accept()
        self.addCleanup(lambda: [s.close() for s in (server, a, b)])
        before = activity.moved([os.getpid()])
        a.sendall(b"x" * 60000)
        got = 0
        while got < 60000:
            got += len(b.recv(65536))
        time.sleep(0.05)
        after = activity.moved([os.getpid()])
        self.assertGreaterEqual(after[1] - before[1], 100000)       # sent by one end, received by the other
        self.assertTrue(activity.transferring(before, after, 1))
        self.assertFalse(activity.transferring(before, after, 30))
        self.assertFalse(activity.transferring(None, after, 1))

    def test_a_terminal(self):
        pid, fd = os.forkpty()
        if pid == 0:
            os.execvp("sh", ["sh", "-c", "sleep 30; :"])
        self.addCleanup(lambda: (os.kill(pid, 9), os.waitpid(pid, 0), os.close(fd)))
        end = time.time() + 5
        found = {}
        while time.time() < end and not found:
            kids = cgroups.read("/proc/%d/task/%d/children" % (pid, pid)).split()
            found, _servers = activity.look([pid] + [int(k) for k in kids])
        self.assertEqual(list(found), ["command"])
        self.assertEqual(activity.look([pid])[0], {})               # a shell that waits is not at work

    def test_somebody_elses_process(self):
        self.assertEqual(activity.look([1], uid=4711)[0], {"system": [1]})
        self.assertEqual(activity.look([os.getpid()])[0].get("system"), None)


class Phone(unittest.TestCase):
    def setUp(self):
        self.root = device.SYS = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.addCleanup(setattr, device, "SYS", "/sys")

    def test_why_it_woke(self):
        for name, why in (("rtc0", "alarm clock"), ("s2mpu08-rtc alarm", "alarm clock"), ("gpio-keys", "power key"),
                          ("exynos7885-cp", "modem"), ("sipc", "modem"), ("s2mu004-charger", "charger"),
                          ("scsc_wlan", "network"), ("mystery", "unknown"), ("ACPI:PNP0C0C:00", "power key")):
            self.assertEqual(device.classify([name]), why, name)
        put(self.root + "/class/wakeup/wakeup3/name", "sipc\n")
        put(self.root + "/class/wakeup/wakeup3/event_count", "4\n")
        before = device.sources()
        self.assertEqual(before, {"sipc": 4})
        self.assertEqual(device.wake_reason({"sipc": 3}, before)[0], "modem")
        put(self.root + "/power/pm_wakeup_irq", "8\n")
        put(self.root + "/kernel/irq/8/actions", "rtc0\n")
        self.assertEqual(device.wake_reason({"sipc": 3}, before)[0], "alarm clock")

    def test_the_alarm(self):
        self.assertFalse(device.set_alarm(100))
        self.assertTrue(device.set_alarm(None))
        put(self.root + "/class/rtc/rtc0/wakealarm", "")
        self.assertTrue(device.set_alarm(1060, now=1000))
        self.assertEqual(device.read("/class/rtc/rtc0/wakealarm"), "+60")
        self.assertTrue(device.set_alarm(990, now=1000))
        self.assertEqual(device.read("/class/rtc/rtc0/wakealarm"), "+2")

    def test_two_people_and_one_clock_chip(self):
        """Whoever sets it last must not take it from the other."""
        chip = self.root + "/class/rtc/rtc0/wakealarm"
        wakes = os.path.join(self.root, "wakes")
        put(chip, "")
        os.mkdir(wakes)
        old, device.WAKES = device.WAKES, wakes
        self.addCleanup(setattr, device, "WAKES", old)
        other = os.path.join(wakes, "4711")
        put(other, "%d 1030\n" % os.getpid())
        self.assertTrue(device.set_alarm(1060, now=1000))
        self.assertEqual(device.read("/class/rtc/rtc0/wakealarm"), "+30")
        with open(os.path.join(wakes, str(os.getuid()))) as f:
            self.assertEqual(f.read().split(), [str(os.getpid()), "1060"])      # for the other one, who may come after us
        self.assertTrue(device.set_alarm(1010, now=1000))
        self.assertEqual(device.read("/class/rtc/rtc0/wakealarm"), "+10")
        self.assertTrue(device.set_alarm(None, now=1000))                       # ours is over, theirs is not
        self.assertEqual(device.read("/class/rtc/rtc0/wakealarm"), "+30")
        self.assertFalse(os.path.exists(os.path.join(wakes, str(os.getuid()))))
        for gone in ("999999999 1030", "half", "", "%d 990" % os.getpid()):     # the last one is over: it would wake us at once, each time
            put(other, gone)
            self.assertTrue(device.set_alarm(1060, now=1000))
            self.assertEqual(device.read("/class/rtc/rtc0/wakealarm"), "+60")
        self.assertTrue(device.set_alarm(None, now=1000))
        self.assertEqual(device.read("/class/rtc/rtc0/wakealarm"), "0")

    def test_battery(self):
        self.assertEqual(device.battery(), (None, None, False))
        base = self.root + "/class/power_supply/battery/"
        for name, text in (("type", "Battery"), ("status", "Discharging"), ("capacity", "49"),
                           ("charge_now", "1500000"), ("charge_full", "3000000"), ("voltage_min_design", "3850000")):
            put(base + name, text)
        percent, joules, charging = device.battery()
        self.assertEqual((percent, charging), (50.0, False))
        self.assertAlmostEqual(joules, 3.0 * 3.85 * 3600)

    def test_touch(self):
        base = self.root + "/class/input/"
        for n, direct in ((0, "0"), (1, "2")):
            put(base + "input%d/properties" % n, direct)
            put(base + "input%d/inhibited" % n, "0")
        device.set_touch(False)
        self.assertEqual([device.read("/class/input/input%d/inhibited" % n) for n in (0, 1)], ["0", "1"])
        device.set_touch(True)
        self.assertEqual(device.read("/class/input/input1/inhibited"), "0")


class Where(unittest.TestCase):
    def test_only_on_a_phone(self):
        import kitelife
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        for text, yes in (("handset\n", True), ("# x\nCHASSIS=\"handset\"\n", True), ("CHASSIS=laptop\nICON_NAME=x\n", False),
                          ("ICON_NAME=x\n", False), ("", False)):
            put(root + "/a", text)
            self.assertEqual(kitelife.active((root + "/none", root + "/a")), yes, text)
        for value, code in (("1", 0), ("0", 1)):
            self.assertEqual(subprocess.run(["sh", MOBILE + "/usr/bin/kite-life", "active"], env={
                "PATH": os.environ["PATH"], "KITE_LIFE": value}).returncode, code)


class Launchers(unittest.TestCase):
    def test_names(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        put(root + "/kite-files.desktop", "[Desktop Entry]\nStartupWMClass=org.kiteos.Files\n")
        put(root + "/Telegram.desktop", "[Desktop Entry]\nName=x\n[Desktop Action a]\nStartupWMClass=no\n")
        n = names.Names(lambda: [root])
        self.assertEqual([n.find(x) for x in ("org.kiteos.Files", "KITE-FILES", "org.telegram", "telegram", "no", "")],
                         ["kite-files", "kite-files", "Telegram", "Telegram", "no", ""])
        put(root + "/new.desktop", "[Desktop Entry]\nStartupWMClass=no\n")
        os.utime(root, (1, 1))
        self.assertEqual(n.find("no"), "new")


@unittest.skipUnless(shutil.which("dbus-daemon"), "needs dbus-daemon")
class Bus(unittest.TestCase):
    """The monitor on a real bus: it hears calls to the ones it was given, and
    nothing else."""

    def setUp(self):
        self.daemon = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"],
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.address = self.daemon.stdout.readline().strip()
        self.addCleanup(lambda: (self.daemon.terminate(), self.daemon.wait(), self.daemon.stdout.close()))
        from gi.repository import Gio
        self.Gio = Gio
        self.app, self.other, self.caller = (self.connect() for _ in range(3))

    def connect(self):
        flags = self.Gio.DBusConnectionFlags
        return self.Gio.DBusConnection.new_for_address_sync(
            self.address, flags.AUTHENTICATION_CLIENT | flags.MESSAGE_BUS_CONNECTION, None, None)

    def call(self, name, member="Ping"):
        self.caller.call(name, "/", "org.freedesktop.DBus.Peer", member, None, None, 0, 1000, None, None)
        self.caller.flush_sync(None)

    def heard(self, monitor):
        time.sleep(0.2)
        return [n for n, _s in monitor.called()]

    def test_calls(self):
        from gi.repository import GLib
        m = buswatch.Monitor([self.app.get_unique_name()], self.address)
        self.addCleanup(m.close)
        self.assertEqual(self.heard(m), [])
        self.call(self.other.get_unique_name())
        self.caller.emit_signal(None, "/", "a.b", "Broadcast", None)
        self.assertEqual(self.heard(m), [])
        self.call(self.app.get_unique_name())
        self.assertEqual(self.heard(m), [self.app.get_unique_name()])
        self.caller.emit_signal(self.app.get_unique_name(), "/", "a.b", "ForYou", GLib.Variant("(s)", ("x" * 9000,)))
        self.assertEqual(self.heard(m), [self.app.get_unique_name()])

    def test_by_its_known_name(self):
        from gi.repository import GLib
        self.app.call_sync("org.freedesktop.DBus", "/", "org.freedesktop.DBus", "RequestName",
                           GLib.Variant("(su)", ("org.x.Player", 0)), None, 0, 1000, None)
        m = buswatch.Monitor([self.app.get_unique_name()], self.address)
        self.addCleanup(m.close)
        self.call("org.x.Player")
        self.assertEqual(self.heard(m), ["org.x.Player"])

    def test_many_names_and_a_bus_that_ends(self):
        m = buswatch.Monitor([":1.%d" % n for n in range(200)], self.address)
        self.addCleanup(m.close)
        self.assertEqual(self.heard(m), [])
        self.app.set_exit_on_close(False), self.other.set_exit_on_close(False), self.caller.set_exit_on_close(False)
        self.daemon.terminate()
        self.daemon.wait()
        time.sleep(0.1)
        self.assertRaises(OSError, m.called)

    def test_rubbish(self):
        self.assertRaises(ValueError, buswatch.split, b"x" * 16)
        self.assertRaises(ValueError, buswatch.split, b"l\1\0\1\xff\xff\xff\x7f" + b"\0" * 8)
        self.assertEqual(buswatch.split(b"l\1\0\1"), (None, b"l\1\0\1"))
        self.assertRaises(OSError, buswatch.Monitor, [":1.1"], "unix:path=/nowhere")


if __name__ == "__main__":
    unittest.main()
