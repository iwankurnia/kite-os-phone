"""The volume and brightness keys: change the value and show a small pop-up.

`start(app)` gives the shell's application six actions, which the compositor's
keys call through `/usr/bin/kite-shell-action NAME`:

    volume-up, volume-down      2 % steps, never above 100 %
    volume-mute, mic-mute
    brightness-up, brightness-down    2 % steps, never to a dark screen

Each changes the value through `kiteshell.media` and shows a pop-up for 1.5 s,
centred above the taskbar: icon, bar and number in a capsule. It is a layer-shell
surface (layer OVERLAY, namespace `kite-osd`) that takes no input and no
keyboard focus; clicks go through it.

Battery: nothing runs while the pop-up is hidden. While it shows (1.5 s after
the last key) it listens to `media` for changes, which is one
`pactl subscribe` process for that long; it also saves reading the volume
again for each repeat of a held key.

    python3 -m kiteshell.osd          run it alone (testing) as the application
                                      org.kiteos.Shell.Test.Osd; with
                                      KITE_SHELL_APP_ID=org.kiteos.Shell it answers
                                      `kite-shell-action volume-up` like the shell
"""
import os
import sys

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import media  # noqa: E402

STEP = 2                 # per cent for each press (owner, 2026-12-16; it was 5)
SHOW_MS = 1500
GAP = 16                 # px between the pop-up and the taskbar
NAMESPACE = "kite-osd"
SHARE = os.environ.get("KITE_SHELL_SHARE", "/usr/share/kite/shell")

# action -> (what, argument)
ACTIONS = {
    "volume-up": ("volume", STEP),
    "volume-down": ("volume", -STEP),
    "volume-mute": ("mute", None),
    "mic-mute": ("mic", None),
    "brightness-up": ("brightness", STEP),
    "brightness-down": ("brightness", -STEP),
}


# ------------------------------------------------------------ pure logic --

def volume_icon(percent, muted):
    if muted or percent <= 0:
        return "audio-volume-muted-symbolic"
    if percent < 34:
        return "audio-volume-low-symbolic"
    if percent < 67:
        return "audio-volume-medium-symbolic"
    return "audio-volume-high-symbolic"


def view(what, available, percent, muted, mic_muted):
    """What the pop-up shows: {'icon', 'fraction' (None: no bar), 'text',
    'dim'}; None for nothing at all (no backlight: the key does nothing)."""
    if what == "brightness":
        if not available:
            return None
        return {"icon": "display-brightness-symbolic", "fraction": percent / 100.0,
                "text": str(percent), "dim": False}
    if not available:
        return {"icon": "audio-volume-muted-symbolic", "fraction": None,
                "text": "No sound device", "dim": True}
    if what == "mic":
        return {"icon": "microphone-sensitivity-muted-symbolic" if mic_muted
                else "microphone-sensitivity-high-symbolic",
                "fraction": None, "text": "Microphone off" if mic_muted else "Microphone on",
                "dim": mic_muted}
    return {"icon": volume_icon(percent, muted), "fraction": percent / 100.0,
            "text": str(percent), "dim": muted}


# -------------------------------------------------------------------- UI --

_css_loaded = False


def load_css():
    """notify.css holds the pop-up's look (the shell loads it too; twice is harmless)."""
    global _css_loaded
    if _css_loaded:
        return
    _css_loaded = True
    path = os.path.join(SHARE, "notify.css")
    if not os.path.exists(path):
        return
    provider = Gtk.CssProvider()
    try:
        provider.load_from_path(path)
    except GLib.Error as e:
        print("kiteshell.osd: %s" % e.message, file=sys.stderr)
        return
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


