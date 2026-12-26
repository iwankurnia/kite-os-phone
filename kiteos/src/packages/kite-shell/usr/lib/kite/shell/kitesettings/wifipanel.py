"""Settings > Network > Wi-Fi channels: the card (wifichannels.py has the
logic; the opt-in extra kite-wifi-channels does the work).

    panel = WifiPanel(page)       # page: the Network page (for rows and later())
    panel.widget                  # the section to pack
    panel.refresh()               # read the status again (when the page is shown)

Only on computers with kite-wifi-channels and an Intel card that uses
iwlmvm; elsewhere the section stays hidden. The status is read when the
page is shown, nothing runs while it is hidden. Change… calls `pkexec
kite-wifi-channels set XX|off`, which loads the driver again: Wi-Fi drops
for a few seconds (the Network page sees that through NetworkManager).
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import util, widgets, wifichannels  # noqa: E402

ROWS = (("wifi-channels", "Channel rules",
         "wi-fi channels 5 ghz 5ghz country region intel regulatory lar dkms driver"),)

STATE_ICONS = {"pending": "view-refresh-symbolic", "blocked": "dialog-warning-symbolic",
               "unbuilt": "dialog-warning-symbolic"}


class WifiPanel:
    def __init__(self, page):
        self.page = page
        self.busy = False
        self.data = None
        self.names = None

        self.change_button = kiteui.pill_button("Change…", compact=True)
        self.change_button.connect("clicked", self.on_change)
        self.rules_row = page.row("wifi-channels", "", control=self.change_button, icon="mark-location-symbolic")

        self.spinner = Gtk.Spinner()
        self.apply_button = kiteui.pill_button("Restart Wi-Fi", compact=True, suggested=True)
        self.apply_button.connect("clicked", lambda _b: self.change(["apply"], "Restarting Wi-Fi…"))
        self.state_controls = widgets.buttons(self.spinner, self.apply_button)
        self.state_icon = kiteui.icon_image("dialog-information-symbolic", 20)
        self.state_row = kiteui.Row("", None, icon=self.state_icon, control=self.state_controls)

        self.driver_value = widgets.value_label("")
        self.driver_row = kiteui.Row("Intel Wi-Fi driver", None, icon="cpu-symbolic", control=self.driver_value)

        self.card = kiteui.Card()
        self.card.add_row(self.state_row)
        self.card.add_row(self.rules_row)
        self.card.add_row(self.driver_row)
        self.note = widgets.note("Changing it drops Wi-Fi for a few seconds. Using another country's "
                                 "channels may not be allowed where you are.")
        self.secure = widgets.note("Secure Boot is on, so the kernel loads only drivers signed with a key it "
                                   "trusts. Enrol DKMS's key once: in a terminal run "
                                   "“sudo mokutil --import /var/lib/dkms/mok.pub” and choose a one-time "
                                   "password, restart, pick “Enroll MOK” on the blue screen and type it, "
                                   "then run “sudo dkms autoinstall”.")
        self.widget = widgets.section("Wi-Fi channels", self.card, self.secure, self.note)
        widgets.show(self.widget, False)

    # ---------------------------------------------------------------- reading --
    def refresh(self):
        if not wifichannels.installed():
            widgets.show(self.widget, False)
            return
        if self.busy:
            return

        def work():
            return wifichannels.status(), (self.names or wifichannels.countries())

        self.page.later(work, lambda result: self.fill(*result), extra=True)

    def fill(self, data, names, after=""):
        self.names = names
        self.data = data
        if data is None:
            widgets.show(self.widget)
            self.show_state("Wi-Fi channels cannot be read", "Update KiteOS and open Network again.",
                            "dialog-warning-symbolic")
            widgets.show(self.rules_row, False)
            widgets.show(self.driver_row, False)
            widgets.show(self.secure, False)
            widgets.show(self.note, False)
            return
        head, line, state = wifichannels.summary(data, names)
        if state == "nocard":
            widgets.show(self.widget, False)
            return
        widgets.show(self.widget)                 # (show_all: the hidden parts are hidden again below)

        # the state row only when something needs saying
        if self.busy:
            pass
        elif state in STATE_ICONS:
            self.show_state(head, after or line, STATE_ICONS[state], apply=state == "pending")
        elif after:
            self.show_state(after, None, "dialog-information-symbolic")
        else:
            widgets.show(self.state_row, False)

        setting = data["setting"]
        self.rules_row.title.set_text(wifichannels.country_name(setting, names) if setting
                                      else "The card's own choice")
        if data["driver"] == "kite" and data["param"] == setting and data["channels5"]:
            rules = wifichannels.country_name(data["rules"], names) if data["rules"] else ""
            if data["rules"] in wifichannels.WORLD:
                rules = "worldwide rules, listening before it sends"
            sub = "5 GHz channels %s" % wifichannels.channel_ranges(data["channels5"])
            self.rules_row.set_subtitle("%s (%s)" % (sub, rules) if rules else sub)
        elif not setting:
            self.rules_row.set_subtitle("Intel's rules for the country it works out from nearby Wi-Fi"
                                        + (": 5 GHz channels %s" % wifichannels.channel_ranges(data["channels5"])
                                           if data["channels5"] else ""))
        else:
            self.rules_row.set_subtitle("Intel's driver follows this country's table")
        self.change_button.set_sensitive(not self.busy)

        driver = {"kite": "KiteOS build", "stock": "The kernel's own"}.get(data["driver"], data["driver"])
        self.driver_value.set_text(driver)
        built = data["built"]
        if built.get(data["kernel"]) == "installed":
            self.driver_row.set_subtitle("Built for this kernel; built again by itself after every kernel update")
        elif built:
            self.driver_row.set_subtitle("Not built for this kernel (%s) yet" % data["kernel"])
        else:
            self.driver_row.set_subtitle("Not built yet")
        widgets.show(self.secure, state == "blocked")

    def show_state(self, title, subtitle, icon, apply=False, spinning=False):
        widgets.show(self.state_row)
        self.state_row.title.set_text(title)
        self.state_row.set_subtitle(subtitle)
        self.state_icon.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
        self.state_icon.set_pixel_size(20)
        self.apply_button.set_visible(apply)
        self.apply_button.set_sensitive(not self.busy)
        self.spinner.set_visible(spinning)
        if spinning:
            self.spinner.start()
        else:
            self.spinner.stop()

    # ---------------------------------------------------------------- changes --
    def on_change(self, _button):
        if self.busy or self.data is None:
            return
        current = self.data["setting"] or wifichannels.OFF
        picked = widgets.choose_from_list(self.page.window, "Wi-Fi channel rules",
                                          wifichannels.choices(self.names), current,
                                          placeholder="Search for a country")
        if not picked or picked == current:
            return
        name = "the card's own choice" if picked == wifichannels.OFF else \
            wifichannels.country_name(picked, self.names)
        self.change(["set", picked], "Switching to %s…" % name)

    def change(self, args, doing):
        """pkexec kite-wifi-channels ARGS, then read the status again."""
        if self.busy:
            return
        self.busy = True
        self.change_button.set_sensitive(False)
        self.show_state(doing, "Your password is asked for. Wi-Fi drops for a few seconds.",
                        "view-refresh-symbolic", spinning=True)

        def work():
            rc, log = util.run(["pkexec", wifichannels.tool()] + args, timeout=180)
            return rc, log, wifichannels.status()

        def done(result):
            self.busy = False
            rc, log, data = result
            if rc == 0:
                self.fill(data, self.names)
            elif rc in (126, 127):
                self.fill(data, self.names, "Nothing was changed.")
            else:
                tail = [ln for ln in log.strip().splitlines() if ln.strip()][-2:]
                self.fill(data, self.names, "That did not work. %s" % " ".join(tail))

        def failed(error):
            self.busy = False
            self.change_button.set_sensitive(True)
            self.show_state("That did not start", str(error), "dialog-warning-symbolic")

        kiteui.run_async(work, done, failed)
