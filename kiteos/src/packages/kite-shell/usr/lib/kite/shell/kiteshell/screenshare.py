"""The sign that the screen is being shared: a red screen at the front of the
tray, with a tooltip, while an app (Brave in a Meet, Teams or Zoom call)
records the screen through the ScreenCast portal. Part of kite-shell.

The portal's screen side is xdg-desktop-portal-wlr (xdpw). Its config
(/etc/xdg/xdg-desktop-portal-wlr/KiteOS) runs

    exec_before = /usr/lib/kite/shell/kite-share-sign on
    exec_after  = /usr/lib/kite/shell/kite-share-sign off

and kite-share-sign makes or removes $XDG_RUNTIME_DIR/kite/screen-share.
xdpw itself counts the shares: it runs exec_before only for the first of
several at once and exec_after only when the last one ends (xdpw 0.7.1,
src/screencast/screencast.c: an empty instance list before the first, a list
of one when the last is destroyed). So the file is a plain on/off; counting
here would be wrong, as one "off" follows any number of shares.

A crash of xdpw runs no exec_after. While the sign is on, the shell watches
xdpw's bus name (org.freedesktop.impl.portal.desktop.wlr): when it goes,
nothing can be sharing through it, so the file is removed and the sign goes.
The same watch, made when the shell starts and finds the file, clears a sign
left by a crash while the shell was not running.

Costs nothing while idle: one inotify watch on the file (its folder made
first, so GLib never has to look for a missing folder on a timer), and the
bus-name watch only while sharing. No polling.

The sign is part of the tray's box, so it moves with the tray to the status
bar of the tablet layout.
"""
import os

STATE_NAME = "screen-share"
XDPW_NAME = "org.freedesktop.impl.portal.desktop.wlr"
ICON = "kite-screen-share-symbolic"
TIP = "Your screen is being shared\nStop it in the app that is sharing it"


def state_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
    return os.path.join(runtime, "kite", STATE_NAME)


def sharing(path=None):
    """True while kite-share-sign says a share is on."""
    return os.path.exists(path or state_path())


def shown(file_there, portal_running):
    """Whether the sign shows: the file says sharing, and xdpw is not known
    to be gone (PORTAL_RUNNING None: not known yet, the bus has not answered)."""
    return bool(file_there) and portal_running is not False


def clear(path=None):
    """Remove the file (xdpw went without running exec_after). True when one
    was removed."""
    try:
        os.unlink(path or state_path())
        return True
    except FileNotFoundError:
        return False
    except OSError as e:
        print("kiteshell.screenshare: %s" % e, flush=True)
        return False


class Watch:
    """The sign's logic, without GTK: whether it shows, from the file and
    from xdpw's bus name. WATCH_NAME(on_appeared, on_vanished) starts
    following xdpw's name and returns an id, UNWATCH(id) stops it;
    ON_CHANGE(shown) is called when the answer changes."""

    def __init__(self, path, watch_name, unwatch, on_change):
        self.path = path
        self.watch_name, self.unwatch, self.on_change = watch_name, unwatch, on_change
        self.portal = None              # True / False once the bus answered, None before
        self.watch_id = 0
        self.on = False

    def update(self):
        """The file changed (or the shell started): look at it again."""
        there = sharing(self.path)
        if there and not self.watch_id:
            self.portal = None
            self.watch_id = self.watch_name(self.portal_appeared, self.portal_vanished) or 0
        elif not there and self.watch_id:
            self.unwatch(self.watch_id)
            self.watch_id = 0
            self.portal = None
        on = shown(there, self.portal)
        if on != self.on:
            self.on = on
            self.on_change(on)

    def portal_appeared(self, *_a):
        self.portal = True
        self.update()

    def portal_vanished(self, *_a):
        """xdpw is not on the bus: no share can be running through it."""
        self.portal = False
        if clear(self.path):
            print("kiteshell.screenshare: the screen portal went while sharing: sign cleared", flush=True)
        self.update()


class Sign:
    """The tray's sharing sign. TRAY: kiteshell.tray.Tray (its relayout()
    shows the tray's box while the sign is on, also with no tray icons)."""

    def __init__(self, tray, path=None):
        from gi.repository import Gio, GLib, Gtk
        self.tray = tray
        self.path = path or state_path()
        self.widget = Gtk.EventBox()   # a sign, not a button: there is nothing to click
        self.widget.set_visible_window(False)
        self.widget.set_valign(Gtk.Align.CENTER)
        self.widget.set_no_show_all(True)
        self.widget.get_style_context().add_class("screen-share")      # red, the tray's width (shell.css)
        self.image = Gtk.Image.new_from_icon_name(ICON, Gtk.IconSize.MENU)
        self.image.set_pixel_size(tray.icon_size)
        self.image.set_halign(Gtk.Align.CENTER)
        self.widget.add(self.image)
        self.image.show()
        self.widget.set_tooltip_text(TIP)
        bus = tray.bus

        def watch_name(appeared, vanished):
            return Gio.bus_watch_name_on_connection(bus, XDPW_NAME, Gio.BusNameWatcherFlags.NONE,
                                                    appeared, vanished)

        self.watch = Watch(self.path, watch_name, Gio.bus_unwatch_name, self.on_change)
        self.monitor = None
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            self.monitor = Gio.File.new_for_path(self.path).monitor_file(Gio.FileMonitorFlags.NONE, None)
            self.monitor.connect("changed", lambda *_a: self.watch.update())
        except (OSError, GLib.Error) as e:
            print("kiteshell.screenshare: %s" % getattr(e, "message", e), flush=True)
        self.watch.update()

    @property
    def on(self):
        return self.watch.on

    def set_icon_size(self, px):
        self.image.set_pixel_size(px)

    def on_change(self, on):
        self.widget.set_visible(on)
        self.tray.relayout()
