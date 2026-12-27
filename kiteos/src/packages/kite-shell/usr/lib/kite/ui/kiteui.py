"""The KiteOS app toolkit: what every KiteOS app shares, so they look alike.

    import sys; sys.path.insert(0, "/usr/lib/kite/ui")
    import kiteui

    kiteui.init("kite-files")                       # once, before any window
    win = kiteui.Window(application=app, title="Files", default_size=(900, 600))
    win.header.pack_start(kiteui.round_button("go-previous-symbolic", "Back"))
    win.set_centre(kiteui.pill_group([("grid", "Grid"), ("list", "List")], on_change))
    card = kiteui.Card()
    card.add_row(kiteui.Row("Wi-Fi", "Connected to Home", control=Gtk.Switch()))
    win.add(kiteui.page(kiteui.page_title("Network"), card))

The look itself is /usr/share/kite/ui/kite-ui.css (class names start with
"kite-"); the design language is described in docs/DESKTOP2.md. Nothing here
runs on its own or keeps a process alive.

Tooltips (owner, 2026-12-02: "just put tooltip in place that really need
it"), as Windows 11: only on a control that shows no words (an icon button,
a colour swatch), and on text while it is cut short with "…"
(tooltip_when_cut; kiteui.label(ellipsize=True) does it by itself). Never
on a button, row, tile or switch whose words are already on screen. A
tooltip is short: what the control does and its key, no sentence.

Shapes: every button, field and group is a rounded rectangle (4 px corners;
menus and cards 8 px), never a pill or a circle; only a toggle switch stays
pill-shaped. The names pill_button, round_button and pill_group and the
classes kite-pill, kite-round and kite-pill-group are kept from an earlier
look so that no caller breaks.
"""
import math
import locale
import os
import sys
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

import kitespoken  # noqa: E402,F401  (in this folder: names icon buttons for a screen reader)
import kitetabs  # noqa: E402  (GTK-free, in this folder)
import kitetouch  # noqa: E402  (in this folder)

# KiteOS's own words are English, so its windows run from the left also where
# the language of the desktop runs from the right (GTK would turn them round:
# an English sentence then has its full stop in front). Names and texts in
# Arabic or Hebrew still run their own way, each by itself.
Gtk.Widget.set_default_direction(Gtk.TextDirection.LTR)
# ... and so are GTK's own beside them (the dialog to open a file, Cut, Copy and Paste in a text box). Only here: the
# environment stays, so programs that are started from here, the names of apps and kinds of files keep the language.
locale.setlocale(locale.LC_MESSAGES, "C")

CSS = os.environ.get("KITE_UI_CSS", "/usr/share/kite/ui/kite-ui.css")
_loaded = False
_css_files = set()          # each CSS file is put on the screen once (apps sharing kite-apphost)


class Application(Gtk.Application):
    """Gtk.Application for a KiteOS app. The same as Gtk.Application, except
    that several of them can live in one process (kite-apphost): GTK 3
    exports its profiler at the fixed path /org/gtk/Profiler for every
    application, so a second one in a process fails to register. The
    profiler (GTK Inspector's) is all that is left out."""

    def do_dbus_register(self, connection, object_path):
        return Gio.Application.do_dbus_register(self, connection, object_path)

    def do_dbus_unregister(self, connection, object_path):
        Gio.Application.do_dbus_unregister(self, connection, object_path)


