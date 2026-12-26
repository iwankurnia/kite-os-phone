"""Settings > Graphics: the computer's graphics chips, which apps use the
dedicated one where there are two, and NVIDIA's own driver as an option.

What the X11 desktop's Graphics window (kite-graphics-settings) showed, as a
page; the logic is in ../graphics.py. The page is in the side bar only on a
computer with two graphics chips or an NVIDIA chip. Nothing is read until
it is shown, and then once; nothing listens.
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, Gtk  # noqa: E402

import kiteui  # noqa: E402
from kiteshell import appicon  # noqa: E402

from .. import graphics, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402


def app_icon(app_id):
    try:
        info = Gio.DesktopAppInfo.new(app_id)
    except TypeError:
        info = None
    if info is not None and info.get_icon() is not None:
        image = Gtk.Image.new_from_gicon(appicon.of(info), Gtk.IconSize.LARGE_TOOLBAR)
        image.set_pixel_size(24)
        return image
    return kiteui.icon_image("application-x-executable", 24)


class Page(BasePage):
    id = "graphics"
    title = "Graphics"
    icon = "cpu-symbolic"
    keywords = ("gpu", "nvidia", "amd", "radeon", "intel", "video card", "dedicated", "discrete", "driver",
                "games", "graphics chip", "prime", "hybrid")
    rows = (("chips", "Graphics chips", "gpu integrated dedicated"),
            ("apps", "Apps on the dedicated chip", "games prime offload"),
            ("nvidia", "NVIDIA's own driver", "proprietary non-free install"))

    def available(self):
        return graphics.worth_showing()

    def build(self):
        self.busy = False
        self.data = None
        self.head = kiteui.label("", "kite-mode-title", wrap=True)
        self.line = kiteui.label("", "kite-muted", wrap=True)
        self.spinner = widgets.spinner()
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text.pack_start(self.head, False, False, 0)
        text.pack_start(self.line, False, False, 0)
        top = Gtk.Box(spacing=12)
        top.pack_start(text, True, True, 0)
        top.pack_end(self.spinner, False, False, 0)
        self.summary = self.anchor("chips", kiteui.card_box(top, padding=16))
        self.chips = kiteui.Card()
        self.chip_section = widgets.section("Graphics chips", self.chips)
        self.apps = kiteui.Card()
        self.app_section = widgets.section("Apps on the dedicated chip", self.apps,
                                           widgets.note(graphics.SAVER))
        self.anchor("apps", self.apps)
        self.nvidia = kiteui.Card()
        self.result = widgets.note("")
        self.result.set_selectable(True)
        self.nvidia_section = widgets.section("NVIDIA's driver", self.nvidia, self.result)
        self.anchor("nvidia", self.nvidia)
        self.password = Gtk.Entry(visibility=False, placeholder_text="8 characters or more")
        self.password.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        kiteui.add_class(self.password, "kite-field")
        self.password.set_width_chars(22)
        widgets.speak(self.password, "A password for the next start")
        for part in (self.chip_section, self.app_section, self.nvidia_section):
            widgets.show(part, False)
        return widgets.column(self.summary, self.chip_section, self.app_section, self.nvidia_section)

    def shown(self):
        if self.busy:
            return
        self.head.set_text("Looking at the graphics chips…")
        self.line.set_text("")
        self.spinner.start()
        self.reread()

    def reread(self):
        self.later(graphics.read_all, self.fill)

    # ----------------------------------------------------------------- showing --
    def fill(self, data, words=""):
        self.data = data
        self.spinner.stop()
        gpu, nv = data["gpu"], data["nvidia"]
        self.head.set_text(graphics.summary(gpu))
        self.line.set_text(graphics.about(gpu))

        self.chips.clear()
        for chip in gpu["chips"]:
            line = graphics.chip_line(chip)
            self.chips.add_row(kiteui.Row(chip.get("name", ""), line[:1].upper() + line[1:], icon="cpu-symbolic"))
        widgets.show(self.chip_section, bool(gpu["chips"]))

        self.apps.clear()
        for app_id, title, condition in gpu["apps"]:
            remove = kiteui.pill_button("Remove")
            remove.connect("clicked", lambda _b, i=app_id: self.gpu_change("remove", i))
            self.apps.add_row(kiteui.Row(title, None if condition == "ok" else condition, icon=app_icon(app_id),
                                         control=remove))
        if not gpu["apps"]:
            self.apps.add_row(kiteui.Row("No apps yet", "Everything runs on the integrated chip"))
        add = kiteui.pill_button("Add an app", icon="list-add-symbolic")
        add.connect("clicked", lambda _b: self.on_add())
        self.apps.add_row(kiteui.Row("Start an app on the dedicated chip", "Games and 3D programs gain most",
                                     control=add))
        widgets.show(self.app_section, gpu["choice"])
        self.apps.show_all()

        self.nvidia.clear()
        if nv["chip"]:
            ask = graphics.needs_password(nv) and not nv["live"]
            if nv["installed"]:
                button = kiteui.pill_button("Remove", destructive=True)
                button.connect("clicked", lambda _b: self.nvidia_job("Removing…", "remove"))
            else:
                button = kiteui.pill_button("Install", suggested=True)
                button.set_sensitive(not nv["live"])
                button.connect("clicked", lambda _b: self.on_install())
            self.nvidia.add_row(kiteui.Row("NVIDIA's own driver", graphics.driver_words(nv) + " " + graphics.ABOUT,
                                           icon="cpu-symbolic", control=button))
            if not nv["installed"]:
                self.nvidia.add_row(kiteui.Row("What installing takes", graphics.COST))
            if ask:
                self.nvidia.add_row(kiteui.Row("Secure Boot", graphics.SECURE))
                holder = self.password.get_parent()
                if holder is not None:
                    holder.remove(self.password)
                controls = [self.password]
                if nv["installed"]:
                    enrol = kiteui.pill_button("Enrol the key again")
                    enrol.connect("clicked", lambda _b: self.on_enrol())
                    controls.append(enrol)
                box = kiteui.Wrap()                 # one under the other in a narrow window
                for control in controls:
                    box.pack_start(control)
                self.nvidia.add_row(kiteui.Row("A password for the next start",
                                               "You type it once more on the blue screen", control=box))
            if nv["live"]:
                self.nvidia.add_row(kiteui.Row("Not in the live session", graphics.LIVE))
            if nv["restart"]:
                self.nvidia.add_row(kiteui.Row("Restart needed", graphics.RESTART))
            self.nvidia.show_all()
        widgets.show(self.nvidia_section, nv["chip"])
        self.result.set_text(words.strip())
        widgets.show(self.result, bool(words.strip()))

    # ----------------------------------------------------------------- changes --
    def done(self, words=""):
        self.busy = False
        self.spinner.stop()
        if self.on_screen:
            self.later(graphics.read_all, lambda data: self.fill(data, words))

    def gpu_change(self, *args):
        if self.busy:
            return
        self.busy = True

        def work():
            if util.run([graphics.gpu_tool(), "apps"] + list(args), timeout=30)[0] != 0:
                raise OSError("The list of apps could not be changed (kite-gpu).")
        kiteui.run_async(work, lambda _r: self.done(), lambda e: self.done(str(e)))

    def on_add(self):
        if self.data is None:
            return
        listed = {a[0] for a in self.data["gpu"]["apps"]}
        wanted = self.data["suggested"]
        infos = [i for i in Gio.AppInfo.get_all()
                 if isinstance(i, Gio.DesktopAppInfo) and i.should_show() and i.get_id() not in listed]
        infos.sort(key=lambda i: (i.get_id() not in wanted, (i.get_display_name() or "").lower()))
        items = [(i.get_id(), (i.get_display_name() or i.get_id()) +
                  ("  (asks for the dedicated chip)" if i.get_id() in wanted else "")) for i in infos]
        chosen = widgets.choose_from_list(self.window, "Add an app", items, placeholder="Search apps")
        if chosen:
            self.gpu_change("add", chosen)

    def secret(self):
        """The password to hand over; None when one is needed and not good enough yet."""
        if not graphics.needs_password(self.data["nvidia"]):
            return b""
        word = self.password.get_text()
        if len(word) < 8:
            self.result.set_text("Secure Boot is on: choose a password of 8 characters or more first. "
                                 "You type it once more at the next start.")
            widgets.show(self.result)
            self.password.grab_focus()
            return None
        return (word + "\n").encode()

    def on_install(self):
        feed = self.secret()
        if feed is not None:
            self.nvidia_job("Installing. This takes a few minutes; leave Settings open…", "install", feed=feed)

    def on_enrol(self):
        feed = self.secret()
        if feed:
            self.nvidia_job("Asking the firmware…", "enrol", feed=feed)

    def nvidia_job(self, waiting, command, feed=None):
        if self.busy:
            return
        self.busy = True
        self.spinner.start()
        self.result.set_text(waiting)
        widgets.show(self.result)
        for row in self.nvidia.get_children():
            if getattr(row, "control", None) is not None:
                row.control.set_sensitive(False)

        def work():
            from .. import signin
            return signin.run_all(["pkexec", graphics.nvidia_tool(), command], timeout=3600, stdin=feed)
        kiteui.run_async(work, lambda result: (self.password.set_text(""), self.done(result[1][-2500:])),
                         lambda e: self.done("That did not work: %s" % e))
