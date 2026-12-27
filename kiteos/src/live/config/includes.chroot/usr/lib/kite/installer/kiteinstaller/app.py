"""The KiteOS installer's pages (GTK 3, kiteui): Welcome, Where, Share the
disk, Can't shrink, Choose a partition, Encrypt, Ready, Installing, Done and
Failed. The look is the mock-up's (docs/notes/own-installer-mockups, boards
01-07): a card on the login screen's frosted background, the big icon, the
question and the step dots on its left, the content on its right, Back and
Next at the bottom right.

Full screen (`--fullscreen`, the boot menu's Install KiteOS) it covers the
live desktop with the frosted background and shows the network, the battery
and Restart / Shut down in the bottom-right corner; from the taskbar it is a normal
window holding just the card.

Nothing here waits: the back end runs as a child process read line by line
from the main loop (backend.py); the background picture is made in a thread.
Nothing runs while the installer is idle but GTK itself: the battery and
network come as D-Bus signals (kitelock.system), and the only animations are
the spinners while the disks are read and while KiteOS is installed.
"""
import fcntl
import os
import pwd
import shutil
import sys
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

import kiteui as ui  # noqa: E402

from . import backend, model  # noqa: E402

APP_ID = "kite-install"          # the window's app id: the taskbar's kite-install.desktop
TITLE = "Install KiteOS"
KIND = "INSTALL KITEOS"
STEPS = 6                        # the dots: welcome, where, encrypt, ready, installing, done
CARD = (1040, 600)
LOG_FILE = "/var/log/kite-installer.log"
LOG_KEEP = 4000                  # lines kept for "Show the log"
LOCK = os.environ.get("KITE_INSTALLER_LOCK", "/run/lock/kite-installer.lock")

CSS = b"""
.kx-card { background-color: alpha(@kite_surface, 0.97); border-radius: 12px;
           box-shadow: 0 16px 48px alpha(black, 0.28); border: 1px solid alpha(@theme_fg_color, 0.08); }
.kx-windowed .kx-card { background-color: @kite_surface; border-radius: 0; box-shadow: none; border: none; }
.kx-side { background-color: alpha(@kite_accent, 0.07); border-radius: 12px 0 0 12px; }
.kx-windowed .kx-side { border-radius: 0; }
.kx-big-icon { color: @kite_accent; }
.kx-title { font-size: 19.5pt; font-weight: 600; }
.kx-text { font-size: 10.5pt; color: @kite_muted; }
.kx-lead { font-size: 11.25pt; font-weight: 600; }
.kx-step { font-size: 9pt; color: @kite_muted; font-weight: 600; letter-spacing: 0.04em; }
.kx-dot { min-width: 8px; min-height: 8px; border-radius: 4px; background-color: alpha(@theme_fg_color, 0.18); }
.kx-dot.on { background-color: @kite_accent; min-width: 22px; }
.kx-bar { border-top: 1px solid @kite_line; }
.kx-big-btn { min-width: 120px; min-height: 36px; }
radiobutton.kx-choice { padding: 14px 16px; border-radius: 8px; border: 1px solid @kite_line;
                        background-color: @kite_surface; }
radiobutton.kx-choice:checked { border: 2px solid @kite_accent; background-color: @kite_accent_soft;
                                padding: 13px 15px; }
radiobutton.kx-choice:disabled { opacity: 0.55; }
radiobutton.kx-choice > radio { margin-right: 14px; }
.kx-choice-title { font-weight: 600; font-size: 10.5pt; }
.kx-corner { color: white; font-size: 9.75pt; }
.kx-corner-btn { color: white; background: alpha(black, 0.52); border-radius: 6px; padding: 6px 10px;
                 border: none; box-shadow: none; min-height: 0; }
button.kx-corner-btn:hover { background: alpha(black, 0.60); }
.kx-progress progress, .kx-progress trough { min-height: 6px; border-radius: 3px; }
.kx-steplist { font-size: 9.75pt; }
.kx-done { color: @kite_accent; }
.kx-failed { color: @kite_danger_text; }
.kx-log { font-family: monospace; font-size: 9pt; }
.kx-wait { font-size: 10.5pt; color: @kite_muted; }
"""

ICONS = {
    "welcome": ("kite-logo", "kiteos-install", "start-here-symbolic"),
    "disk": ("drive-harddisk-symbolic",),
    "ssd": ("drive-harddisk-solidstate-symbolic", "drive-harddisk-symbolic"),
    "usb": ("drive-removable-media-symbolic", "drive-harddisk-symbolic"),
    "lock": ("channel-secure-symbolic", "security-high-symbolic"),
    "ready": ("emblem-ok-symbolic", "object-select-symbolic"),
    "installing": ("folder-download-symbolic", "document-save-symbolic"),
    "done": ("emblem-ok-symbolic", "object-select-symbolic"),
    "failed": ("dialog-error-symbolic", "dialog-warning-symbolic"),
    "computer": ("computer-symbolic",),
    "erase": ("edit-clear-all-symbolic", "user-trash-symbolic"),
    "partition": ("drive-multidisk-symbolic", "view-grid-symbolic"),
    "menu": ("view-list-symbolic",),
    "person": ("avatar-default-symbolic",),
    "check": ("emblem-ok-symbolic", "object-select-symbolic"),
    "todo": ("radio-symbolic", "media-record-symbolic"),
    "stick": ("media-removable-symbolic",),
    "power": ("system-shutdown-symbolic",),
}


def icon(key, size):
    theme = Gtk.IconTheme.get_default()
    for name in ICONS.get(key, (key,)):
        if theme.has_icon(name):
            return ui.icon_image(name, size)
    return ui.icon_image(ICONS.get(key, (key,))[-1], size)


def short_combo(combo):
    """A drop-down as wide as its column, not as its longest item (the
    keyboard lists have very long names): the chosen one is cut with "…"."""
    cell = combo.get_cells()[0]
    cell.set_property("ellipsize", Pango.EllipsizeMode.END)
    cell.set_property("width-chars", 12)
    return combo


def text(words, *classes, wrap=False, xalign=0.0, width=48):
    widget = ui.label(words, *classes, wrap=wrap, xalign=xalign)
    if wrap:
        widget.set_max_width_chars(width)
    return widget


def vbox(*children, spacing=14):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    for child in children:
        if child is not None:
            box.pack_start(child, False, False, 0)
    return box


def field(caption, widget):
    return vbox(text(caption, "kite-row-title"), widget, spacing=6)