def init(name=None, extra_css=None):
    """Load the shared look (and an app's own CSS file after it). NAME becomes
    the program name, which is the window's app id on Wayland: the taskbar
    finds NAME.desktop by it, so name the launcher file the same. (In
    kite-apphost the host sets the program name for each window as it is
    shown, so every window keeps its own app's id.)"""
    global _loaded
    if name:
        GLib.set_prgname(name)
    screen = Gdk.Screen.get_default()
    if screen is None:
        return
    paths = ([] if _loaded else [CSS]) + ([extra_css] if extra_css else [])
    for path in paths:
        if path in _css_files or not os.path.isfile(path):
            continue
        _css_files.add(path)
        provider = Gtk.CssProvider()
        try:
            provider.load_from_path(path)
        except GLib.Error as e:
            print("kiteui: %s: %s" % (path, e.message))
            continue
        Gtk.StyleContext.add_provider_for_screen(screen, provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    if not _loaded:
        _wheel_for_all()
        _follow_contrast(screen)
        _follow_theme(screen)
    _loaded = True


SHELL_DIR = os.environ.get("KITE_SHELL_DIR", "/usr/lib/kite/shell")


def appscope():
    """The shell's kiteshell.appscope, or None where it is not installed."""
    import sys
    if SHELL_DIR not in sys.path:
        sys.path.append(SHELL_DIR)
    try:
        from kiteshell import appscope as found
    except Exception:                           # noqa: BLE001 - apps start all the same
        return None
    return found


def launch_context(widget=None):
    """For Gio's app.launch() and launch_default_for_uri(): each app started
    gets a scope of its own, as from Start. Else it counts as a part of the app
    it was opened from (its memory, and what ends when that one is ended)."""
    display = widget.get_display() if widget is not None else Gdk.Display.get_default()
    context = display.get_app_launch_context() if display is not None else None
    scope = appscope()
    return scope.hook(context) if scope is not None else context


def _follow_theme(screen):
    """Light, dark or mixed mode (kite-shell theme_mode): the shared
    kitetheme.py puts the dark style sheets on the screen and takes them
    off as the mode changes; one file monitor for the process."""
    try:
        import kitetheme
        kitetheme.follow("app", screen)
    except Exception as e:                    # the app still runs, in light
        print("kiteui: theme mode: %s" % e)


def dark_content():
    """True while this app's content is dark (dark mode; not mixed, where
    only the title bar is dark). For code that draws its own colours."""
    try:
        import kitetheme
        return kitetheme.is_dark()
    except Exception:
        return False


CONTRAST_CSS = os.environ.get("KITE_UI_CONTRAST_CSS", "/usr/share/kite/ui/kite-ui-contrast.css")
_contrast = {"provider": None, "controls": None}
# Check boxes and radio buttons are drawn by the person's style sheet for all GTK apps (gtk-apps.css), which is above an
# app's own: so this goes above that one. What is not chosen has an edge: a grey disc on white could not be seen.
CONTRAST_CONTROLS = b"""
check, checkbutton check, treeview.view check, list row check,
radio, checkbutton radio, radiobutton radio, treeview.view radio, list row radio, radio:hover, radio:active {
    border-color: @theme_fg_color; background-color: @theme_base_color; box-shadow: inset 0 0 0 1px @theme_fg_color;
}
check:checked, check:indeterminate, radio:checked, radio:checked:hover, radio:checked:active {
    border-color: @theme_selected_bg_color; background-color: @theme_selected_bg_color; box-shadow: none;
}
"""


def high_contrast():
    """For what is drawn by hand (style sheets have kite-ui-contrast.css)."""
    return _contrast["provider"] is not None


def _follow_contrast(screen):
    """Settings > Accessibility > High contrast switches GTK's HighContrast
    theme on; while it is in use our own greys (muted text, hair lines)
    become strong too (kite-ui-contrast.css, above every app's own CSS).
    A signal, no polling."""
    settings = Gtk.Settings.get_default()
    if settings is None or not os.path.isfile(CONTRAST_CSS):
        return

    def follow(*_args):
        high = "highcontrast" in (settings.get_property("gtk-theme-name") or "").lower()
        if high and _contrast["provider"] is None:
            provider = Gtk.CssProvider()
            try:
                provider.load_from_path(CONTRAST_CSS)
            except GLib.Error as e:
                print("kiteui: %s: %s" % (CONTRAST_CSS, e.message))
                return
            Gtk.StyleContext.add_provider_for_screen(screen, provider,
                                                     Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            controls = Gtk.CssProvider()
            controls.load_from_data(CONTRAST_CONTROLS)
            Gtk.StyleContext.add_provider_for_screen(screen, controls, Gtk.STYLE_PROVIDER_PRIORITY_USER + 2)
            _contrast.update(provider=provider, controls=controls)
        elif not high and _contrast["provider"] is not None:
            for provider in _contrast.values():
                Gtk.StyleContext.remove_provider_for_screen(screen, provider)
            _contrast.update(provider=None, controls=None)

    settings.connect("notify::gtk-theme-name", follow)
    follow()


def add_class(widget, *names):
    ctx = widget.get_style_context()
    for name in names:
        if name:
            ctx.add_class(name)
    return widget


# ----------------------------------------------------------------- window --
class Window(Gtk.ApplicationWindow):
    """An app window with the KiteOS header bar. `header` is the Gtk.HeaderBar;
    `set_centre()` puts a widget (a segmented control, a search field) in its
    true centre in place of the title."""

    def __init__(self, title="", default_size=(900, 600), **kwargs):
        super().__init__(**kwargs)
        add_class(self, "kite-window")
        # A question holds up its own window, not every window of the program: kite-apphost has most of KiteOS's
        # apps in one, and Screenshot's "Save?" behind another window made Settings and Files deaf. (Dialogs join
        # the group of the window they belong to.)
        self._group = Gtk.WindowGroup()
        self._group.add_window(self)
        self.set_default_size(*default_size)
        self.header = Gtk.HeaderBar(show_close_button=True, title=title)
        add_class(self.header, "kite-header")
        self.set_titlebar(self.header)
        self.set_title(title)
        self._caption_fix_queued = False
        self.header.connect("size-allocate", self._caption_buttons_allocated)
        self._mica_setup()
        # GtkApplicationWindow keeps its actions to the end of its life, and what they call keeps the window
        self.connect_after("destroy", lambda *_: [self.remove_action(name) for name in self.list_actions()])
        # a finger's touch that the compositor cancels (its edge swipe, its
        # held lift) leaves no GTK widget with its press still down
        # (kitetouch.watch_cancels: found on the Fujitsu, Files' side bar)
        kitetouch.watch_cancels()
        self._bars_timer = 0
        self.connect("notify::is-active", self._bars_rest_soon)
        self.connect("destroy", lambda *_: self._bars_rest_soon())

    def present(self):
        """To the front, also when nobody clicked for it: GTK asks the compositor for nothing without a click's token, and
        a window that was open already stayed behind (`kite-settings sound` from a service, "Updates are ready")."""
        there = self.get_mapped()
        Gtk.ApplicationWindow.present(self)
        if there and not self.is_active():
            GLib.timeout_add(150, self._come_forward)

    def _come_forward(self):
        if self.is_active() or not self.get_mapped() or self.in_destruction():
            return False
        title = self.get_title() or ""

        def work():
            if not os.environ.get("WAYFIRE_SOCKET") and os.environ.get("KITE_SESSION") != "wayland":
                return
            shell = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shell")
            if shell not in sys.path:
                sys.path.append(shell)
            from kiteshell import wf
            mine = [v for v in wf.views() if v.get("pid") == os.getpid() and v.get("title") == title]
            if mine and not mine[0].get("activated"):           # (of two with one title: the one used last)
                wf.call("window-rules/focus-view", {"id": mine[0]["id"]})
        run_async(work, lambda _r: None, lambda _e: None)
        return False

    # GTK's scroll bars fade by themselves, frame by frame, and look twice a second whether they have gone.
    # A window that is minimised or covered before that gets no frames, and went on looking for good.
    def _bars_rest_soon(self, *_):
        if self._bars_timer:
            GLib.source_remove(self._bars_timer)
            self._bars_timer = 0
        if not self.is_active() and not self.in_destruction():
            self._bars_timer = GLib.timeout_add(BARS_FADED_MS, self._bars_ask)

    def _bars_ask(self):
        """Does the window still get frames?"""
        seen = []
        tick = self.add_tick_callback(lambda *_: bool(seen.append(1)))      # (append gives None: once)
        self._bars_timer = GLib.timeout_add(500, self._bars_rest, seen, tick)
        return False

    def _bars_rest(self, seen, tick):
        self._bars_timer = 0
        if not seen:
            self.remove_tick_callback(tick)
            put_bars_away(self)
        return False

    def _caption_buttons_allocated(self, header, _allocation):
        # GTK centres the caption buttons (minimise, maximise, close) in the
        # bar; when the bar is taller than they are (tabs, larger text), a
        # strip is left above and below their hover fill. Windows 11 fills
        # the cell from the window's top edge to the bar's foot: make them
        # fill the bar. GTK rebuilds them when the window is maximised or
        # restored, so this looks each time the bar is laid out; it changes
        # something (on the next idle, outside the layout) only then.
        if self._caption_fix_queued:
            return
        boxes = []
        header.forall(lambda child: boxes.append(child) if isinstance(child, Gtk.Box) else None)
        pending = [button for box in boxes for button in box.get_children()
                   if isinstance(button, Gtk.Button)
                   and button.get_style_context().has_class("titlebutton")
                   and button.get_valign() != Gtk.Align.FILL]
        if not pending:
            return
        self._caption_fix_queued = True

        def fill():
            self._caption_fix_queued = False
            for button in pending:
                button.set_valign(Gtk.Align.FILL)
            return False
        GLib.idle_add(fill)

    # ---- Mica: the wallpaper, frosted, behind the title bar and side columns --
    # (owner, 2026-12-12: KiteOS Phone's look, then "now apply the same to all
    # kite apps"). kiteshell.mica makes the picture and follows where the
    # window is; the title bar's own background is cleared (MICA_CLEAR) and
    # _draw_header paints the picture with the bar's colour at MICA_TINT over
    # it. A side column opts in with mica_side(widget) and a see-through
    # colour of its own in CSS. Only while the window has the focus or is being
    # dragged (the compositor's drag takes the focus), as Windows 11's Mica; in
    # the background the old solid look, and no compositor events but drags.
    def _mica_setup(self):
        self._mica_follow = None
        self._mica_sides = []
        mica = _mica_lib()
        if mica is None:
            return
        try:
            self._mica_follow = mica.Follow(self, self.mica_moved)
        except Exception as e:
            print("kiteui: no Mica: %s" % e)
            return
        _mica_clear_headers(self.get_screen())
        add_class(self.header, "kite-mica")
        self.header.connect("draw", self._draw_header)
        self.connect("notify::is-active", self._mica_active_changed)

    def mica_now(self):
        """The frosted wallpaper shows now: focused, or being dragged."""
        f = self._mica_follow
        return f is not None and (self.is_active() or f.dragging())

    def mica_moved(self):
        self.header.queue_draw()
        for widget in self._mica_sides:
            widget.queue_draw()

    def _mica_active_changed(self, *_):
        if self._mica_follow is not None:
            if self.is_active():
                self._mica_follow.start()       # where it is now, and follow it again
            else:
                self._mica_follow.pause()       # drag reports stay: a grab takes the focus
        self.mica_moved()

    def _draw_header(self, header, cr):
        """The title bar: the frosted wallpaper, then its colour (the tab
        row's when it holds tabs; dark in dark and mixed mode) at MICA_TINT,
        within the window's round top corners; its colour alone otherwise."""
        width, height = header.get_allocated_width(), header.get_allocated_height()
        try:
            import kitetheme
            dark = kitetheme.chrome_dark()
        except Exception:
            dark = False
        tabbed = self.get_style_context().has_class("kite-title-tabbed")
        name = ("kite_dark_" if dark else "kite_") + ("tabbar" if tabbed else "page")
        ctx = header.get_style_context()
        found, colour = ctx.lookup_color(name)
        if not found:
            found, colour = ctx.lookup_color("theme_bg_color")
        win = self.get_window()
        square = self.is_maximized() or (win is not None and win.get_state() &
                                         (Gdk.WindowState.TILED | Gdk.WindowState.FULLSCREEN))
        r = 0 if square else MICA_RADIUS
        cr.save()
        cr.new_sub_path()
        cr.arc(r, r, r, math.pi, 1.5 * math.pi)
        cr.arc(width - r, r, r, 1.5 * math.pi, 2 * math.pi)
        cr.line_to(width, height)
        cr.line_to(0, height)
        cr.close_path()
        cr.clip()
        frosted = False
        if self.mica_now():
            try:
                frosted = _mica_lib().paint(cr, header, self._mica_follow)
            except Exception as e:
                print("kiteui: Mica title bar: %s" % e)
        if found:
            cr.set_source_rgba(colour.red, colour.green, colour.blue, MICA_TINT if frosted else 1.0)
            cr.paint()
        cr.restore()
        return False

    def set_centre(self, widget):
        # a segmented control (pill_group, or choice_or_list around one) sits
        # in the bar's true centre as a compact pill, as Notes' tools do
        # (owner, 2026-12-22). After set_custom_title, which centres it.
        self.header.set_custom_title(widget)
        if widget is not None:
            # GtkHeaderBar only lets go of it at its end, and the tabs' buttons would then keep the window for good
            self.header.connect("destroy", lambda *_: widget.destroy())
            widget.show_all()

    def set_title_tabs(self, tabs):
        """Put a TitleTabs strip in the title bar: it fills the bar from the
        left up to what is packed at the end, and the bar takes the tab
        row's slightly darker colour (the chosen tab runs into the window)."""
        self.set_centre(tabs)
        add_class(self, "kite-title-tabbed")

    def do_show(self):
        # A window never opens larger than the screen it opens on (a 1024 x
        # 600 netbook, 1280 x 720 at 150 %): its default size, the app's own
        # or a remembered one, is cut down to fit first.
        width, height = self.get_default_size()
        fitted = fit_to_screen(width, height, self)
        if fitted != (width, height):
            self.set_default_size(*fitted)
        Gtk.ApplicationWindow.do_show(self)


# ---------------------------------------------------------- small windows --
# Every KiteOS app can be made as small as SMALLEST, title bar included, and
# stays usable there (owner, 2026-12-12: "make all kite apps minimum width and
# height as low as it can be so that this distro can running on many
# resolution ... make it still usable"): 360 x 400, a phone's width, two apps
# side by side on an 800 px screen, 1280 x 720 at 150 %. A side bar hides
# behind a menu button in the title bar when the window gets narrow and slides
# over the page from it (SideLayout); tall pages scroll; nothing is cut off.
SMALLEST = (360, 400)
PAGE_ROOM = 420                 # px a page keeps beside its side bar before the bar hides
TASKBAR = 40                    # px, the taskbar at the screen's foot


BARS_FADED_MS = 3500        # the 2 s GTK leaves a scroll bar, and its 1 s of fading


def put_bars_away(widget):
    """The scroll bars in WIDGET that wait for a frame to fade: gone now."""
    if isinstance(widget, Gtk.ScrolledWindow) and widget.get_overlay_scrolling():
        if any(bar is not None and bar.get_mapped() and bar.get_opacity() > 0
               for bar in (widget.get_vscrollbar(), widget.get_hscrollbar())):
            widget.set_overlay_scrolling(False)         # the only way to end its timer from outside
            widget.set_overlay_scrolling(True)
    if isinstance(widget, Gtk.Container) and widget.get_mapped():
        for child in widget.get_children():
            put_bars_away(child)


def fit_to_screen(width, height, widget=None):
    """WIDTH x HEIGHT cut down to fit the screen (the monitor WIDGET is on, the
    primary one before it is shown): the taskbar and a little air are left."""
    try:
        display = Gdk.Display.get_default()
        monitor = None
        gdk_window = widget.get_window() if widget is not None else None
        if gdk_window is not None:
            monitor = display.get_monitor_at_window(gdk_window)
        monitor = monitor or display.get_primary_monitor() or display.get_monitor(0)
        area = monitor.get_workarea()
        room_w = area.width - 24
        room_h = area.height - 28 - (TASKBAR if area.height == monitor.get_geometry().height else 0)
    except (AttributeError, TypeError):
        return width, height
    # cut down to the room there is (never below SMALLEST); never enlarged
    return (min(width, max(SMALLEST[0], room_w)) if width > 0 else width,
            min(height, max(SMALLEST[1], room_h)) if height > 0 else height)


def _listboxes(widget, found=None):
    found = [] if found is None else found
    if isinstance(widget, Gtk.ListBox):
        found.append(widget)
    if isinstance(widget, Gtk.Container):
        widget.forall(lambda child: _listboxes(child, found))
    return found


class SideLayout(Gtk.Overlay):
    """A side bar beside a page. While the window is wide enough for both
    (the side bar's width and PAGE_ROOM), as before; narrower, the side bar
    leaves the row, a menu button appears at the left of the title bar, and
    pressing it slides the side bar over the page (Windows 11's Settings when
    narrow). Picking a row in it, Escape, or a click on the page closes it.

        layout = kiteui.SideLayout(win, side, page)
        win.add(layout)                 # in place of Gtk.Box(side, page)
        layout.connect_narrow(callback) # callback(narrow) after each switch

    The page must be able to shrink to SMALLEST[0] on its own; the window's
    "kite-narrow" class is on while the side bar is hidden, for CSS."""

    def __init__(self, window, side, page, room=PAGE_ROOM, tooltip="Menu"):
        super().__init__()
        self.window, self.side, self.page, self.room = window, side, page, room
        self.narrow = None              # not known until the first layout
        self._callbacks = []
        self._queued = False
        self.row = Gtk.Box()
        self.slot = Gtk.Box()
        self.slot.pack_start(side, True, True, 0)
        self.row.pack_start(self.slot, False, False, 0)
        page.set_hexpand(True)
        self.row.pack_start(page, True, True, 0)
        self.add(self.row)

        self.scrim = Gtk.EventBox()
        add_class(self.scrim, "kite-side-scrim")
        self.scrim.set_no_show_all(True)
        self.scrim.connect("button-press-event", lambda *_: self.close() or True)
        self.scrim.connect("touch-event", lambda *_: self.close() or True)
        self.add_overlay(self.scrim)
        self.drawer = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_RIGHT,
                                   transition_duration=160, halign=Gtk.Align.START,
                                   valign=Gtk.Align.FILL)
        self.drawer_box = Gtk.Box()
        add_class(self.drawer_box, "kite-side-drawer")
        self.drawer.add(self.drawer_box)
        self.add_overlay(self.drawer)
        self.drawer.connect("notify::child-revealed", self._drawer_settled)

        self.button = round_button("open-menu-symbolic", tooltip, toggle=True)
        self.button.get_child().show()          # the button itself waits for a narrow window
        self.button.set_no_show_all(True)
        self.button.connect("toggled", lambda b: self.open() if b.get_active() else self.close())
        header = getattr(window, "header", None)
        if header is not None:
            header.pack_start(self.button)
            header.child_set_property(self.button, "position", 0)
        for box in _listboxes(side):
            box.connect("row-activated", lambda *_: self.close())
        window.connect("key-press-event", self._key)
        self.connect("size-allocate", self._allocated)

    def connect_narrow(self, callback):
        self._callbacks.append(callback)

    def _allocated(self, _w, allocation):
        want = allocation.width < self.side.get_preferred_width()[0] + self.room
        if want != self.narrow and not self._queued:
            self._queued = True
            GLib.idle_add(self._switch)         # never inside a layout pass

    def _switch(self):
        self._queued = False
        self.set_narrow(self.get_allocated_width() < self.side.get_preferred_width()[0] + self.room)
        return False

    def set_narrow(self, want):
        """Hide the side bar behind the menu button (True) or put it back."""
        if want == self.narrow:
            return
        first = self.narrow is None
        self.narrow = want
        if first and not want:
            return                              # wide from the start: all is in place
        if want:
            self.slot.remove(self.side)
            self.drawer_box.pack_start(self.side, True, True, 0)
            self.button.show()
            add_class(self.window, "kite-narrow")
        else:
            self.close(at_once=True)
            self.drawer_box.remove(self.side)
            self.slot.pack_start(self.side, True, True, 0)
            self.button.hide()
            self.window.get_style_context().remove_class("kite-narrow")
        self.side.show()
        for callback in self._callbacks:
            callback(want)

    def is_open(self):
        return bool(self.narrow) and self.drawer.get_reveal_child()

    def open(self):
        if not self.narrow:
            return
        self.scrim.show()
        self.drawer.set_reveal_child(True)
        if not self.button.get_active():
            self.button.set_active(True)
        self.side.child_focus(Gtk.DirectionType.TAB_FORWARD)

    def close(self, at_once=False):
        if self.button.get_active():
            self.button.set_active(False)
        if not self.drawer.get_reveal_child():
            return
        if at_once:
            duration = self.drawer.get_transition_duration()
            self.drawer.set_transition_duration(0)
            self.drawer.set_reveal_child(False)
            self.drawer.set_transition_duration(duration)
        else:
            self.drawer.set_reveal_child(False)
        self.scrim.hide()

    def _drawer_settled(self, *_):
        if not self.drawer.get_child_revealed() and self.drawer.get_reveal_child() is False:
            self.scrim.hide()

    def _key(self, _w, event):
        if event.keyval == Gdk.KEY_Escape and self.is_open():
            self.close()
            self.button.grab_focus()
            return True
        return False


# ------------------------------------------------------------------- Mica --
MICA_TINT = 0.90                # the title bar's colour over the frosted wallpaper
MICA_RADIUS = 8                 # px, a window's top corners (the theme's)
SHELL_LIB = "/usr/lib/kite/shell"
_mica = None                    # kiteshell.mica, False when it is not there
_mica_cleared = set()           # screens the title-bar rule is on


def _mica_lib():
    global _mica
    if _mica is None:
        try:
            import sys
            if SHELL_LIB not in sys.path:
                sys.path.append(SHELL_LIB)
            from kiteshell import mica
            _mica = mica
        except Exception as e:
            print("kiteui: no Mica (kiteshell.mica): %s" % e)
            _mica = False
    return _mica or None


def _mica_clear_headers(screen):
    """The title bars that paint Mica have no background of their own: above
    kitetheme's mixed-mode title bar (GTK's user priority + 1)."""
    if screen is None or screen in _mica_cleared:
        return
    _mica_cleared.add(screen)
    provider = Gtk.CssProvider()
    provider.load_from_data(b"headerbar.kite-header.kite-mica, headerbar.kite-header.kite-mica:backdrop, "
                            b".kite-window:backdrop headerbar.kite-header.kite-mica "
                            b"{ background-color: transparent; }")
    Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 5)


def mica_side(widget):
    """WIDGET (a window's side column) shows the frosted wallpaper under its
    own CSS colour while its window has the focus. Give it a see-through
    colour in CSS (its old one at 90 %); with the window in the background
    that lies on the window's colour, the look from before."""
    widget.connect("draw", _draw_mica_side)
    return widget


def _draw_mica_side(widget, cr):
    win = widget.get_toplevel()
    if not isinstance(win, Window) or getattr(win, "_mica_follow", None) is None:
        return False
    if widget not in win._mica_sides:
        win._mica_sides.append(widget)
        widget.connect("destroy", lambda w: w in win._mica_sides and win._mica_sides.remove(w))
    if win.mica_now():
        try:
            _mica_lib().paint(cr, widget, win._mica_follow)
        except Exception as e:
            print("kiteui: Mica side: %s" % e)
    return False


# ---------------------------------------------------------------- buttons --
CUSTOM_ICON_ATTRS = "metadata::custom-icon,metadata::custom-icon-name"


def custom_folder_icon(info):
    """The icon a folder was given in Files > Properties > Customise (GIO
    metadata, as other Linux file managers keep it), or None. INFO is a
    Gio.FileInfo queried with CUSTOM_ICON_ATTRS."""
    if info is None:
        return None
    uri = info.get_attribute_string("metadata::custom-icon") \
        if info.has_attribute("metadata::custom-icon") else None
    if uri:
        return Gio.FileIcon.new(Gio.File.new_for_uri(uri))
    name = info.get_attribute_string("metadata::custom-icon-name") \
        if info.has_attribute("metadata::custom-icon-name") else None
    if name:
        return Gio.ThemedIcon.new_from_names([name, "folder"])
    return None


def icon_image(name, size=16):
    image = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.BUTTON)
    image.set_pixel_size(size)
    return image


BUTTON_CHARS = 32               # a button's words are cut with "…" beyond about this many
MENU_CHARS = 56                 # ... and a menu entry's


