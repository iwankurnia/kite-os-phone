"""Settings > Drivers on a phone (Start's Drivers opens it too): each part of the
phone and whether it works.

The firmware of the built-in parts is Samsung's: KiteOS may not hand it out, so it is
copied once from the phone's own Android partitions (kite-phone-firmware.service). What
is plugged in later is another matter: its firmware is Debian's, and kite-drivers says
what is missing and installs it, as on a laptop."""
import kitemobile as km
import kiteui
from gi.repository import Gtk

from .. import desktop, host, parts

desk = desktop.module("pages.drivers")
SIGN = {"works": ("object-select-symbolic", "km-tick"), "missing": ("dialog-warning-symbolic", "km-warn"),
        "silent": ("dialog-warning-symbolic", "km-warn"), "none": None}


def part_row(name, state, text, icon, sign):
    """A part, how it is in words, and a sign at the end that says the same at a glance."""
    mark = None
    if sign:
        mark = kiteui.add_class(kiteui.icon_image(sign[0], km.MINOR), sign[1])
        mark.set_valign(Gtk.Align.CENTER)
    row = km.Row(name, ": ".join(w for w in (state, text[:1].lower() + text[1:] if state and text[1:2].islower() else text)
                                 if w), icon=icon, control=mark, lines=6)
    km.set_name(row, "%s, %s, %s" % (name, state, text))
    return row


class Page(host.PhonePage):
    rows = (("parts", "Parts of the phone", "modem wi-fi bluetooth sound camera sensors graphics firmware"),
            ("plugged", "Plugged in", "usb adapter dongle firmware install missing"))

    def build(self):
        self.working = False
        self.mark = kiteui.add_class(kiteui.icon_image("content-loading-symbolic", km.PICTURE), "km-mark")
        head = host.Head(self.mark, "Looking at the parts…", "")
        self.title_words, self.line = head.name, head.lines[0]
        self.list = self.keep("parts", km.Card())
        self.parts_words = km.Section("Parts of the phone")
        self.more = self.keep("plugged", km.Card())
        self.more_words = km.Section("Plugged in")
        self.how = host.note("New USB adapter? Go online and tap “Install what is missing”. Your PIN is asked for.")
        self.foot = km.BigButton("Install what is missing", self.on_install)
        self.foot.set_no_show_all(True)
        return host.body(head, self.parts_words, self.list, self.more_words, self.more, self.how)

    def actions(self):
        return (km.IconButton("view-refresh-symbolic", "Look again", self.look),)

    def shown(self):
        if not self.working:
            self.look()

    def look(self):
        self.later(lambda: (parts.read(), desk.survey()), self.fill)

    def fill(self, found, after=""):
        mine, data = found
        self.list.clear()
        for part in mine:
            state = part["state"]
            words = parts.WORDS[state] if state in ("missing", "silent") else ""
            self.list.add_row(part_row(part["name"], words, part["words"], part["icon"], SIGN[state]))
        for widget in (self.list, self.parts_words):
            host.show(widget, bool(mine))
        extra = data["rows"] if data else []
        self.more.clear()
        for item in extra:
            self.more.add_row(part_row(desktop.phone_words(item["name"]), item["state"], item["package"], "usb-symbolic",
                                       SIGN["works" if item["kind"] == "ok" else "missing"]))
        for widget in (self.more, self.more_words, self.how):
            host.show(widget, bool(extra))
        missing = bool(data and data["missing"])
        self.foot.set_no_show_all(False)
        host.show(self.foot, missing)
        self.host._room()
        bad = [p for p in mine if p["state"] in ("missing", "silent")]
        if not mine and not data:
            self.host.set_state("empty", "Drivers cannot be checked", "This phone's package does not say which parts it has.",
                                icon="cpu-symbolic")
            return
        name = "dialog-warning-symbolic" if bad or missing else "emblem-ok-symbolic"
        self.mark.set_from_icon_name(name, Gtk.IconSize.DIALOG)
        context = self.mark.get_style_context()
        (context.add_class if bad or missing else context.remove_class)("km-warn")
        if bad:
            self.title_words.set_text("One part does not work" if len(bad) == 1 else "%d parts do not work" % len(bad))
            self.line.set_text("Restart the phone first. If it stays, its firmware may be missing on the phone's own "
                               "partitions." if any(p["state"] == "missing" for p in bad) else
                               "Restarting the phone often helps.")
        elif missing:
            self.title_words.set_text("Some firmware is missing")
            self.line.set_text("What is marked Missing does not work fully until it is installed.")
        else:
            self.title_words.set_text("Nothing is missing")
            waits = sum(p["state"] == "none" for p in mine)
            self.line.set_text(after or ("KiteOS is not ready for %s yet; the others answer." % (
                "one part" if waits == 1 else "%d parts" % waits) if waits else "Every part answers."))

    def on_install(self):
        self.working = True
        self.foot.set_sensitive(False)
        self.foot.set_text("Installing…")

        def done(result):
            self.working = False
            self.foot.set_sensitive(True)
            self.foot.set_text("Install what is missing")
            code, _out = result
            if code == 0:
                self.snack("Installed. Unplug the adapter and plug it in again")
            elif self.on_screen:
                km.message(self.window, "Not installed", "Check that the phone is online, then try again. Without the PIN "
                           "nothing is installed.")
            if self.on_screen:
                self.look()
        kiteui.run_async(lambda: desktop.module("util").run(["pkexec", desk.kite_drivers(), "install"], 900), done,
                         lambda e: done((1, str(e))))