def choice(group, title, words, key=None, sensitive=True):
    """A choice as the mock-up draws it: the whole box is one radio button
    (clicked anywhere, reached with Tab, arrows move within its group)."""
    radio = Gtk.RadioButton.new_from_widget(group)
    ui.add_class(radio, "kx-choice")
    row = Gtk.Box(spacing=14)
    if key:
        image = icon(key, 28)
        image.set_valign(Gtk.Align.START)
        row.pack_start(image, False, False, 0)
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    col.pack_start(text(title, "kx-choice-title", wrap=True), False, False, 0)
    if words:
        col.pack_start(text(words, "kx-text", wrap=True), False, False, 0)
    row.pack_start(col, True, True, 0)
    radio.add(row)
    radio.set_sensitive(sensitive)
    radio.get_accessible().set_name(title)
    return radio


class ShareBar(Gtk.DrawingArea):
    """The disk shared: the other system's part and KiteOS's, each with its
    name and size, a white line where they meet."""

    def __init__(self, os_name, total):
        super().__init__()
        self.os_name, self.total, self.kite = os_name, total, 0
        self.set_size_request(-1, 44)
        self.other = Gdk.RGBA()
        # grey, whatever it is: Windows' blue was nearly the accent's own beside it
        self.other.parse("#5d6b7a")
        self.connect("draw", self.draw)

    def set_kite(self, size):
        self.kite = size
        self.queue_draw()

    def draw(self, widget, cr):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        found, accent = widget.get_style_context().lookup_color("kite_accent")
        if not found:
            accent = Gdk.RGBA()
            accent.parse("#2c5aa0")
        keep = max(0, self.total - self.kite)
        split = int(round(w * keep / self.total)) if self.total else w // 2
        split = max(6, min(w - 6, split))
        r = 6

        def rounded(x, y, width, height, left, right):
            cr.new_sub_path()
            if left:
                cr.arc(x + r, y + r, r, 3.1416, 4.7124)
            else:
                cr.move_to(x, y)
            if right:
                cr.arc(x + width - r, y + r, r, 4.7124, 6.2832)
                cr.arc(x + width - r, y + height - r, r, 0, 1.5708)
            else:
                cr.line_to(x + width, y)
                cr.line_to(x + width, y + height)
            if left:
                cr.arc(x + r, y + height - r, r, 1.5708, 3.1416)
            else:
                cr.line_to(x, y + height)
            cr.close_path()

        Gdk.cairo_set_source_rgba(cr, self.other)
        rounded(0, 0, split - 2, h, True, False)
        cr.fill()
        Gdk.cairo_set_source_rgba(cr, accent)
        rounded(split + 4, 0, w - split - 4, h, False, True)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.rectangle(split - 1, 0, 4, h)
        cr.fill()
        layout = PangoCairo.create_layout(cr)
        font = widget.get_style_context().get_font(Gtk.StateFlags.NORMAL).copy()
        font.set_weight(Pango.Weight.BOLD)
        font.set_size(9 * Pango.SCALE)
        layout.set_font_description(font)
        for x, room, words in ((8, split - 18, "%s · %s" % (self.os_name, model.size_text(keep))),
                               (split + 12, w - split - 20, "KiteOS · %s" % model.size_text(self.kite))):
            layout.set_text(words, -1)
            if layout.get_pixel_size()[0] > room:
                layout.set_text(words.split(" · ")[-1], -1)
            if layout.get_pixel_size()[0] > room:
                continue
            cr.move_to(x, (h - layout.get_pixel_size()[1]) / 2)
            PangoCairo.show_layout(cr, layout)
        return False