def short_words(widget, chars=BUTTON_CHARS):
    """The label WIDGET (or the one a plain text button holds) keeps to about
    CHARS characters and ends in "…" beyond, the whole text then in a tooltip:
    a file's or a network's name in a button never makes its window wider.
    Shorter words are left as they are. Follows later changes of the words."""
    def limit(words):
        def fit(*_args):
            is_long = len(words.get_text()) > chars
            if is_long == (words.get_ellipsize() != Pango.EllipsizeMode.NONE):
                return
            words.set_ellipsize(Pango.EllipsizeMode.END if is_long else Pango.EllipsizeMode.NONE)
            words.set_max_width_chars(chars if is_long else -1)
            words.set_width_chars(min(12, chars) if is_long else -1)
        fit()
        words.connect("notify::label", fit)
        tooltip_when_cut(words)

    if isinstance(widget, Gtk.Label):
        limit(widget)
        return widget

    def new_label(*_args):              # set_label() puts a new label in the button
        words = widget.get_child()
        if isinstance(words, Gtk.Label) and not getattr(words, "kite_limited", False):
            words.kite_limited = True
            limit(words)
    new_label()
    widget.connect("notify::label", new_label)
    return widget


def pill_button(label=None, icon=None, tooltip=None, suggested=False, destructive=False,
                flat=False, compact=False):
    """A text button (optionally with an icon before the text): a rounded
    rectangle with 4 px corners. TOOLTIP is used only when there is no
    LABEL (an icon-only button): words on screen need no tooltip."""
    button = Gtk.Button()
    if icon and label:
        box = Gtk.Box(spacing=8)
        box.pack_start(icon_image(icon), False, False, 0)
        box.pack_start(short_words(Gtk.Label(label=label)), False, False, 0)
        box.set_halign(Gtk.Align.CENTER)
        button.add(box)
    elif icon:
        button.add(icon_image(icon))
    else:
        button.set_label(label or "")
        short_words(button)
    add_class(button, "kite-pill", "suggested-action" if suggested else None,
              "destructive-action" if destructive else None, "flat" if flat else None,
              "compact" if compact else None)
    button.set_valign(Gtk.Align.CENTER)
    if tooltip and not label:
        button.set_tooltip_text(tooltip)
    return button


def round_button(icon, tooltip=None, suggested=False, flat=True, compact=False, toggle=False):
    """A lone icon button: a square with 4 px corners."""
    button = Gtk.ToggleButton() if toggle else Gtk.Button()
    button.add(icon_image(icon))
    add_class(button, "kite-round", "suggested-action" if suggested else None,
              "flat" if flat else None, "compact" if compact else None)
    button.set_valign(Gtk.Align.CENTER)
    if tooltip:
        button.set_tooltip_text(tooltip)
    return button


def pill_group(items, on_change=None, active=None):
    """Tabs or a choice as one segmented control (a 4 px track, the chosen
    one filled): ITEMS is [(id, label)] or [(id, label, icon)].
    `on_change(id)` is called when the choice changes. The returned box has `.get_active_id()` and `.set_active_id(id)`."""
    box = Gtk.Box()
    add_class(box, "kite-pill-group")
    box.set_halign(Gtk.Align.CENTER)
    box.set_valign(Gtk.Align.CENTER)
    buttons = {}
    state = {"busy": False, "active": active if active is not None else (items[0][0] if items else None)}

    def choose(item_id, notify=True):
        state["busy"] = True
        for key, b in buttons.items():
            b.set_active(key == item_id)
        state["busy"] = False
        changed = state["active"] != item_id
        state["active"] = item_id
        if notify and changed and on_change:
            on_change(item_id)

    def toggled(button, item_id):
        if state["busy"]:
            return
        if button.get_active():
            choose(item_id)
        elif state["active"] == item_id:          # no "none chosen" state
            state["busy"] = True
            button.set_active(True)
            state["busy"] = False

    for item in items:
        item_id, label = item[0], item[1]
        button = Gtk.ToggleButton()
        if len(item) > 2 and item[2]:
            inner = Gtk.Box(spacing=6)
            inner.pack_start(icon_image(item[2]), False, False, 0)
            inner.pack_start(Gtk.Label(label=label), False, False, 0)
            button.add(inner)
        else:
            button.set_label(label)
        button.connect("toggled", toggled, item_id)
        button.kite_item = item_id
        buttons[item_id] = button
        box.pack_start(button, False, False, 0)
    choose(state["active"], notify=False)
    box.get_active_id = lambda: state["active"]
    box.set_active_id = lambda item_id: choose(item_id, notify=False)
    return box


def search_entry(placeholder="Search"):
    entry = Gtk.SearchEntry(placeholder_text=placeholder)
    add_class(entry, "kite-pill")

    def stop(_entry):
        """Escape: the words go, then, in a dialog, the dialog (GTK's search
        field keeps the key to itself, and the dialog stayed open)."""
        top = entry.get_toplevel()
        if entry.get_text():
            entry.set_text("")
        elif isinstance(top, Gtk.Dialog):
            top.response(Gtk.ResponseType.CANCEL)
    entry.connect("stop-search", stop)
    entry.set_valign(Gtk.Align.CENTER)
    return entry


# ------------------------------------------------------------------ text --
def wrap_words(widget):
    """The label WIDGET goes on in the next line, within a word too when it has
    no space; no hyphen is put there, as it would look like part of a file's
    or a network's name."""
    widget.set_line_wrap(True)
    widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    attributes = widget.get_attributes() or Pango.AttrList()
    attributes.insert(Pango.attr_insert_hyphens_new(False))
    widget.set_attributes(attributes)
    return widget


def label(text="", *classes, wrap=False, selectable=False, xalign=0.0, ellipsize=False, lines=0):
    """A label. Words that somebody else chose (a file, a network, an app, an
    error) must never make a window wider: WRAP goes on in a new line, within a
    word too when it has no space; ELLIPSIZE keeps one line and ends it in "…";
    LINES wraps up to that many lines, then "…". Cut words have a tooltip."""
    widget = Gtk.Label(label=text, xalign=xalign)
    widget.set_halign(Gtk.Align.START if xalign == 0.0 else Gtk.Align.FILL)
    if wrap:
        wrap_words(widget)
        widget.set_max_width_chars(60)
    if lines:
        wrap_words(widget)
        widget.set_lines(lines)
        ellipsize = True
    if ellipsize:
        widget.set_ellipsize(Pango.EllipsizeMode.END)
        tooltip_when_cut(widget)
    widget.set_selectable(selectable)
    return add_class(widget, *classes)


def tooltip_when_cut(widget, text=None):
    """Give the label WIDGET a tooltip only while its text is cut short with
    "…" (checked on every new size and new text), never while it is shown
    whole. TEXT is what the tooltip says (a callable or a string); by
    default the label's own text."""
    def check(*_args):
        layout = widget.get_layout()
        cut = layout is not None and layout.is_ellipsized()
        full = (text() if callable(text) else text) or widget.get_text()
        if cut and full:
            if widget.get_tooltip_text() != full:
                widget.set_tooltip_text(full)
        elif widget.get_has_tooltip():
            widget.set_tooltip_text(None)
            widget.set_has_tooltip(False)
    widget.connect("size-allocate", check)
    widget.connect("notify::label", lambda *_a: GLib.idle_add(lambda: (check(), False)[1]))
    widget.recheck_tooltip = check
    return widget


def page_title(text, subtitle=None):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    box.pack_start(label(text, "kite-title", wrap=True), False, False, 0)
    if subtitle:
        box.pack_start(label(subtitle, "kite-subtitle", wrap=True), False, False, 0)
    return box


def section_label(text):
    return label(text, "kite-section", wrap=True)


class _PageColumn(Gtk.Box):
    """A page's column: WIDTH px wide where there is room, as narrow as its
    contents allow in a small window (it never holds the window wider)."""

    def __init__(self, width, **kwargs):
        super().__init__(**kwargs)
        self.kite_width = width

    def do_get_preferred_width(self):
        minimum, natural = Gtk.Box.do_get_preferred_width(self)
        if self.kite_width:
            natural = max(minimum, self.kite_width)
        return minimum, natural


