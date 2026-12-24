"""Settings > About: which phone, which KiteOS, and the numbers somebody asks for
(IMEI, serial number), hidden until they are tapped: they are the phone's identity."""
import glob
import os
import platform
import re

import kitemobile as km
import kiteui
from gi.repository import Gtk

from .. import bus, desktop, host, modem
from .network import copy_row

sysinfo = desktop.module("sysinfo")
util = desktop.module("util")
desk = desktop.module("pages.about")
ROOT = os.environ.get("KITE_ROOT", "")
CORES = {0xd03: "Cortex-A53", 0xd05: "Cortex-A55", 0xd08: "Cortex-A72", 0xd09: "Cortex-A73", 0xd0a: "Cortex-A75",
         0xd0b: "Cortex-A76", 0xd41: "Cortex-A78"}


def tree(name):
    """A word from the device tree, "" on a computer without one."""
    try:
        with open("%s/proc/device-tree/%s" % (ROOT, name), "rb") as f:
            return f.read().split(b"\0")[0].decode("utf-8", "replace").strip()
    except OSError:
        return ""


def model():
    return tree("model") or sysinfo.model() or "Phone"


def cores(text):
    """"2 x Cortex-A73, 6 x Cortex-A53" from /proc/cpuinfo of an ARM processor."""
    found = {}
    for part in re.findall(r"^CPU part\s*:\s*(0x[0-9a-fA-F]+)", text, re.M):
        number = int(part, 16)
        found[number] = found.get(number, 0) + 1
    return ", ".join("%d x %s" % (count, CORES.get(number, "ARM 0x%x" % number))
                     for number, count in sorted(found.items(), reverse=True))


def processor():
    chip = ""
    for path in glob.glob(ROOT + "/sys/devices/soc*/machine"):
        chip = util.read_text(path).strip() or chip
    return ", ".join(w for w in (chip, cores(util.read_text(ROOT + "/proc/cpuinfo"))) if w) or sysinfo.processor() \
        or platform.machine()


def gather():
    packages = sysinfo.kite_packages()
    total, free = sysinfo.disk("/")
    return {"model": model(), "processor": processor(), "memory": sysinfo.memory_label(sysinfo.memory_bytes()),
            "disk": "%s, %s free" % (kiteui.format_size(total), kiteui.format_size(free)) if total else "",
            "version": desk.kite_version(packages), "base": sysinfo.os_name(),
            "kernel": "%s\n%s" % (sysinfo.kernel(), platform.version()), "packages": packages, "serial": tree("serial-number")}


class Page(host.PhonePage):
    rows = (("version", "KiteOS version", "release build"), ("model", "Model", "phone name"),
            ("processor", "Processor", "cpu chip cores"), ("memory", "Memory", "ram"), ("disk", "Storage", "space"),
            ("kernel", "Kernel", "linux version"), ("imei", "IMEI", "modem number identity"),
            ("serial", "Serial number"), ("packages", "KiteOS packages", "versions"))
    LINES = (("version", "KiteOS"), ("base", "Built on"), ("kernel", "Kernel"))
    PHONE = (("model", "Model"), ("processor", "Processor"), ("memory", "Memory"), ("disk", "Storage"))
    imei = serial = None

    def build(self):
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        kiteui.add_class(head, "km-about-head")
        theme = Gtk.IconTheme.get_default()
        head.pack_start(kiteui.icon_image("distributor-logo-kite" if theme.has_icon("distributor-logo-kite") else
                                          "smartphone-symbolic", 72), False, False, 0)
        self.name = km.Label("KiteOS", "km-app-name", xalign=0.5)
        self.under = km.Label("", "km-row-second", lines=2, xalign=0.5)
        head.pack_start(self.name, False, False, 0)
        head.pack_start(self.under, False, False, 0)
        self.system, self.phone, self.numbers = km.Card(), km.Card(), km.Card()
        self.packages = host.body()
        self.fold = self.keep("packages", host.fold("KiteOS packages", "With their versions", self.packages))
        self.mm = bus.Service(modem.NAME, modem.ROOT)
        return host.body(head, self.system, km.Section("This phone"), self.phone, km.Section("Numbers"), self.numbers, self.fold,
                         host.note("A long press copies a line."))

    def shown(self):
        self.later(gather, self.fill)
        self.mm.objects(self.on_modem, modem.ROOT)

    def fill(self, info):
        version = info["version"]
        self.name.set_text("KiteOS %s" % version if version else "KiteOS")
        self.under.set_text(info["model"])
        for card, lines in ((self.system, self.LINES), (self.phone, self.PHONE)):
            card.clear()
            for key, title in lines:
                card.add_row(self.keep(key, copy_row(self, title, info[key] or "Not known")))
            card.show_all()
        for child in self.packages.get_children():
            child.destroy()
        for name, number in info["packages"]:
            self.packages.pack_start(host.note("%s %s" % (name, number)), False, False, 0)
        self.serial = info["serial"]
        self.show_numbers()

    def on_modem(self, objects):
        for interfaces in (objects or {}).values():
            if modem.MODEM in interfaces:
                self.imei = interfaces[modem.MODEM].get("EquipmentIdentifier")
        self.show_numbers()

    def show_numbers(self):
        if not self.on_screen:
            return
        self.numbers.clear()
        for key, title, value in (("imei", "IMEI", self.imei), ("serial", "Serial number", self.serial)):
            if value:
                row = km.Row(title, "Tap to show", chevron=False, on_activate=lambda: None)
                row.on_activate = lambda r=row, v=value: r.set_subtitle(v if r.subtitle.get_text() != v else "Tap to show")
            else:
                row = km.Row(title, "The modem does not say it" if key == "imei" else "Not known", chevron=False)
            self.numbers.add_row(self.keep(key, row))
        self.numbers.show_all()