class Installer:
    """The installer's pages and the flow between them. HOST is "window"
    (the taskbar), "fullscreen" (the boot menu's Install KiteOS) or
    "offscreen" (tests and screenshots: the full-screen look, never shown)."""

    def __init__(self, host="window", size=(1366, 768)):
        self.host = host
        self.full = host in ("fullscreen", "offscreen")
        self.size = size
        self.probe = None
        self.probe_error = None
        self.probing = False
        self.layouts, self.variants = model.keyboard_lists(os.environ.get("KITE_XKB_RULES", model.RULES))
        self.choice = {"mode": None, "disk": None, "entry": None, "target": None, "kite_size": 0,
                       "encrypt": False, "language": model.DEFAULT_LANGUAGE,
                       "keyboard": model.keyboard_default(os.environ.get("KITE_KEYBOARD_FILE",
                                                                         model.KEYBOARD_FILE))}
        self.history = []
        self.current = None
        self.page_widgets = {}
        self.buttons = {}
        self.run = None
        self.installing = False
        self.log = []
        self.restart_after = False
        self.on_quit = None
        self.power_actions = []
        self.power_busy = False
        self.background = None
        self.low = False                # a low screen: a smaller picture beside the page

    # ------------------------------------------------------------ frame --
    def build(self):
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2)
        width, height = self.size
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(0 if self.host == "offscreen" else 120)
        self.card = ui.add_class(Gtk.Box(), "kx-card")
        self.card.pack_start(self.stack, True, True, 0)
        if not self.full:
            self.root = ui.add_class(Gtk.Box(), "kx-windowed")
            self.root.pack_start(self.card, True, True, 0)
            self.side_width = 320
        else:
            card_w = min(CARD[0], width - 64)
            card_h = min(CARD[1], height - 120)
            self.side_width = 360 if card_w >= 960 else 280 if card_w >= 760 else 220
            self.low = card_h < 470
            # Its place comes from its margins, so nothing that is on a page can make it larger (over the corner).
            for edge, room in (("start", width - card_w), ("end", width - card_w), ("top", height - card_h),
                               ("bottom", height - card_h)):
                getattr(self.card, "set_margin_" + edge)(room // 2)
            self.root = Gtk.Overlay()
            area = Gtk.DrawingArea()
            area.connect("draw", self.draw_background)
            self.root.add(area)
            self.root.add_overlay(self.card)
            self.root.add_overlay(self.build_corner())
            self.load_background(width, height, area)
        self.go("welcome", remember=False)
        self.start_probe()
        return self.root

    def load_background(self, width, height, area):
        """The login screen's picture, frosted (kitelock.wallpaper), made in a
        thread the first time; a dark colour until it is there."""
        try:
            from kitelock import loginconf, wallpaper
        except ImportError:
            return
        path = loginconf.background()
        if not path:
            return
        surface = wallpaper.load_cached(path, width, height)
        if surface is not None:
            self.background = surface
            return

        def ready(made):
            self.background = made
            area.queue_draw()
        if self.host == "offscreen":
            ready(wallpaper.acrylic(path, width, height))
        else:
            wallpaper.make_async(path, width, height, ready)

    def draw_background(self, widget, cr):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        if self.background is not None:
            bw, bh = self.background.get_width(), self.background.get_height()
            cr.save()
            if (bw, bh) != (w, h) and bw and bh:
                factor = max(w / bw, h / bh)
                cr.scale(factor, factor)
            cr.set_source_surface(self.background, 0, 0)
            cr.paint()
            cr.restore()
            cr.set_source_rgba(0, 0, 0, 0.12)
        else:
            cr.set_source_rgb(0.11, 0.14, 0.19)
        cr.paint()
        return False

    def build_corner(self):
        """The bottom-right corner: the network, the battery, and Restart /
        Shut down (each only where it is there or logind allows it)."""
        corner = Gtk.Box(spacing=8, halign=Gtk.Align.END, valign=Gtk.Align.END)
        corner.set_margin_end(20)
        corner.set_margin_bottom(16)
        self.corner = corner
        self.net_tag = ui.add_class(Gtk.Box(spacing=6), "kx-corner-btn")
        self.net_icon = ui.add_class(icon("network-offline-symbolic", 16), "kx-corner")
        self.net_tag.pack_start(self.net_icon, False, False, 0)
        self.net_tag.set_no_show_all(True)
        self.bat_tag = ui.add_class(Gtk.Box(spacing=6), "kx-corner-btn")
        self.bat_icon = ui.add_class(icon("battery-good-symbolic", 16), "kx-corner")
        self.bat_words = text("", "kx-corner")
        self.bat_tag.pack_start(self.bat_icon, False, False, 0)
        self.bat_tag.pack_start(self.bat_words, False, False, 0)
        self.bat_tag.set_no_show_all(True)
        # Restart and Shut down as the login screen has them: buttons with
        # their words, each only where logind allows it (added as it answers).
        self.power = Gtk.Box(spacing=8)
        self.power_buttons = {}
        self.power.set_no_show_all(True)
        for child in (self.net_tag, self.bat_tag, self.power):
            corner.pack_start(child, False, False, 0)
        for child in (self.net_tag.get_children() + self.bat_tag.get_children()):
            child.show()
        if self.host == "offscreen":
            return corner
        try:
            from kitelock import system
        except ImportError:
            return corner
        self.network_watch = system.Network(self.set_network)
        self.network_watch.start()
        self.battery_watch = system.Battery(self.set_battery)
        self.battery_watch.start()
        for action in ("restart", "shutdown"):
            system.can(action, lambda ok, a=action: ok and self.add_power(a))
        return corner

    def set_network(self, state):
        if state is None:
            self.net_tag.hide()
            return
        name, words = state
        self.net_icon.set_from_icon_name(name, Gtk.IconSize.BUTTON)
        self.net_icon.set_pixel_size(16)
        self.net_tag.set_tooltip_text(words)
        self.net_tag.show()

    def set_battery(self, state):
        if state is None:
            self.bat_tag.hide()
            return
        percent, _charging, name = state
        self.bat_icon.set_from_icon_name(name, Gtk.IconSize.BUTTON)
        self.bat_icon.set_pixel_size(16)
        self.bat_words.set_text("%d %%" % percent)
        self.bat_tag.show()

    def add_power(self, action):
        if action in self.power_actions:
            return
        self.power_actions.append(action)
        words = {"restart": ("view-refresh-symbolic", "Restart"),
                 "shutdown": ("system-shutdown-symbolic", "Shut down")}
        for child in self.power.get_children():
            self.power.remove(child)
        for name in ("restart", "shutdown"):
            if name in self.power_actions:
                button = ui.add_class(Gtk.Button(), "kx-corner-btn")
                inner = Gtk.Box(spacing=6)
                inner.pack_start(ui.add_class(icon(words[name][0], 16), "kx-corner"), False, False, 0)
                inner.pack_start(text(words[name][1], "kx-corner"), False, False, 0)
                button.add(inner)
                button.connect("clicked", lambda _b, n=name: self.power_do(n))
                button.show_all()
                self.power.pack_start(button, False, False, 0)
                self.power_buttons[name] = button
        self.power.show()
        self.corner_for_page()

    def corner_for_page(self):
        """The corner's Restart is left out where the page has its own (Done,
        Failed): one Restart on screen."""
        button = getattr(self, "power_buttons", {}).get("restart")
        if button is not None:
            button.set_visible(self.current not in ("done", "failed"))

    def power_do(self, action, retried=False):
        # One request at a time: a second click while logind answers, or while
        # its refusal is on screen, does nothing.
        if self.installing or (self.power_busy and not retried):
            return
        if self.host == "offscreen":        # tests and screenshots: never the real computer
            self.power_requested = action
            return
        try:
            from kitelock import system
        except ImportError:
            return
        self.power_busy = True

        def done(error):
            if not error:
                # The computer is going down. Should it not, the buttons work again after 30 s.
                GLib.timeout_add_seconds(30, lambda: setattr(self, "power_busy", False) or False)
                return
            if not retried and "inhibitor" in error:
                # The install's inhibitor was let go a moment ago; logind
                # drops it from its list after it answers bus calls, so a
                # restart straight after (Restart when it's done) can still
                # meet it. Once more, a second later.
                GLib.timeout_add(1000, lambda: (self.power_do(action, retried=True), False)[1])
                return
            print("kite-installer: %s: %s" % (action, error), file=sys.stderr)
            # Said on screen too: a button that does nothing leaves the person stuck.
            what = "restart" if action == "restart" else "shut down"
            top = self.corner.get_toplevel() if getattr(self, "corner", None) else None
            ui.message(top if isinstance(top, Gtk.Window) else None,
                       "The computer could not %s" % what,
                       "%s.\n\nHold the power button down for a few seconds to switch it off."
                       % error.rstrip("."), error=True)
            self.power_busy = False
        system.do(action, done)

    # ------------------------------------------------------------- pages --
    def frame(self, name, step, icon_key, title, words, body, primary=None, back=True, extra=None,
              primary_ok=True, scroll=True):
        """One page: the side (step dots, big icon, title, words) and the
        right (BODY, then Back / PRIMARY at the bottom right, EXTRA at the
        bottom left). PRIMARY is (label, callback)."""
        page = Gtk.Box()
        side = ui.add_class(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "kx-side")
        side.set_size_request(self.side_width, -1)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        inner.set_margin_start(36)
        inner.set_margin_end(32)
        inner.set_margin_top(36)
        inner.set_margin_bottom(32)
        inner.pack_start(text(KIND, "kx-step"), False, False, 0)
        big = ui.add_class(icon(icon_key, 48 if self.low else 96), "kx-big-icon")
        big.set_halign(Gtk.Align.START)
        big.set_margin_top(0 if self.low else 48 if self.full else 24)
        inner.pack_start(big, False, False, 0)
        heading = text(title, "kx-title", wrap=True, width=15 if self.side_width >= 360 else 12)
        inner.pack_start(heading, False, False, 0)
        if words:
            inner.pack_start(text(words, "kx-text", wrap=True, width=30 if self.side_width >= 360 else 24),
                             False, False, 0)
        dots = Gtk.Box(spacing=6, valign=Gtk.Align.END)
        for i in range(STEPS):
            dots.pack_start(ui.add_class(Gtk.Box(), "kx-dot", "on" if i == step else None), False, False, 0)
        inner.pack_end(dots, False, False, 0)
        around = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True)
        around.add(inner)
        side.pack_start(around, True, True, 0)
        page.pack_start(side, False, False, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        right.set_hexpand(True)
        body.set_margin_start(36)
        body.set_margin_end(36)
        body.set_margin_top(36)
        body.set_margin_bottom(20)
        if scroll:
            scroller = Gtk.ScrolledWindow()
            scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroller.set_propagate_natural_height(True)
            scroller.add(body)
            right.pack_start(scroller, True, True, 0)
        else:
            right.pack_start(body, True, True, 0)
        buttons = {}
        if primary or back or extra:
            bar = ui.add_class(Gtk.Box(), "kx-bar")
            bar.set_margin_start(24)
            bar.set_margin_end(24)
            row = Gtk.Box(spacing=10)
            row.set_margin_top(16)
            row.set_margin_bottom(18)
            if extra:
                button = ui.add_class(ui.pill_button(extra[0], flat=True), "kx-big-btn")
                button.connect("clicked", lambda _b: extra[1]())
                row.pack_start(button, False, False, 0)
                buttons["extra"] = button
            if primary:
                button = ui.add_class(ui.pill_button(primary[0], suggested=True), "kx-big-btn")
                button.connect("clicked", lambda _b: primary[1]())
                button.set_can_default(True)
                button.set_sensitive(primary_ok)
                row.pack_end(button, False, False, 0)
                buttons["primary"] = button
            if back:
                button = ui.add_class(ui.pill_button("Back", flat=True), "kx-big-btn")
                button.connect("clicked", lambda _b: self.back())
                row.pack_end(button, False, False, 0)
                buttons["back"] = button
            bar.pack_start(row, True, True, 0)
            right.pack_end(bar, False, False, 0)
        page.pack_start(right, True, True, 0)
        page.kx_name = name
        page.kx_title = title
        self.buttons[name] = buttons
        return page

    def go(self, name, remember=True):
        if remember and self.current:
            self.history.append(self.current)
        builder = getattr(self, "page_" + name)
        page = builder()
        old = self.page_widgets.get(name)
        if page.get_parent() is None:
            page.show_all()
            self.stack.add_named(page, name + "-%d" % id(page))
        self.stack.set_visible_child(page)
        if old is not None and old is not page:
            GLib.idle_add(lambda: (old.destroy(), False)[1])
        self.page_widgets[name] = page
        self.current = name
        self.corner_for_page()
        self.focus_first(name)

    def back(self):
        if self.history and not self.installing:
            self.go(self.history.pop(), remember=False)

    def focus_first(self, name):
        """Where the keys start on each page: the page's own first field
        where it has one, else the main button (Enter then presses it)."""
        buttons = self.buttons.get(name, {})
        primary = buttons.get("primary")
        top = self.root.get_toplevel()
        if primary is not None and isinstance(top, Gtk.Window):
            top.set_default(primary)
        first = getattr(self, "first_" + name, None)
        target = first if first is not None and first.get_sensitive() else None
        if target is None and primary is not None and primary.get_sensitive():
            target = primary
        if target is not None:
            target.grab_focus()

    # Welcome ---------------------------------------------------------------
    def page_welcome(self):
        if "welcome" in self.page_widgets:
            return self.page_widgets["welcome"]
        language = Gtk.ComboBoxText()
        for code, words in model.LANGUAGES:
            language.append(code, words)
        language.set_active_id(self.choice["language"])
        language.connect("changed", lambda c: self.choice.update(language=c.get_active_id()))
        language.get_accessible().set_name("Language for the installer")
        short_combo(language)
        layout = Gtk.ComboBoxText()
        for code, words in self.layouts:
            layout.append(code, words)
        kb = self.choice["keyboard"]
        if not layout.set_active_id(kb["layout"]):
            layout.set_active_id("us")
        layout.get_accessible().set_name("Keyboard layout")
        short_combo(layout)
        variant = Gtk.ComboBoxText()
        variant.get_accessible().set_name("Keyboard variant")
        short_combo(variant)
        self.fill_variants(variant, kb["layout"], kb["variant"])
        layout.connect("changed", lambda c: self.layout_changed(c, variant))
        variant.connect("changed", lambda c: self.variant_changed(c))
        keys = Gtk.Grid(column_spacing=12, column_homogeneous=True)
        keys.attach(field("Keyboard layout", layout), 0, 0, 1, 1)
        keys.attach(field("Variant", variant), 1, 0, 1, 1)
        body = vbox(field("Language for the installer", language), keys, spacing=20)
        if self.full:
            try_button = ui.pill_button("Try KiteOS")
            try_button.connect("clicked", lambda _b: self.quit())
            body.pack_start(ui.banner("Want to look around first? Try KiteOS runs from the USB stick and "
                                      "changes nothing on this computer.", button=try_button), False, False, 0)
        self.first_welcome = None
        return self.frame("welcome", 0, "welcome", "Welcome to KiteOS",
                          "This puts KiteOS on this computer. You set up your account, network and the "
                          "rest when it starts for the first time.",
                          body, primary=("Next", lambda: self.go("where")), back=False)

    def fill_variants(self, combo, layout, chosen=""):
        combo.remove_all()
        combo.append("", "Default")
        for code, words in self.variants.get(layout, []):
            combo.append(code, words)
        if not combo.set_active_id(chosen or ""):
            combo.set_active_id("")
        combo.set_sensitive(bool(self.variants.get(layout)))

    def layout_changed(self, combo, variant):
        code = combo.get_active_id()
        if not code:
            return
        self.choice["keyboard"]["layout"] = code
        self.choice["keyboard"]["variant"] = ""
        self.fill_variants(variant, code)
        self.apply_layout()

    def variant_changed(self, combo):
        if combo.get_active_id() is None:
            return
        if combo.get_active_id() != self.choice["keyboard"]["variant"]:
            self.choice["keyboard"]["variant"] = combo.get_active_id()
            self.apply_layout()

    def keyboard_words(self):
        kb = self.choice["keyboard"]
        return model.layout_words(self.layouts, self.variants, kb["layout"], kb["variant"])

    def layout_commands(self):
        """The commands that give the live desktop the layout chosen, so that
        the passphrase is typed with it: kite-shell-config as the person whose
        desktop this is (KITE_SESSION_UID, from kite-install), which Wayfire
        applies at once. None without such a person (tests, a bare root)."""
        uid = os.environ.get("KITE_SESSION_UID", "")
        runuser = shutil.which("runuser")
        if not uid.isdigit() or int(uid) == 0 or runuser is None:
            return None
        try:
            user = pwd.getpwuid(int(uid))
        except KeyError:
            return None
        kb = self.choice["keyboard"]
        env = ["env", "HOME=" + user.pw_dir, "XDG_CONFIG_HOME=" + os.path.join(user.pw_dir, ".config"),
               "XDG_RUNTIME_DIR=/run/user/%s" % uid]
        return [[runuser, "-u", user.pw_name, "--"] + env + ["kite-shell-config", "set", "input", key, value]
                for key, value in (("xkb_layout", kb["layout"]), ("xkb_variant", kb["variant"]))]

    def apply_layout(self):
        commands = self.layout_commands()
        if not commands:
            return

        def one(rest):
            if not rest:
                return
            try:
                proc = Gio.Subprocess.new(rest[0], Gio.SubprocessFlags.STDOUT_SILENCE
                                          | Gio.SubprocessFlags.STDERR_SILENCE)
            except GLib.Error as e:
                print("kite-installer: keyboard layout: %s" % e.message, file=sys.stderr)
                return
            proc.wait_async(None, lambda *_a: one(rest[1:]))
        one(commands)

    # Where -------------------------------------------------------------------
    def start_probe(self):
        if self.probing:
            return
        self.probing = True
        self.probe_error = None

        def done(result):
            self.probing = False
            if isinstance(result, Exception):
                self.probe, self.probe_error = None, str(result)
            else:
                self.probe = result
                disk = model.default_disk(result)
                self.pick_disk(disk)
            if self.current == "where":
                self.go("where", remember=False)
        backend.probe(done)

    def pick_disk(self, disk):
        self.choice["disk"] = disk
        kind, entry = model.default_offer(self.probe, disk) if disk else (None, None)
        self.choice["mode"], self.choice["entry"] = kind, entry

    def page_where(self):
        self.first_where = None
        title = "Where should KiteOS go?"
        words = "Choose how to use the disk. Nothing is written until you press Install."
        if self.probing or (self.probe is None and self.probe_error is None):
            spinner = Gtk.Spinner(active=True)
            spinner.set_size_request(32, 32)
            body = vbox(spinner, text("Looking at the disks…", "kx-wait", xalign=0.5), spacing=12)
            body.set_valign(Gtk.Align.CENTER)
            return self.frame("where", 1, "disk", title, words, body,
                              primary=("Next", self.where_next), primary_ok=False)
        if self.probe_error:
            again = ui.pill_button("Look again")
            again.connect("clicked", lambda _b: (self.start_probe(), self.go("where", remember=False)))
            body = ui.empty_state("dialog-warning-symbolic", "The disks could not be read",
                                  self.probe_error, button=again)
            self.first_where = again
            return self.frame("where", 1, "disk", title, words, body,
                              primary=("Next", self.where_next), primary_ok=False)
        disks = model.usable_disks(self.probe)
        fits = [d for d in disks if model.big_enough(self.probe, d)]
        if not fits:
            again = ui.pill_button("Look again")
            again.connect("clicked", lambda _b: (self.start_probe(), self.go("where", remember=False)))
            need = model.size_text(self.probe.get("min_size"))
            if disks:
                body = ui.empty_state("drive-harddisk-symbolic", "No disk is big enough for KiteOS",
                                      "KiteOS needs a disk of at least %s." % need, button=again)
            else:
                body = ui.empty_state("drive-harddisk-symbolic", "No disk found",
                                      "Connect a disk of at least %s, then look again." % need, button=again)
            self.first_where = again
            return self.frame("where", 1, "disk", title, words, body,
                              primary=("Next", self.where_next), primary_ok=False)

        body = vbox(spacing=10)
        disk = self.choice["disk"]
        if len(disks) > 1:
            group = None
            radios = []
            for d in disks:
                ok = model.big_enough(self.probe, d)
                contents = model.disk_contents(d) if ok else model.disk_refusal(self.probe, d)
                radio = choice(group, model.disk_name(d), contents,
                               key="usb" if d.get("removable") else "ssd", sensitive=ok)
                group = group or radio
                radios.append((radio, d))
            for radio, d in radios:
                radio.set_active(d is disk)
                radio.connect("toggled", self.disk_toggled, d)
                body.pack_start(radio, False, False, 0)
                if d is disk:
                    self.first_where = radio
            body.pack_start(text("How to use it", "kite-section"), False, False, 0)
        else:
            card = ui.Card()
            card.add_row(ui.Row(model.disk_name(disk), model.disk_contents(disk),
                                icon=icon("usb" if disk.get("removable") else "ssd", 20)))
            body.pack_start(card, False, False, 0)
        self.where_body = body
        group = Gtk.RadioButton()       # stays out of sight, so that none of these can be the one chosen
        first = None
        for kind, entry in model.offers(self.probe, disk):
            key = {"alongside": "computer", "erase": "erase", "partition": "partition"}[kind]
            radio = choice(group, model.offer_title(kind, entry, disk), model.offer_text(kind, entry, disk), key)
            radio.set_active(kind == self.choice["mode"] and entry is self.choice["entry"])
            radio.connect("toggled", self.offer_toggled, kind, entry)
            body.pack_start(radio, False, False, 0)
            if radio.get_active() or first is None:
                first = radio
        if self.first_where is None:
            self.first_where = first
        return self.frame("where", 1, "disk", title, words, body,
                          primary=("Next", self.where_next), primary_ok=self.choice["mode"] is not None)

    def disk_toggled(self, radio, disk):
        if radio.get_active() and disk is not self.choice["disk"]:
            self.pick_disk(disk)
            self.go("where", remember=False)

    def offer_toggled(self, radio, kind, entry):
        if radio.get_active():
            self.choice["mode"], self.choice["entry"] = kind, entry
            self.buttons["where"]["primary"].set_sensitive(True)

    def where_next(self):
        mode, entry = self.choice["mode"], self.choice["entry"]
        if mode == "alongside":
            self.go("blocked" if entry.get("blocker") else "share")
        elif mode == "partition":
            self.go("partition")
        elif mode == "erase":
            self.go("encrypt")

    # Share the disk ----------------------------------------------------------
    def page_share(self):
        entry, disk = self.choice["entry"], self.choice["disk"]
        part = model.partition_of(disk, entry["partition"]) or {}
        whole = part.get("size") or entry.get("size") or 0
        total = whole + int(entry.get("gap") or 0) or entry.get("kite_max", 0) * 2
        low, high, start = model.share_range(entry)
        size = self.choice.get("kite_size") or 0
        if self.choice.get("share_of") is not entry or not low <= size <= high:
            self.choice["kite_size"] = start
            self.choice["share_of"] = entry
        os_name = model.alongside_name(entry)
        bar = ShareBar(os_name, total)
        bar.set_kite(self.choice["kite_size"])
        adj = Gtk.Adjustment(value=self.choice["kite_size"], lower=low, upper=high,
                             step_increment=model.GB, page_increment=10 * model.GB)
        scale = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=adj)
        scale.set_draw_value(False)
        scale.get_accessible().set_name("Room for KiteOS")
        kite_row = ui.Row("KiteOS", "", icon=icon("computer", 20))
        os_row = ui.Row(os_name, "", icon=icon("computer", 20))
        used = part.get("used") if part.get("used") is not None else entry.get("used")

        spare = text("", "kx-text")
        spare.set_no_show_all(not entry.get("gap"))

        def show(size):
            keep = model.kept_size(entry, part, size)
            spare.set_text(model.spare_text(entry, part, size))
            kite_row.set_subtitle("%s · at least %s" % (model.size_text(size), model.size_text(low)))
            os_row.set_subtitle("%s · %s in use" % (model.size_text(keep), model.size_text(used))
                                if used is not None else model.size_text(keep))
            bar.total = max(total if size > (entry.get("gap") or 0) else keep + size, 1)
            bar.set_kite(size)

        def moved(a):
            self.choice["kite_size"] = model.round_size(a.get_value())
            show(self.choice["kite_size"])
        adj.connect("value-changed", moved)
        show(self.choice["kite_size"])
        card = ui.Card()
        card.add_row(kite_row)
        card.add_row(os_row)
        body = vbox(bar, scale, card, spare,
                    ui.banner("Before you go on: back up anything important. Making room beside %s is safe on a "
                              "healthy disk, but nothing is ever risk-free." % os_name), spacing=14)
        self.first_share = scale
        return self.frame("share", 1, "disk", "Share the disk",
                          "Drag to choose how much room KiteOS gets. %s keeps its files." % os_name,
                          body, primary=("Next", lambda: self.go("encrypt")))

    # Can't shrink -----------------------------------------------------------
    def page_blocked(self):
        # the system that cannot be shrunk (kept: Back from a later page comes here again)
        if self.choice["mode"] == "alongside":
            self.blocked_entry = self.choice["entry"]
        entry, disk = self.blocked_entry, self.choice["disk"]
        group = Gtk.RadioButton()          # nothing chosen yet: Next waits for a choice
        self.blocked_choice = None
        body = vbox(ui.banner(model.blocker_text(entry, disk, self.probe), kind="warning"), spacing=14)
        others = [(k, e) for k, e in model.offers(self.probe, disk) if k != "alongside"]
        others += [(k, e) for k, e in model.offers(self.probe, disk)
                   if k == "alongside" and e is not entry and not e.get("blocker")]
        if others:
            body.pack_start(text("Or install KiteOS another way:", "kx-text"), False, False, 0)
        self.first_blocked = None
        for kind, other in others:
            key = {"alongside": "computer", "erase": "erase", "partition": "partition"}[kind]
            radio = choice(group, model.offer_title(kind, other, disk), model.offer_text(kind, other, disk), key)
            radio.connect("toggled", self.blocked_toggled, kind, other)
            body.pack_start(radio, False, False, 0)
            self.first_blocked = self.first_blocked or radio
        return self.frame("blocked", 1, "disk", model.blocker_title(entry), None, body,
                          primary=("Next", self.blocked_next), primary_ok=False)

    def blocked_toggled(self, radio, kind, entry):
        if radio.get_active():
            self.blocked_choice = (kind, entry)
            self.buttons["blocked"]["primary"].set_sensitive(True)

    def blocked_next(self):
        if not self.blocked_choice:
            return
        self.choice["mode"], self.choice["entry"] = self.blocked_choice
        self.where_next()

    # Choose a partition --------------------------------------------------
    def page_partition(self):
        disk = self.choice["disk"]
        group = Gtk.RadioButton()
        body = vbox(spacing=10)
        self.first_partition = None
        chosen = self.choice.get("target")
        for target in disk.get("targets", []):
            radio = choice(group, model.target_title(target), model.target_text(target),
                           key="partition", sensitive=not target.get("blocker"))
            radio.set_active(target is chosen)
            radio.connect("toggled", self.target_toggled, target)
            body.pack_start(radio, False, False, 0)
            if self.first_partition is None and radio.get_sensitive():
                self.first_partition = radio
            if target is chosen:
                self.first_partition = radio
        if self.probe.get("firmware") == "uefi":
            body.pack_start(ui.banner("The partition you choose is erased. The computer’s EFI partition "
                                      "is kept and used for KiteOS’s start-up files too."), False, False, 0)
        else:
            body.pack_start(ui.banner("The partition you choose is erased."), False, False, 0)
        return self.frame("partition", 1, "partition", "Choose a partition",
                          "Pick where KiteOS goes. Nothing is written until you press Install.",
                          body, primary=("Next", lambda: self.go("encrypt")),
                          primary_ok=chosen is not None and chosen in disk.get("targets", []))

    def target_toggled(self, radio, target):
        if radio.get_active():
            self.choice["target"] = target
            self.buttons["partition"]["primary"].set_sensitive(True)

    # Encrypt ---------------------------------------------------------------
    def page_encrypt(self):
        if "encrypt" in self.page_widgets:
            self.update_encrypt()
            return self.page_widgets["encrypt"]
        switch = Gtk.Switch(active=self.choice["encrypt"])
        switch.get_accessible().set_name("Encrypt")
        self.encrypt_switch = switch
        card = ui.Card()
        card.add_row(ui.Row("Encrypt the system", "You type the passphrase every time the computer starts.",
                            icon=icon("lock", 20), control=switch))
        self.pass1 = Gtk.Entry(placeholder_text="Passphrase", visibility=False, activates_default=True)
        self.pass2 = Gtk.Entry(placeholder_text="Passphrase again", visibility=False, activates_default=True)
        for entry, name in ((self.pass1, "Passphrase"), (self.pass2, "Passphrase again")):
            entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
            entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "view-reveal-symbolic")
            entry.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, "Show the passphrase")
            entry.connect("icon-press", self.reveal)
            entry.connect("changed", lambda _e: self.update_encrypt())
            entry.get_accessible().set_name(name)
        self.pass_hint = text("", "kx-text", wrap=True)
        self.us_hint = text("", "kx-text", wrap=True)
        self.pass_fields = vbox(self.pass1, self.pass2, self.pass_hint, self.us_hint, spacing=8)
        switch.connect("notify::active", self.encrypt_switched)
        body = vbox(card, self.pass_fields,
                    ui.banner("If you forget the passphrase, nothing on the disk can be recovered.",
                              kind="warning"), spacing=16)
        self.first_encrypt = switch
        page = self.frame("encrypt", 2, "lock", "Encrypt KiteOS?",
                          "With encryption, nobody can read your files without the passphrase, even with "
                          "the disk taken out.", body, primary=("Next", self.encrypt_next))
        GLib.idle_add(lambda: (self.update_encrypt(), False)[1])
        return page

    def reveal(self, entry, _pos, _event):
        show = not entry.get_visibility()
        for e in (self.pass1, self.pass2):
            e.set_visibility(show)
            e.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY,
                                      "view-conceal-symbolic" if show else "view-reveal-symbolic")
            e.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY,
                                    "Hide the passphrase" if show else "Show the passphrase")

    def encrypt_switched(self, switch, _pspec):
        self.choice["encrypt"] = switch.get_active()
        self.update_encrypt()
        if switch.get_active():
            self.pass1.grab_focus()

    def update_encrypt(self):
        on = self.choice["encrypt"]
        self.pass_fields.set_sensitive(on)
        first, second = self.pass1.get_text(), self.pass2.get_text()
        problem = model.passphrase_problem(first, second) if on else None
        word, _ok = model.strength(first)
        layout = "keyboard: %s" % self.keyboard_words()
        if not on:
            self.pass_hint.set_text("Off: anyone with the disk can read its files. %s" % layout.capitalize())
        elif problem and problem != word:
            self.pass_hint.set_text("%s%s · %s" % (word + " · " if word else "", problem, layout))
        else:
            self.pass_hint.set_text("%s · %s" % (problem or word, layout))
        us = self.choice["keyboard"]["layout"] == "us" and not self.choice["keyboard"]["variant"]
        self.us_hint.set_visible(on and not us)
        self.us_hint.set_text("The start-up menu reads the passphrase as typed on an English (US) keyboard: "
                              "letters a–z and digits are safest.")
        primary = self.buttons.get("encrypt", {}).get("primary")
        if primary is not None:
            primary.set_sensitive(not on or problem is None)

    def encrypt_next(self):
        if self.choice["encrypt"] and model.passphrase_problem(self.pass1.get_text(), self.pass2.get_text()):
            return
        self.go("ready")

    # Ready -----------------------------------------------------------------
    def current_choice(self):
        """The choice as model.make_plan and model.summary take it."""
        c = self.choice
        made = {"mode": c["mode"], "disk": c["disk"]["path"], "encrypt": c["encrypt"],
                "language": c["language"], "keyboard": dict(c["keyboard"])}
        if c["mode"] == "alongside":
            made.update(shrink_partition=c["entry"]["partition"], kite_size=c["kite_size"],
                        os=model.alongside_name(c["entry"]), gap=c["entry"].get("gap") or 0)
        elif c["mode"] == "partition":
            made["target"] = c["target"]
        return made

    def page_ready(self):
        made, disk = self.current_choice(), self.choice["disk"]
        card = ui.Card()
        card.add_row(ui.Row(model.disk_name(disk), model.ready_disk_line(made, disk),
                            icon=icon("usb" if disk.get("removable") else "ssd", 20)))
        if made["encrypt"]:
            card.add_row(ui.Row("Encrypted", "Passphrase at every start · keyboard: %s" % self.keyboard_words(),
                                icon=icon("lock", 20)))
        else:
            card.add_row(ui.Row("Not encrypted", "Anyone with the disk can read its files",
                                icon=icon("lock", 20)))
        kept = model.other_systems(made, disk, self.probe)
        if kept:
            card.add_row(ui.Row("Start-up menu", "Choose KiteOS or %s when the computer starts" %
                                " or ".join(kept), icon=icon("menu", 20)))
        card.add_row(ui.Row("Then", "Your account, network and the rest at the first start",
                            icon=icon("person", 20)))
        body = vbox(text(model.summary(made, disk), "kx-lead", wrap=True, width=60), card, spacing=16)
        self.first_ready = None
        return self.frame("ready", 3, "ready", "Ready to install",
                          "Check this once more. After Install, the disk is changed.",
                          body, primary=("Install", self.install))

    # Installing -----------------------------------------------------------
    def install(self, extra_args=()):
        if self.installing:
            return
        made = self.current_choice()
        plan = model.make_plan(made, self.choice["disk"])
        passphrase = self.pass1.get_text() if made["encrypt"] and hasattr(self, "pass1") else None
        self.groups = model.step_groups(made["mode"], made["encrypt"])
        self.group_now = -1
        self.fraction = 0.0
        self.started = time.monotonic()
        self.done_seen = False
        self.failed = None
        self.log = []
        self.installing = True
        self.history = []
        if hasattr(self, "power"):
            self.power.hide()               # nothing switches the computer off while it writes
        self.go("installing", remember=False)
        try:
            self.run = backend.Run(plan, passphrase, self.on_line, self.on_exit, extra_args)
        except (GLib.Error, OSError) as e:
            self.on_line("FAILED start %s" % (getattr(e, "message", None) or e))
            self.on_exit(1)
        finally:
            # the passphrase now lives only in the back end
            if hasattr(self, "pass1"):
                self.pass1.set_text("")
                self.pass2.set_text("")

    def page_installing(self):
        self.progress = ui.add_class(Gtk.ProgressBar(), "kx-progress")
        self.progress.set_fraction(0.0)
        self.now_words = text("Starting", "kx-text", wrap=True, width=60)
        self.step_rows = []
        steps = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for words, _ids in self.groups:
            row = Gtk.Box(spacing=10)
            mark = Gtk.Stack()
            mark.set_size_request(16, 16)
            todo = ui.add_class(icon("todo", 16), "dim-label")
            done = ui.add_class(icon("check", 16), "kx-done")
            spinner = Gtk.Spinner()
            mark.add_named(todo, "todo")
            mark.add_named(done, "done")
            mark.add_named(spinner, "now")
            label = text(words, "kx-steplist", "dim-label")
            row.pack_start(mark, False, False, 0)
            row.pack_start(label, False, False, 0)
            steps.pack_start(row, False, False, 0)
            self.step_rows.append((mark, spinner, label))
        check = Gtk.CheckButton(label="Restart when it’s done")
        check.set_active(self.restart_after)
        check.connect("toggled", lambda c: setattr(self, "restart_after", c.get_active()))
        self.first_installing = check
        body = vbox(self.progress, self.now_words, steps, check, spacing=14)
        self.side_words = None
        page = self.frame("installing", 4, "installing", "Installing KiteOS",
                          "This takes a few minutes. Keep the computer plugged in.", body,
                          primary=None, back=False)
        self.side_words = self.find_side_words(page)
        return page

    @staticmethod
    def find_side_words(page):
        side = page.get_children()[0].get_children()[0].get_child().get_child()
        labels = [w for w in side.get_children() if isinstance(w, Gtk.Label)]
        return labels[-1] if labels else None

    def mark_group(self, index):
        if index is None or index <= self.group_now:
            return
        for i, (mark, spinner, label) in enumerate(self.step_rows):
            if i < index:
                spinner.stop()
                mark.set_visible_child_name("done")
                label.get_style_context().remove_class("dim-label")
            elif i == index:
                spinner.start()
                mark.set_visible_child_name("now")
                label.get_style_context().remove_class("dim-label")
        self.group_now = index

    def on_line(self, line):
        kind, values = model.parse_line(line)
        if kind != "progress":
            self.log.append(line)
            del self.log[:-LOG_KEEP]
        if kind == "step":
            ident, words = values
            self.mark_group(model.group_of(ident, self.groups))
            if words and self.current == "installing":
                self.now_words.set_text(words)
        elif kind == "progress":
            self.fraction = values[0]
            if self.current == "installing":
                self.progress.set_fraction(self.fraction)
                left = model.minutes_left(self.fraction, time.monotonic() - self.started)
                if left and self.side_words is not None:
                    self.side_words.set_text("%s. Keep the computer plugged in." % left)
        elif kind == "done":
            self.done_seen = True
        elif kind == "failed":
            self.failed = values

    def on_exit(self, status):
        self.installing = False
        self.run = None
        for mark, spinner, _label in getattr(self, "step_rows", []):
            spinner.stop()
        if hasattr(self, "power") and self.power_actions:
            self.power.show()
        if self.done_seen and status == 0 and not self.failed:
            self.mark_group(len(self.groups))
            self.go("done", remember=False)
            if self.restart_after:
                self.power_do("restart")
        else:
            if not self.failed:
                self.failed = ("", "The installer stopped before it had finished (status %d)." % status)
            self.go("failed", remember=False)

    # Done and Failed ---------------------------------------------------------
    def leave_label(self):
        return "Try KiteOS" if self.full else "Close"

    def page_done(self):
        body = vbox(ui.empty_state("media-removable-symbolic", "Restart to continue",
                                   "The log of this install is kept in %s." % LOG_FILE), spacing=14)
        body.set_valign(Gtk.Align.CENTER)
        self.first_done = None
        return self.frame("done", 5, "done", "KiteOS is installed",
                          "Remove the USB stick when the screen goes dark. At the next start KiteOS asks "
                          "for your language, network and account.", body,
                          primary=("Restart", lambda: self.power_do("restart")), back=False,
                          extra=(self.leave_label(), self.quit))

    def page_failed(self):
        ident, message = self.failed or ("", "")
        words = message or "Something went wrong while KiteOS was being installed."
        logview = Gtk.TextView(editable=False, cursor_visible=False, monospace=True)
        ui.add_class(logview, "kx-log")
        logview.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        logview.get_buffer().set_text("\n".join(self.log) or "The installer printed nothing.")
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_size_request(-1, 220)
        scroller.add(logview)
        reveal = Gtk.Revealer()
        reveal.set_transition_duration(0)
        reveal.add(ui.card_box(scroller, padding=8))
        show = ui.pill_button("Show the log")

        def toggle(_b):
            reveal.set_reveal_child(not reveal.get_reveal_child())
            show.set_label("Hide the log" if reveal.get_reveal_child() else "Show the log")
            if reveal.get_reveal_child():
                end = logview.get_buffer().get_end_iter()
                GLib.idle_add(lambda: (logview.scroll_to_iter(end, 0.0, False, 0, 1), False)[1])
        show.connect("clicked", toggle)
        show.set_halign(Gtk.Align.START)
        group = model.group_of(ident, getattr(self, "groups", ()))
        if ident == "plan":                 # refused before anything was written
            after = "Nothing was written to the disk. The whole log is in %s." % LOG_FILE
        else:
            where = ("at “%s”" % self.groups[group][0]) if group is not None else "before it had finished"
            after = ("It stopped %s. The disk may be only partly changed: KiteOS will not start from it. "
                     "The whole log is in %s; keep it if you ask for help." % (where, LOG_FILE))
        body = vbox(ui.banner(words, kind="error"), text(after, "kx-text", wrap=True, width=60),
                    show, reveal, spacing=14)
        self.first_failed = show
        return self.frame("failed", 5, "failed", "KiteOS could not be installed",
                          "Nothing more is written to the disk.", body,
                          primary=("Restart", lambda: self.power_do("restart")), back=False,
                          extra=(self.leave_label(), self.quit))

    # --------------------------------------------------------------- end --
    def can_close(self):
        return not self.installing

    def quit(self):
        if self.installing:
            return
        if self.on_quit:
            self.on_quit()