def page(*children, width=720, margin=24, spacing=16, scroll=True):
    """A page body: its children in a column of at most WIDTH pixels, centred,
    inside a scroller."""
    column = _PageColumn(width, orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    column.set_margin_top(margin)
    column.set_margin_bottom(margin)
    column.set_margin_start(margin)
    column.set_margin_end(margin)
    for child in children:
        column.pack_start(child, False, False, 0)
    holder = Gtk.Box()
    holder.pack_start(column, True, True, 0)
    column.set_hexpand(True)
    holder.set_hexpand(True)
    holder.set_halign(Gtk.Align.FILL)
    column.set_halign(Gtk.Align.CENTER)
    if not scroll:
        holder.column = column
        return holder
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroller.set_propagate_natural_width(True)
    scroller.add(holder)
    scroller.column = column
    let_go(scroller)
    return scroller


def let_go(scroller):
    """What SCROLLER holds goes when it goes. GTK 3 only takes the content out
    of a closed window's scroller, and content whose buttons call back the
    object that keeps it is then never freed: a page, a form with its words.
    To use the content again, remove() it before the scroller is destroyed."""
    def gone(_scroller):
        child = scroller.get_child()
        if isinstance(child, Gtk.Viewport):
            child = child.get_child()
        if child is not None:
            child.destroy()
    scroller.connect("destroy", gone)
    return scroller


def menu_of(button, popover):
    """POPOVER is the menu of BUTTON (a Gtk.MenuButton) and goes with it. GTK
    only takes it off the button, and what is in it then keeps the closed
    window, with all it held, until the program ends."""
    button.set_popover(popover)
    button.connect("destroy", lambda *_: popover.destroy())


def focus_place(top):
    """Where in TOP the keyboard is: the way down to it, child by child ([]: elsewhere). With
    focus_at() a page that is made again keeps the keyboard's place, which would else be lost."""
    window = top.get_toplevel()
    widget = window.get_focus() if isinstance(window, Gtk.Window) else None
    place = []
    while widget is not None and widget is not top:
        parent = widget.get_parent()
        children = parent.get_children() if isinstance(parent, Gtk.Container) else []
        if widget not in children:
            return []
        place.insert(0, children.index(widget))
        widget = parent
    return place if widget is top else []


def focus_at(top, place):
    """The keyboard goes to PLACE of TOP (from focus_place), or near it when that is gone."""
    if not place:
        return
    widget = top
    for step in place:
        children = widget.get_children() if isinstance(widget, Gtk.Container) else []
        if not children:
            break
        widget = children[min(step, len(children) - 1)]
    while widget is not None:
        if widget.get_can_focus() and widget.is_sensitive():
            widget.grab_focus()
            return
        if widget.child_focus(Gtk.DirectionType.TAB_FORWARD) or widget is top:
            return
        widget = widget.get_parent()


# ------------------------------------------------------------ cards, rows --
class Reflow(Gtk.Container):
    """LEAD (words) and TRAIL (a switch, drop-down, slider or button) side by
    side, TRAIL at the end at its natural width, while LEAD keeps at least
    LEAD_ROOM px (or its whole width, if less); narrower, TRAIL goes under
    LEAD at its start (as Windows 11's Settings in a narrow window), so a row
    never makes a window wider than the widest of the two."""
    __gtype_name__ = "KiteReflow"
    GAP = 8                     # px between LEAD and TRAIL when stacked
    lead = trail = None         # GTK may walk the children before __init__ ends
    stacked = False

    def __init__(self, lead, trail, spacing=12, lead_room=180):
        super().__init__()
        self.set_has_window(False)
        self.spacing, self.lead_room = spacing, lead_room
        self.lead = self.trail = None
        self.stacked = False
        for child in (lead, trail):
            if child is not None:
                self.add(child)

    def do_add(self, child):
        if self.lead is None:
            self.lead = child
        elif self.trail is None:
            self.trail = child
        else:
            raise ValueError("a Reflow holds two widgets")
        child.set_parent(self)
        self.queue_resize()

    def do_remove(self, child):
        if child is self.lead:
            self.lead = None
        elif child is self.trail:
            self.trail = None
        else:
            return
        child.unparent()
        self.queue_resize()

    def do_forall(self, _include_internals, callback, *data):
        for child in (self.lead, self.trail):
            if child is not None:
                callback(child, *data)

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def _shown(self):
        return [c for c in (self.lead, self.trail) if c is not None and c.get_visible()]

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def _side_by_side(self, width):
        if len(self._shown()) < 2:
            return True
        lmin, lnat = self.lead.get_preferred_width()
        tnat = self.trail.get_preferred_width()[1]
        return width >= max(lmin, min(lnat, self.lead_room)) + self.spacing + tnat

    def do_get_preferred_width(self):
        shown = self._shown()
        if len(shown) < 2:
            return shown[0].get_preferred_width() if shown else (0, 0)
        lmin, lnat = self.lead.get_preferred_width()
        tmin, tnat = self.trail.get_preferred_width()
        return max(lmin, tmin), max(lmin, lnat) + self.spacing + tnat

    def do_get_preferred_width_for_height(self, _height):
        return self.do_get_preferred_width()

    def _widths(self, width):
        """(side by side, LEAD's width, TRAIL's width) at WIDTH."""
        tmin, tnat = self.trail.get_preferred_width()
        if self._side_by_side(width):
            trail = max(tmin, min(tnat, width - self.spacing - self.lead.get_preferred_width()[0]))
            return True, max(0, width - self.spacing - trail), trail
        return False, width, max(tmin, min(tnat, width))

    def do_get_preferred_height_for_width(self, width):
        shown = self._shown()
        if len(shown) < 2:
            if not shown:
                return 0, 0
            child = shown[0]
            return child.get_preferred_height_for_width(max(width, child.get_preferred_width()[0]))
        side, lw, tw = self._widths(width)
        lh = self.lead.get_preferred_height_for_width(max(lw, self.lead.get_preferred_width()[0]))
        th = self.trail.get_preferred_height_for_width(tw)
        if side:
            return max(lh[0], th[0]), max(lh[1], th[1])
        return lh[0] + self.GAP + th[0], lh[1] + self.GAP + th[1]

    def do_get_preferred_height(self):
        return self.do_get_preferred_height_for_width(self.do_get_preferred_width()[0])

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        shown = self._shown()
        if len(shown) < 2:
            if shown:
                shown[0].size_allocate(allocation)
            return
        side, lw, tw = self._widths(allocation.width)
        if side != (not self.stacked):
            self.stacked = not side
            ctx = self.get_style_context()
            (ctx.add_class if self.stacked else ctx.remove_class)("kite-stacked")
        lead, trail = Gdk.Rectangle(), Gdk.Rectangle()
        lead.x, lead.y = allocation.x, allocation.y
        if side:
            lead.width, lead.height = lw, allocation.height
            trail.x, trail.y = allocation.x + allocation.width - tw, allocation.y
            trail.width, trail.height = tw, allocation.height
        else:
            lh = self.lead.get_preferred_height_for_width(max(lw, self.lead.get_preferred_width()[0]))[0]
            th = max(0, allocation.height - lh - self.GAP)
            lead.width, lead.height = lw, lh
            trail.x, trail.y = allocation.x, allocation.y + lh + self.GAP
            trail.width, trail.height = tw, th
        self.lead.size_allocate(lead)
        self.trail.size_allocate(trail)


class Wrap(Gtk.Container):
    """Widgets in a line at their natural widths, from the start, going on to
    a new line where the width runs out (a row of buttons in a narrow
    window). `pack_start(child, ...)` and `add(child)` both append."""
    __gtype_name__ = "KiteWrap"
    kids = ()

    def __init__(self, spacing=8, line_spacing=8):
        super().__init__()
        self.set_has_window(False)
        self.kids = []
        self.spacing, self.line_spacing = spacing, line_spacing

    def pack_start(self, child, *_ignored):
        self.add(child)

    def do_add(self, child):
        self.kids.append(child)
        child.set_parent(self)
        self.queue_resize()

    def do_remove(self, child):
        if child in self.kids:
            self.kids.remove(child)
            child.unparent()
            self.queue_resize()

    def do_forall(self, _include_internals, callback, *data):
        for child in list(self.kids):
            callback(child, *data)

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def _shown(self):
        return [c for c in self.kids if c.get_visible()]

    def do_get_preferred_width(self):
        shown = self._shown()
        if not shown:
            return 0, 0
        sizes = [c.get_preferred_width() for c in shown]
        return (max(s[0] for s in sizes),
                sum(s[1] for s in sizes) + self.spacing * (len(shown) - 1))

    def do_get_preferred_width_for_height(self, _height):
        return self.do_get_preferred_width()

    def _lines(self, width):
        """[(height, [(child, x, w)])] for WIDTH."""
        lines, line, x, tall = [], [], 0, 0
        for child in self._shown():
            cmin, cnat = child.get_preferred_width()
            w = max(cmin, min(cnat, width))
            if line and x + self.spacing + w > width:
                lines.append((tall, line))
                line, x, tall = [], 0, 0
            cx = x + (self.spacing if line else 0)
            line.append((child, cx, w))
            x = cx + w
            tall = max(tall, child.get_preferred_height_for_width(w)[1])
        if line:
            lines.append((tall, line))
        return lines

    def do_get_preferred_height_for_width(self, width):
        lines = self._lines(width)
        h = sum(t for t, _ in lines) + self.line_spacing * max(0, len(lines) - 1)
        return h, h

    def do_get_preferred_height(self):
        return self.do_get_preferred_height_for_width(self.do_get_preferred_width()[1])

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        y = allocation.y
        for tall, line in self._lines(allocation.width):
            for child, x, w in line:
                rect = Gdk.Rectangle()
                rect.x, rect.y, rect.width, rect.height = allocation.x + x, y, w, tall
                child.size_allocate(rect)
            y += tall + self.line_spacing


class Squeezer(Gtk.Container):
    """Shows the first of its widgets that fits the width it is given, the
    others hidden: a full control while there is room, a compact one in a
    narrow window (a segmented choice that becomes a drop-down, a toolbar
    whose labels go). Its minimum width is the smallest of theirs."""
    __gtype_name__ = "KiteSqueezer"
    kids = ()

    def __init__(self, *widgets):
        super().__init__()
        self.set_has_window(False)
        self.kids = []
        self.shown_child = None
        for widget in widgets:
            self.add(widget)

    def do_add(self, child):
        self.kids.append(child)
        child.set_parent(self)
        self.queue_resize()

    def do_remove(self, child):
        if child in self.kids:
            self.kids.remove(child)
            child.unparent()
            self.queue_resize()

    def do_forall(self, _include_internals, callback, *data):
        for child in list(self.kids):
            callback(child, *data)

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def _shown(self):
        return [c for c in self.kids if c.get_visible()]

    def pick(self, width):
        shown = self._shown()
        for child in shown:
            if child.get_preferred_width()[0] <= width:
                return child
        return shown[-1] if shown else None

    def do_get_preferred_width(self):
        shown = self._shown()
        if not shown:
            return 0, 0
        return min(c.get_preferred_width()[0] for c in shown), shown[0].get_preferred_width()[1]

    def do_get_preferred_width_for_height(self, _height):
        return self.do_get_preferred_width()

    def do_get_preferred_height_for_width(self, width):
        child = self.pick(width)
        if child is None:
            return 0, 0
        return child.get_preferred_height_for_width(max(width, child.get_preferred_width()[0]))

    def do_get_preferred_height(self):
        # asked without a width (a GtkHeaderBar does): room for the tallest
        # of them, so whichever is shown is never squashed
        shown = self._shown()
        if not shown:
            return 0, 0
        heights = [c.get_preferred_height() for c in shown]
        return max(h[0] for h in heights), max(h[1] for h in heights)

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        chosen = self.pick(allocation.width)
        for child in self.kids:
            child.set_child_visible(child is chosen)
        if chosen is not None:
            chosen.size_allocate(allocation)
        self.shown_child = chosen


def choice_or_list(group, items):
    """A pill_group (GROUP, made from ITEMS) that turns into a drop-down of the
    same choices when its window is too narrow for it. Returns a Squeezer
    that answers get_active_id / set_active_id as the group does."""
    combo = Gtk.ComboBoxText()
    add_class(combo, "kite-drop")
    combo.set_valign(Gtk.Align.CENTER)
    combo.set_halign(group.get_halign())
    for item in items:
        combo.append(str(item[0]), item[1])
    ids = {str(item[0]): item[0] for item in items}
    busy = {"on": False}
    group_set = group.set_active_id

    def to_combo(item_id):
        busy["on"] = True
        combo.set_active_id(str(item_id))
        busy["on"] = False

    def from_combo(_combo):
        if busy["on"] or combo.get_active_id() is None:
            return
        item_id = ids[combo.get_active_id()]
        # click the group's own button: its on_change runs as for a click there
        group.foreach(lambda b: b.set_active(True) if getattr(b, "kite_item", None) == item_id else None)

    def set_both(item_id):
        group_set(item_id)
        to_combo(item_id)

    to_combo(group.get_active_id())
    combo.connect("changed", from_combo)
    group.foreach(lambda b: b.connect("toggled", lambda btn: to_combo(btn.kite_item) if btn.get_active() else None))
    squeezer = Squeezer(group, combo)
    squeezer.set_halign(group.get_halign())
    squeezer.set_valign(group.get_valign())
    squeezer.get_active_id = group.get_active_id
    squeezer.set_active_id = set_both
    group.set_active_id = set_both
    squeezer.group, squeezer.combo = group, combo
    return squeezer


def wheel_scrolls_page(widget):
    """The wheel (or two fingers) over a slider, number box or drop-down in
    WIDGET scrolls the page it is in. GTK 3 changes the value instead: a
    setting changed unseen while somebody scrolled past it. Where nothing
    scrolls, the wheel goes on changing the value, and in a number box that
    somebody clicked or typed in. init() does this for every control the
    program makes (_wheel_for_all)."""
    def wheel(control, event):
        if event.type != Gdk.EventType.SCROLL:
            return False
        if isinstance(control, Gtk.SpinButton) and control.has_focus() and getattr(control, "kite_used", False):
            return False
        part = control.get_parent()
        while part is not None:                 # (a box that shows all it has may lie in a page that scrolls)
            if isinstance(part, Gtk.ScrolledWindow) and part.get_policy()[1] != Gtk.PolicyType.NEVER:
                adjustment = part.get_vadjustment()
                if adjustment.get_upper() > adjustment.get_page_size():
                    part.event(event)
                    return True
            part = part.get_parent()
        return False

    def inside(part):                               # a drop-down's button takes the wheel
        take(part)
        if isinstance(part, Gtk.Container):
            part.forall(inside)

    def take(part):
        if not getattr(part, "kite_wheel", False):
            part.kite_wheel = True
            part.connect("scroll-event", wheel)

    if isinstance(widget, (Gtk.Scale, Gtk.SpinButton)):
        take(widget)
        if isinstance(widget, Gtk.SpinButton):      # (the keyboard's place on a page that just opened is no use of it)
            for signal, used in (("button-press-event", True), ("key-press-event", True), ("focus-out-event", False)):
                widget.connect(signal, _used, used)
    elif isinstance(widget, Gtk.ComboBox):
        inside(widget)
    elif isinstance(widget, Gtk.Container):
        widget.foreach(wheel_scrolls_page)


def _used(control, _event, used):
    control.kite_used = used
    return False


def _wheel_for_all():
    """wheel_scrolls_page for every slider, number box and drop-down from now on, as each is made (GObject's
    emission hooks would run for every widget under the pointer at each step of the wheel)."""
    if getattr(Gtk.Scale, "kite_wheel_all", False):
        return
    Gtk.Scale.kite_wheel_all = True

    def wrap(kind, name):
        made = getattr(kind, name)
        if name == "__init__":
            def init(self, *args, **kwargs):
                made(self, *args, **kwargs)
                wheel_scrolls_page(self)
            kind.__init__ = init
        else:
            def new(*args, **kwargs):
                control = made(*args, **kwargs)
                wheel_scrolls_page(control)
                return control
            setattr(kind, name, staticmethod(new))
    for kind in (Gtk.Scale, Gtk.SpinButton, Gtk.ComboBox, Gtk.ComboBoxText):
        for name in ("__init__", "new", "new_with_range", "new_with_entry", "new_with_model", "new_with_model_and_entry"):
            if name in kind.__dict__ or (name == "__init__" and kind is not Gtk.ComboBoxText):
                wrap(kind, name)


class Row(Gtk.ListBoxRow):
    """A card row: icon, title and subtitle on the left, a control on the
    right. With ON_ACTIVATE the whole row is clickable."""

    def __init__(self, title, subtitle=None, icon=None, control=None, on_activate=None, icon_size=20):
        super().__init__()
        self.on_activate = on_activate
        self.set_activatable(on_activate is not None)
        self.set_selectable(False)
        # Tab stops only where something happens: a row that does nothing
        # itself is skipped (its control, if any, still takes the focus).
        self.set_can_focus(on_activate is not None)
        box = Gtk.Box(spacing=12)
        add_class(box, "kite-row")
        if icon is not None:
            image = icon if isinstance(icon, Gtk.Widget) else icon_image(icon, icon_size)
            image.set_valign(Gtk.Align.CENTER)
            box.pack_start(image, False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.set_valign(Gtk.Align.CENTER)
        # a long title goes on in a second line and a third, then "…"
        self.title = label(title, "kite-row-title", lines=3)
        # a control beside it may shrink the title, but never to a bare "..."
        self.title.set_width_chars(min(len(title or ""), 14))
        text.pack_start(self.title, False, False, 0)
        self.subtitle = label(subtitle or "", "kite-row-subtitle", wrap=True)
        self.subtitle.set_no_show_all(not subtitle)
        text.pack_start(self.subtitle, False, False, 0)
        if control is not None:
            control.set_valign(Gtk.Align.CENTER)
            # in a narrow window the control goes under the words (Reflow)
            box.pack_start(Reflow(text, control), True, True, 0)
        else:
            box.pack_start(text, True, True, 0)
        if control is None and on_activate is not None:
            box.pack_end(icon_image("go-next-symbolic"), False, False, 0)
        self.control = control
        if control is not None:
            wheel_scrolls_page(control)
        self._name_control()
        self.add(box)

    def _name_control(self):
        """A switch, slider or drop-down shows no words of its own: a screen
        reader calls it by the row's title."""
        if isinstance(self.control, (Gtk.Switch, Gtk.Scale, Gtk.ComboBox, Gtk.SpinButton)):
            accessible = self.control.get_accessible()
            if accessible is not None and not accessible.get_name():
                accessible.set_name(self.title.get_text())

    def set_subtitle(self, text):
        self.subtitle.set_text(text or "")
        self.subtitle.set_visible(bool(text))


class Card(Gtk.ListBox):
    """A white rounded box of rows with hair lines between them."""

    def __init__(self):
        super().__init__()
        add_class(self, "kite-card")
        self.set_selection_mode(Gtk.SelectionMode.NONE)
        self.connect("row-activated", self._activated)

    @staticmethod
    def _activated(_box, row):
        if getattr(row, "on_activate", None):
            row.on_activate()

    def add_row(self, row):
        self.add(row)
        return row

    def do_focus(self, direction):
        """Tab goes through the rows that do something and the rows'
        controls. GtkListBox gives the focus to a row and stops there, also
        at one that cannot take it (a row that does nothing itself): Tab
        never got past the first of those. A card where every row takes the
        focus keeps GtkListBox's way (one stop, then the arrows)."""
        rows = [r for r in self.get_children() if r.get_visible() and r.get_sensitive()]
        if all(r.get_can_focus() for r in rows):
            return Gtk.ListBox.do_focus(self, direction)
        back = direction in (Gtk.DirectionType.TAB_BACKWARD, Gtk.DirectionType.UP, Gtk.DirectionType.LEFT)
        if back:
            rows.reverse()
        here = self.get_focus_child()
        for row in rows[rows.index(here):] if here in rows else rows:
            on_row, was_here = row.has_focus(), row is here
            if not back and not on_row and not was_here and row.get_can_focus():
                row.grab_focus()
                return True
            child = row.get_child()
            if child is not None and not (back and on_row) and child.child_focus(direction):
                return True
            if back and not on_row and row.get_can_focus():
                row.grab_focus()
                return True
        return False

    def clear(self):
        for child in self.get_children():
            self.remove(child)


class SideList(Gtk.ListBox):
    """The list of pages beside a window's content: one stop for Tab, the arrows go from page to page.
    A Gtk.ListBox takes Tab through its rows, and each row it reaches opens its page: the keyboard
    never got into any page but the last."""

    def __init__(self):
        super().__init__()
        add_class(self, "kite-sidebar")
        self.set_selection_mode(Gtk.SelectionMode.SINGLE)

    def do_focus(self, direction):
        if direction not in (Gtk.DirectionType.TAB_FORWARD, Gtk.DirectionType.TAB_BACKWARD):
            return Gtk.ListBox.do_focus(self, direction)
        if self.get_focus_child() is not None:
            return False
        rows = [r for r in self.get_children() if r.get_visible() and r.get_sensitive() and r.get_can_focus()]
        row = self.get_selected_row()
        if row not in rows:
            row = rows[0] if rows else None
        if row is not None:
            row.grab_focus()
        return row is not None


def card_box(child, padding=14):
    """A card around any widget (not a list of rows)."""
    frame = Gtk.Box()
    add_class(frame, "kite-card")
    child.set_margin_top(padding)
    child.set_margin_bottom(padding)
    child.set_margin_start(padding)
    child.set_margin_end(padding)
    frame.pack_start(child, True, True, 0)
    return frame


def empty_state(icon, title, text=None, button=None):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    add_class(box, "kite-empty")
    box.set_valign(Gtk.Align.CENTER)
    box.set_halign(Gtk.Align.CENTER)
    box.set_margin_top(32)
    box.set_margin_bottom(32)
    box.pack_start(icon_image(icon, 48), False, False, 0)
    box.set_margin_start(16)
    box.set_margin_end(16)
    # wrapped and centred, line by line: a narrow window never cuts them
    heading = label(title, "kite-empty-title", wrap=True, xalign=0.5)
    heading.set_justify(Gtk.Justification.CENTER)
    box.pack_start(heading, False, False, 0)
    if text:
        words = label(text, "kite-muted", wrap=True, xalign=0.5)
        words.set_justify(Gtk.Justification.CENTER)
        box.pack_start(words, False, False, 0)
    if button is not None:
        button.set_halign(Gtk.Align.CENTER)
        button.set_margin_top(8)
        box.pack_start(button, False, False, 0)
    return box


def banner(text, kind=None, button=None):
    """A soft rounded note across a page. KIND: None, "warning" or "error"."""
    box = Gtk.Box(spacing=12)
    add_class(box, "kite-banner", kind)
    words = label(text, wrap=True)
    if button is not None:                      # under the words in a narrow window
        button.set_valign(Gtk.Align.CENTER)
        box.pack_start(Reflow(words, button), True, True, 0)
    else:
        box.pack_start(words, True, True, 0)
    return box


# ---------------------------------------------------------------- dialogs --
def dialog_look(dialog):
    """One dialog pattern for every KiteOS app (A4-10), as Windows 11's:
    no title strip (the title is the first line of the dialog), title and
    text left-aligned, the buttons at the right of a footer band, 8 px
    corners all round. Call before the dialog is shown."""
    add_class(dialog, "kite-dialog")
    if not isinstance(dialog, Gtk.MessageDialog) and not dialog.get_realized():
        header = dialog.get_header_bar() if hasattr(dialog, "get_header_bar") else None
        if header is None and dialog.get_titlebar() is None:
            strip = Gtk.Box()                    # an empty title bar: no strip is drawn
            strip.set_size_request(-1, 0)
            add_class(strip, "kite-dialog-strip")
            dialog.set_titlebar(strip)
    if isinstance(dialog, Gtk.MessageDialog):
        for child in dialog.get_message_area().get_children():
            if isinstance(child, Gtk.Label):
                child.set_xalign(0.0)
                child.set_halign(Gtk.Align.FILL)
                child.set_justify(Gtk.Justification.LEFT)
                child.set_max_width_chars(56)
                # a file's name without a space goes on in the next line too
                wrap_words(child)
    area = dialog.get_action_area() if hasattr(dialog, "get_action_area") else None
    if isinstance(area, Gtk.ButtonBox):
        area.set_layout(Gtk.ButtonBoxStyle.END)
        area.set_homogeneous(False)
        area.set_spacing(8)
        dialog.connect("show", _footer_to_edges, area)
    return dialog


def _footer_to_edges(dialog, footer):
    """GTK 3 keeps the buttons inside the content box, so the margins an app
    gives that box would inset the footer band: move them onto the other
    children, once, so the band runs to the dialog's edges."""
    if getattr(dialog, "kite_spread", False):
        return
    dialog.kite_spread = True
    box = dialog.get_content_area()
    border = box.get_border_width()
    top, bottom = box.get_margin_top() + border, box.get_margin_bottom() + border
    start, end = box.get_margin_start() + border, box.get_margin_end() + border
    if not (top or bottom or start or end):
        return
    box.set_border_width(0)
    for side in ("top", "bottom", "start", "end"):
        getattr(box, "set_margin_" + side)(0)
    kids = [c for c in box.get_children() if c is not footer and c is not footer.get_parent()]
    for child in kids:
        child.set_margin_start(child.get_margin_start() + start)
        child.set_margin_end(child.get_margin_end() + end)
    if kids:
        kids[0].set_margin_top(kids[0].get_margin_top() + top)
        kids[-1].set_margin_bottom(kids[-1].get_margin_bottom() + bottom)


def confirm(parent, title, text=None, ok="OK", cancel="Cancel", destructive=False, careful=False):
    """Ask; True when the person chose OK. CAREFUL: Enter alone means Cancel."""
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
                               text=title, secondary_text=text)
    dialog.add_button(cancel, Gtk.ResponseType.CANCEL)
    button = dialog.add_button(ok, Gtk.ResponseType.OK)
    add_class(button, "destructive-action" if destructive else "suggested-action")
    dialog.set_default_response(Gtk.ResponseType.CANCEL if destructive or careful else Gtk.ResponseType.OK)
    dialog_look(dialog)
    if destructive:
        # The second press of a double click on the question before lands on this one's button, which comes up at the
        # same place: "Move to Trash" twice deleted a picture for ever.
        button.set_sensitive(False)
        wait = GLib.timeout_add(HOLD_OFF_MS, lambda: (button.set_sensitive(True), False)[1])
        dialog.connect("destroy", lambda *_: GLib.source_remove(wait) if not button.get_sensitive() else None)
    answer = dialog.run()
    dialog.destroy()
    return answer == Gtk.ResponseType.OK


HOLD_OFF_MS = 700               # before a button that cannot be undone takes a press


def confirm_replace(parent, asked, target):
    """After a Save dialog: True when TARGET may be written. The dialog asked
    about replacing ASKED, the name as typed; when the app gave it another
    ending since and that file is there, it has not been asked about yet."""
    if target == asked or not os.path.lexists(target):
        return True
    return confirm(parent, "Replace “%s”?" % os.path.basename(target), "A file with that name is already there.",
                   ok="Replace", destructive=True)


def message(parent, title, text=None, error=False):
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True,
                               message_type=Gtk.MessageType.ERROR if error else Gtk.MessageType.INFO,
                               buttons=Gtk.ButtonsType.CLOSE, text=title, secondary_text=text)
    dialog_look(dialog)
    dialog.run()
    dialog.destroy()


