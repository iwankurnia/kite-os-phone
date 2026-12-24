"""Settings > Developer: a way in over the USB cable. Only on a phone with the
package kite-device-phone-dev (developer.installed()); its units are what is
switched here, by systemd, with the PIN."""
import os

import kitemobile as km
from gi.repository import GLib

from .. import bus, desktop, developer, host

util = desktop.module("util")
MANAGER = "org.freedesktop.systemd1.Manager"
SSH = "ssh.socket"


def state():
    unit = developer.usb_unit()

    def active(name):
        return bool(name) and util.run(["systemctl", "is-active", "--quiet", name], 10)[0] == 0
    return {"unit": unit, "usb": active(unit), "ssh": active(SSH), "keys": os.path.exists("/etc/kite/dev-keys")}


class Page(host.PhonePage):
    rows = (("usb", "Network over the USB cable", "usb ethernet gadget computer"),
            ("ssh", "ssh over the cable", "remote shell login key"),
            ("terminal", "Terminal", "shell command"))

    def build(self):
        self.quiet = False
        self.unit = None
        self.systemd = bus.Service("org.freedesktop.systemd1")
        self.usb = self.keep("usb", km.SwitchRow("Network over the USB cable", "A computer on the cable reaches this phone at "
                                                 "172.16.42.1", icon="usb-symbolic",
                                                 on_change=lambda on: self.turn(self.unit, on)))
        self.ssh = self.keep("ssh", km.SwitchRow("ssh over the cable", "", icon="utilities-terminal-symbolic",
                                                 on_change=lambda on: self.turn(SSH, on)))
        terminal = self.keep("terminal", km.Row("Terminal", icon="utilities-terminal-symbolic", on_activate=self.on_terminal))
        return host.body(km.Card(self.usb, self.ssh), km.Card(terminal),
                         host.note("For trying things out. Only a key lets somebody in, never the PIN, and only over the cable. "
                                   "Add one in Terminal: sudo kite-dev-key file KEY.pub"))

    def shown(self):
        self.later(state, self.fill)

    def fill(self, found):
        self.unit = found["unit"]
        self.quiet = True
        self.usb.switch.set_active(found["usb"])
        self.ssh.switch.set_active(found["ssh"])
        self.quiet = False
        self.ssh.set_subtitle("ssh root@172.16.42.1, with a key" if found["keys"] else "No key is stored yet: nobody gets in")

    def turn(self, unit, on):
        if self.quiet or not unit:
            return

        def done(_answer, error):
            if error is not None:
                self.snack("Not changed: %s" % bus.reason(error))
            GLib.timeout_add(600, lambda: self.on_screen and self.shown() and False)
        self.systemd.call("StartUnit" if on else "StopUnit", GLib.Variant("(ss)", (unit, "replace")), done,
                          interface=MANAGER, ask=True)

    def on_terminal(self):
        try:
            GLib.spawn_async(["kite-terminal"], flags=GLib.SpawnFlags.SEARCH_PATH)
        except GLib.Error as e:
            self.snack("Terminal did not start: %s" % e.message)
