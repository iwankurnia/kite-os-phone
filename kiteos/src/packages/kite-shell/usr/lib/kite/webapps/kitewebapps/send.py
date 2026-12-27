"""A web app's messages, on the desktop, as the app's own: its name, its icon,
its launcher. They stay when the browser has gone; a click opens the app, at
the message's address when it has one (the x-kite-address hint, which KiteOS's
notification service hands to the app's launcher)."""
import html
import os
import subprocess
import tempfile

from . import store

NAME, PATH = "org.freedesktop.Notifications", "/org/freedesktop/Notifications"
PICTURE = 96                    # pixels of the picture in a message


def _bus():
    from gi.repository import Gio
    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


def notify(app, title, body="", url="", replaces=0, quiet=False, answer=False, picture=None):
    """Send one; its number, or 0. PICTURE: (width, height, bytes of RGBA). ANSWER: to what a person has just pressed."""
    from gi.repository import GLib
    title, body, url = (store.whole(t) for t in (title, body, url))
    hints = {"desktop-entry": GLib.Variant("s", store.PREFIX + app["id"]), "category": GLib.Variant("s", "x-kite.answer" if answer else "im.received"),
             "urgency": GLib.Variant("y", 1)}
    if answer:
        hints["transient"] = GLib.Variant("b", True)
    if quiet:
        hints["x-kite-quiet"] = GLib.Variant("b", True)
    if url:
        hints["x-kite-address"] = GLib.Variant("s", url)
    if picture:
        width, height, pixels = picture
        hints["image-data"] = GLib.Variant("(iiibiiay)", (width, height, width * 4, True, 8, 4, pixels))
    try:
        answer = _bus().call_sync(
            NAME, PATH, NAME, "Notify",
            GLib.Variant("(susssasa{sv}i)", (app["name"], replaces & 0xFFFFFFFF, store.icon_of(app), store.clean(title, 300) or app["name"],
                                             html.escape(body[:2000], quote=False), [], hints, -1)),
            GLib.VariantType.new("(u)"), 0, 5000, None)
        return answer.unpack()[0]
    except (GLib.Error, TypeError, ValueError) as e:
        print("kite-webapp: %s" % e, flush=True)
        return 0


def close(number):
    from gi.repository import GLib
    try:
        _bus().call_sync(NAME, PATH, NAME, "CloseNotification", GLib.Variant("(u)", (number,)), None, 0, 5000, None)
    except GLib.Error:
        pass


def picture(raw):
    """The bytes of a message's picture, a stranger's: decoded apart (pictures.py); None when it is none."""
    from . import pictures
    with tempfile.TemporaryDirectory(prefix="kite-webapp-") as folder:
        path = os.path.join(folder, "out")
        try:
            if not pictures.apart(raw, path, PICTURE, form="raw"):
                return None
            with open(path, "rb") as f:
                pixels = f.read(PICTURE * PICTURE * 4 + 1)
        except (OSError, subprocess.SubprocessError):
            return None
    return (PICTURE, PICTURE, pixels) if len(pixels) == PICTURE * PICTURE * 4 else None