def ask_text(parent, title, text=None, value="", ok="OK", placeholder=None, password=False, multiline=False):
    """Ask for one line of text (MULTILINE: several, Enter starts a new line
    and Ctrl+Enter is OK); None when cancelled. Enter in a one-line field
    presses OK itself (a MessageDialog's default response is not always
    reached from the field)."""
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.OTHER,
                               text=title, secondary_text=text)
    if multiline:
        return _ask_lines(dialog, value, ok, placeholder)
    entry = Gtk.Entry(text=value, activates_default=False, visibility=not password)
    entry.connect("activate", lambda *_: dialog.response(Gtk.ResponseType.OK))
    add_class(entry, "kite-field")
    if password:
        # an eye to see what was typed, as Windows has (A4-37)
        entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "view-reveal-symbolic")
        entry.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, "Show the password")

        def eye(e, _pos, _event):
            shown = not e.get_visibility()
            e.set_visibility(shown)
            e.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY,
                                      "view-conceal-symbolic" if shown else "view-reveal-symbolic")
            e.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY,
                                    "Hide the password" if shown else "Show the password")
        entry.connect("icon-press", eye)
    if placeholder:
        entry.set_placeholder_text(placeholder)
    dialog.get_message_area().pack_end(entry, False, False, 0)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    add_class(dialog.add_button(ok, Gtk.ResponseType.OK), "suggested-action")
    dialog.set_default_response(Gtk.ResponseType.OK)
    dialog_look(dialog)
    dialog.show_all()
    answer = dialog.run()
    result = entry.get_text() if answer == Gtk.ResponseType.OK else None
    dialog.destroy()
    return result


def lines_field(scroller, view):
    """SCROLLER with VIEW (several lines of text) in it as a field: its frame
    shows the focus as an entry's does. GTK 3's style sheets cannot see that
    the view inside has it."""
    add_class(scroller, "kite-field", "kite-field-lines")
    context = scroller.get_style_context()
    view.connect("focus-in-event", lambda *_: context.add_class("kite-has-focus"))
    view.connect("focus-out-event", lambda *_: context.remove_class("kite-has-focus"))
    return scroller


def _ask_lines(dialog, value, ok, placeholder):
    view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
    view.set_left_margin(8)
    view.set_right_margin(8)
    view.set_top_margin(6)
    view.set_bottom_margin(6)
    view.get_buffer().set_text(value or "")
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    lines_field(scroller, view)
    scroller.set_size_request(360, 110)
    scroller.add(view)
    if placeholder:
        view.set_tooltip_text(placeholder)

    def key(_w, event):
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and event.state & Gdk.ModifierType.CONTROL_MASK:
            dialog.response(Gtk.ResponseType.OK)
            return True
        return False
    view.connect("key-press-event", key)
    dialog.get_message_area().pack_end(scroller, True, True, 0)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    button = dialog.add_button(ok, Gtk.ResponseType.OK)
    add_class(button, "suggested-action")
    button.set_tooltip_text("Ctrl+Enter")
    dialog_look(dialog)
    dialog.show_all()
    view.grab_focus()
    answer = dialog.run()
    buf = view.get_buffer()
    result = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False) if answer == Gtk.ResponseType.OK else None
    dialog.destroy()
    return result


def tap_types(_widget):
    """A tap anywhere on WIDGET means writing (a terminal's grid): on a phone it
    brings the keyboard. Here the keyboard has a button in the tray."""


# What a key is called, where GTK's name for it is not the one on the keys and in KiteOS's sentences
KEY_NAMES = {"Return": "Enter", "KP_Enter": "Enter", "ISO_Enter": "Enter", "Escape": "Esc", "BackSpace": "Backspace",
             "space": "Space", "Page_Up": "Page Up", "Page_Down": "Page Down", "Prior": "Page Up", "Next": "Page Down",
             "KP_Delete": "Delete", "plus": "+", "minus": "\u2212", "equal": "=", "comma": ",", "period": "."}


def key_text(key, mods=0):
    """"Ctrl+Shift+N", "Alt+Enter" for a keyval and its modifiers: Ctrl first, as it is written everywhere."""
    names = [name for mask, name in ((Gdk.ModifierType.CONTROL_MASK, "Ctrl"), (Gdk.ModifierType.MOD1_MASK, "Alt"),
                                     (Gdk.ModifierType.SHIFT_MASK, "Shift"), (Gdk.ModifierType.SUPER_MASK, "Super")) if mods & mask]
    name = Gdk.keyval_name(key) or ""
    sign = Gdk.keyval_to_unicode(key)
    name = KEY_NAMES.get(name) or (chr(sign).upper() if sign > 32 and sign != 127 else name.replace("_", " "))
    return "+".join(names + [name])


def menu_keys(menu):
    """The keys in a menu made from a model (Gtk.Menu.new_from_model) and in its submenus in KiteOS's words (key_text):
    GTK 3 says "Shift+Ctrl+1" and "Return". Each moves from the item's GtkAccelLabel to a plain label at its right
    (class kite-menu-key)."""
    for child in menu.get_children():
        if not isinstance(child, Gtk.MenuItem):
            continue
        if child.get_submenu() is not None:
            menu_keys(child.get_submenu())
        box = child.get_child()
        for label in box.get_children() if isinstance(box, Gtk.Box) else ():
            key, mods = label.get_accel() if isinstance(label, Gtk.AccelLabel) else (0, 0)
            if not key:
                continue
            label.set_accel(0, 0)
            # GtkModelMenuItem packs its label at the box's end: the name
            # keeps the room on the left, the key goes after it
            for part in box.get_children():
                box.child_set_property(part, "pack-type", Gtk.PackType.START)
                if isinstance(part, Gtk.Image):
                    box.reorder_child(part, 0)
            box.child_set_property(label, "expand", True)
            label.set_xalign(0.0)
            shown = Gtk.Label(label=key_text(key, mods), xalign=1.0)
            add_class(shown, "kite-menu-key")
            box.pack_end(shown, False, False, 0)
            shown.show()
    return menu


