"""Settings > Apps: the apps that open things, the apps that start with the
desktop, and what happens when a drive is plugged in.

Default apps are the ones `xdg-mime` / `gio mime` would set: they are written
to ~/.config/mimeapps.list through Gio. Start-up apps are XDG autostart
entries; switching one off puts a copy with Hidden=true in
~/.config/autostart, exactly as Task Manager's Startup tab does, and the
session (kite-autostart) obeys it at the next sign-in. Drives are handled by
the shell, which reads "automount" and "automount_open" from desktop.json.
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import autostart, looks, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402


def gather():
    """The apps for each kind of file and the start-up entries (off the main loop)."""
    defaults = {}
    for key, _title, kind, _kinds in looks.DEFAULT_APPS:
        defaults[key] = looks.apps_for(kind)
    return {"defaults": defaults, "startup": autostart.entries(), "desktop": util.read_desktop()}


class Page(BasePage):
    id = "apps"
    title = "Apps"
    icon = "view-app-grid-symbolic"
    keywords = ("default", "browser", "mail", "email", "files", "editor", "image", "video", "music", "player",
                "startup", "start-up", "autostart", "login", "drive", "usb", "removable", "automount")
    # (written out: Start reads them without running this; looks.DEFAULT_APPS, test_start_pages.py)
    rows = (
        ("default-browser", "Web browser", "default open with"),
        ("default-mail", "Email", "default open with"),
        ("default-files", "File manager", "default open with"),
        ("default-text", "Text editor", "default open with"),
        ("default-images", "Image viewer", "default open with"),
        ("default-video", "Video player", "default open with"),
        ("default-music", "Music player", "default open with"),
        ("startup", "Start-up apps", "autostart login boot run"),
        ("automount", "Make drives ready automatically", "usb removable mount card open plugged in"),
        ("automount-open", "Show a drive's files when it is plugged in", "usb removable open window mounted"))

    def build(self):
        self.drops = {}
        self.kinds = {key: kinds for key, _t, _k, kinds in looks.DEFAULT_APPS}
        default_card = kiteui.Card()
        for key, title, _kind, _kinds in looks.DEFAULT_APPS:
            drop = widgets.dropdown([], None, lambda app_id, k=key: self.on_default(k, app_id), width=220)
            self.drops[key] = drop
            default_card.add_row(self.row("default-" + key, None, drop))

        self.startup = kiteui.Card()
        self.startup_note = widgets.note("")
        self.startup_section = self.anchor("startup", widgets.section("Start-up apps", self.startup))

        self.mount = widgets.switch(True, lambda on: self.set_drive("automount", on))
        self.mount_open = widgets.switch(False, lambda on: self.set_drive("automount_open", on))
        drives = kiteui.Card()
        drives.add_row(self.row("automount", "Memory cards and USB sticks, as soon as they "
                                "are plugged in", self.mount, icon="drive-removable-media-symbolic"))
        self.open_row = self.row("automount-open", "Otherwise a notice offers to open it", self.mount_open)
        drives.add_row(self.open_row)
        return widgets.column(widgets.section("Default apps", default_card), self.startup_section,
                              self.startup_note, widgets.section("Drives", drives))

    def shown(self):
        self.reread()

    def reread(self):
        self.later(gather, self.fill)

    # ----------------------------------------------------------------- showing --
    def fill(self, info):
        for key, drop in self.drops.items():
            apps, default = info["defaults"][key]
            if not apps:
                drop.set_items([("", "None installed")], "")
                drop.set_sensitive(False)
                continue
            drop.set_sensitive(True)
            items = apps if default else [("", "Choose…")] + apps
            drop.set_items(items, default or "")
        self.fill_startup(info["startup"])
        desktop = info["desktop"]
        self.mount.set_quietly(bool(desktop.get("automount", True)))
        self.mount_open.set_quietly(bool(desktop.get("automount_open", False)))
        self.mount_open.set_sensitive(self.mount.get_active())

    def fill_startup(self, entries):
        def row(entry):
            switch = widgets.switch(entry["enabled"], lambda on: self.set_startup(entry["file"], on))
            icon = kiteui.icon_image(entry["icon"], 24)
            return kiteui.Row(entry["name"], entry["comment"], icon=icon, control=switch)

        widgets.sync_rows(self.startup, [(e["file"], (e["name"], e["comment"], e["icon"]), lambda e=e: row(e))
                                         for e in entries] or
                          [("", None, lambda: kiteui.Row("Nothing starts with the desktop except the desktop itself"))])
        for shown, entry in zip(self.startup.get_children(), entries):
            shown.control.set_quietly(entry["enabled"])
        self.startup_note.set_text("Changes apply the next time you sign in." if entries else "")

    # ----------------------------------------------------------------- changes --
    def on_default(self, key, app_id):
        if not app_id:
            return

        def done(failed):
            if failed:
                kiteui.message(self.window, "Not every kind of file could be set",
                               "These could not be changed: %s" % ", ".join(failed), error=True)
                self.reread()

        def broke(error):
            kiteui.message(self.window, "The default app could not be set", str(error), error=True)
            self.reread()

        kiteui.run_async(lambda: looks.set_default_app(app_id, self.kinds[key]), done, broke)

    def set_startup(self, file, enabled):
        try:
            autostart.set_enabled(file, enabled)
        except OSError as e:
            kiteui.message(self.window, "The change could not be saved", str(e), error=True)
            self.later(autostart.entries, self.fill_startup)

    def set_drive(self, key, on):
        try:
            util.write_desktop(**{key: bool(on)})
        except OSError as e:
            kiteui.message(self.window, "The change could not be saved", str(e), error=True)
            self.reread()
            return
        if key == "automount":
            self.mount_open.set_sensitive(bool(on))
