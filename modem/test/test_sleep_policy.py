"""NetworkManager does not hear that the phone sleeps, everybody else does: a real dbus-daemon with the policy
of the phone's packages, and three connections that play logind, NetworkManager and another service."""
import os
import subprocess

import pytest

gi = pytest.importorskip("gi")
from gi.repository import Gio, GLib  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
LOGIND, NM = "org.freedesktop.login1", "org.freedesktop.NetworkManager"
# as systemd's and NetworkManager's own files, which allow root everything of theirs; read after ours
CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd"><busconfig><type>system</type><listen>unix:dir={dir}</listen>
 <policy context="default"><allow user="*"/><deny own="*"/><deny send_type="method_call"/><allow send_type="signal"/>
  <allow send_requested_reply="true" send_type="method_return"/><allow send_requested_reply="true" send_type="error"/>
  <allow receive_type="method_call"/><allow receive_type="method_return"/><allow receive_type="error"/><allow receive_type="signal"/>
  <allow send_destination="org.freedesktop.DBus"/></policy>
 {ours}
 <policy user="{user}"><allow own="*"/><allow send_destination="org.freedesktop.login1"/><allow receive_sender="org.freedesktop.login1"/>
  <allow send_destination="org.freedesktop.NetworkManager"/></policy></busconfig>"""
XML = """<node><interface name="org.freedesktop.login1.Manager"><method name="Inhibit"><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="out"/></method><method name="CanSuspend"><arg type="s" direction="out"/></method></interface></node>"""


class Phone:
    def __init__(self, folder, ours):
        config = folder / "bus.conf"
        config.write_text(CONFIG.format(dir=folder, user=os.getuid(), ours='<include>%s</include>' % ours if ours else ""))
        out = subprocess.run(["dbus-daemon", "--config-file=%s" % config, "--fork", "--print-address=1", "--print-pid=1"],
                             stdout=subprocess.PIPE, text=True, check=True).stdout.split()
        self.address, self.pid, self.heard = out[0], int(out[1]), []
        self.logind, self.nm, self.other = self.join(LOGIND), self.join(NM), self.join("org.example.Other")
        node = Gio.DBusNodeInfo.new_for_xml(XML)
        self.logind.register_object("/org/freedesktop/login1", node.interfaces[0], lambda *a: a[6].return_value(GLib.Variant("(s)", ("yes",))), None, None)
        for bus, name in ((self.nm, "nm"), (self.other, "other")):
            bus.signal_subscribe(LOGIND, LOGIND + ".Manager", None, None, None, Gio.DBusSignalFlags.NONE,
                                 lambda *a, name=name: self.heard.append((name, a[4])))

    def join(self, name):
        bus = Gio.DBusConnection.new_for_address_sync(self.address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
                                                      Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
        assert bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                             GLib.Variant("(su)", (name, 4)), None, 0, 2000, None).unpack() == (1,)
        return bus

    def say(self, word, value):
        self.logind.emit_signal(None, "/org/freedesktop/login1", LOGIND + ".Manager", word, GLib.Variant("(b)", (value,)))

    def ask(self, bus, method, args=None):
        """-> what logind answers, or the error's name"""
        got = []

        def done(source, result):
            try:
                got.append(source.call_finish(result).unpack()[0])
            except GLib.Error as e:
                got.append(Gio.dbus_error_get_remote_error(e))
        bus.call(LOGIND, "/org/freedesktop/login1", LOGIND + ".Manager", method, args, None, 0, 3000, None, done)
        self.spin(lambda: got)
        return got[0]

    @staticmethod
    def spin(ready, seconds=4):
        context, late = GLib.MainContext.default(), []
        GLib.timeout_add(int(seconds * 1000), lambda: late.append(1) and False)
        while not ready() and not late:
            context.iteration(True)

    def close(self):
        os.kill(self.pid, 15)


@pytest.fixture(params=[True, False], ids=["with the policy", "without"])
def phone(request, tmp_path):
    p = Phone(tmp_path, os.path.join(HERE, "..", "files", "dbus-sleep.conf") if request.param else None)
    p.quiet = request.param
    yield p
    p.close()


def test_who_hears_that_the_phone_sleeps(phone):
    phone.say("PrepareForSleep", True)
    phone.say("PrepareForSleep", False)
    phone.say("PrepareForShutdown", True)
    phone.spin(lambda: ("nm", "PrepareForShutdown") in phone.heard and ("other", "PrepareForShutdown") in phone.heard)
    heard = [w for who, w in phone.heard if who == "nm"]
    assert heard == (["PrepareForShutdown"] if phone.quiet else ["PrepareForSleep"] * 2 + ["PrepareForShutdown"])
    assert [w for who, w in phone.heard if who == "other"] == ["PrepareForSleep"] * 2 + ["PrepareForShutdown"]


def test_who_may_hold_the_sleep(phone):
    lock = GLib.Variant("(ssss)", ("sleep", "NetworkManager", "NetworkManager needs to turn off networks", "delay"))
    assert phone.ask(phone.other, "Inhibit", lock) == "yes"
    assert phone.ask(phone.nm, "CanSuspend") == "yes"
    assert phone.ask(phone.nm, "Inhibit", lock) == ("org.freedesktop.DBus.Error.AccessDenied" if phone.quiet else "yes")