def popup_menu(widget, event, items):
    """The KiteOS context menu at the pointer, as Files and Music show it.
    ITEMS: (label, callback, enabled[, icon name[, key hint]]) tuples, None
    for a line between groups. A disabled entry stays in place, greyed. The
    menu is destroyed once it closes."""
    menu = Gtk.Menu()
    add_class(menu, "kite-menu", "kite-context-menu")
    any_icon = any(item and len(item) > 3 and item[3] for item in items)
    last_was_line = True
    for item in items:
        if item is None:
            if not last_was_line:
                menu.append(Gtk.SeparatorMenuItem())
            last_was_line = True
            continue
        text, callback, enabled = item[:3]
        icon = item[3] if len(item) > 3 else None
        hint = item[4] if len(item) > 4 else None
        entry = Gtk.MenuItem()
        row = Gtk.Box(spacing=10)
        if any_icon:
            image = icon_image(icon) if icon else Gtk.Box()
            image.set_size_request(16, 16)
            row.pack_start(image, False, False, 0)
        row.pack_start(short_words(label(text), MENU_CHARS), True, True, 0)
        if hint:
            row.pack_end(label(hint, "kite-muted", "kite-menu-key"), False, False, 0)
        entry.add(row)
        entry.set_sensitive(bool(enabled))
        entry.connect("activate", lambda *_a, cb=callback: cb())
        menu.append(entry)
        last_was_line = False
    kids = menu.get_children()
    if kids and isinstance(kids[-1], Gtk.SeparatorMenuItem):
        menu.remove(kids[-1])
    menu.attach_to_widget(widget, None)
    menu.connect("deactivate", lambda m: GLib.idle_add(m.destroy))
    menu.show_all()
    if event is None or event.type in (Gdk.EventType.KEY_PRESS, Gdk.EventType.KEY_RELEASE):
        menu.popup_at_widget(widget, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, event)     # from the keyboard
    else:
        menu.popup_at_pointer(event)
    return menu


# ---------------------------------------------------------------- avatars --
ACCOUNT_ICONS = "/var/lib/AccountsService/icons"


def avatar_file(home=None, name=None):
    """The picture file of an account, or None: ~/.face first (the account
    itself can read it), else the copy AccountsService keeps for the login
    screen. HOME and NAME default to this program's own account."""
    home = home if home is not None else os.path.expanduser("~")
    name = name or GLib.get_user_name()
    for path in ((os.path.join(home, ".face") if home else None),
                 os.path.join(os.environ.get("KITE_ACCOUNT_ICONS", ACCOUNT_ICONS), name)):
        try:
            if path and os.path.isfile(path) and os.access(path, os.R_OK) and os.path.getsize(path) > 0:
                return path
        except OSError:
            pass
    return None


def draw_avatar(cr, size, widget, pixbuf=None):
    """An account picture in a circle of SIZE px at (0, 0): PIXBUF (square,
    any size) when there is one, else KiteOS's one default picture for
    everyone (A1-12): a head and shoulders in the accent colour on a pale
    disc of it, the same on the login screen, the lock screen, Start and
    Settings. Colours come from WIDGET's theme, never a fixed blue."""
    r = size / 2.0
    cr.save()
    cr.arc(r, r, r, 0, 2 * math.pi)
    cr.clip()
    if pixbuf is not None:
        scale = size / float(max(1, pixbuf.get_width()))
        cr.scale(scale, scale)
        Gdk.cairo_set_source_pixbuf(cr, pixbuf, 0, 0)
        cr.paint()
        cr.restore()
        return
    found, accent = widget.get_style_context().lookup_color("theme_selected_bg_color")
    red, green, blue = (accent.red, accent.green, accent.blue) if found else (0.1, 0.45, 0.91)
    cr.set_source_rgb(0.86 + 0.14 * red, 0.86 + 0.14 * green, 0.86 + 0.14 * blue)
    cr.paint()
    cr.set_source_rgb(red, green, blue)
    cr.arc(r, size * 0.40, size * 0.17, 0, 2 * math.pi)      # head
    cr.fill()
    cr.arc(r, size * 1.02, size * 0.36, 0, 2 * math.pi)      # shoulders
    cr.fill()
    cr.restore()


def square_pixbuf(pixbuf, px):
    """The middle square of PIXBUF scaled to PX x PX."""
    w, h = pixbuf.get_width(), pixbuf.get_height()
    side = min(w, h)
    sub = pixbuf.new_subpixbuf((w - side) // 2, (h - side) // 2, side, side)
    return sub.scale_simple(px, px, GdkPixbuf.InterpType.BILINEAR)


class Avatar(Gtk.DrawingArea):
    """An account picture in a circle; KiteOS's default picture without one.
    `set_file(path or None)` (a broken file shows the default),
    `set_pixbuf(pixbuf or None)`. Sharp on a 2x screen."""

    def __init__(self, size, path=None):
        super().__init__()
        self.size = size
        self.pixbuf = None
        self.set_size_request(size, size)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        add_class(self, "kite-avatar")
        self.connect("draw", lambda _w, cr: draw_avatar(cr, self.size, self, self.pixbuf) or False)
        if path:
            self.set_file(path)

    def set_file(self, path):
        pixbuf = None
        if path:
            try:
                px = self.size * max(1, self.get_scale_factor())
                image = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, px * 2, px * 2, True)
                if min(image.get_width(), image.get_height()) < px:
                    image = GdkPixbuf.Pixbuf.new_from_file(path)
                pixbuf = square_pixbuf(image, px)
            except Exception:                   # not a picture: the default one
                pixbuf = None
        self.pixbuf = pixbuf
        self.queue_draw()

    def set_pixbuf(self, pixbuf):
        if pixbuf is not None:
            pixbuf = square_pixbuf(pixbuf, self.size * max(1, self.get_scale_factor()))
        self.pixbuf = pixbuf
        self.queue_draw()


def round_choice(widget, size, tooltip=None):
    """One item of a round picker (account pictures, colour swatches): a
    FlowBoxChild holding WIDGET (SIZE px, round) inside a ring box, for a
    FlowBox with the class "kite-round-picker" (kite-ui.css). Mark the
    chosen one with the class "kite-chosen" on the child. TOOLTIP only for
    what cannot be read off the picture (a colour's name), not a picture's."""
    ring = Gtk.Box()
    add_class(ring, "kite-round-choice")
    ring.set_halign(Gtk.Align.CENTER)
    ring.set_valign(Gtk.Align.CENTER)
    widget.set_halign(Gtk.Align.CENTER)
    widget.set_valign(Gtk.Align.CENTER)
    ring.pack_start(widget, False, False, 0)
    side = size + 2 * (2 + 3)                       # padding 2 px + ring 3 px on each side
    ring.set_size_request(side, side)
    child = Gtk.FlowBoxChild()
    child.set_halign(Gtk.Align.CENTER)
    child.add(ring)
    if tooltip:
        child.set_tooltip_text(tooltip)
    return child


# ------------------------------------------------------------------ work --
def run_async(work, done=None, failed=None):
    """Run WORK() off the main loop; then DONE(result) or FAILED(exception)
    on the main loop. For anything slow: D-Bus calls, subprocesses, disk."""
    def runner():
        try:
            result = work()
        except Exception as e:                         # handed to the caller, never lost
            if failed is not None:              # once, whatever it returns
                GLib.idle_add(lambda error: (failed(error), False)[1], e)
            else:
                print("kiteui.run_async: %s" % e)
            return
        if done is not None:
            GLib.idle_add(lambda: (done(result), False)[1])
    threading.Thread(target=runner, daemon=True).start()


def format_size(n):
    """Bytes as people read them: 0 B, 942 B, 1.5 KB, 12 MB, 3.4 GB."""
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            if unit == "B":
                return "%d B" % n
            return ("%.1f %s" % (n, unit)) if n < 10 else ("%d %s" % (round(n), unit))
        n /= 1000.0
    return "%d TB" % n


# ------------------------------------------------------------ title tabs --
# Tabs in the title bar, one look and one behaviour for Files, Terminal and
# Text Editor (owner, 2026-12-02; A4-17, A5-14), as in Windows 11's File
# Explorer, Terminal and Notepad: each tab an icon, its name and a close
# button (on the chosen tab and under the pointer), a "+" after the last
# tab, the caption buttons at the right end of the bar.
#
# Tabs are as wide as TAB_MAX while they fit, narrower (down to TAB_MIN, the
# name shortened) when there are many; the chosen tab never goes under
# TAB_ACTIVE_MIN, so it keeps the most of its name (A4-6); only the chosen
# tab and the one under the pointer give room to a close button, as Edge
# does. Past that the row scrolls: arrows at its ends show that tabs are
# hidden and scroll it, and the chosen tab is kept in view. The chosen tab is
# the colour of what is under the title bar (set_layer) and runs into it,
# with Windows' small curves at its foot; the others are only text on the
# bar until the pointer is over them. A tab with unsaved changes shows a dot
# where its close button goes, the close button again under the pointer (as
# Notepad). Middle-click closes a tab, a drag along the row reorders, and a
# right-click asks the window for a menu. The order and the keys are
# kitetabs' (GTK-free, tested).
TAB_MIN, TAB_MAX = 96, 216
TAB_ACTIVE_MIN = 130            # (150 until 2026-12-12: a 360 px window's title bar)
TAB_TARGET = "application/x-kite-tab"
URI_TARGET = "text/uri-list"
TAB_HOVER_OPEN_MS = 700
TAB_DRAG_ROOM = 48
TAB_DRAG_ROOM_NARROW = 8        # ... what is left of it in a narrow window


class _Room(Gtk.Box):
    """Empty room WIDTH px wide that a narrow window may take down to SMALLEST."""

    def __init__(self, width, smallest):
        super().__init__()
        self.width, self.smallest = width, smallest

    def do_get_preferred_width(self):
        return self.smallest, self.width
_layer_ids = iter(range(1, 1 << 30))


