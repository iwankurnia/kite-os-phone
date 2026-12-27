"""Settings > Firmware: updates from the computer's maker for its BIOS, SSD,
docks and the like (fwupd), as the X11 desktop's Firmware Updates window
(kite-firmware-settings) offered them; the logic is in ../firmware.py.

The devices are read once when the page is shown. The makers' service is
asked only when "Check for updates" is pressed: no background check, so the
network is not woken on battery. In the side bar where fwupd is installed.
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import firmware, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402


class Page(BasePage):
    id = "firmware"
    title = "Firmware"
    icon = "media-flash-symbolic"          # a flash chip, not the update arrow again (A4-18)
    keywords = ("firmware", "bios", "uefi", "update", "fwupd", "lvfs", "dock", "ssd", "maker")
    rows = (("check", "Check for updates", "lvfs maker bios update"),
            ("devices", "Devices", "bios ssd dock"))

    def available(self):
        return firmware.installed()

    def build(self):
        self.busy = False
        self.head = kiteui.label("", "kite-mode-title", wrap=True)
        self.line = kiteui.label("", "kite-muted", wrap=True)
        self.spinner = widgets.spinner()
        self.check_button = kiteui.pill_button("Check for updates")
        self.check_button.connect("clicked", lambda _b: self.on_check())
        self.install_button = kiteui.pill_button("Install updates", suggested=True)
        self.install_button.connect("clicked", lambda _b: self.on_install())
        self.install_button.set_no_show_all(True)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text.pack_start(self.head, False, False, 0)
        text.pack_start(self.line, False, False, 0)
        # the buttons go under the words, and under each other, when narrow
        actions = kiteui.Wrap()
        for widget in (self.spinner, self.check_button, self.install_button):
            actions.pack_start(widget)
        actions.set_valign(Gtk.Align.CENTER)
        top = kiteui.Reflow(text, actions)
        self.summary = self.anchor("check", kiteui.card_box(top, padding=16))
        self.updates = kiteui.Card()
        self.update_section = widgets.section("Updates", self.updates)
        self.devices = kiteui.Card()
        self.device_section = widgets.section("Devices", self.devices)
        self.anchor("devices", self.devices)
        self.words = kiteui.label("", "kite-muted", "kite-small", "kite-mono", wrap=True, selectable=True)
        self.words_box = kiteui.card_box(self.words, padding=14)
        self.how = widgets.note("Updates come from the computer's maker. Checking uses the internet. Keep the "
                                "charger plugged in while installing; some updates finish at the next start.")
        for part in (self.update_section, self.words_box):
            widgets.show(part, False)
        return widgets.column(self.summary, self.update_section, self.device_section, self.words_box, self.how)

    def shown(self):
        if self.busy:
            return
        self.head.set_text("This computer's devices")
        self.line.set_text("Reading them…")
        self.spinner.start()
        self.later(firmware.read_devices, self.fill_devices)

    def show_words(self, text):
        self.words.set_text((text or "").strip()[-3000:])
        widgets.show(self.words_box, bool((text or "").strip()))

    def fill_devices(self, result):
        status, text, found = result
        self.spinner.stop()
        self.devices.clear()
        if status == 127:
            self.head.set_text("Not available")
            self.line.set_text(firmware.NOT_INSTALLED)
            widgets.show(self.device_section, False)
            widgets.show(self.check_button, False)     # nothing to check with: no dead button
            return
        widgets.show(self.check_button, True)
        if found is None:
            self.head.set_text("The firmware service did not answer")
            self.line.set_text("fwupd is not running. Restart the computer and try again.")
            widgets.show(self.device_section, False)
            self.show_words(text)
            return
        updatable = [d for d in found if d["updatable"]]
        self.head.set_text("This computer's devices")
        self.line.set_text("%d can get updates from their maker. Nothing is checked until you ask." % len(updatable)
                           if updatable else "None of them gets updates through this service.")
        for d in found:
            self.devices.add_row(kiteui.Row(d["name"], firmware.device_line(d),
                                            # a device icon, never a tick before any check (A4-38)
                                            icon="cpu-symbolic" if d["updatable"] else "drive-harddisk-symbolic"))
        self.devices.show_all()
        widgets.show(self.device_section, bool(found))

    # ----------------------------------------------------------------- changes --
    def set_busy(self, busy, words=""):
        self.busy = busy
        self.check_button.set_sensitive(not busy)
        self.install_button.set_sensitive(not busy)
        if busy:
            self.spinner.start()
            self.line.set_text(words)
        else:
            self.spinner.stop()

    def on_check(self):
        if self.busy:
            return
        self.set_busy(True, "Asking the makers' service…")
        kiteui.run_async(firmware.check, self.checked, self.broke)

    def broke(self, error):
        """The firmware tool could not be run at all: no spinner for ever."""
        self.set_busy(False)
        self.head.set_text("That did not work")
        self.line.set_text(str(error))

    def checked(self, result):
        title, found, text = result
        self.set_busy(False)
        self.head.set_text(title)
        self.line.set_text("Keep the charger plugged in while installing." if found else "")
        self.updates.clear()
        for u in found or []:
            self.updates.add_row(kiteui.Row(u["name"], "%s → %s%s" % (u["current"] or "?", u["new"],
                                                                      ". " + u["summary"] if u["summary"] else ""),
                                            icon="software-update-available-symbolic"))
        self.updates.show_all()
        widgets.show(self.update_section, bool(found))
        self.install_button.set_visible(bool(found))
        self.show_words(text)

    def on_install(self):
        if self.busy:
            return
        self.set_busy(True, "Installing. Do not switch the computer off…")
        kiteui.run_async(firmware.install, self.installed, self.broke)

    def installed(self, result):
        title, text = result
        self.set_busy(False)
        self.head.set_text(title)
        self.line.set_text("Some updates finish while the computer starts again." if title.startswith("Installed") else "")
        widgets.show(self.update_section, not title.startswith("Installed"))
        self.install_button.hide()
        self.show_words(text)
