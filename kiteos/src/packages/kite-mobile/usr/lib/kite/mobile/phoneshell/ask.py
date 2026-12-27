"""Questions the shell asks: may this app keep working in the background,
where should sound come out, may an app use the camera."""
import subprocess

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402

from . import log  # noqa: E402

WAYS = (("always", "Always runs", "At once, also with the screen off. Uses the most battery."),
        ("checkin", "Wakes now and then", "Looks for news with the other apps' check-ins, about every 15 minutes."),
        ("pause", "Pauses", "Rests until you open it. No news meanwhile."))


def card(shell, title, text, buttons, icon=None, rows=()):
    """A question as a card at the foot of the screen. BUTTONS: [(words, call,
    main)]; ROWS instead: [(words, second line, call)] for answers that need
    explaining. Putting it away calls the last one."""
    from .cards import PhoneDialog
    dialog = PhoneDialog(shell, "ms-question")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    head = Gtk.Box(spacing=16)
    if icon is not None:
        icon.set_valign(Gtk.Align.START)
        head.pack_start(icon, False, False, 0)
    both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    both.pack_start(km.Label(title, "ms-question-title", lines=5), False, False, 0)
    if text:
        both.pack_start(km.Label(text, "ms-question-text", lines=8), False, False, 0)
    head.pack_start(both, True, True, 0)
    box.pack_start(head, False, False, 0)
    if rows:
        answers = km.Card()
        for words, second, call in rows:
            answers.add_row(km.Row(words, second, chevron=False, lines=3, on_activate=lambda c=call: (dialog.close(), c())))
        box.pack_start(answers, False, False, 0)
    column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    for words, call, main in buttons:
        column.pack_start(km.BigButton(words, lambda c=call: (dialog.close(), c and c()), kind="main" if main else "plain"),
                          False, False, 0)
    if buttons:
        box.pack_start(column, False, False, 0)
    dialog.on_cancel = buttons[-1][1] if buttons else rows[-1][2]
    dialog.set_content(box)
    dialog.present()
    return dialog


def app_icon(shell, app, size=48):
    if app is None:
        image = Gtk.Image.new_from_icon_name("application-x-executable", Gtk.IconSize.DND)
        image.set_pixel_size(size)
        return image
    return Gtk.Image.new_from_surface(shell.apps.icon(app.id, size, shell.home.get_scale_factor()))


def background(shell, app, app_id, name, wanted):
    """Once for each app that wants to work off the screen (org.kiteos.Life1's
    AskBackground). WANTED is what it asked for."""
    def choose(policy):
        shell.life.do("SetPolicy", "ss", app_id, policy)
    del wanted
    card(shell, "May %s keep working when you leave it?" % name, "You can change it in Settings.", [],
         app_icon(shell, app), [(title, words, lambda k=key: choose(k)) for key, title, words in WAYS])


def output(shell, surface):
    """Where sound comes out: a sheet on SURFACE."""
    def read():
        from kiteshell.quick import parse_sinks
        env = {"LC_ALL": "C", "PATH": "/usr/bin:/bin"}
        import os
        env.update({k: os.environ[k] for k in ("XDG_RUNTIME_DIR", "PULSE_SERVER") if k in os.environ})
        listing = subprocess.run(["pactl", "list", "sinks"], capture_output=True, text=True, timeout=4, env=env).stdout
        default = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True, timeout=4, env=env).stdout
        return parse_sinks(listing, default.strip())

    def show(sinks):
        if not sinks:
            surface.kite_phone.snack("There is nothing to play sound on")
            return
        km.choose(surface, "Where sound comes out", [(s["name"], s["label"]) for s in sinks],
                  next((s["name"] for s in sinks if s["active"]), None),
                  lambda name: subprocess.Popen(["pactl", "set-default-sink", name], stdin=subprocess.DEVNULL))
    kiteui.run_async(read, show, lambda e: (log("sound output: %s" % e), show([])))


# ------------------------------------------------------- questions of Flatpaks --
ACCESS_XML = """<node><interface name="org.freedesktop.impl.portal.Access">
<method name="AccessDialog"><arg type="o" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/>
<arg type="u" direction="out"/><arg type="a{sv}" direction="out"/></method></interface></node>"""


PAGES = "org.kiteos.Browser.Pages"               # what kite-browser's pages are called at the portal (kitebrowser/shut.py)


def ask_browser(bus, handle, camera, answer):
    """Which page wants the camera, and may it? The browser knows, and asks with the site's name. Nothing else is a page given here."""
    def said(_bus, result):
        try:
            answer(0 if bus.call_finish(result).unpack()[0] else 1)
        except GLib.Error as e:
            log("the browser: %s" % e.message)
            answer(1)
    if not camera:
        return answer(1)
    return bus.call("org.kiteos.Browser", "/org/kiteos/Browser/Pages", "org.kiteos.Browser1", "MayFilm", GLib.Variant("(o)", (handle,)),
                    GLib.VariantType("(b)"), Gio.DBusCallFlags.NO_AUTO_START, GLib.MAXINT, None, said)


class Access:
    """The portal's "may this app use the camera, the microphone, your place?"
    (org.freedesktop.impl.portal.Access), as a card of the shell's."""

    def __init__(self, shell, bus):
        self.shell = shell
        self.open = {}
        node = Gio.DBusNodeInfo.new_for_xml(ACCESS_XML)
        bus.register_object("/org/freedesktop/portal/desktop", node.interfaces[0], self._call, None, None)
        Gio.bus_own_name_on_connection(bus, "org.freedesktop.impl.portal.desktop.kite.phone", Gio.BusNameOwnerFlags.NONE,
                                       None, None)

    def _call(self, _bus, _sender, _path, _interface, _method, params, invocation):
        handle, app_id, _parent, title, subtitle, body, options = params.unpack()
        if app_id == PAGES:
            camera = options.get("icon") == "camera-web-symbolic" and not self.shell.locked
            return ask_browser(_bus, handle, camera, lambda code: invocation.return_value(GLib.Variant("(ua{sv})", (code, {}))))
        app = self.shell.apps.by_key(app_id)

        def answer(code):
            if app_id in self.open:
                self.open.pop(app_id)
                if invocation is not None:
                    invocation.return_value(GLib.Variant("(ua{sv})", (code, {})))
        if app_id in self.open or self.shell.locked:
            invocation.return_value(GLib.Variant("(ua{sv})", (1, {})))
            return None
        self.open[app_id] = card(self.shell, title or "Allow %s?" % (app.name if app else "this app"),
                                 "\n".join(t for t in (subtitle, body) if t),
                                 [(str(options.get("grant_label") or "Allow"), lambda: answer(0), True),
                                  (str(options.get("deny_label") or "Do not allow"), lambda: answer(1), False)],
                                 app_icon(self.shell, app))