class TitleTab(Gtk.EventBox):
    """One tab. Asks for TAB_MIN (TAB_ACTIVE_MIN when chosen) .. TAB_MAX
    whatever its name, so that the tabs share the width alike."""

    def __init__(self, strip, tab):
        super().__init__()
        self.strip = strip
        self.tab = tab
        self.modified = False
        self.set_visible_window(False)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        outer = Gtk.Box()
        add_class(outer, "kite-title-tab")
        self.outer = outer
        foot_l, foot_r = Gtk.Box(), Gtk.Box()
        add_class(foot_l, "kite-title-tab-foot", "left")
        add_class(foot_r, "kite-title-tab-foot", "right")
        for foot in (foot_l, foot_r):
            foot.set_valign(Gtk.Align.END)
        body = Gtk.Box(spacing=8)
        add_class(body, "kite-title-tab-body")
        self.icon = icon_image("text-x-generic-symbolic", 16)
        self.icon.set_no_show_all(True)
        self.label = Gtk.Label(xalign=0.0)
        self.label.set_ellipsize(Pango.EllipsizeMode.END)
        self.label.set_width_chars(1)
        self.full_name = ""
        tooltip_when_cut(self.label, lambda: self.full_name)
        # The close button and the unsaved dot share one slot, so the name
        # does not move when one takes the other's place.
        slot = Gtk.Box()
        slot.set_valign(Gtk.Align.CENTER)
        self.close = Gtk.Button()
        self.close.add(icon_image("window-close-symbolic", 16))
        self.close.set_relief(Gtk.ReliefStyle.NONE)
        self.close.set_focus_on_click(False)
        self.close.set_can_focus(False)
        self.close.set_valign(Gtk.Align.CENTER)
        self.close.set_tooltip_text(strip.close_tooltip)
        add_class(self.close, "kite-title-tab-close")
        self.close.connect("clicked", lambda *_: strip.on_close(self.tab))
        self.close.set_no_show_all(True)
        self.close.get_child().show()
        self.dot = Gtk.Box()
        add_class(self.dot, "kite-title-tab-dot")
        self.dot.set_halign(Gtk.Align.CENTER)
        self.dot.set_valign(Gtk.Align.CENTER)
        self.dot_slot = Gtk.Box()
        add_class(self.dot_slot, "kite-title-tab-dot-slot")
        self.dot_slot.set_center_widget(self.dot)
        self.dot_slot.set_no_show_all(True)
        self.dot.show()
        slot.pack_start(self.close, False, False, 0)
        slot.pack_start(self.dot_slot, False, False, 0)
        body.pack_start(self.icon, False, False, 0)
        body.pack_start(self.label, True, True, 0)
        body.pack_end(slot, False, False, 0)
        outer.pack_start(foot_l, False, False, 0)
        outer.pack_start(body, True, True, 0)
        outer.pack_start(foot_r, False, False, 0)
        self.add(outer)

        # Drag to reorder (registered before our own press handler, which
        # must not stop GTK seeing the start of a drag). A finger (the
        # owner's rule, 2026-12-07; kitetouch's gate goes first, so its
        # handlers run before the drag source's):
        #   touch and move at once   moves the WINDOW (the tab is in the
        #                            title bar), and selects nothing
        #   a quick tap              selects the tab (on the lift)
        #   touch and hold           on the chosen tab: grabs it (it flashes,
        #                            the CSS class "grabbed"), and a slide
        #                            then drags it (along the row, or out to
        #                            a window of its own); on another tab:
        #                            only chooses it (a slide then moves the
        #                            window); held and lifted: the
        #                            compositor's right click (the menu)
        # GtkWindow's own title-bar drag would move the window for any
        # slide past 5 px, also after the hold; for a finger on a tab it is
        # kept out (_touch_block, below) and the window is moved here, only
        # for a slide past the slop before the hold (_move_window).
        self._touch_block = Gtk.GestureDrag.new(self)
        self._touch_block.set_touch_only(True)
        self._touch_block.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        kitetouch.hold_gate(self, on_hold=lambda _i: self.set_grabbed(True),
                            on_unhold=lambda _i: self.set_grabbed(False),
                            is_selected=lambda _i: self.is_active(),
                            select=lambda _i: self._touch_select(),
                            on_stray=lambda _i, press, event: self._move_window(press, event))
        kitetouch.safe_drag(self)
        self.drag_source_set(Gdk.ModifierType.BUTTON1_MASK,
                             [Gtk.TargetEntry.new(TAB_TARGET, Gtk.TargetFlags.SAME_APP, 1)],
                             Gdk.DragAction.MOVE)
        self.connect("drag-begin", self._drag_begin)
        self.connect("drag-data-get", self._drag_get)
        self.connect("drag-failed", self._drag_failed)
        self._refused = False
        targets = [Gtk.TargetEntry.new(TAB_TARGET, Gtk.TargetFlags.SAME_APP, 1)]
        if strip.accept_files:
            targets.append(Gtk.TargetEntry.new(URI_TARGET, 0, 0))
        self.drag_dest_set(Gtk.DestDefaults.ALL, targets, Gdk.DragAction.COPY | Gdk.DragAction.MOVE)
        self.connect("drag-data-received", self._drag_received)
        self.connect("drag-motion", self._drag_motion)
        self.connect("drag-leave", self._drag_leave)
        self._hover_timer = 0

        self.connect("button-press-event", self._pressed)
        self.connect("button-release-event", self._released)
        self.connect("enter-notify-event", self._enter)
        self.connect("leave-notify-event", self._leave)
        self.connect("destroy", lambda *_: self._stop_hover())

    # Every tab asks for the same width (see the section's comment).
    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_get_preferred_width(self):
        return (TAB_ACTIVE_MIN if self.is_active() else TAB_MIN), TAB_MAX

    def is_active(self):
        return self.outer.get_style_context().has_class("active")

    def set_state(self, title, icon, active, modified=False, tooltip=None):
        self.label.set_text(title)
        if icon:
            self._icon_name = icon
            self._show_icon(active)
        self.icon.set_visible(bool(icon))
        self.full_name = tooltip or title          # shown only while the name is cut short
        self.label.recheck_tooltip()
        ctx = self.outer.get_style_context()
        was = ctx.has_class("active")
        (ctx.add_class if active else ctx.remove_class)("active")
        (ctx.add_class if modified else ctx.remove_class)("modified")
        self.modified = bool(modified)
        if was != active:
            self.queue_resize()
        self._show_close()

    def _show_icon(self, active):
        """A coloured icon in a tab that sits on the dark title bar (dark
        and mixed mode, not the chosen tab, which belongs to the content)
        goes through the dark-surface filter (kitetheme.dark_icon); a
        symbolic one is left to the theme's colours."""
        name = getattr(self, "_icon_name", None)
        if not name:
            return
        try:
            import kitetheme
            if not getattr(self, "_theme_hooked", False) and kitetheme.follower() is not None:
                self._theme_hooked = True
                again = lambda *_: self._show_icon(self.is_active())      # noqa: E731
                kitetheme.connect(again)
                self.connect("destroy", lambda *_: again in kitetheme.follower().callbacks
                             and kitetheme.follower().callbacks.remove(again))
            kitetheme.dark_icon(self.icon, name, 16, kitetheme.chrome_dark() and not active
                                and not name.endswith("-symbolic"))
        except Exception:
            self.icon.set_from_icon_name(name, Gtk.IconSize.BUTTON)
            self.icon.set_pixel_size(16)

    def _show_close(self):
        """The close button takes room only on the chosen tab and under the
        pointer, so narrow tabs keep more of their names; a tab with unsaved
        changes shows its dot there until the pointer comes."""
        ctx = self.outer.get_style_context()
        hover = ctx.has_class("hover")
        self.close.set_visible(hover or (ctx.has_class("active") and not self.modified))
        self.dot_slot.set_visible(self.modified and not hover)

    def set_grabbed(self, on):
        """A finger's hold grabbed this tab (kitetouch): the class "grabbed"
        flashes the tab with the accent twice and keeps a grabbed look
        (kite-ui.css, a CSS animation GTK runs only then and leaves out when
        its animations are off); "grab-still" leaves the flash out also for
        the shell's own Reduce motion."""
        ctx = self.outer.get_style_context()
        if on:
            (ctx.add_class if kitetouch.reduce_motion() else ctx.remove_class)("grab-still")
            ctx.add_class("grabbed")
        else:
            ctx.remove_class("grabbed")
            ctx.remove_class("grab-still")

    def _touch_select(self):
        """A finger's quick tap (or hold) chose this tab."""
        self.strip.hover_only(None)
        self.strip.on_select(self.tab)

    def _move_window(self, press, event):
        """A finger slid past the slop on this tab before the hold (or on a
        tab that was not chosen): the window moves with it, as GtkWindow's
        own title-bar drag would have moved it (gdk_window_begin_move_drag
        for the finger's device, from where it went down)."""
        try:
            gdkwin = self.get_toplevel().get_window()
            if gdkwin is None or press is None:
                return
            self._touch_block.set_state(Gtk.EventSequenceState.CLAIMED)
            gdkwin.begin_move_drag_for_device(event.get_device(), 1, int(press.x_root), int(press.y_root),
                                              event.time)
        except (AttributeError, TypeError, ValueError):
            pass
        finally:
            self._touch_block.reset()
            tap = getattr(self, "kite_hold", None)
            if tap is not None:
                tap.cancel()                  # the window has the finger now: no tap, no hold

    def set_before_active(self, on):
        ctx = self.outer.get_style_context()
        (ctx.add_class if on else ctx.remove_class)("before-active")

    # ------------------------------------------------------------- mouse --
    def _pressed(self, _w, event):
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return True                      # no double-click maximise on a tab
        if event.button == 1:
            self.strip.hover_only(self)
            self.strip.on_select(self.tab)
            return False                     # a drag may follow
        if event.button == 2:
            return True
        if event.button == 3:
            self.strip.on_menu(self.tab, event)
            return True
        return False

    def _released(self, _w, event):
        if event.button == 2:
            self.strip.on_close(self.tab)
            return True
        return False

    def clear_hover(self):
        ctx = self.outer.get_style_context()
        if ctx.has_class("hover"):
            ctx.remove_class("hover")
            self._show_close()

    def _enter(self, _w, _event):
        if kitetouch.touch_crossing(_event):    # no hover look from a finger
            return False
        # One tab at a time: a "leave" swallowed by the guard below (or lost
        # while the row re-lays out under a fast pointer) must not leave the
        # old tab looking hovered.
        self.strip.hover_only(self)
        ctx = self.outer.get_style_context()
        if not ctx.has_class("hover"):
            ctx.add_class("hover")
            self._show_close()
        return False

    def _leave(self, _w, event):
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        # The close button appearing moves things by a pixel or two; the
        # compositor then reports a "leave" although the pointer is still on
        # the tab. Hiding the button on it brings the tab back under the
        # pointer, which shows the button again, and so on without end (a
        # terminal at 100 % CPU, 2026-12-04). Only a pointer that really is
        # outside the tab ends the hover. A finger's leave always ends it:
        # get_pointer() reads the mouse, not the finger. So does a leave after
        # which the pointer is over none of this program's windows (another
        # window, or the compositor's touch shield, took it): get_pointer()
        # then still reads where the mouse was left.
        try:
            if kitetouch.touch_crossing(event) or kitetouch.pointer_gone(event):
                raise TypeError("touch")
            x, y = self.get_pointer()
            alloc = self.get_allocation()
            if kitetabs.pointer_inside(x, y, alloc.width, alloc.height):
                return False
        except (AttributeError, TypeError):
            pass
        ctx = self.outer.get_style_context()
        if ctx.has_class("hover"):
            ctx.remove_class("hover")
            self._show_close()
        return False

    # ------------------------------------------------------ drag and drop --
    def _drag_begin(self, _w, ctx):
        self._refused = False
        self.set_grabbed(False)               # the picture is the tab as it looks, never the flash
        alloc = self.get_allocation()
        try:
            import cairo
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, alloc.width, alloc.height)
            cr = cairo.Context(surface)
            self.draw(cr)
            Gtk.drag_set_icon_surface(ctx, surface)
        except Exception:                     # no pycairo: GTK's default icon
            pass

    def _drag_get(self, _w, _ctx, data, _info, _time):
        data.set(Gdk.Atom.intern(TAB_TARGET, False), 8, str(self.tab.id).encode())

    def _drag_failed(self, _w, ctx, result):
        """Dropped where no tab strip of this app took it (the desktop,
        another app, the window's own content): the tab leaves for a window
        of its own, as Windows' File Explorer, Terminal and Notepad do. Not
        when Esc stopped the drag or when it is the window's only tab, and
        not when it was let go of within kitetabs.tear_tolerance() below
        its own tab bar (TitleTabs.dropped_back): then it stays, or moves
        to the nearest place along the row.
        Another hosted app's tab strip never takes it (the pointer shows
        "no drop" there; the compositor then cancels the drop, so it too
        ends in a new window); _refused covers a drop GTK still delivers
        there."""
        refused, self._refused = self._refused, False
        if result == Gtk.DragResult.USER_CANCELLED or refused:
            return False
        strip = self.strip
        if self.tab.id not in strip.buttons:
            return False
        # Let go of just under the bar (or elsewhere high on its own
        # window): back on the strip, not a new window (owner, 2026-12-02).
        if strip.dropped_back(ctx, self.tab):
            return True
        if strip.on_tear_out is None or len(strip.buttons) < 2:
            return False
        GLib.idle_add(lambda: strip.on_tear_out(self.tab) and False)
        return True                          # no snap-back animation

    def _drag_motion(self, _w, ctx, _x, _y, time):
        target = self.drag_dest_find_target(ctx, None)
        if target is not None and target.name() == TAB_TARGET \
                and not same_app(Gtk.drag_get_source_widget(ctx), self):
            Gdk.drag_status(ctx, 0, time)    # another app's tab (kite-apphost): not here
            return True
        if target is not None and target.name() == URI_TARGET and not self._hover_timer \
                and not self.is_active():
            self._hover_timer = GLib.timeout_add(TAB_HOVER_OPEN_MS, self._hover_open)
        if target is not None and target.name() == URI_TARGET and self.strip.drop_action is not None:
            action = self.strip.drop_action(self.tab, ctx, self)
            if action is not None:
                Gdk.drag_status(ctx, action, time)      # what the pointer shows (GTK's own answer was "copy")
        return False

    def _hover_open(self):
        self._hover_timer = 0
        self.strip.on_select(self.tab)
        return False

    def _stop_hover(self):
        if self._hover_timer:
            GLib.source_remove(self._hover_timer)
            self._hover_timer = 0

    def _drag_leave(self, *_):
        self._stop_hover()

    def _drag_received(self, _w, ctx, _x, _y, data, info, time):
        self._stop_hover()
        if info == 1:
            try:
                tab_id = int(bytes(data.get_data()).decode())
            except (TypeError, ValueError):
                Gtk.drag_finish(ctx, False, False, time)
                return
            self.strip.tab_dropped(ctx, tab_id, self.tab, time)
            return
        uris = data.get_uris() or []
        Gtk.drag_finish(ctx, bool(uris), False, time)
        if uris:
            self.strip.on_drop(self.tab, uris, self)


def window_app(widget):
    """The Gtk.Application of WIDGET's window (or of the window a dialog
    belongs to), or None."""
    win = widget.get_toplevel() if widget is not None else None
    for _ in range(8):
        if not isinstance(win, Gtk.Window):
            return None
        app = win.get_application()
        if app is not None:
            return app
        win = win.get_transient_for() or win.get_attached_to()
        win = win.get_toplevel() if win is not None else None
    return None


def same_app(a, b):
    """True when widgets A and B belong to the same app. Drag targets with
    Gtk.TargetFlags.SAME_APP mean the same process, which several apps share
    in kite-apphost."""
    if a is None or b is None:
        return False
    app_a, app_b = window_app(a), window_app(b)
    return app_a is None or app_b is None or app_a is app_b


