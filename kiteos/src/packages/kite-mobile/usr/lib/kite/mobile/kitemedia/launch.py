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


def offered(app):
    """Paint says on a phone that it is made for a bigger screen and leads to Preview: no way to open a file."""
    return app.should_show() and app.get_id() not in km.LEFT_OUT


def may_open(app, kind):
    """Is it worth a try with APP, which does not say that it opens KIND? Not Phone or Files, which take addresses and folders only;
    of KiteOS's own those for something alike (another kind of sound), and Text Editor, which shows anything."""
    says = [t for t in app.get_supported_types() or () if not t.startswith(("x-scheme-handler/", "inode/"))]
    if not says or not (app.supports_files() or app.supports_uris()):
        return False
    app_id = app.get_id() or ""
    return app_id == "kite-text.desktop" or not app_id.startswith(("kite-", "org.kiteos.")) or \
        any(t.split("/")[0] == kind.split("/")[0] != "application" for t in says)


def apps_for(content_type):
    """The apps that open CONTENT_TYPE, the usual one first."""
    found = list(Gio.AppInfo.get_recommended_for_type(content_type) or []) or \
        list(Gio.AppInfo.get_all_for_type(content_type) or [])
    usual = Gio.AppInfo.get_default_for_type(content_type, False)
    if usual is not None:
        found = [usual] + [a for a in found if a.get_id() != usual.get_id()]
    return [a for a in found if offered(a) or a is usual]


def _store():
    try:
        return Gio.DesktopAppInfo.new("kite-apps.desktop")
    except TypeError:                           # not installed
        return None


def open_files(paths, window, content_type=None):
    """Open PATHS (of one kind) with their usual app; ask when there is none."""
    kind = content_type or type_of(paths[0])
    app = Gio.AppInfo.get_default_for_type(kind, False)
    if app is None:
        return open_with(paths, window, kind)
    return start(app, paths, window)


def open_with(paths, window, content_type=None, but=None):
    """A sheet of the apps that can open PATHS, with "always" for the kind; without the app BUT, where they are open now."""
    kind = content_type or type_of(paths[0])
    apps = [a for a in apps_for(kind) if a.get_id() != but]
    others = [a for a in Gio.AppInfo.get_all() if offered(a) and may_open(a, kind)
              and a.get_id() not in {but, *(b.get_id() for b in apps)}]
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
    else:
        words = "No %sapp here says that it opens %s." % ("other " if but else "", Gio.content_type_get_description(kind))
        sheet.add(km.Label(words + (" Look for one, or try one of these." if others else ""), use="second", lines=4))
        store = _store()
        if store is not None:
            sheet.add(km.Card(km.Row("Look in App Centre", icon="system-software-install-symbolic",
                                     on_activate=lambda: (sheet.close(True), GLib.idle_add(lambda: start(store, [], window) and False)))))
        if others:
            sheet.add(rows(others), km.Card(always))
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
