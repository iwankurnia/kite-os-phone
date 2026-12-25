"""Paint on a phone: its ribbon, its canvas of a thousand pixels and its eleven
tools are made for a bigger screen, and a phone has two apps that do what one
would want of it: Notes draws, Preview draws on photos. So this says so and goes
there; a picture that was opened with Paint opens in Preview.
"""
import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from kiteapps import common  # noqa: E402

from . import launch, look, space  # noqa: E402


def run(window, name):
    """Another app of KiteOS, in a scope of its own; this window goes."""
    try:
        app = Gio.DesktopAppInfo.new(name + ".desktop")
    except TypeError:                       # not installed (Notes is an extra)
        app = None
    if app is None:
        km.message(window, "It is not installed", "App Centre has it.")
    elif launch.start(app, [], window):
        GLib.timeout_add(600, lambda: window.destroy() or False)


class PaintNote(km.PhoneWindow):
    def __init__(self, app, files):
        super().__init__(application=app, title="Paint")
        look()
        both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.CARD_GAP)
        both.pack_start(km.BigButton("Edit this picture in Preview" if files else "Draw in Notes",
                                     lambda: launch.open_files(files, self) if files else run(self, "org.kiteos.Notes")), False, False, 0)
        both.pack_start(km.BigButton("Draw in Notes" if files else "Draw on a photo",
                                     lambda: run(self, "org.kiteos.Notes" if files else "kite-preview"), kind="plain"), False, False, 0)
        page = km.Page("Paint", foot=both)
        page.set_state("empty", "Made for a bigger screen", "Paint has more tools than fit beside a picture here. On this phone, "
                       "Notes is for drawing and Preview draws, writes and crops on photos.", "kite-paint-pencil-symbolic")
        self.push(page)


class App(kiteui.Application):
    def __init__(self):
        super().__init__(application_id="org.kiteos.Paint", flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)

    def do_command_line(self, line):
        files = [line.create_file_for_arg(a).get_path() for a in line.get_arguments()[1:] if not a.startswith("-")]
        for old in self.get_windows():
            old.destroy()
        PaintNote(self, [f for f in files if f]).present()
        return 0


def make_app():
    kiteui.init("kite-paint", common.APPS_CSS)
    GLib.set_application_name("Paint")
    Gtk.Window.set_default_icon_name("kite-paint")
    return App()