class TitleTabs(Gtk.Box):
    """The row of tabs for a window's title bar (Window.set_title_tabs).
    The window sets the callbacks: on_select(tab), on_close(tab), on_new(),
    on_reorder(tab_id, onto_tab), on_menu(tab, event) and, with
    ACCEPT_FILES, on_drop(tab, uris, widget). A tab is any object with an
    `id`; `sync()` shows a kitetabs.TabList (or anything with the same
    `current` and iteration).

    Between windows of one app, as Windows' Explorer, Terminal and Notepad:
    with on_take(source_strip, tab_id, onto_tab) set, a tab dropped on this
    strip from another window of the same app moves here (before ONTO_TAB,
    or at the end when it is None; the window takes it out of
    source_strip's window, closing that window when it was its last tab);
    with on_tear_out(tab) set, a tab dropped where no strip of the app takes
    it (the desktop, another app, the window's own content) moves to a new
    window. Both are left out (None) by an app that cannot move its tabs."""

    def __init__(self, new_tooltip="New tab (Ctrl+T)", close_tooltip="Close tab (Ctrl+W)",
                 accept_files=False):
        super().__init__(spacing=0)
        add_class(self, "kite-title-tabs")
        self.set_hexpand(True)
        self.set_valign(Gtk.Align.FILL)
        self.close_tooltip = close_tooltip
        self.accept_files = accept_files
        self.drop_action = None         # drop_action(tab, context, widget): the Gdk.DragAction of files dropped on a tab
        self.buttons = {}                    # tab id -> TitleTab
        self.on_select = self.on_close = self.on_reorder = self.on_drop = self.on_menu = \
            lambda *a: None
        self.on_new = lambda: None
        self.on_take = self.on_tear_out = None
        self._layer = None
        # The strip itself (past the last tab, the + button, the grip) takes
        # a tab at the end; the tabs take it in their own place.
        self.drag_dest_set(Gtk.DestDefaults.ALL,
                           [Gtk.TargetEntry.new(TAB_TARGET, Gtk.TargetFlags.SAME_APP, 1)],
                           Gdk.DragAction.MOVE)
        self.connect("drag-motion", self._strip_drag_motion)
        self.connect("drag-data-received", self._strip_drag_received)
        self.add_events(Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("leave-notify-event", self._strip_leave)

        self.row = Gtk.Box(homogeneous=False)
        add_class(self.row, "kite-title-tab-row")
        # AUTOMATIC with its (overlay) scroll bar hidden by CSS, not EXTERNAL:
        # an EXTERNAL scroller asks for its whole content as its minimum, so
        # thirty tabs pushed the strip past the window's edge (A4-6).
        self.scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                           vscrollbar_policy=Gtk.PolicyType.NEVER)
        add_class(self.scroller, "kite-title-tab-scroller")
        self.scroller.set_overlay_scrolling(True)
        # at the least the chosen tab shows; the others scroll (a narrow window)
        self.scroller.set_min_content_width(TAB_ACTIVE_MIN)
        self.scroller.set_propagate_natural_width(True)
        self.scroller.set_shadow_type(Gtk.ShadowType.NONE)
        self.scroller.set_valign(Gtk.Align.FILL)
        let_go(self.scroller).add(self.row)
        self.scroller.get_child().set_shadow_type(Gtk.ShadowType.NONE)
        self.scroller.connect("scroll-event", self._wheel)
        # Arrows at the ends of a row that does not fit: hidden tabs are
        # never cut off without a sign (as Windows Terminal and Edge do).
        self.left = round_button("go-previous-symbolic", "Earlier tabs", compact=True)
        self.right = round_button("go-next-symbolic", "Later tabs", compact=True)
        for arrow, step in ((self.left, -1), (self.right, 1)):
            add_class(arrow, "kite-title-tab-scroll")
            arrow.set_can_focus(False)
            arrow.get_child().show()
            arrow.set_no_show_all(True)
            arrow.connect("clicked", lambda _b, d=step: self._nudge(d))
        self.pack_start(self.left, False, False, 0)
        self.pack_start(self.scroller, False, True, 0)
        self.pack_start(self.right, False, False, 0)
        adj = self.scroller.get_hadjustment()
        adj.connect("changed", self._arrows)
        adj.connect("value-changed", self._arrows)

        self.plus = round_button("list-add-symbolic", new_tooltip, compact=True)
        add_class(self.plus, "kite-title-tab-new")
        self.plus.set_can_focus(False)
        self.plus.connect("clicked", lambda *_: self.on_new())
        self.pack_start(self.plus, False, False, 0)
        # Room to grab the window by, as Windows keeps beside its tabs.
        grip = _Room(TAB_DRAG_ROOM, TAB_DRAG_ROOM_NARROW)
        self.pack_start(grip, False, False, 0)
        self._scroll_source = 0

    def hover_only(self, keep=None):
        """Only KEEP (or no tab) shows the hover look."""
        for b in list(self.buttons.values()):
            if b is not keep:
                b.clear_hover()

    def _strip_leave(self, _w, event):
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        try:
            x, y = self.get_pointer()
            alloc = self.get_allocation()
            if kitetabs.pointer_inside(x, y, alloc.width, alloc.height):
                return False
        except (AttributeError, TypeError):
            pass
        self.hover_only(None)
        return False

    def sync(self, model, title_of, icon_of=None, modified_of=None, tooltip_of=None):
        """Make the row show MODEL's tabs, in order, with their names (and
        icons, unsaved dots and tooltips when those functions are given)."""
        wanted = [t.id for t in model]
        for tab_id in list(self.buttons):
            if tab_id not in wanted:
                self.buttons.pop(tab_id).destroy()
        for i, tab in enumerate(model):
            b = self.buttons.get(tab.id)
            if b is None:
                b = TitleTab(self, tab)
                self.buttons[tab.id] = b
                self.row.pack_start(b, True, True, 0)
                b.show_all()
            self.row.reorder_child(b, i)
            b.set_state(title_of(tab), icon_of(tab) if icon_of else None, i == model.current,
                        modified_of(tab) if modified_of else False,
                        tooltip_of(tab) if tooltip_of else None)
            b.set_before_active(i == model.current - 1)
        self.keep_in_view()

    def update(self, tab, title, icon=None, active=False, modified=False, tooltip=None):
        b = self.buttons.get(tab.id)
        if b is not None:
            b.set_state(title, icon, active, modified, tooltip)

    def set_layer(self, background, foreground=None):
        """The colour of what is under the title bar (a CSS colour: "#1c1f26",
        "@kite_surface"), which the chosen tab takes so that it runs into it;
        FOREGROUND for its text and icons. Without a call the chosen tab is
        the page colour (@kite_page), as the toolbars under the bar are."""
        screen = Gdk.Screen.get_default()
        if screen is None:
            return
        if self._layer is None:
            name = "kite-tt-%d" % next(_layer_ids)
            add_class(self, name)
            self._layer = (name, Gtk.CssProvider())
            Gtk.StyleContext.add_provider_for_screen(screen, self._layer[1],
                                                     Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            self.connect("destroy", lambda *_: Gtk.StyleContext.remove_provider_for_screen(
                screen, self._layer[1]))
        name, provider = self._layer
        sel = ".kite-title-tabs.%s .kite-title-tab.active" % name
        css = ["%s .kite-title-tab-body { background-color: %s; }" % (sel, background),
               "%s .kite-title-tab-foot.left { background-image: radial-gradient(circle 6px at 0 0, "
               "transparent 5.5px, %s 6px); }" % (sel, background),
               "%s .kite-title-tab-foot.right { background-image: radial-gradient(circle 6px at 100%% 0, "
               "transparent 5.5px, %s 6px); }" % (sel, background)]
        if foreground:
            css += ["%s .kite-title-tab-body, %s label, %s image { color: %s; }" % (sel, sel, sel, foreground),
                    "%s button.kite-title-tab-close:hover { background-color: alpha(%s, 0.16); }"
                    % (sel, foreground),
                    "%s button.kite-title-tab-close:active { background-color: alpha(%s, 0.24); }"
                    % (sel, foreground),
                    "%s .kite-title-tab-dot { background-color: alpha(%s, 0.8); }" % (sel, foreground)]
        try:
            provider.load_from_data("\n".join(css).encode())
        except GLib.Error as e:
            print("kiteui: tab layer colour: %s" % e.message)

    # ------------------------------------------- tabs between windows --
    def _strip_drag_motion(self, _w, ctx, _x, _y, time):
        if not same_app(Gtk.drag_get_source_widget(ctx), self):
            Gdk.drag_status(ctx, 0, time)
        return True

    def _strip_drag_received(self, _w, ctx, _x, _y, data, _info, time):
        try:
            tab_id = int(bytes(data.get_data()).decode())
        except (TypeError, ValueError):
            Gtk.drag_finish(ctx, False, False, time)
            return
        self.tab_dropped(ctx, tab_id, None, time)

    def tab_dropped(self, ctx, tab_id, onto, time):
        """A tab (TAB_ID, dragged from the TitleTab that is the drag's source)
        dropped on ONTO (None: past the last tab) of this strip."""
        src = Gtk.drag_get_source_widget(ctx)
        ours = isinstance(src, TitleTab) and same_app(src, self) and src.tab.id == tab_id
        if not ours or (src.strip is not self and self.on_take is None):
            # another app in the same process (kite-apphost): not our tab
            if isinstance(src, TitleTab):
                src._refused = True
            Gtk.drag_finish(ctx, False, False, time)
            return
        Gtk.drag_finish(ctx, True, False, time)
        if src.strip is self:
            if onto is None:
                onto = self._last_tab()
            if onto is not None and onto.id != tab_id:
                self.on_reorder(tab_id, onto)
        else:
            # after GTK has finished with the drag: the source tab (and its
            # window, for a last tab) may go
            GLib.idle_add(lambda: self.on_take(src.strip, tab_id, onto) and False)

    def _last_tab(self):
        kids = [b for b in self.row.get_children() if isinstance(b, TitleTab)]
        return kids[-1].tab if kids else None

    def dropped_back(self, ctx, tab):
        """TAB, dragged from this strip, was let go of where no strip took
        it. When that place is on this strip's own window, no further than
        kitetabs.tear_tolerance() below the tab bar, the tab stays where it
        was, or moves to the nearest place along the row when it was
        dragged sideways, and the answer is True. Below that, outside the
        window or where the pointer cannot be found: False (a new window)."""
        import kitetabs
        top = self.get_toplevel()
        gdkwin = top.get_window() if isinstance(top, Gtk.Window) else None
        if gdkwin is None:
            return False
        x = y = None
        device = ctx.get_device() if ctx is not None else None
        if device is not None and device.get_source() == Gdk.InputSource.KEYBOARD:
            device = device.get_associated_device()
        if device is None:
            seat = Gdk.Display.get_default().get_default_seat()
            device = seat.get_pointer() if seat is not None else None
        if device is not None:
            try:
                _w, x, y, _mask = gdkwin.get_device_position(device)
            except (TypeError, ValueError):
                x = y = None
        def at(widget):
            """WIDGET's top-left corner in the window's coordinates."""
            spot = widget.translate_coordinates(top, 0, 0)
            return (spot[-2], spot[-1]) if spot else (0, 0)
        bar = top.get_titlebar() or self
        bx, by = at(bar)
        body = top.get_child() or bar
        cy = at(body)[1]
        window = (bx, by, bx + bar.get_allocated_width(), max(by + bar.get_allocated_height(),
                                                             cy + body.get_allocated_height()))
        bar_bottom = by + bar.get_allocated_height()
        tolerance = kitetabs.tear_tolerance(text_scale())
        back = kitetabs.drop_on_strip(x, y, window, bar_bottom, tolerance)
        if os.environ.get("KITE_TABS_DEBUG"):
            print("kiteui: tab let go of at %s,%s; window %s, bar bottom %s, tolerance %s: %s"
                  % (x, y, window, bar_bottom, tolerance, "stays" if back else "new window"), flush=True)
        if not back:
            return False
        kids = [b for b in self.row.get_children() if isinstance(b, TitleTab)]
        slots = []
        for b in kids:
            tx = at(b)[0]
            slots.append((tx, tx + b.get_allocated_width()))
        i = kitetabs.nearest_slot(x, slots)
        if i is not None and kids[i].tab.id != tab.id:
            onto, tab_id = kids[i].tab, tab.id
            GLib.idle_add(lambda: self.on_reorder(tab_id, onto) and False)
        return True

    def popup_menu(self, event, items):
        """A small menu at the pointer: ITEMS is [(label, callback, enabled)]
        with None for a line between groups."""
        menu = Gtk.Menu()
        add_class(menu, "kite-title-tab-menu")
        for item in items:
            if item is None:
                menu.append(Gtk.SeparatorMenuItem())
                continue
            text, callback, enabled = item
            entry = Gtk.MenuItem(label=text)
            entry.set_sensitive(bool(enabled))
            entry.connect("activate", lambda *_a, cb=callback: cb())
            menu.append(entry)
        menu.attach_to_widget(self, None)
        menu.connect("deactivate", lambda m: GLib.idle_add(m.destroy))
        menu.show_all()
        menu.popup_at_pointer(event)

    def keep_in_view(self):
        if not self._scroll_source:
            self._scroll_source = GLib.idle_add(self._scroll_to_active)

    def _scroll_to_active(self):
        self._scroll_source = 0
        adj = self.scroller.get_hadjustment()
        if adj is None:                             # the window closed meanwhile
            return False
        for b in self.buttons.values():
            if b.is_active():
                a = b.get_allocation()
                if a.x < adj.get_value():
                    adj.set_value(a.x)
                elif a.x + a.width > adj.get_value() + adj.get_page_size():
                    adj.set_value(a.x + a.width - adj.get_page_size())
        return False

    def _arrows(self, adj):
        over = adj.get_upper() - adj.get_page_size() > 1
        self.left.set_visible(over)
        self.right.set_visible(over)
        self.left.set_sensitive(over and adj.get_value() > 0.5)
        self.right.set_sensitive(over and adj.get_value() < adj.get_upper() - adj.get_page_size() - 0.5)

    def _nudge(self, direction):
        adj = self.scroller.get_hadjustment()
        adj.set_value(max(0, min(adj.get_value() + direction * TAB_MAX,
                                 adj.get_upper() - adj.get_page_size())))

    def _wheel(self, _w, event):
        adj = self.scroller.get_hadjustment()
        if adj.get_upper() <= adj.get_page_size():
            return False
        ok, dx, dy = event.get_scroll_deltas()
        if not ok:
            dy = {Gdk.ScrollDirection.UP: -1, Gdk.ScrollDirection.LEFT: -1,
                  Gdk.ScrollDirection.DOWN: 1, Gdk.ScrollDirection.RIGHT: 1}.get(event.direction, 0)
            dx = 0
        step = (dx or dy) * TAB_MIN
        adj.set_value(max(0, min(adj.get_value() + step, adj.get_upper() - adj.get_page_size())))
        return True


def text_scale():
    """Settings' text size (1.0, 1.25 ...): GTK's font resolution
    (gtk-xft-dpi, 1024ths of a dot per inch) over 96 dpi."""
    settings = Gtk.Settings.get_default()
    dpi = settings.get_property("gtk-xft-dpi") if settings is not None else 0
    return dpi / (96.0 * 1024) if dpi and dpi > 0 else 1.0


def tab_key(event, terminal=False):
    """What a key press does to a window's tabs (kitetabs.key_action): None,
    ("new",), ("close",), ("step", 1 or -1) or ("number", n). The key is
    read without Shift whatever the layout (Ctrl+Shift+2 is "2", not "@")."""
    import kitetabs
    mods = event.state & Gtk.accelerator_get_default_mod_mask()
    keyval = event.keyval
    if keyval != Gdk.KEY_ISO_Left_Tab:
        keymap = Gdk.Keymap.get_for_display(Gdk.Display.get_default())
        ok, base, _g, _l, _c = keymap.translate_keyboard_state(event.hardware_keycode,
                                                                Gdk.ModifierType(0), event.group)
        if ok:
            keyval = base
    name = Gdk.keyval_name(keyval) or ""
    return kitetabs.key_action(name, ctrl=bool(mods & Gdk.ModifierType.CONTROL_MASK),
                               shift=bool(mods & Gdk.ModifierType.SHIFT_MASK),
                               alt=bool(mods & Gdk.ModifierType.MOD1_MASK), terminal=terminal)


# ------------------------------------------------------------- on a phone --
def _phone_form():
    """On a phone (package kite-mobile, and kitemobile.active()) the names above
    get their phone form: one column, sheets, touch sizes. On a laptop the
    package is not there and this is one look at a folder."""
    folder = os.environ.get("KITE_MOBILE_DIR", "/usr/lib/kite/mobile")
    if not os.path.isdir(folder):
        return
    import sys
    if folder not in sys.path:
        sys.path.append(folder)
    try:
        import kitemobile
        if kitemobile.active():
            from kitemobile import adapt
            adapt.install(sys.modules[__name__])
    except Exception as e:                    # the app still runs, in its laptop form
        import traceback
        traceback.print_exc()
        print("kiteui: no phone form: %s" % e)


_phone_form()