class Osd:
    def __init__(self, app):
        self.app = app
        self.win = None
        self.timer = 0
        self.what = None
        self.source = None          # the media object listened to while the pop-up shows
        self.handler = 0
        for name in ACTIONS:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", self.on_action)
            app.add_action(action)

    def on_action(self, action, _param):
        what, arg = ACTIONS[action.get_name()]
        obj = media.brightness() if what == "brightness" else media.volume()
        self.listen(obj)            # first: then the state is read once, not per key
        if what == "mute":
            obj.toggle_mute()
        elif what == "mic":
            obj.toggle_mic_mute()
        else:
            obj.step(arg)
        self.show(what, obj)

    # ---- the pop-up (CSS class .pill: a capsule, as in Windows 11) ----
    def build(self):
        import cairo
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell
        win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, decorated=False, resizable=False,
                         accept_focus=False, focus_on_map=False)
        win.set_title("KiteOS volume and brightness")
        if GtkLayerShell.is_supported():
            GtkLayerShell.init_for_window(win)
            GtkLayerShell.set_namespace(win, NAMESPACE)
            GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
            GtkLayerShell.set_anchor(win, GtkLayerShell.Edge.BOTTOM, True)
            GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)
        win.set_app_paintable(True)
        visual = win.get_screen().get_rgba_visual()
        if visual is not None:
            win.set_visual(visual)
        win.get_style_context().add_class("kite-osd")
        # Nothing of it takes the pointer: clicks land on what is under it.
        win.connect("realize", lambda w: w.input_shape_combine_region(cairo.Region()))
        win.connect("delete-event", lambda *_: True)

        # Clear room round it for its soft shadow; below, the taskbar (GAP
        # away) cuts the shadow, as it does under the panel's pop-ups.
        pill = Gtk.Box(spacing=12, margin_top=ROOM, margin_start=ROOM, margin_end=ROOM,
                       margin_bottom=GAP)
        pill.get_style_context().add_class("pill")
        self.icon = Gtk.Image(pixel_size=20)
        self.bar = Gtk.ProgressBar(valign=Gtk.Align.CENTER)
        self.bar.set_size_request(168, -1)
        self.text = Gtk.Label(xalign=1.0)
        self.text.get_style_context().add_class("value")
        pill.pack_start(self.icon, False, False, 0)
        pill.pack_start(self.bar, True, True, 0)
        pill.pack_start(self.text, False, False, 0)
        pill.show_all()
        win.add(pill)
        self.pill = pill
        self.win = win

    def draw(self):
        obj = self.source
        v = view(self.what, obj.available, obj.percent, obj.muted, obj.mic_muted)
        if v is None:
            return False
        self.icon.set_from_icon_name(v["icon"], Gtk.IconSize.LARGE_TOOLBAR)
        self.icon.set_pixel_size(20)
        self.bar.set_visible(v["fraction"] is not None)
        if v["fraction"] is not None:
            self.bar.set_fraction(v["fraction"])
            self.text.set_width_chars(3)
        else:
            self.text.set_width_chars(-1)
        self.text.set_text(v["text"])
        ctx = self.pill.get_style_context()
        (ctx.add_class if v["dim"] else ctx.remove_class)("dim")
        return True

    def show(self, what, obj):
        if self.win is None:
            self.build()
        self.what = what
        self.listen(obj)
        if not self.draw():
            self.hide()
            return
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(SHOW_MS, self.hide)
        if not self.win.get_visible():
            self.win.resize(1, 1)       # the size the pill asks for (text or bar)
            self.place()
            self.win.show()

    def place(self):
        """Above the taskbar: on the main screen (kiteshell.screens)."""
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell
        if not GtkLayerShell.is_supported():
            return
        from . import screens
        monitor = screens.main_monitor()
        if monitor is not None:
            GtkLayerShell.set_monitor(self.win, monitor)

    def listen(self, obj):
        if self.source is obj:
            return
        self.unlisten()
        self.source = obj
        self.handler = obj.connect("changed", lambda *_: self.win is not None
                                   and self.win.get_visible() and self.draw())

    def unlisten(self):
        if self.source is not None and self.handler:
            self.source.disconnect(self.handler)
        self.source, self.handler = None, 0

    def hide(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.win is not None:
            self.win.hide()
        self.unlisten()
        return False


ROOM = 48                # px of clear window round the pop-up for its soft shadow
                         # (GTK draws a 24 px blur over 40 px wide)
_state = None


def start(app):
    """Called once by kite-shell after its application has started."""
    global _state
    if _state is None:
        load_css()
        _state = Osd(app)
    return _state


def main(argv=None):
    argv = sys.argv if argv is None else argv
    if len(argv) > 1 and argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    app = Gtk.Application(application_id=os.environ.get("KITE_SHELL_APP_ID", "org.kiteos.Shell.Test.Osd"))

    def startup(a):
        a.hold()
        start(a)
    app.connect("startup", startup)
    app.connect("activate", lambda a: None)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 15, app.quit)
    return app.run(argv[:1])


if __name__ == "__main__":
    sys.exit(main())
