"""Settings > About: which KiteOS this is and what the computer is."""
import shutil
import subprocess

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import sysinfo, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402


def gather():
    """Everything the page shows; slow parts (dpkg) included, so call it off
    the main loop."""
    release = sysinfo.os_release()
    total, free = sysinfo.disk("/")
    packages = sysinfo.kite_packages()
    return {"name": kite_name(packages), "version": kite_version(packages), "base": sysinfo.os_name(release),
            "packages": packages, "model": sysinfo.model(), "processor": sysinfo.processor(),
            "memory": sysinfo.memory_label(sysinfo.memory_bytes()), "disk": (total, free),
            "encrypted": sysinfo.encrypted(),
            "kernel": sysinfo.kernel()}


RELEASE_FILE = "/var/lib/kite/release"


def kite_version(packages, release_file=RELEASE_FILE):
    """KiteOS's own version: the release installed, as kite-update (or the
    ISO) noted it ("v2.1.7" -> "2.1.7"; owner, 2026-12-08: a release that
    changes only some packages showed kite-shell's older version). Without
    that note, from its packages (A1-15): os-release names Debian, which
    KiteOS is built on, not KiteOS."""
    try:
        with open(release_file, encoding="utf-8") as f:
            tag = f.read().strip()
        if tag.startswith("v") and tag[1:].replace(".", "").isdigit():
            return tag[1:]
    except OSError:
        pass
    found = dict(packages)
    for name in ("kite-shell", "kite-system", "kite-desktop"):
        if found.get(name):
            return found[name].split("-")[0].split("+")[0].split("~")[0]
    return ""


def kite_name(packages):
    version = kite_version(packages)
    short = ".".join(version.split(".")[:2]) if version else ""
    return ("KiteOS " + short) if short else "KiteOS"


class Page(BasePage):
    id = "about"
    title = "About"
    icon = "help-about-symbolic"
    keywords = ("version", "kiteos", "update", "upgrade", "model", "processor", "cpu", "memory", "ram",
                "disk", "storage", "kernel", "linux", "system", "information")
    rows = (("updates", "Check for updates", "upgrade new version"),
            ("version", "KiteOS version"),
            ("base", "Built on", "debian"),
            ("model", "Computer"),
            ("processor", "Processor", "cpu"),
            ("memory", "Memory", "ram"),
            ("disk", "Disk", "storage space free"),
            ("encryption", "Disk encryption", "encrypt encrypted luks security privacy password disk"),
            ("kernel", "Linux kernel"))

    def build(self):
        self.values = {}
        head = Gtk.Box(spacing=16)          # the button goes under the words in a narrow window
        logo = kiteui.icon_image("distributor-logo-kite", 56)
        if not Gtk.IconTheme.get_default().has_icon("distributor-logo-kite"):
            logo = kiteui.icon_image("computer-symbolic", 40)
        head.pack_start(logo, False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_valign(Gtk.Align.CENTER)
        self.name = kiteui.label("KiteOS", "kite-big-value", wrap=True)
        self.model_line = kiteui.label("", "kite-muted", wrap=True)
        text.pack_start(self.name, False, False, 0)
        text.pack_start(self.model_line, False, False, 0)
        self.update_button = kiteui.pill_button("Check for updates", suggested=True)
        self.update_button.connect("clicked", self.on_update)
        head.pack_start(kiteui.Reflow(text, self.update_button), True, True, 0)
        top = self.anchor("updates", kiteui.card_box(head, padding=16))

        system = kiteui.Card()
        for key in ("version", "base", "kernel"):
            self.values[key] = widgets.value_label("…")
            system.add_row(self.row(key, control=self.values[key]))
        self.packages = kiteui.Row("KiteOS packages", "")
        system.add_row(self.packages)

        computer = kiteui.Card()
        for key in ("model", "processor", "memory", "disk"):
            self.values[key] = widgets.value_label("…")
            computer.add_row(self.row(key, control=self.values[key]))
        self.values["encryption"] = widgets.value_label("…")
        self.encryption_row = computer.add_row(self.row(
            "encryption", "Asks for a password before KiteOS starts. It is chosen when KiteOS is installed.",
            self.values["encryption"]))
        self.status = widgets.note("")
        self.status.set_no_show_all(True)
        return widgets.column(top, self.status, widgets.section("KiteOS", system),
                              widgets.section("This computer", computer))

    def shown(self):
        self.later(gather, self.fill)

    def fill(self, info):
        self.name.set_text(info["name"])
        self.model_line.set_text(info["model"] or "This computer")
        self.values["version"].set_text(info["version"] or "Not known")
        self.values["base"].set_text(info["base"] or "Not known")
        self.values["kernel"].set_text(info["kernel"])
        self.values["model"].set_text(info["model"] or "Not known")
        self.values["processor"].set_text(info["processor"] or "Not known")
        self.values["memory"].set_text(info["memory"] or "Not known")
        total, free = info["disk"]
        self.values["disk"].set_text("%s, %s free" % (kiteui.format_size(total), kiteui.format_size(free))
                                     if total else "Not known")
        self.values["encryption"].set_text("On" if info["encrypted"] else "Off")
        widgets.show(self.encryption_row, info["encrypted"] is not None)
        if info["packages"]:
            # one package a line: a name is never broken at its hyphen
            self.packages.set_subtitle("\n".join("%s %s" % p for p in info["packages"]))
        else:
            self.packages.set_subtitle("No KiteOS packages are installed here.")

    def on_update(self, _button):
        """App Centre's Updates page, where KiteOS updates are shown as a card
        (A4-11); a terminal only when App Centre is not installed."""
        if shutil.which("kite-app-centre"):
            try:
                subprocess.Popen(["kite-app-centre", "--page", "updates"], stdin=subprocess.DEVNULL,
                                 start_new_session=True)
                self.say("")
                return
            except OSError:
                pass
        argv = sysinfo.terminal_command(
            "sudo kite-update; echo; printf 'Press Enter to close this window. '; read _")
        if argv is None:
            self.say("No terminal app was found. Run “sudo kite-update” in a terminal.")
            return
        try:
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, start_new_session=True)
            self.say("")
        except OSError as e:
            self.say("The terminal could not be started: %s" % e)

    def say(self, text):
        self.status.set_text(text)
        self.status.set_visible(bool(text))