def take_lock():
    """One installer at a time (the start-up one and the taskbar's): None
    when another one runs, else the open lock file (kept until the end)."""
    try:
        f = open(LOCK, "w")
    except OSError:
        return True                     # no place for a lock: go on
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def main(argv):
    full = "--fullscreen" in argv
    lock = take_lock()
    if lock is None:
        print("kite-installer: the installer is open already", file=sys.stderr)
        return 0
    ui.init(APP_ID)
    if Gdk.Screen.get_default() is None:
        print("kite-installer: no display to show the installer on", file=sys.stderr)
        return 1
    if full:
        window = Gtk.Window(title=TITLE)
        window.set_decorated(False)
        monitor = Gdk.Display.get_default().get_primary_monitor() or Gdk.Display.get_default().get_monitor(0)
        geometry = monitor.get_geometry()
        size = (geometry.width, geometry.height)
    else:
        window = ui.Window(title=TITLE, default_size=CARD)
        size = CARD
    installer = Installer("fullscreen" if full else "window", size)
    window.add(installer.build())
    installer.on_quit = Gtk.main_quit

    def closing(*_a):
        if installer.can_close():
            Gtk.main_quit()
            return False
        return True                     # never while it writes to the disk
    window.connect("delete-event", closing)
    for signum in (2, 15, 1):           # SIGINT, SIGTERM, SIGHUP: as closing the window
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signum, lambda: (closing(), True)[1])
    if full:
        window.fullscreen()
    window.show_all()
    installer.focus_first(installer.current)
    Gtk.main()
    return 0
