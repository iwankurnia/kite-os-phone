"""Two private buses, the stand-in on both and the real service between them, in a
home of its own. For the tests here and for the pictures (scene.py)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

from gi.repository import Gio, GLib

HERE = os.path.dirname(os.path.abspath(__file__))
MOBILE = os.environ.get("KITE_MOBILE_DIR") or os.path.normpath(os.path.join(HERE, "..", "..", "packages", "kite-mobile", "usr", "lib",
                                                                            "kite", "mobile"))
if not os.path.isdir(MOBILE):                   # installed: the machine of tests/life
    MOBILE = "/usr/lib/kite/mobile"
SERVICE = os.path.join(MOBILE, "kite-callsd")
CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd"><busconfig><listen>unix:dir=%s</listen>
 <policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>"""


class Rig:
    def __init__(self, session=None, env=None, service=True):
        self.dir = tempfile.mkdtemp(prefix="calls-")
        self.children, self.pids = [], []
        self.env = dict(os.environ, **(env or {}))
        if session is None:
            home = os.path.join(self.dir, "home")
            for name in ("run", "home", "config", "data", "state"):
                os.mkdir(os.path.join(self.dir, name), 0o700)
            self.env.update(HOME=home, XDG_RUNTIME_DIR=self.dir + "/run", XDG_CONFIG_HOME=self.dir + "/config",
                            XDG_DATA_HOME=self.dir + "/data", XDG_STATE_HOME=self.dir + "/state")
            for name in ("WAYFIRE_SOCKET", "_WAYFIRE_SOCKET", "WAYLAND_DISPLAY", "DISPLAY"):
                self.env.pop(name, None)
            session = self._bus()
        self.addresses = {"session": session, "system": self._bus()}
        self.env.update(DBUS_SESSION_BUS_ADDRESS=session, DBUS_SYSTEM_BUS_ADDRESS=self.addresses["system"],
                        KITE_EMERGENCY_TEST="000999", KITE_PHONE_SINK="fakesink sync=true", PYTHONUNBUFFERED="1",
                        KITE_MODEM_EVENTS=self.dir + "/modem-events", KITE_PACTL=self.env.get("KITE_PACTL", "/bin/false"),
                        KITE_CALL_SCREEN=self.env.get("KITE_CALL_SCREEN", "/bin/true"))
        self.buses = {k: Gio.DBusConnection.new_for_address_sync(a, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
                                                                 Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
                      for k, a in self.addresses.items()}
        self.log = open(os.path.join(self.dir, "log"), "w+", encoding="utf-8")
        for kind in ("system", "session"):
            self.start([sys.executable, os.path.join(HERE, "standin.py"), kind])
            self.wait(lambda k=kind: self.owned(k, "org.kiteos.StandIn"), "the stand-in")
        self.service = None
        if service:
            self.start_service()

    def _bus(self):
        config = os.path.join(self.dir, "bus.conf")
        with open(config, "w", encoding="utf-8") as f:
            f.write(CONFIG % self.dir)
        out = subprocess.run(["dbus-daemon", "--config-file=" + config, "--fork", "--print-address=1", "--print-pid=1"],
                             stdout=subprocess.PIPE, text=True, check=True).stdout.split()
        self.pids.append(int(out[1]))
        return out[0]

    def start(self, command, **env):
        child = subprocess.Popen(command, env=dict(self.env, **env), stdout=self.log, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, start_new_session=True)
        self.children.append(child)
        return child

    def start_service(self, **env):
        self.service = self.start([sys.executable, SERVICE], **env)
        self.wait(lambda: self.owned("session", "org.kiteos.Calls1"), "the service")
        return self.service

    @staticmethod
    def spin(seconds=0.02):
        """Let what came in on the buses be dealt with."""
        context = GLib.MainContext.default()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while context.iteration(False):
                pass
            time.sleep(0.004)

    def wait(self, ready, what, seconds=8):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                found = ready()
            except GLib.Error:
                found = None
            if found:
                return found
            self.spin()
        raise AssertionError("waited in vain for %s\n%s" % (what, self.log_text()[-3000:]))

    def owned(self, bus, name):
        return self.buses[bus].call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                                         GLib.Variant("(s)", (name,)), None, 0, 2000, None).unpack()[0]

    # -- the stand-in
    def _stand_in(self, bus, method, args):
        return json.loads(self.buses[bus].call_sync("org.kiteos.StandIn", "/org/kiteos/StandIn", "org.kiteos.StandIn", method, args,
                                                    None, 0, 5000, None).unpack()[0])

    def world(self, what, _bus="system", **more):
        kinds = {bool: "b", int: "i", str: "s", float: "d"}
        return self._stand_in(_bus, "Do", GLib.Variant("(sa{sv})", (what, {k: GLib.Variant(kinds[type(v)], v) for k, v in more.items()})))

    def desk(self, what, **more):
        """The desktop's side: press(id, action), reply(id, text)."""
        if "id" in more:
            more["id"] = int(more["id"])
        return self._stand_in("session", "Do", GLib.Variant("(sa{sv})", (what, {
            k: GLib.Variant("u" if isinstance(v, int) else "s", v) for k, v in more.items()})))

    def seen(self, what, bus="system"):
        return [e for e in self._stand_in(bus, "Seen", None) if e["what"] == what]

    def notes(self):
        """The notifications that are up now, by their number."""
        out = {}
        for e in self._stand_in("session", "Seen", None):
            if e["what"] == "notify":
                out[e["id"]] = e
            elif e["what"] == "close":
                out.pop(e["id"], None)
        return list(out.values())

    # -- the service
    def calls(self, method, signature=None, *args, name="org.kiteos.Calls1", path="/org/kiteos/Calls1", timeout=8000):
        answer = self.buses["session"].call_sync(name, path, name, method, GLib.Variant(signature, args) if signature else None, None, 0,
                                                 timeout, None)
        return answer.unpack() if answer is not None else None

    def get(self, name):
        return self.buses["session"].call_sync("org.kiteos.Calls1", "/org/kiteos/Calls1", "org.freedesktop.DBus.Properties", "Get",
                                               GLib.Variant("(ss)", ("org.kiteos.Calls1", name)), None, 0, 5000, None).unpack()[0]

    def talk(self, **like):
        return next((t for t in self.get("Calls") if all(t.get(k) == v for k, v in like.items())), None)

    def log_text(self):
        self.log.flush()
        with open(self.log.name, encoding="utf-8", errors="replace") as f:
            return f.read()

    def close(self, wait=True):
        for child in reversed(self.children):
            if child.poll() is None:
                child.kill()
            child.wait()
        for pid in self.pids:
            try:
                os.kill(pid, 9)
            except ProcessLookupError:
                pass
        self.log.close()
        shutil.rmtree(self.dir, ignore_errors=True)
