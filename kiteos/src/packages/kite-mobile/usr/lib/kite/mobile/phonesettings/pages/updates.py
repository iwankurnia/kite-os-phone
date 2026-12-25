"""Settings > Updates: what is waiting, and what will never come by itself.

/var/lib/kite/updates.json is root's count (kite-updates-count, after every run of
apt); this page reads it and listens to it with one inotify watch. Installing is
App Centre's, KiteOS's own packages too (kite-update). The kernel is written from here
(kernel.py), after somebody has read how to come back from one that does not start."""
import json
import os
import time

import kitemobile as km
from gi.repository import Gio, GLib

from .. import host
from ..values import kite_version
from . import kernel

STATE = os.environ.get("KITE_UPDATES_STATE", "/var/lib/kite/updates.json")


def read():
    try:
        with open(STATE, encoding="utf-8") as f:
            found = json.load(f)
        found = found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        found = {}
    return found, kernel.state()


def ago(seconds):
    if not seconds:
        return "never"
    if seconds > time.time() + 300:
        return "when the phone had another date"
    days = int((time.time() - seconds) // 86400)
    if days < 1:
        return time.strftime("today at %H:%M", time.localtime(seconds)) \
            if time.localtime(seconds).tm_yday == time.localtime().tm_yday else "yesterday"
    return "yesterday" if days == 1 else "%d days ago" % days


def names(packages, most=3):
    known = [p.get("name", "") for p in packages if p.get("name")]
    words = ", ".join(known[:most])
    return words + (" and %d more" % (len(known) - most) if len(known) > most else "")


class Page(host.PhonePage):
    rows = (("waiting", "Updates waiting", "install upgrade new version apps"),
            ("security", "Security updates", "automatic debian unattended"),
            ("kiteos", "KiteOS version", "system image release"),
            ("kernel", "Kernel", "linux boot start new former back"))

    def build(self):
        self.monitor = None
        self.head = km.Row("", "", icon="system-software-update-symbolic", lines=3)
        self.debian = self.keep("waiting", km.Row("From Debian", "", icon="package-x-generic-symbolic", lines=3))
        self.flathub = km.Row("From Flathub", "", icon="view-app-grid-symbolic", lines=3)
        security = self.keep("security", km.Row(
            "Security updates", "Debian's install by themselves while the phone charges on Wi-Fi",
            icon="security-high-symbolic", lines=4))
        self.system = self.keep("kiteos", km.Row("KiteOS", "", icon="smartphone-symbolic", lines=6))
        self.kernel = self.keep("kernel", km.Row("Kernel", "", icon="application-x-firmware-symbolic", lines=6,
                                                 on_activate=lambda: self.push(self.part("kernel"))))
        self.foot = km.BigButton("Open App Centre", self.on_open)
        return host.body(km.Card(self.head), km.Section("Waiting"), km.Card(self.debian, self.flathub),
                         km.Section("By itself"), km.Card(security), km.Section("KiteOS"), km.Card(self.system, self.kernel))

    def part(self, name):
        return kernel.Page(self.window) if name == "kernel" else None

    def shown(self):
        self.later(read, self.fill)
        try:
            self.monitor = Gio.File.new_for_path(STATE).monitor_file(Gio.FileMonitorFlags.NONE, None)
            self.monitor.connect("changed", lambda *_: self.later(read, self.fill))
        except GLib.Error:
            self.monitor = None

    def hidden(self):
        if self.monitor is not None:
            self.monitor.cancel()
            self.monitor = None

    def fill(self, found):
        state, phone = found
        packages = [p for p in state.get("packages") or [] if isinstance(p, dict)]
        flatpak = state.get("flatpak") or {}
        apps = [p for p in flatpak.get("packages") or [] if not p.get("runtime")]
        newer = state.get("kiteos") or {}
        version = kite_version()
        # (the count is from the last look; what was installed since is known)
        own = newer.get("state") == "updates" and str(newer.get("tag") or "").lstrip("v") != version
        total = int(state.get("count") or 0) + len(apps) + own
        if phone["state"] in ("damaged", "writing"):
            self.head.title.set_text("Do not switch off the phone")
            self.head.set_subtitle("See Kernel, at the end of this page")
        elif phone["state"] == "ready" and not total:
            self.head.title.set_text("A new kernel is ready")
            self.head.set_subtitle("All else is up to date. See Kernel, at the end of this page")
        elif not state:
            self.head.title.set_text("Not looked yet")
            self.head.set_subtitle("KiteOS looks twice a day while the phone charges. App Centre looks at once")
        else:
            self.head.title.set_text("1 update is waiting" if total == 1 else "%d updates are waiting" % total if total else
                                     "Everything is up to date")
            self.head.set_subtitle("Last looked: %s" % ago(state.get("checked")))
        self.debian.set_subtitle(names(packages) or "Nothing")
        self.flathub.set_subtitle(names(apps) or ("Nothing" if flatpak.get("checked") else "Not asked yet"))
        mine = "This phone has %s. " % version if version else ""
        self.system.set_subtitle(mine + (
            "%s is ready to install" % (newer.get("tag") or "A newer one").lstrip("v") if own else
            "It is the newest." if newer.get("state") in ("current", "updates") else
            "A newer one is being made: look again in half an hour." if newer.get("state") == "building" else
            "There is no other release for phones yet." if "No KiteOS" in str(newer.get("message")) else
            "Whether there is a newer one could not be asked." if newer.get("state") == "error" else "Not asked yet."))
        self.kernel.set_subtitle(kernel.line(phone))
        host.show(self.kernel, phone["state"] != "none")
        self.foot.set_text("Install in App Centre" if total else "Look now in App Centre")

    def on_open(self):
        try:
            GLib.spawn_async(["kite-app-centre", "--page", "updates"], flags=GLib.SpawnFlags.SEARCH_PATH
                             | GLib.SpawnFlags.STDOUT_TO_DEV_NULL | GLib.SpawnFlags.STDERR_TO_DEV_NULL)
        except GLib.Error as e:
            self.snack("App Centre did not start: %s" % e.message)
