"""Open files with other apps, and hand them on.

An app that Files starts gets a scope of its own (kiteshell.appscope), as those
the shell starts: in Files' scope it would be paused and ended together with
Files (docs/BACKGROUND.md).
"""
import os

from gi.repository import Gio, GLib, Gtk

import kitemobile as km

TERMINAL = "kite-terminal.desktop"


def uri_of(path):
    return path if "://" in path else Gio.File.new_for_path(path).get_uri()


def type_of(path):
    """The content type by name, and by a look inside when the name says nothing."""
    kind, unsure = Gio.content_type_guess(path, None)
    if unsure and os.path.isfile(path):
        try:
            with open(path, "rb") as f:
                kind, _unsure = Gio.content_type_guess(path, f.read(4096))
        except OSError:
            pass
    return kind or "application/octet-stream"


def _context(widget):
    try:
        from kiteshell import appscope
        return appscope.launch_context()
    except ImportError:
        return widget.get_display().get_app_launch_context() if widget is not None else None


def start(app, paths, window):
    """APP (a Gio.AppInfo) with PATHS. False when it could not be started (said so)."""
    files = [Gio.File.new_for_uri(uri_of(p)) for p in paths]
    try:
        if app.supports_files() or not app.supports_uris():
            app.launch(files, _context(window))
        else:
            app.launch_uris([f.get_uri() for f in files], _context(window))
    except GLib.Error as e:
        km.message(window, "Could not open with %s" % app.get_display_name(), e.message)
        return False
    recent = Gtk.RecentManager.get_default()
    for path in paths:
        if not os.path.isdir(path):
            recent.add_item(uri_of(path))
    return True


def apps_for(content_type):
    """The apps that open CONTENT_TYPE, the usual one first."""
    found = list(Gio.AppInfo.get_recommended_for_type(content_type) or []) or \
        list(Gio.AppInfo.get_all_for_type(content_type) or [])
    usual = Gio.AppInfo.get_default_for_type(content_type, False)
    if usual is not None:
        found = [usual] + [a for a in found if a.get_id() != usual.get_id()]
    return [a for a in found if a.should_show() or a is usual]


def open_files(paths, window, content_type=None):
    """Open PATHS (of one kind) with their usual app; ask when there is none."""
    kind = content_type or type_of(paths[0])
    app = Gio.AppInfo.get_default_for_type(kind, False)
    if app is None:
        return open_with(paths, window, kind)
    return start(app, paths, window)


def open_with(paths, window, content_type=None):
    """A sheet of the apps that can open PATHS, with "always" for the kind."""
    kind = content_type or type_of(paths[0])
    apps = apps_for(kind)
    others = [a for a in Gio.AppInfo.get_all() if a.should_show() and (a.supports_files() or a.supports_uris())
              and a.get_id() not in {b.get_id() for b in apps}]
    others.sort(key=lambda a: a.get_display_name().casefold())
    sheet = km.Sheet(window, "Open with")
    always = km.SwitchRow("Always for this kind of file", Gio.content_type_get_description(kind))

    def pick(app):
        if always.switch.get_active():
            try:
                app.set_as_default_for_type(kind)
            except GLib.Error as e:
                print("kitemedia: %s" % e.message, flush=True)
        sheet.close(True)
        GLib.idle_add(lambda: start(app, paths, window) and False)

    def rows(which):
        card = km.Card()
        for app in which:
            card.add_row(km.Row(app.get_display_name(), icon=icon_of(app, 32), icon_size=32, chevron=False,
                                on_activate=lambda a=app: pick(a)))
        return card
    if apps:
        sheet.add(rows(apps), km.Card(always))
        if others:
            more = km.BigButton("Other apps", kind="plain")

            def show():
                more.destroy()
                sheet.add(km.Section("Other apps"), rows(others))
                sheet.column.show_all()
                sheet.fit()
            more.connect("clicked", lambda *_: show())
            sheet.add(more)
    elif others:
        sheet.add(km.Label("No app here says that it opens %s. Try one of these." %
                           Gio.content_type_get_description(kind), use="second", lines=4), rows(others), km.Card(always))
    else:
        sheet.add(km.Label("There is no app for this kind of file yet.", use="second", lines=3))
    sheet.open()
    return True


def icon_of(app, size=32):
    """An app's own coloured icon."""
    image = Gtk.Image.new_from_gicon(app.get_icon() or Gio.ThemedIcon.new("application-x-executable"),
                                     Gtk.IconSize.DIALOG)
    image.set_pixel_size(size)
    return image


def terminal_in(folder, window):
    app = Gio.DesktopAppInfo.new(TERMINAL)
    argv = ["kite-terminal", "--working-directory", folder.replace("%", "%%")]     # (% is a sign of the desktop file's line)
    try:
        made = Gio.AppInfo.create_from_commandline(" ".join(GLib.shell_quote(a) for a in argv), "Terminal",
                                                   Gio.AppInfoCreateFlags.NONE)
        made.launch([], _context(window))
    except GLib.Error as e:
        km.message(window, "Could not open Terminal", e.message)
    return app
