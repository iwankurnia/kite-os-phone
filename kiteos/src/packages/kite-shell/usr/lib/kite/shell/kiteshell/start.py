"""KiteOS Start: the Start menu, as a part of the shell (the owner's pictures of
2026-12-25; docs/audit/start.md says what each part does).

It opens above the Start button: a search box, what you pinned, what you used
last, all apps by the alphabet, and a foot with your name, how busy the computer
is, Settings and Power. Typing searches at once: apps, their
actions, commands, Settings and (with the indexer running) your files; ">" in
front runs a command in Terminal. Drag an app to the row on top to pin it, along
the row to arrange it, onto another app to make a folder of the two.

The parts:

    start.py          the surface, opening and closing, keys, drag and drop,
                      right-click menus, launching
    startapps.py      Pinned, the open folder, Recent, All Apps, the index
    startresults.py   a search, a command
    startfoot.py      the foot
    startkit.py       icons, the thing to press, the layouts
    startdata.py, startcommands.py, startpages.py, filesearch.py
                      what they show and write down, without GTK

`start(app)` builds it hidden and gives the shell's application two actions:

    start           open Start, or close it when it is open
    start-search    the same, for the Search key (the search box has the focus
                    either way)

/usr/bin/kite-start calls them (`kite-shell-action start`). It closes on
Escape, on a click outside it (the taskbar and other monitors included), when
it loses the keyboard focus (another window was activated) and when one of the
panel's pop-ups opens.

How: one layer-shell surface (namespace `kite-start`, layer TOP) covers the
main screen above the taskbar and is see-through; the drawer is a card in
its bottom-left corner, 8 px from the left edge and 8 px above the taskbar.
A click on the see-through part is the "click outside".

Battery: nothing runs while it is closed. The opening view is built once and
kept (so it opens at once), and only what has changed is made again;
Gio.AppInfoMonitor tells it about installed or removed apps (an inotify watch
GLib keeps anyway). A file search runs on a thread 150 ms after typing pauses
(two questions to the index, about a millisecond each). The processor's and the
memory's share are read every 2 s while Start is open. Opening and closing
animate on the frame clock for 140 ms and stop; a scroll bar fades 0.6 s after
scrolling.

    python3 -m kiteshell.start      run it alone (testing) as the application
                                    org.kiteos.Shell.Test.Start, opened once
"""
import errno
import json
import os
import re
import sys
import time

from .startdata import (COLUMNS, CONFIG, add_to_folder, badge_text, classify, drop_zone, fkey, folder_of,  # noqa: F401
                        load_config, make_folder, move_item, note_counts, pin, place_in_folder, record_use,
                        remove_from_folder, save_config, sync_config, tidy, unfold, unpin, visible)
from . import startcommands, startdata

DESKTOP_JSON = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                            "kite", "desktop.json")
SHARE = os.environ.get("KITE_SHELL_SHARE", "/usr/share/kite/shell")
DEBUG = bool(os.environ.get("KITE_START_DEBUG"))
NAMESPACE = "kite-start"
BAR_NAMESPACE = "kite-panel"   # the taskbar's layer-shell namespace (docs/DESKTOP2.md, contracts)
WIDTH, HEIGHT = 580, 600
GAP = 8                  # px to the screen's left edge and to the taskbar
BAR = 40                 # the taskbar's height as KiteOS sets it (autohide.HEIGHT says what it is now)
SLIDE = GAP              # px the drawer travels up while it fades in (from the bar)
OPEN_MS = 140
CLOSE_MS = 100
# A click on the Start button (or the Search key) that takes the focus away
# from the open drawer closes it; the same click then asks for it again, which
# must not open it straight back: asked within this long, it stays closed.
REOPEN_S = 0.5


def drawer_height(monitor_height, bar=BAR, gap=GAP, wanted=HEIGHT):
    """The drawer's height on a monitor this high: WANTED, or what fits."""
    return max(240, min(wanted, monitor_height - bar - 2 * gap))


def taskbar_align(path=None):
    """Where the taskbar's Start button and apps sit: 'center' (the default,
    like Windows 11) or 'left'; ~/.config/kite/desktop.json, key taskbar_align."""
    try:
        with open(path or DESKTOP_JSON) as f:
            value = json.load(f).get("taskbar_align")
    except (OSError, ValueError, AttributeError):
        value = None
    return "left" if value == "left" else "center"


def start_align():
    """Where Start opens: as the taskbar is aligned, but always in the middle
    over the tablet layout's dock (kiteshell/tabletlayout)."""
    try:
        from . import tabletlayout
        if tabletlayout.active():
            return "center"
    except Exception:
        pass
    return taskbar_align()


def drawer_x(align, monitor_width, width=WIDTH, gap=GAP):
    """The drawer's left edge: centred on the monitor, or GAP from the left
    edge with a left-aligned taskbar; never off the monitor."""
    if align == "left":
        x = gap
    else:
        x = (monitor_width - width) // 2
    return max(0, min(x, monitor_width - width))


def ease_out(t):
    t = min(1.0, max(0.0, t))
    return 1.0 - (1.0 - t) * (1.0 - t)


# -------------------------------------------------------------------- UI --
DRAG_EDGE = 30          # px at the list's top and bottom where a held app scrolls it
ASIDE_MS = 120          # an app held over another's edge this long: the others make way
HELD_MS = 450           # a finger that moves sooner does not drag: a little less than kitetouch.HOLD_MS
SLIDE_PX = 6            # and has moved so far: less than GTK's own 8, where its drag begins
PAGE_PX = 48            # a slide this far turns a folder's page
HOLD_OPEN_MS = 700      # an app held over a folder this long opens it
SECTION_GAP = 30        # px over the title of the next section (owner, 2026-12-26: "some more space between section")
BESIDE_MS = 300         # held beside an open folder: it closes
BAR_ROOM = 8            # px the scroll bar keeps at the right (start.css: 4 px and 2 on each side)
BAR_HIDE_MS = 600       # the scroll bar fades this long after scrolling stops
SEARCH_HINT = "Search apps, files, or type >command…"
BADGE_ROOM = 8          # px either side of a tile's icon: a badge stands half out past its corner
WAIT_MS = 120           # typing has paused: the words are looked for
FILES_MS = 400          # an Enter waits so long for the files, when there is nothing else but the web
ARROWS = {"Up": "up", "KP_Up": "up", "Down": "down", "KP_Down": "down",
          "Left": "left", "KP_Left": "left", "Right": "right", "KP_Right": "right"}
# The pinned section title's frosted pill (owner, 2026-12-12: "make the pills
# like frosted glass", then "make the blur more and more spread"): the apps
# under it are drawn at 1/PIN_BLUR of their size, smoothed PIN_BLUR_PASSES times
# with a 3 x 3 average there, and scaled back up in two steps; PIN_BLUR_ROOM px
# round it go in too, so colours from beside it spread into it.
PIN_BLUR = 12
PIN_BLUR_PASSES = 2
PIN_BLUR_ROOM = 24


def _box3(surface):
    """SURFACE blurred once: each pixel the average of the 3 x 3 round it (the
    edges padded), as nine shifted copies added at a ninth each."""
    import cairo
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, surface.get_width(), surface.get_height())
    oc = cairo.Context(out)
    oc.set_operator(cairo.OPERATOR_ADD)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            oc.set_source_surface(surface, dx, dy)
            oc.get_source().set_extend(cairo.EXTEND_PAD)
            oc.paint_with_alpha(1.0 / 9)
    return out


def frosted_backdrop(cr, source, x, y, width, height, radius, base=None, cache=None,
                     shrink=PIN_BLUR, passes=PIN_BLUR_PASSES, room=PIN_BLUR_ROOM):
    """Paint what SOURCE (a GTK widget) draws at (X, Y, WIDTH, HEIGHT) of it,
    blurred, into CR at (0, 0), clipped to a rectangle with RADIUS corners,
    over BASE (an (r, g, b) colour, 0-1) so the sharp content under it does
    not show through where the blurred copy is thin.
    The compositor cannot blur inside a surface, so a frosted thing over the
    surface's own content draws its blur itself. CACHE (a dict) keeps the
    blurred copy while the place and SOURCE's height stay the same, so a
    repaint with nothing moved costs one scaled paint. SHRINK, PASSES and ROOM
    set how far it spreads (the pinned title's by default)."""
    import cairo
    key = (x, y, width, height, source.get_allocated_height(), shrink, passes, room)
    mid = cache.get(key) if cache is not None else None
    if mid is None:
        small_w = max(1, -(-(width + 2 * room) // shrink))
        small_h = max(1, -(-(height + 2 * room) // shrink))
        small = cairo.ImageSurface(cairo.FORMAT_ARGB32, small_w, small_h)
        sc = cairo.Context(small)
        sc.scale(1.0 / shrink, 1.0 / shrink)
        sc.translate(-(x - room), -(y - room))
        source.draw(sc)
        for _ in range(passes):
            small = _box3(small)
        # a third of the way up first, then the rest: smoother than one bilinear step
        mid = cairo.ImageSurface(cairo.FORMAT_ARGB32, small_w * 3, small_h * 3)
        mc = cairo.Context(mid)
        mc.scale(3, 3)
        mc.set_source_surface(small, 0, 0)
        mc.get_source().set_filter(cairo.FILTER_BILINEAR)
        mc.get_source().set_extend(cairo.EXTEND_PAD)
        mc.paint()
        if cache is not None:
            cache.clear()
            cache[key] = mid
    r = max(0.0, min(radius, width / 2.0, height / 2.0))
    cr.save()
    cr.new_sub_path()
    cr.arc(width - r, r, r, -1.5708, 0)
    cr.arc(width - r, height - r, r, 0, 1.5708)
    cr.arc(r, height - r, r, 1.5708, 3.14159)
    cr.arc(r, r, r, 3.14159, 4.71239)
    cr.close_path()
    cr.clip()
    if base is not None:
        cr.set_source_rgb(*base)
        cr.paint()
    cr.translate(-room, -room)
    cr.scale(shrink / 3.0, shrink / 3.0)
    cr.set_source_surface(mid, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_BILINEAR)
    cr.get_source().set_extend(cairo.EXTEND_PAD)
    cr.paint()
    cr.restore()


_start = None
_css_loaded = False


def _make_start(app):
    """The GTK half, built on first use so that the data code above can be
    imported (and tested) without a screen."""
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import Gdk, Gio, GLib, Gtk, GtkLayerShell
    ui = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "ui")
    if ui not in sys.path:                      # (app.py has done it, but not when Start runs alone)
        sys.path.append(ui)
    import kitetouch
    from . import appicon, filesearch, startapps, startfoot, startkit, startresults
    from .startkit import Item, mark, style

    def load_css():
        """The shell loads start.css too; twice is harmless."""
        global _css_loaded
        if _css_loaded:
            return
        _css_loaded = True
        path = os.path.join(SHARE, "start.css")
        if not os.path.exists(path):
            return
        provider = Gtk.CssProvider()
        try:
            provider.load_from_path(path)
        except GLib.Error as e:
            print("kiteshell.start: %s" % e.message, file=sys.stderr)
            return
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    # Start's own: no text for a search box or a window to take in
    DRAGGED = [Gtk.TargetEntry.new("application/x-kite-start", Gtk.TargetFlags.SAME_APP, 0)]

    class Start:
        def __init__(self, application):
            self.app = application
            self.window = None
            self.is_open = False
            self.closed_by_focus = 0.0   # when losing the focus last closed it (monotonic)
            self.apps_dirty = False      # apps installed or removed since the list was read
            self.generation = 0          # goes up when the apps or the icons were read again
            self.prepare_id = 0
            self.focus_id = 0
            self.watch = None            # the compositor's events while open
            self.busy = 0                # a menu, popover or drag is open: losing focus is not "outside"
            self.drag = None             # {"src", "from" ("card", "recent", "row" or "cell"), "folder", "zone", "target" ...}
            self.held = startdata.Held() # Enter or Space held down is one press
            self.waiting = 0             # Enter was pressed; the files' answer may still bring what it means
            self.unsaved = False         # the person was told that nothing can be written
            self.drag_keys = None        # Escape, heard from the compositor while something is dragged
            self.hold_timer = 0
            self.beside = 0              # until an open folder makes way for what is held beside it
            self.aside = 0
            self.scroll_timer, self.scroll_way = 0, 0
            self.was_active = False
            self.keyed = False           # the keyboard walks about in Start, so the focus shows
            self.tick = 0
            self.anim = None
            self.level = 0.0
            self.bars = {}               # the taskbar's window(s) -> our press listener on it
            self.bar_closed = False      # the press now held on the taskbar closed Start
            self.catchers = []           # see-through surfaces on the other monitors while open
            self.badges = []             # each tile's badge (its .ids: the apps it counts)
            self.note_counts = {}        # app id -> notifications in the list
            self.notes_server = None
            self.icons = startkit.Icons()
            self.searcher = None
            for name, handler in (("start", lambda *_: self.toggle()),
                                  ("start-search", lambda *_: self.toggle(search=True))):
                action = Gio.SimpleAction.new(name, None)
                action.connect("activate", handler)
                application.add_action(action)
            load_css()
            self.unread = False              # start.json is there but could not be read
            self.load(first_run=True)
            self.watch_notes()
            self.build()
            self.searcher = filesearch.Searcher(filesearch.TrackerBackend(), self.on_files)
            # An app installed or removed (a .desktop file added, changed or
            # deleted) shows in the drawer without a restart.
            self.monitor = Gio.AppInfoMonitor.get()
            self.monitor.connect("changed", self.on_apps_changed)
            # A new icon theme (Settings, or the dark-surface copy that
            # kitetheme.py puts on in dark and mixed mode): tiles drawn again.
            Gtk.IconTheme.get_default().connect("changed", self.on_apps_changed)
            self.prepare()
            # One of the panel's pop-ups opening closes Start.
            try:
                from . import popup
                popup.opened_hooks.append(lambda _p: self.close(animate=False))
            except Exception:
                pass

        # ---------------------------------------------------- open, close --
        def toggle(self, search=False):
            if self.is_open:
                self.close()
            elif time.monotonic() - self.closed_by_focus >= REOPEN_S:
                self.open()

        def open(self):
            if self.is_open:
                return
            try:
                from . import popup
                popup.close_all()
            except Exception:
                pass
            if self.prepare_id or self.apps_dirty:
                if self.prepare_id:
                    GLib.source_remove(self.prepare_id)
                self.prepare()
            from . import screens
            display = Gdk.Display.get_default()
            monitor = screens.main_monitor()               # the taskbar's screen
            from . import autohide
            if monitor is not None:
                GtkLayerShell.set_monitor(self.window, monitor)
                geometry = monitor.get_geometry()
                self.screen_height = geometry.height
                # the tablet layout's dock is always centred: Start opens over
                # its middle, whatever the taskbar's alignment (owner, 2026-12-13)
                self.card.set_margin_start(drawer_x(start_align(), geometry.width))
            else:
                self.screen_height = 0
            from . import motion
            self.slide = motion.slide(SLIDE)
            # With auto-hide the bar has no exclusive zone: the drawer keeps
            # its place free itself (the same height fits either way).
            self.below = autohide.room()
            self.is_open = True
            self.fit_room()
            autohide.hold("start", True)
            self.was_active = False
            self.busy = 0
            self.closed_by_focus = 0.0
            self.level = 0.0
            self.apply_level()
            self.window.show()
            self.window.present()
            # Nothing has the focus: typing still searches (on_key puts the key
            # in the search box), but no text field is focused, so the on-screen
            # keyboard does not come up just because Start opened (owner,
            # 2026-12-04); a tap on the search box brings it.
            self.window.set_focus(None)
            self.keyed = False
            self.foot.opened()
            self.results.warm()
            self.animate(1.0, OPEN_MS)
            self.watch_windows(True)
            self.watch_outside(display, monitor)

        def fit_room(self):
            """As tall as what the bar, and the on-screen keyboard under it, leave."""
            if self.is_open:
                from . import autohide
                self.card.set_size_request(WIDTH, drawer_height(self.screen_height, autohide.taken()) if self.screen_height else HEIGHT)

        def search_for(self, words):
            """Open with WORDS in the search box (Task view found no window
            for them)."""
            self.open()
            self.entry.set_text(words)
            self.entry.grab_focus()
            self.entry.set_position(-1)

        def watch_outside(self, display, mine):
            """Two places Start's own surface does not cover, where a press
            is a click outside all the same: the taskbar (the surface ends
            where the bar begins) and the other monitors."""
            try:
                for win in Gtk.Window.list_toplevels():
                    if win in self.bars or win is self.window:
                        continue
                    if not (GtkLayerShell.is_layer_window(win)
                            and GtkLayerShell.get_namespace(win) == BAR_NAMESPACE):
                        continue
                    gesture = Gtk.GestureMultiPress(widget=win, button=0)
                    gesture.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
                    gesture.connect("pressed", self.on_bar_press)
                    gesture.connect("released", self.on_bar_release)
                    self.bars[win] = gesture
                    win.connect("destroy", lambda w: self.bars.pop(w, None))
                for i in range(display.get_n_monitors()):
                    monitor = display.get_monitor(i)
                    if monitor is None or monitor == mine:
                        continue
                    win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, decorated=False)
                    style(win, "kite-start-window")
                    visual = win.get_screen().get_rgba_visual()
                    if visual is not None:
                        win.set_visual(visual)
                    win.set_app_paintable(True)
                    GtkLayerShell.init_for_window(win)
                    GtkLayerShell.set_namespace(win, NAMESPACE)
                    GtkLayerShell.set_layer(win, GtkLayerShell.Layer.TOP)
                    for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT,
                                 GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM):
                        GtkLayerShell.set_anchor(win, edge, True)
                    GtkLayerShell.set_exclusive_zone(win, 0)
                    GtkLayerShell.set_monitor(win, monitor)
                    GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)
                    win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
                    win.connect("button-press-event", lambda *_a: self.close() or True)
                    win.show()
                    self.catchers.append(win)
            except Exception as e:           # Start works without them
                print("kiteshell.start: %s" % e, file=sys.stderr)

        def unwatch_outside(self):
            for win in self.catchers:
                win.destroy()
            self.catchers = []

        def on_bar_press(self, gesture, *_):
            """A press anywhere on the taskbar while Start is open closes
            it. On the Start button the same click then asks for Start
            again (on release), which must not open it straight back: see
            on_bar_release and toggle."""
            self.bar_closed = False
            from . import popup
            if self.is_open and self.busy == 0 and not popup.on_keyboard_button(gesture):
                self.bar_closed = True
                self.close(by_focus=True)

        def on_bar_release(self, *_):
            if self.bar_closed:
                self.bar_closed = False
                self.closed_by_focus = time.monotonic()     # however long the button was held

        def watch_windows(self, on):
            """While open: an app window that maps or takes the focus (a
            taskbar click, an app starting) closes Start. Start holds the
            keyboard while it is open, so it never sees the focus leave."""
            if self.watch is not None:
                self.watch.close()
                self.watch = None
            if not on:
                return
            try:
                from . import wf
                self.watch = wf.Watch(self.on_compositor, ["view-focused", "view-mapped"])
            except Exception as e:
                print("kiteshell.start: %s" % e, file=sys.stderr)

        def on_compositor(self, event):
            view = event.get("view") if isinstance(event, dict) else None
            if self.is_open and self.busy == 0 and isinstance(view, dict) and view.get("role") == "toplevel":
                self.close(by_focus=True)

        def close(self, animate=True, by_focus=False):
            if not self.is_open:
                return
            self.is_open = False
            self.cancel_drag()
            self.stop_waiting()
            self.searcher.stop()
            from . import autohide
            autohide.hold("start", False)
            self.watch_windows(False)
            self.unwatch_outside()
            self.foot.closed()
            self.home.close_folder(animate=False)
            self.drag, self.busy = None, 0      # GTK tells no end of a drag whose window is gone
            if by_focus:
                self.closed_by_focus = time.monotonic()
            if animate and self.window.get_mapped():
                self.animate(0.0, CLOSE_MS)
            else:
                self.finish(0.0)
            self.prepare_later(CLOSE_MS + 200)          # after the slide-out

        def stop(self):
            self.searcher.stop()
            self.foot.closed()
            self.watch_windows(False)
            self.unwatch_outside()
            self.stop_animation()
            self.cancel_drag()
            for name in ("prepare_id", "focus_id", "hold_timer", "aside", "typed", "scroll_timer", "waiting"):
                if getattr(self, name):
                    GLib.source_remove(getattr(self, name))
                    setattr(self, name, 0)
            if self.window is not None:
                self.window.destroy()
                self.window = None

        def prepare(self, *_):
            """Get the closed drawer ready for the next opening: search box
            empty, no folder open, at the top, the app list up to date. Done
            while closed, so opening only has to show it."""
            self.prepare_id = 0
            if self.is_open:
                return False
            if self.apps_dirty:
                self.apps_dirty = False
                self.load()
            if self.entry.get_text():
                self.entry.set_text("")
            self.results.forget()
            self.refresh()
            self.home.update()
            self.scroll.get_vadjustment().set_value(0)
            # The lists are measured now, not as Start opens (100 ms with 160 apps after a change).
            self.card.get_preferred_height_for_width(WIDTH)
            self.content.get_preferred_height_for_width(WIDTH)
            return False

        def prepare_later(self, ms=0):
            if self.prepare_id:
                GLib.source_remove(self.prepare_id)
            self.prepare_id = GLib.timeout_add(ms, self.prepare)

        def load(self, first_run=False):
            """The installed apps, and the arrangement brought up to date."""
            self.apps = startkit.load_apps()
            self.generation += 1
            self.icons.clear()
            self.by_id = {a["id"]: a for a in self.apps}
            self.shown = visible(self.apps)
            self.settings_ids = {a["id"] for a in self.shown if classify(a) == "settings"}
            self.count_notes()
            old = self.cfg if not first_run and not self.unread else None
            if old is None:
                try:
                    old, self.unread = load_config(), False
                except OSError as e:         # it is there, but cannot be read now: not a first run, so nothing is written over it
                    print("kiteshell.start: cannot read start.json: %s" % e, file=sys.stderr)
                    self.unread = True
            try:
                self.cfg = sync_config(old, self.apps)
            except Exception as e:           # what is written there is not to be understood: never no Start for that
                print("kiteshell.start: start.json: %s: %s" % (type(e).__name__, e), file=sys.stderr)
                startdata.set_aside()
                old, self.cfg = None, sync_config(None, self.apps)
            if self.cfg != old:
                self.save()

        # ---- a badge on the apps with notifications in the list ----
        def watch_notes(self):
            """Follow the notification list (kiteshell.notify, started before
            Start): each change counts again. Nothing runs in between."""
            try:
                from . import notify
                server = notify.server()
            except Exception:
                server = None
            if server is not None and self.notes_server is None:
                self.notes_server = server
                server.connect("history-changed", lambda *_a: self.on_notes_changed())
            self.count_notes()

        def count_notes(self):
            history = self.notes_server.history() if self.notes_server is not None else []
            self.note_counts = note_counts(history, getattr(self, "apps", []))

        def on_notes_changed(self):
            self.count_notes()
            for badge in self.badges:
                self.show_badge(badge)

        def show_badge(self, badge):
            count = sum(self.note_counts.get(i, 0) for i in badge.ids)
            badge.set_text(badge_text(count))
            badge.set_visible(count > 0)

        def badge(self, ids):
            """How many notifications the apps IDS have in the list."""
            badge = style(Gtk.Label(halign=Gtk.Align.END, valign=Gtk.Align.START), "tile-badge")
            badge.set_no_show_all(True)
            badge.ids = list(ids)
            self.badges.append(badge)
            badge.connect("destroy", lambda b: b in self.badges and self.badges.remove(b))
            self.show_badge(badge)
            return badge

        def badged(self, widget, ids):
            """WIDGET (an app's icon, or a folder's) with a badge at its top
            right counting the notifications of IDS."""
            over = Gtk.Overlay(halign=Gtk.Align.CENTER)
            # room beside the icon so the badge stands half out past its corner
            widget.set_margin_start(BADGE_ROOM)
            widget.set_margin_end(BADGE_ROOM)
            over.add(widget)
            badge = self.badge(ids)
            over.add_overlay(badge)
            over.set_overlay_pass_through(badge, True)
            return over

        def on_apps_changed(self, *_):
            self.apps_dirty = True
            if not self.is_open:
                self.prepare_later(1000)     # an install changes many files at once
            elif self.drag is None and self.busy == 0 and self.home.pane is None \
                    and not self.entry.get_text():
                self.apps_dirty = False
                self.load()
                self.home.update()

        def save(self):
            if self.unread:
                return
            try:
                save_config(self.cfg)
                self.unsaved = False
            except OSError as e:
                print("kiteshell.start: cannot save: %s" % e, file=sys.stderr)
                if not self.unsaved:         # once, until it works again
                    self.unsaved = True
                    self.tell("Start's arrangement could not be saved", "The disk is full" if e.errno == errno.ENOSPC else e.strerror or str(e))

        def tell(self, title, body):
            """A notification."""
            name = "org.freedesktop.Notifications"
            hints = {"desktop-entry": GLib.Variant("s", "kite-settings")}
            try:
                Gio.bus_get_sync(Gio.BusType.SESSION, None).call(
                    name, "/org/freedesktop/Notifications", name, "Notify",
                    GLib.Variant("(susssasa{sv}i)", ("Start", 0, "dialog-warning-symbolic", title, body, [], hints, -1)),
                    None, Gio.DBusCallFlags.NONE, -1, None, None)
            except GLib.Error as e:
                print("kiteshell.start: %s" % e.message, file=sys.stderr)

        def busy_add(self, n):
            self.busy = max(0, self.busy + n)

        # ------------------------------------------------------ the fade --
        def apply_level(self):
            self.card.set_opacity(self.level)
            slide = getattr(self, "slide", SLIDE)
            self.card.set_margin_bottom(GAP + getattr(self, "below", 0) - slide + int(round(slide * self.level)))

        def animate(self, target, duration):
            self.stop_animation()
            if not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
                self.finish(target)
                return
            self.anim = (None, duration * 1000.0, self.level, target)
            self.tick = self.window.add_tick_callback(self.on_tick)

        def stop_animation(self):
            if self.tick and self.window is not None:
                self.window.remove_tick_callback(self.tick)
            self.tick = 0
            self.anim = None

        def finish(self, target):
            self.stop_animation()
            self.level = target
            self.apply_level()
            if target <= 0.0 and not self.is_open:
                self.window.hide()

        def on_tick(self, _widget, clock):
            start, duration, begin, target = self.anim
            now = clock.get_frame_time()
            if start is None:
                start = now
                self.anim = (start, duration, begin, target)
            t = ease_out((now - start) / duration)
            self.level = begin + (target - begin) * t
            if t >= 1.0:
                self.tick = 0
                self.anim = None
                self.finish(target)
                return False
            self.apply_level()
            return True

        # ------------------------------------------------------- window --
        def build(self):
            win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, decorated=False)
            win.set_title("KiteOS Start")
            style(win, "kite-start-window")
            visual = win.get_screen().get_rgba_visual()
            if visual is not None:
                win.set_visual(visual)
            win.set_app_paintable(True)
            if GtkLayerShell.is_supported():
                GtkLayerShell.init_for_window(win)
                GtkLayerShell.set_namespace(win, NAMESPACE)
                GtkLayerShell.set_layer(win, GtkLayerShell.Layer.TOP)
                for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT,
                             GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM):
                    GtkLayerShell.set_anchor(win, edge, True)
                GtkLayerShell.set_exclusive_zone(win, 0)
                # The keyboard while open, so typing searches at once.
                # "On demand" would let an app window take it back, but
                # Wayfire 0.9 does not always give such a surface the focus
                # when it maps; an app window taking the focus is heard
                # from the compositor instead (watch_windows).
                GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.EXCLUSIVE)
            win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            win.connect("delete-event", lambda *_: self.close() or True)
            win.connect("key-press-event", self.on_key)
            win.connect("key-release-event", lambda _w, e: self.held.lift(e.keyval) and False)
            win.connect("button-press-event", self.on_press)
            win.connect("focus-out-event", self.on_focus_out)
            win.connect("notify::is-active", self.on_active)
            win.connect("set-focus", self.on_focus_widget)
            if DEBUG:
                def show_event(_w, e):
                    if e.type not in (Gdk.EventType.MOTION_NOTIFY, Gdk.EventType.KEY_RELEASE):
                        print("kiteshell.start: %s %s" % (e.type.value_nick, getattr(e, "x_root", "")),
                              flush=True)
                    return False
                win.connect("event", show_event)
                win.connect("notify::is-active", lambda w, *_: print(
                    "kiteshell.start: active=%s" % w.is_active(), flush=True))
            self.window = win
            self.target(win, "away")

            holder = Gtk.Box()
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.START,
                           valign=Gtk.Align.END, margin_start=GAP, margin_bottom=GAP)
            style(card, "kite-start")
            card.set_size_request(WIDTH, HEIGHT)
            self.card = card
            settings = Gtk.Settings.get_default()
            settings.connect("notify::gtk-theme-name", lambda *_: self.on_theme())
            settings.connect("notify::gtk-xft-dpi", lambda *_: None if self.is_open else self.prepare_later(300))
            self.on_theme()
            from . import autohide
            autohide.taken_changed.append(self.fit_room)
            holder.pack_start(card, True, True, 0)       # placed by halign/valign and margins
            win.add(holder)
            card.pack_start(self.search_box(), False, False, 0)

            self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                                   margin_start=14, margin_end=14 - BAR_ROOM, margin_bottom=14)
            self.home = startapps.Home(self)
            self.results = startresults.Results(self)
            self.content.pack_start(self.home, False, False, 0)
            self.content.pack_start(self.results, False, False, 0)
            area = Gtk.EventBox()          # drop on empty space: out of the row on top, or of a folder
            area.add(self.content)
            self.target(area, "area")
            area.add_events(Gdk.EventMask.TOUCH_MASK)
            self.follow_finger(area)
            scroll = Gtk.ScrolledWindow()
            self.quick_scrollbar(scroll)
            scroll.add(area)
            self.scroll = scroll
            self.area = area
            overlay = Gtk.Overlay()
            # in a box: with a scrolled window as its child, GTK's overlay
            # keeps what it lays over the list off the scroll bar's strip,
            # and the pinned title's line stopped short of the right edge
            holder_box = Gtk.Box()
            holder_box.pack_start(scroll, True, True, 0)
            overlay.add(holder_box)
            self.over, self.list_box = overlay, holder_box
            overlay.add_overlay(self.build_pinned_heading())
            self.pin_pass_through(overlay)
            overlay.add_overlay(self.home.index)
            self.home.index.set_margin_end(5)
            overlay.connect("size-allocate", lambda *_a: self.place_index())
            card.pack_start(overlay, True, True, 0)
            self.foot = startfoot.Foot(self)
            card.pack_start(self.foot, False, False, 0)
            self.closes_folder(self.field)
            self.closes_folder(self.foot)
            holder.show_all()
            self.results.hide()

        def on_theme(self):
            """High contrast: Start is solid (start.css .solid)."""
            name = Gtk.Settings.get_default().get_property("gtk-theme-name") or ""
            mark(self.card, "solid", "highcontrast" in name.lower())

        def search_box(self):
            """The field: a glass, the words, and at its right the way to a
            command, or (with words in it) a cross and the key that closes Start."""
            self.entry = Gtk.Entry(has_frame=False)
            style(self.entry, "search")
            self.entry.get_accessible().set_name("Search apps and files, or type > and a command")
            self.entry.connect("changed", self.on_words)
            self.entry.connect("populate-popup", self.on_entry_menu)
            self.typed = 0               # the wait until the words are looked for
            # GTK 3 hides an entry's placeholder while it has the focus, and
            # the search box has it whenever the drawer is open; so the hint
            # is a label over the empty box instead, shown focused or not.
            self.hint = style(Gtk.Label(label=SEARCH_HINT, halign=Gtk.Align.START, ellipsize=3), "hint")
            words = Gtk.Overlay()
            words.add(self.entry)
            words.add_overlay(self.hint)
            words.set_overlay_pass_through(self.hint, True)
            field = style(Gtk.Box(spacing=9), "search-box")
            field.pack_start(style(startkit.symbol("system-search-symbolic"), "glass"), False, False, 0)
            field.pack_start(words, True, True, 0)
            self.command = self.field_button("Run a command", Gtk.Label(label=">_"), self.on_command_button)
            style(self.command, "prompt")
            self.clear = self.field_button("Clear the search", startkit.symbol("edit-clear-symbolic"),
                                           lambda _b: self.set_words(""))
            self.escape = startkit.chip("Esc")
            for part in (self.command, self.clear, self.escape):
                part.show_all()
                part.set_no_show_all(True)
                field.pack_start(part, False, False, 0)
            self.field = Gtk.EventBox(visible_window=False, margin_start=20, margin_end=20, margin_top=20, margin_bottom=10)
            self.field.add(field)
            self.field.connect("button-press-event", lambda *_: self.entry.grab_focus())     # beside the words
            self.entry.connect("notify::has-focus", lambda *_: mark(field, "focused", self.entry.has_focus()))
            self.show_keys()
            return self.field

        @staticmethod
        def field_button(name, child, do):
            b = style(Gtk.Button(focus_on_click=False, valign=Gtk.Align.CENTER), "field-button")
            b.add(child)
            b.get_accessible().set_name(name)
            b.set_tooltip_text(name)
            b.connect("clicked", do)
            return b

        def on_entry_menu(self, _entry, menu):
            """Cut, Copy, Paste: the box's own menu does not close Start."""
            style(menu, "kite-menu")
            self.busy_add(1)
            menu.connect("deactivate", lambda *_: self.busy_add(-1))

        def show_keys(self):
            some = bool(self.entry.get_text())
            self.command.set_visible(not some)
            self.clear.set_visible(some)
            self.escape.set_visible(some)

        def set_words(self, text):
            self.entry.set_text(text)
            self.entry.grab_focus_without_selecting()
            self.entry.set_position(-1)

        def on_command_button(self, _b):
            self.set_words(">")

        def lay_over(self, pane):
            """An open folder over the lists (startapps.Pane)."""
            self.over.add_overlay(pane)
            self.over.reorder_overlay(pane, -1)

        def closes_folder(self, widget):
            """A press on WIDGET, outside the lists, closes an open folder too;
            it does its own work as well."""
            press = Gtk.GestureMultiPress(widget=widget)
            press.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            press.connect("pressed", lambda *_: self.home.close_folder())
            widget.closes_folder = press        # it lives as long as WIDGET

        def pale(self, part):
            """What an open folder leaves of the lists behind it."""
            for widget in (self.list_box, self.pin_box, self.home.index):
                widget.set_opacity(part)

        def place_index(self):
            """A to Z beside All Apps, or under the pinned title once that is there."""
            top = self.home.list.translate_coordinates(self.area, 0, 0)
            room = self.scroll.get_allocated_height()
            if top is None or room <= 1:
                return
            least = self.pinned.get_preferred_height()[1] + self.PIN_TOP + self.PIN_BOTTOM
            step = min(startapps.INDEX_STEP * self.text_scale(), (room - least - 8) / float(len(startdata.INDEX)))
            self.home.index.place(max(least, top[1] - self.scroll.get_vadjustment().get_value()), step)

        def text_scale(self):
            dpi = Gtk.Settings.get_default().get_property("gtk-xft-dpi")
            return dpi / (96.0 * 1024) if dpi > 0 else 1.0

        def quick_scrollbar(self, scroll):
            """A scroll bar that shows while the list scrolls or the pointer is
            on it and fades BAR_HIDE_MS after. GTK 3's overlay bar stays about
            three seconds, and that delay is fixed in GTK."""
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.ALWAYS)     # its room is always kept: nothing shifts
            scroll.set_overlay_scrolling(False)
            bar = scroll.get_vscrollbar()
            state = {"wait": 0, "over": False}

            def later():
                state["wait"] = 0
                mark(bar, "shown", state["over"])           # start.css fades it
                return False

            def show(*_):
                adj = scroll.get_vadjustment()
                if not self.is_open or adj.get_upper() <= adj.get_page_size():
                    return                  # prepare() scrolling the closed drawer to the top; nothing to scroll
                if state["wait"]:
                    GLib.source_remove(state["wait"])
                mark(bar, "shown", True)
                state["wait"] = GLib.timeout_add(BAR_HIDE_MS, later)

            def over(on):
                state["over"] = on
                show()
                return False

            scroll.get_vadjustment().connect("value-changed", show)
            bar.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
            bar.connect("enter-notify-event", lambda *_: over(True))
            bar.connect("leave-notify-event", lambda *_: over(False))

        # -------------------------------------------------------- icons --
        def icon(self, key, size):
            """The app KEY's icon as a picture SIZE px large."""
            return self.icons.image(self.by_id[key], size, self.window.get_scale_factor() if self.window is not None else 1)

        def named_icon(self, name, size):
            """An app's coloured icon by NAME."""
            return startkit.symbol(name, size)

        # ---- the section's title pinned at the top while its apps scroll ----
        PIN_TOP = 12        # the pinned title's text, from the list's top (the first heading's too)
        PIN_BOTTOM = 14     # and the room under it, clear of the apps (owner, 2026-12-08: more)

        def build_pinned_heading(self):
            """Owner, 2026-12-08: "when scroll the section title stick at the
            top". A copy of the section's title over the list's top, shown
            once its own heading has scrolled under it, in a frosted pill;
            it gives way as the next section's heading comes up. Looked at
            only when the list scrolls or is laid out: nothing runs while
            Start sits still."""
            # A pill (owner, 2026-12-12: "make the section subtitle stick as pills
            # with solid background", then "make the pills like frosted glass"),
            # the apps scrolling past beside it; clicks pass through. In the
            # middle, between the two columns, where it covers no name (since
            # 2026-12-25; it stood at the left over the first tile). The label is
            # the pill: GTK 3 gives a label its CSS padding and line, an event box
            # neither.
            self.pinned = style(Gtk.Label(xalign=0), "heading", "pinned-heading")
            pill = Gtk.EventBox(halign=Gtk.Align.CENTER, valign=Gtk.Align.START, visible_window=False,
                                margin_top=self.PIN_TOP - 7, margin_end=26)       # clear of the right column's icons
            pill.add(self.pinned)
            # frosted: before GTK paints the pill's tint, the apps under it, blurred
            self.pin_blur_cache = {}
            self.pinned.connect("draw", self.draw_pill_backdrop)
            self.pin_box = Gtk.EventBox(halign=Gtk.Align.CENTER, valign=Gtk.Align.START, visible_window=False)
            self.target(self.pin_box, "pill")       # only as large as the pill: a drag goes on beside and over it
            self.pin_box.add(pill)
            pill.show_all()
            self.pin_box.set_no_show_all(True)
            self.pin_idle = 0
            self.scroll.get_vadjustment().connect("value-changed", lambda *_a: self.pin_heading())
            self.content.connect("size-allocate", lambda *_a: self.pin_later())
            return self.pin_box

        def draw_pill_backdrop(self, label, cr):
            """The apps under the pinned title, blurred, under the pill's
            see-through tint and glass edge (start.css .pinned-heading)."""
            xy = label.translate_coordinates(self.area, 0, 0)
            width, height = label.get_allocated_width(), label.get_allocated_height()
            if xy is None or width <= 0 or height <= 0:
                return False
            # the drawer's own colour under the blur (light or dark with the mode)
            found, colour = label.get_style_context().lookup_color("theme_bg_color")
            base = (colour.red, colour.green, colour.blue) if found else None
            try:
                frosted_backdrop(cr, self.area, xy[0], xy[1], width, height, height / 2.0,
                                 base, self.pin_blur_cache)
            except Exception:                # the pill just shows its tint
                pass
            return False

        def pin_pass_through(self, overlay):
            overlay.set_overlay_pass_through(self.pin_box, True)

        def pin_later(self):
            if not self.pin_idle:
                self.pin_idle = GLib.idle_add(self.pin_heading)

        def pin_heading(self):
            self.pin_idle = 0
            self.place_index()
            value = self.scroll.get_vadjustment().get_value()
            height = self.pinned.get_preferred_height()[1] + self.PIN_TOP + self.PIN_BOTTOM
            current = upcoming = None
            for lab in (self.results if self.results.get_visible() else self.home).headings():
                if not lab.get_mapped():
                    continue
                xy = lab.translate_coordinates(self.area, 0, 0)
                if xy is None:
                    continue
                top = xy[1] - value
                if top + lab.get_allocated_height() <= 0:        # out of sight
                    current = lab
                else:
                    upcoming = top
                    break
            # the next heading close under it: no pinned title, so the two never overlap
            show = current is not None and (upcoming is None or upcoming >= height)
            if show:
                if self.pinned.get_text() != current.get_text():
                    self.pinned.set_text(current.get_text())
                self.pin_box.show()
            elif self.pin_box.get_visible():
                self.pin_box.hide()
            return False

        @staticmethod
        def heading(text, after_section=False):
            # A heading under another section stands clear of that section's apps.
            # (the first heading's text sits where the pinned one does)
            lab = Gtk.Label(label=text, xalign=0, margin_start=9, margin_bottom=12,
                            margin_top=SECTION_GAP if after_section else 13)
            return style(lab, "heading")

        # ------------------------------------------------------- what is shown --
        def on_words(self, _entry):
            """The words changed: looked for once typing pauses."""
            text = self.entry.get_text()
            self.stop_waiting()
            self.hint.set_visible(not text)
            self.show_keys()
            if self.typed:
                GLib.source_remove(self.typed)
                self.typed = 0
            if not text.strip():
                self.refresh()
            else:
                self.typed = GLib.timeout_add(WAIT_MS, self.refresh)

        def refresh(self):
            """The opening view, or what the words in the search box find."""
            if self.typed:
                GLib.source_remove(self.typed)
                self.typed = 0
            text = self.entry.get_text()
            self.shown_text = text        # what is now on show was drawn for this
            searching = bool(text.strip())
            changed = searching != self.results.get_visible()
            if searching:
                self.home.close_folder(animate=False)
                self.results.show(text)
            if changed:
                self.home.set_visible(not searching)
                self.home.index.set_visible(not searching)
                self.results.set_visible(searching)
                if not searching:
                    self.results.forget()
            if searching or changed:
                self.scroll.get_vadjustment().set_value(0)
            if self.searcher is not None:
                wanted = text if self.is_open and startcommands.command_of(text) is None else ""
                self.searcher.request(wanted)
            return False

        def keep_place(self, value):
            """The list was made again: back to where it stood once it is laid out."""
            def put():
                adj = self.scroll.get_vadjustment()
                adj.set_value(min(value, max(0, adj.get_upper() - adj.get_page_size())))
                return False
            GLib.idle_add(put, priority=GLib.PRIORITY_LOW)

        def scroll_to(self, widget):
            """WIDGET at the top, under the pinned title."""
            spot = widget.translate_coordinates(self.area, 0, 0)
            if spot is not None:
                adj = self.scroll.get_vadjustment()
                pill = self.pinned.get_preferred_height()[1] + self.PIN_TOP
                adj.set_value(max(0, min(spot[1] - pill, adj.get_upper() - adj.get_page_size())))

        def show_whole(self, widget):
            """Scroll as little as it takes to see all of WIDGET."""
            spot = widget.translate_coordinates(self.area, 0, 0)
            if spot is None:
                return
            adj = self.scroll.get_vadjustment()
            top, bottom, page = spot[1], spot[1] + widget.get_allocated_height(), adj.get_page_size()
            above = self.pinned.get_preferred_height()[1] + self.PIN_TOP if top > page / 2 else 8
            if top - above < adj.get_value() or bottom - top > page:
                adj.set_value(max(0, top - above))
            elif bottom + 8 > adj.get_value() + page:
                adj.set_value(bottom + 8 - page)

        # ------------------------------------------------------------- actions --
        def activate(self, item):
            """ITEM was pressed."""
            kind, value = item.what[0], item.what[1] if len(item.what) > 1 else None
            if kind == "app":
                self.launch(value)
            elif kind == "folder":
                self.home.open_folder(value)
            elif kind == "action":
                self.launch_action(value, item.what[2])
            elif kind == "recent":
                self.launch(value, [item.what[2]])
            elif kind == "run":
                self.run_command(value)
            elif kind == "quiet":
                self.run_command(value, quiet=True)
            elif kind == "start":
                self.spawn(value, item.what[2])
                self.close()
            elif kind == "kill":
                self.results.kill(item)
            elif kind == "write":
                self.set_words(">" + value)
            elif kind == "power":
                self.foot.open_power()
            elif kind == "forget":
                self.forget_command()
            elif kind == "more-apps":
                self.results.more += startresults.MORE_APPS
                self.results.show(self.entry.get_text())
            elif kind == "page":
                self.open_settings(value, item.what[2])
            elif kind == "file":
                self.open_file(value)
            elif kind == "more":
                self.spawn(["kite-files", "--search", value.strip()], "kite-files")
                self.close()
            elif kind == "web":
                self.open_uri(filesearch.web_search_url(value))

        def open_first(self):
            # The lists follow the words WAIT_MS after the last key: an Enter
            # before that would open a match of the text before. Draw them
            # for what the box says now first.
            if self.shown_text != self.entry.get_text():
                self.refresh()
            best = self.results.best if self.results.get_visible() else None
            if (best is None or best.what[0] == "web") and self.files_coming():
                # only the web so far (or a file of the letters before, greyed), but
                # the files' answer is on its way: they come first
                if not self.waiting:
                    self.waiting = GLib.timeout_add(FILES_MS, self.waited)
            elif best is not None and best.get_sensitive():       # never a file of the last search
                self.activate(best)

        def files_coming(self):
            """The files for the words in the box are still being looked for."""
            words = self.entry.get_text()
            return bool(words.strip()) and self.results.get_visible() and startcommands.command_of(words) is None \
                and self.results.files_text != words

        def on_files(self, text, found):
            """The files' answer; an Enter may be waiting for it."""
            self.results.on_files(text, found)
            if self.waiting and text == self.entry.get_text():
                self.stop_waiting()
                self.waited()

        def waited(self):
            self.waiting = 0
            best = self.results.best
            if self.is_open and best is not None and best.get_sensitive():
                self.activate(best)
            return False

        def stop_waiting(self):
            if self.waiting:
                GLib.source_remove(self.waiting)
                self.waiting = 0

        def launch(self, app_id, uris=(), close=True):
            """Start the app. GLib starts it through a short-lived middle
            process, so it is not the shell's child: it lives on when the
            shell ends or restarts. It runs in a scope of its own, apart
            from the desktop (kiteshell.appscope)."""
            from . import appscope
            self.cfg = record_use(self.cfg, app_id)
            ctx = appscope.hook(self.window.get_display().get_app_launch_context(), app_id)
            try:
                self.by_id[app_id]["info"].launch_uris_as_manager(
                    list(uris), ctx, GLib.SpawnFlags.SEARCH_PATH, None, None, None, None)
            except GLib.Error as e:
                print("kiteshell.start: %s" % e.message, file=sys.stderr)
            if close:
                self.save()
                self.close()

        def note_use(self, app_id):
            """APP_ID was opened somewhere else: from the taskbar, the desktop, a file, another app
            (kiteshell.taskbar tells). Recent is of every app, not only of those Start opened."""
            if self.apps_dirty and not self.is_open:
                self.apps_dirty = False             # it was installed a moment ago
                self.load()
            if self.unread or app_id not in {a["id"] for a in self.shown} or self.cfg.get("recent", [None])[:1] == [app_id]:
                return
            self.cfg = record_use(self.cfg, app_id)
            self.save()
            if not self.is_open:
                self.prepare_later(500)             # (while it is open nothing moves under the pointer)

        def launch_all(self, ids):
            for app_id in ids:
                self.launch(app_id, close=False)
            self.save()
            self.close()

        def launch_action(self, app_id, action):
            """One of the launcher's own actions (New Window ...)."""
            from . import appscope
            self.cfg = record_use(self.cfg, app_id)
            self.save()
            self.by_id[app_id]["info"].launch_action(
                action, appscope.hook(self.window.get_display().get_app_launch_context(), app_id))
            self.close()

        def run_command(self, command, quiet=False):
            """What was typed after ">", unchanged: in Terminal, or without a
            window."""
            if not command.strip():
                return
            self.cfg = startcommands.remember(self.cfg, command)
            self.save()
            if quiet:
                self.spawn(startcommands.quiet_argv(command), "command")
            else:
                self.spawn(startcommands.terminal_argv(command), "kite-terminal")
            self.close()

        def open_uri(self, uri):
            from . import appscope
            try:
                Gio.AppInfo.launch_default_for_uri(uri, appscope.launch_context())
            except GLib.Error as e:
                print("kiteshell.start: %s" % e.message, file=sys.stderr)
            self.close()

        def open_file(self, path, otherwise=None):
            """The file with its default app; a folder in Files (OTHERWISE when
            PATH is gone). Which of the two is asked without waiting: a network
            drive may not answer."""
            place = Gio.File.new_for_path(path)

            def answer(_file, result):
                try:
                    folder = place.query_info_finish(result).get_file_type() == Gio.FileType.DIRECTORY
                except GLib.Error:
                    folder = False
                    if otherwise:
                        self.open_file(otherwise)
                        return
                if folder and GLib.find_program_in_path("kite-files"):
                    self.spawn(["kite-files", path], "kite-files")
                else:
                    self.open_uri(place.get_uri())
            place.query_info_async("standard::type", Gio.FileQueryInfoFlags.NONE, GLib.PRIORITY_DEFAULT, None, answer)
            self.close()

        def open_location(self, path):
            """Files on the file's folder with the file selected."""
            if GLib.find_program_in_path("kite-files"):
                self.spawn(["kite-files", path], "kite-files")
                self.close()
            else:
                self.open_uri(Gio.File.new_for_path(os.path.dirname(path)).get_uri())

        def copy_path(self, path):
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(path, -1)
            self.close()

        def open_settings(self, page=None, row=None):
            self.spawn(["kite-settings"] + [p for p in (page, row) if p], "kite-settings")
            self.close()

        @staticmethod
        def spawn(argv, name):
            """Start ARGV in the home folder, in a scope named after NAME."""
            from . import appscope
            env = ["%s=%s" % kv for kv in os.environ.items() if kv[0] != "_WAYFIRE_SOCKET"]
            try:
                appscope.spawned(GLib.spawn_async(argv, envp=env, working_directory=os.path.expanduser("~"),
                                                  flags=GLib.SpawnFlags.SEARCH_PATH
                                                  | GLib.SpawnFlags.STDOUT_TO_DEV_NULL
                                                  | GLib.SpawnFlags.STDERR_TO_DEV_NULL), name)
            except GLib.Error as e:
                print("kiteshell.start: %s" % e.message, file=sys.stderr)

        def edit_launcher(self, app_id):
            """The app's .desktop file in a window (kite-launcher-editor)."""
            self.run_tool("kite-launcher-editor " + GLib.shell_quote(app_id).replace("%", "%%"), "Edit launcher")

        def run_tool(self, command, name):
            """Start one of KiteOS's own programs by its command, whether or
            not its launcher is shown in Start."""
            from . import appscope
            ctx = appscope.hook(self.window.get_display().get_app_launch_context(), command.split()[0])
            try:
                info = Gio.AppInfo.create_from_commandline(
                    command, name, Gio.AppInfoCreateFlags.SUPPORTS_STARTUP_NOTIFICATION)
                info.launch([], ctx)
            except GLib.Error as e:
                print("kiteshell.start: %s" % e.message, file=sys.stderr)
            self.close()

        def power(self, cmd):
            self.close(animate=False)
            if cmd is None:
                try:
                    from . import quick
                    quick.sign_out()
                    return
                except Exception as e:      # the panel's part is missing: logind's way
                    print("kiteshell.start: sign out: %s" % e, file=sys.stderr)
                    sid = os.environ.get("XDG_SESSION_ID")
                    cmd = ["loginctl", "terminate-session", sid] if sid else None
            from . import sessionend
            if cmd and sessionend.takes(cmd):
                sessionend.start(cmd[1])
            elif cmd:
                try:
                    GLib.spawn_async(cmd, flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL)
                except GLib.Error as e:
                    print("kiteshell.start: %s" % e.message, file=sys.stderr)

        def on_press(self, _window, event):
            """A press nobody in the drawer took: outside the drawer it closes."""
            if not self.is_open:
                return True
            spot = self.card.translate_coordinates(self.window, 0, 0)
            area = self.card.get_allocation()
            if spot is not None and not (spot[0] <= event.x_root < spot[0] + area.width and
                                         spot[1] <= event.y_root < spot[1] + area.height):
                self.close()
                return True
            return False

        def changed(self):
            """The arrangement is another one now."""
            self.cfg = tidy(self.cfg)
            self.save()
            self.home.update()

        # -------------------------------------------------- a finger's slide --
        def follow_finger(self, widget):
            finger = Gtk.GestureDrag(widget=widget, touch_only=True)
            finger.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            finger.connect("drag-begin", lambda g, *_: setattr(self, "slide_from", self.touch_time(g)))
            finger.connect("drag-update", self.on_finger_slides)
            finger.connect("drag-end", self.on_finger_slid)
            widget.finger = finger              # it lives as long as WIDGET

        def on_finger_slides(self, gesture, dx, dy):
            """A finger drags only what it has held first (kitetouch's rule, owner
            2026-12-07): one that moves at once scrolls the list, or
            sideways turns an open folder's page. In the folder there is no
            list that would take the ones up and down."""
            inside = self.home.pane is not None and gesture.get_widget() is self.home.pane.ground
            if self.slide_from and (abs(dx) > SLIDE_PX and abs(dx) > abs(dy) or inside and abs(dy) > SLIDE_PX):
                if self.touch_time(gesture) - self.slide_from < HELD_MS:
                    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                self.slide_from = 0
            elif abs(dy) > SLIDE_PX:
                self.slide_from = 0

        @staticmethod
        def touch_time(gesture):
            """When the finger itself did it: GTK's list holds a press back for a while."""
            event = gesture.get_last_event(gesture.get_last_updated_sequence())
            return event.get_time() if event is not None else 0

        def on_finger_slid(self, gesture, dx, dy):
            pane = self.home.pane
            if pane is not None and gesture.get_widget() is pane.ground and pane.pages > 1 and self.drag is None \
                    and abs(dx) >= max(PAGE_PX, abs(dy)):
                pane.show_page(pane.page + (1 if dx < 0 else -1))

        # ---------------------------------------------------- drag & drop --
        # From anywhere: into the cards on top, where the others move aside to
        # show where it will land (that pins it); over the middle of another
        # card, which lights up, to make a folder of the two, or over a folder
        # to put it in (a folder held this way opens); within an open folder
        # to arrange it. Held beside an open folder, the folder closes, and
        # Start is there to drop on. Off the cards, or out of a folder, onto Recent or All
        # Apps: unpinned, or out of the folder; the title there says so before.
        # All Apps is by the alphabet: there an app goes only into a folder.
        # Held at the list's upper or lower edge, it scrolls.
        def draggable(self, item):
            kitetouch.safe_drag(item)
            item.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, DRAGGED, Gdk.DragAction.MOVE)
            app_ = self.by_id.get(item.key)
            if app_ is not None and app_["info"].get_icon():
                item.drag_source_set_icon_gicon(appicon.of(app_["info"]))
            else:
                item.drag_source_set_icon_name("folder")
            item.connect("drag-begin", self.on_drag_begin)
            item.connect("drag-data-get", lambda w, _ctx, data, *_: data.set(data.get_target(), 8, w.key.encode()))
            item.connect("drag-end", self.on_drag_end)

        def target(self, widget, role):
            widget.role = role
            widget.drag_dest_set(Gtk.DestDefaults.DROP, DRAGGED, Gdk.DragAction.MOVE)
            widget.connect("drag-motion", self.on_drag_motion)
            widget.connect("drag-leave", self.on_drag_leave)
            widget.connect("drag-data-received", self.on_drop)

        def on_drag_begin(self, item, ctx):
            self.busy_add(1)
            # "was": cards or a folder's apps that made way -> their order before
            self.drag = {"src": item.key, "from": item.where, "folder": getattr(item, "folder", None), "item": item, "ctx": ctx,
                         "zone": None, "target": None, "made": None, "was": {}, "over": None, "lit": None, "off": False}
            mark(item, "dragged", True)
            # The compositor keeps the keyboard during a drag, so Start hears of
            # Escape through a binding that lives as long as the drag.
            from . import wf
            self.drag_keys = wf.Watch(lambda _e: self.cancel_drag(), method="command/register-binding",
                                      data={"binding": "KEY_ESC", "exec-always": True})

        def cancel_drag(self):
            """Nothing is dragged any more and nothing changes (Escape, Start
            closing). GTK and the compositor go on with their part, unseen,
            until the button is let go: after Gtk.drag_cancel the compositor
            (wlroots 0.18) gave no window the pointer until the next click."""
            d = self.drag
            if d is None or d["off"]:
                return
            d["off"] = True
            self.rest_drag()
            self.take_back()
            for widget, name in ((d["item"], "dragged"), (d["lit"], "drop-into")):
                if widget is not None:
                    mark(widget, name, False)
            import cairo
            Gtk.drag_set_icon_surface(d["ctx"], cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1))

        def rest_drag(self):
            """What runs only while something is dragged ends."""
            self.stop_hold()
            self.stop_aside()
            self.stop_scroll()
            self.stop_beside()
            self.home.say()
            if self.drag_keys is not None:
                self.drag_keys.close()
                self.drag_keys = None
            if self.home.pane is not None:
                self.home.pane.stop_edge()

        def on_drag_end(self, item, _ctx):
            """Dropped or not: drawn again as the arrangement now is."""
            self.busy_add(-1)
            self.rest_drag()
            d, self.drag = self.drag, None
            mark(item, "dragged", False)
            self.home.drawn.pop("cards", None)

            def again():
                self.home.update()
                if d is not None and d["made"] in self.cfg["folders"] and self.is_open:
                    self.home.open_folder(d["made"])
                return False
            GLib.idle_add(again)           # not from inside the drag's own signal

        def ghost_card(self, src):
            """SRC, dragged from elsewhere, has a faint card in the row: the gap
            shows where it will land."""
            if src not in self.home.cards.keys:
                self.home.cards.put(self.home.card(src, ghost=True))

        def scroll_edge(self, y):
            """The list scrolls while something is held at its edge (Y in it)."""
            way = -1 if y < DRAG_EDGE else (1 if y > self.scroll.get_allocated_height() - DRAG_EDGE else 0)
            if way != self.scroll_way:
                self.stop_scroll()
                self.scroll_way = way
                if way:
                    self.scroll_timer = GLib.timeout_add(16, self.scroll_on)

        def scroll_on(self):
            adj = self.scroll.get_vadjustment()
            adj.set_value(adj.get_value() + 7 * self.scroll_way)
            return True

        def stop_scroll(self):
            if self.scroll_timer:
                GLib.source_remove(self.scroll_timer)
            self.scroll_timer, self.scroll_way = 0, 0

        def on_drag_motion(self, widget, ctx, x, y, time_):
            d, role = self.drag, widget.role
            off = d is None or d["off"]
            Gdk.drag_status(ctx, 0 if off or role == "away" else Gdk.DragAction.MOVE, time_)
            if off:
                return True
            src, pane = d["src"], self.home.pane
            folder = src.startswith("folder:")
            if role == "area":             # beside and above the cards: not off them yet
                cards = self.home.cards
                spot = cards.translate_coordinates(self.area, 0, 0) if cards.get_mapped() else None
                role = "area" if spot is None or y > spot[1] + cards.get_allocated_height() else "beside"
            d["over"] = role
            at = widget.translate_coordinates(self.scroll, x, y)
            if role != "beside-folder":
                self.stop_beside()
            elif not self.beside:
                self.beside = GLib.timeout_add(BESIDE_MS, self.beside_folder)
            if role in ("away", "beside-folder", "cell", "pane"):             # Start's foot, its search box, the desktop round it: nothing happens there
                self.stop_scroll()
            elif at is not None:
                self.scroll_edge(at[1])
            self.take_back(None if role in ("row", "area", "away") else pane.cells if role in ("cell", "pane", "beside-folder") and pane is not None else self.home.cards)
            own = self.own_folder(widget)
            into_folder = role == "row" and widget.what[0] == "folder" and not folder and not own
            out = "" if role not in ("row", "area") or into_folder or own else \
                ": let go to take it out of “%s”" % d["folder"] if d["folder"] is not None else \
                ": let go to unpin it" if d["from"] == "card" else ""
            top = self.home.all_heading.translate_coordinates(widget, 0, 0)
            self.home.say(out, top is not None and y < top[1])
            mark(self.home.none, "drop-into", role == "none")
            if pane is not None:
                spot = widget.translate_coordinates(pane.ground, x, 0) if role in ("cell", "pane") else None
                pane.drag_edge(spot[0]) if spot is not None and not folder else pane.stop_edge()
            if role not in ("card", "cards", "row", "cell") or getattr(widget, "key", None) == src:
                return True
            if role == "cards":            # past the last card: it goes to the end
                zone = "after" if self.past_cards(x, y) else None
            elif role == "row":
                zone = "into" if into_folder else None
            else:
                zone = drop_zone(x, widget.get_allocated_width(), role == "card" and not folder)
                if zone == "into" and own:
                    zone = None
            mark(widget, "drop-into", zone == "into")
            d["lit"] = widget
            key = self.home.cards.keys[-1] if role == "cards" and zone else getattr(widget, "key", None)
            if (d["zone"], d["target"]) != (zone, key):
                self.stop_aside()
            d["zone"], d["target"] = zone, key
            if zone == "into":
                if widget.what[0] == "folder" and not self.hold_timer:
                    self.hold_timer = GLib.timeout_add(HOLD_OPEN_MS, self.hold_open, widget.what[1])
                return True
            self.stop_hold()
            if zone is not None and not self.aside:
                self.aside = GLib.timeout_add(ASIDE_MS, self.make_way, widget)
            return True

        def own_folder(self, widget):
            """Is WIDGET the folder that what is dragged came from?"""
            return getattr(widget, "what", ("", ""))[:2] == ("folder", self.drag["folder"])

        def take_back(self, but=None):
            """What made way stands as before, and the faint one is gone: letting
            go here would not put it there. Not in BUT, where the pointer is."""
            d = self.drag
            for cells in [c for c in d["was"] if c is not but]:
                before = d["was"].pop(cells)
                ghosts = [cells.items.pop(k) for k in cells.keys if k not in before]
                cells.keys = before
                cells.arrange()
                for ghost in ghosts:
                    ghost.destroy()

        def past_cards(self, x, y):
            """Is this place on the row of cards after the last of them?"""
            items = self.home.cards.shown_items()
            spot = items[-1].translate_coordinates(self.home.cards, 0, 0) if items else None
            return spot is not None and y >= spot[1] and x > spot[0] + items[-1].get_allocated_width()

        def make_way(self, widget):
            """The others move aside for the dragged one, once it has rested over
            WIDGET's edge for ASIDE_MS: what it only passes over stays, or the
            app one wants to drop it on would have moved away."""
            self.aside = 0
            d, pane = self.drag, self.home.pane
            target = d["target"] if d is not None and widget.role == "cards" else getattr(widget, "key", None)
            if d is None or d["zone"] not in ("before", "after") or d["target"] != target or target == d["src"]:
                return False
            src = d["src"]
            if widget.role in ("card", "cards"):
                cells = self.home.cards
                d["was"].setdefault(cells, list(cells.keys))
                self.ghost_card(src)
            elif widget.role == "cell" and not src.startswith("folder:") and pane is not None:
                cells = pane.cells
                d["was"].setdefault(cells, list(cells.keys))
                if src not in cells.keys:
                    cells.put(pane.cell(src, ghost=True))
            else:
                return False
            cells.keys = move_item(cells.keys, src, target, d["zone"] == "after")
            cells.arrange()
            d["zone"] = None               # done: the next move of the pointer looks again
            return False

        def stop_aside(self):
            if self.aside:
                GLib.source_remove(self.aside)
                self.aside = 0

        def on_drag_leave(self, widget, *_):
            mark(widget, "drop-into", False)
            if isinstance(widget, Item):
                self.stop_hold()
                self.stop_aside()

        def beside_folder(self):
            """Something is held beside the open folder: out of its way."""
            self.beside = 0
            if self.drag is not None:
                self.home.close_folder(animate=False)
            return False

        def stop_beside(self):
            if self.beside:
                GLib.source_remove(self.beside)
                self.beside = 0

        def hold_open(self, name):
            self.hold_timer = 0
            if self.drag is not None and name in self.cfg["folders"] \
                    and (self.home.pane is None or self.home.pane.name != name):
                self.home.open_folder(name)
            return False

        def stop_hold(self):
            if self.hold_timer:
                GLib.source_remove(self.hold_timer)
                self.hold_timer = 0

        def on_drop(self, widget, _ctx, _x, _y, _data, *_):
            """What the drop means for the arrangement; on_drag_end draws it."""
            d, role, cfg = self.drag, widget.role, self.cfg
            if d is None or d["off"]:
                return
            src, pane = d["src"], self.home.pane
            folder = src.startswith("folder:")
            if role == "cards" or role in ("card", "cell") and widget.key == d["target"]:
                self.make_way(widget)      # let go before it had rested there
            if role in ("card", "row") and d["zone"] == "into" and widget.key == d["target"]:
                kind, key = widget.what
                if kind == "folder":
                    cfg = add_to_folder(cfg, key, src)
                else:
                    before = set(cfg["folders"])
                    cfg = make_folder(cfg, src, key)
                    d["made"] = next(iter(set(cfg["folders"]) - before), None)
                if d["from"] == "card":
                    cfg = unpin(cfg, src)
            elif (role in ("card", "cards") or d["over"] == "beside") and self.home.cards in d["was"]:
                cfg = pin(cfg, src, self.home.cards.keys)
                if d["folder"] is not None:         # after it: with one app left, that one takes the folder's place
                    cfg = remove_from_folder(cfg, d["folder"], src)
            elif role in ("cell", "pane") and not folder and pane is not None:
                live = pane.cells.keys
                cfg = place_in_folder(cfg, src, pane.name, live if src in live else live + [src])
                if d["from"] == "card":
                    cfg = unpin(cfg, src)
            elif role == "none":
                cfg = pin(cfg if d["folder"] is None else remove_from_folder(cfg, d["folder"], src), src)
            elif (role == "row" and not self.own_folder(widget)) or d["over"] == "area":
                if d["folder"] is not None:
                    cfg = remove_from_folder(cfg, d["folder"], src)
                elif d["from"] == "card":
                    cfg = unpin(cfg, src)
            if cfg is not self.cfg:
                self.cfg = tidy(cfg)
                self.save()

        # ---------------------------------------------------- right-click --
        def on_button(self, item, event):
            if event is not None and event.button != 3:
                return False
            kind, key = item.what[0], item.what[1] if len(item.what) > 1 else None
            entries = {"file": self.file_menu, "app": self.app_menu, "folder": self.folder_menu, "run": self.command_menu}.get(kind)
            if kind == "recent":
                entries, key = self.file_menu, Gio.File.new_for_uri(item.what[2]).get_path()
            if entries is None or key is None:
                return True
            return self.show_entries(entries(key), item, event)

        def show_entries(self, entries, widget, event):
            menu = style(Gtk.Menu(), "kite-menu")
            self.fill_menu(menu, entries)
            mark(widget, "menu", True)     # so that it is seen whose menu it is
            menu.connect("deactivate", lambda *_: mark(widget, "menu", False))
            self.pop_menu(menu, widget, event)
            return True

        def fill_menu(self, menu, entries):
            """ENTRIES: None for a line, (words, what it does, or None when it
            cannot be done now, or a list of entries for a menu of its own)."""
            for entry in entries:
                if entry is None:
                    menu.append(Gtk.SeparatorMenuItem())
                    continue
                words, do = entry
                item = Gtk.MenuItem(label=words)
                if isinstance(do, list):
                    sub = style(Gtk.Menu(), "kite-menu")
                    self.fill_menu(sub, do)
                    item.set_submenu(sub)
                elif do is None:
                    item.set_sensitive(False)
                else:
                    item.connect("activate", lambda _i, do=do: do())
                menu.append(item)

        def file_menu(self, path):
            return [("Open", lambda: self.open_file(path)), ("Open file location", lambda: self.open_location(path)),
                    ("Copy path", lambda: self.copy_path(path))]

        def command_menu(self, command):
            entries = [("Run in Terminal", lambda: self.run_command(command)),
                       ("Run without a window", lambda: self.run_command(command, quiet=True)),
                       ("Write it in the search box", lambda: self.set_words(">" + command))]
            if command in startcommands.history(self.cfg):
                entries.append(("Remove from the last commands", lambda: self.forget_command(command)))
            return entries

        def forget_command(self, command=None):
            """COMMAND out of the last ones; all of them without."""
            self.cfg = dict(self.cfg, commands=[c for c in startcommands.history(self.cfg) if command is not None and c != command])
            self.save()
            self.results.show(self.entry.get_text())

        def pin_entry(self, key):
            if key in self.cfg["pinned"]:
                return ("Unpin from Start", lambda: self.do(lambda: unpin(self.cfg, key)))
            return ("Pin to Start", lambda: self.do(lambda: pin(self.cfg, key)))

        def folder_menu(self, name):
            ids = [i for i in self.cfg["folders"].get(name, []) if i in self.by_id]
            shown = self.home.pane is not None and self.home.pane.name == name

            def rename():
                if not shown:
                    self.home.open_folder(name)
                self.home.pane.edit()
            return [("Close" if shown else "Open", lambda: self.home.open_folder(name)), ("Rename", rename),
                    ("Launch all %d apps" % len(ids), lambda: self.launch_all(ids)), None, self.pin_entry(fkey(name)),
                    ("Remove folder (apps stay)", lambda: self.do(lambda: unfold(self.cfg, name)))]

        def app_menu(self, key):
            app_ = self.by_id[key]
            if classify(app_) == "phone":
                # a phone app goes in no folder, and the phone names it
                return [self.taskbar_entry(key)]
            home = folder_of(self.cfg, key)
            others = [(n, lambda n=n: self.do(lambda: unpin(add_to_folder(self.cfg, n, key), key)))
                      for n in self.cfg["folders"] if n != home]
            entries = [self.pin_entry(key), self.taskbar_entry(key), None]
            if home is not None:
                entries.append(("Move out of folder", lambda: self.do(lambda: remove_from_folder(self.cfg, home, key))))
            entries += [("Add to folder", others + ([None] if others else [])
                         + [("New folder: drag it onto a pinned app", None)]), None,
                        ("Edit launcher…", lambda: self.edit_launcher(key))]
            if key.startswith("kite-webapp-"):          # Web Apps writes its launcher, and removes it there
                entries[-1] = ("App settings…", lambda: self.web_app(key))
            if self.can_uninstall(app_):
                entries.append(("Uninstall in App Centre…", lambda path=app_["info"].get_filename(): self.uninstall(path)))
            return entries

        def web_app(self, key):
            """Web Apps at the settings of the app KEY: its name, icon, background, removing it."""
            self.spawn(["kite-webapps", "--app", key[len("kite-webapp-"):-len(".desktop")]], "kite-webapps")
            self.close()

        def taskbar_entry(self, key):
            from . import taskbar
            saved = taskbar.load_pins()
            pins = taskbar.default_pins(self.by_id) if saved is None else saved

            def toggle():
                try:
                    taskbar.save_pins(taskbar.toggle_pin(pins, key))       # the taskbar watches the file
                except OSError as e:
                    print("kiteshell.start: cannot pin: %s" % e, file=sys.stderr)
            return ("Unpin from taskbar" if key in pins else "Pin to taskbar", toggle)

        @staticmethod
        def can_uninstall(app_):
            """App Centre lists what a package or Flathub brought, KiteOS's own
            apps apart."""
            path = app_["info"].get_filename() or ""
            return bool(GLib.find_program_in_path("kite-app-centre")) and not path.startswith(os.path.expanduser("~/.local/")) \
                and not re.match(r"(org\.)?kite(os\.|-)", app_["id"])

        def uninstall(self, path):
            """App Centre at the app of the launcher PATH, with its menu open."""
            self.spawn(["kite-app-centre", "--app", path], "kite-apps")
            self.close()

        def pop_menu(self, menu, widget, event):
            """At the pointer, or under WIDGET when a key asked for it (no EVENT)."""
            if not self.is_open:             # pressed while Start fades out: its window is about to go
                return
            menu.show_all()
            self.busy_add(1)
            menu.connect("deactivate", lambda *_: self.busy_add(-1))
            menu.attach_to_widget(self.card)       # not to WIDGET: the words would take the size of a card's name
            if event is not None:
                menu.popup_at_pointer(event)
            else:
                menu.popup_at_widget(widget, Gdk.Gravity.SOUTH, Gdk.Gravity.NORTH, None)
                menu.select_first(False)

        def do(self, change):
            self.cfg = change()
            self.changed()

        # --------------------------------------------------------- keys --
        def on_key(self, _w, event):
            key, focus = event.keyval, self.window.get_focus()
            pane = self.home.pane
            naming = pane is not None and focus is not None and focus is pane.entry
            enter = key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter)
            if (enter or key == Gdk.KEY_space) and self.held.press(key, event.time) and (enter or isinstance(focus, Gtk.Button)):
                return True                  # held down: one press, never the answer to a question it made
            if self.foot.power_button.get_active():
                self.foot.power_key(key, ARROWS.get(Gdk.keyval_name(key)), enter)
                return True
            if key == Gdk.KEY_Escape:
                # The folder's name as it was, then the folder, then Start,
                # search text or not (it is cleared for the next opening anyway).
                if naming:
                    pane.rename(False)
                    self.window.set_focus(None)
                elif pane is not None and not pane.folding:
                    self.home.close_folder()
                else:
                    self.close()
                return True
            if naming:
                return False
            if event.state & Gdk.ModifierType.MOD1_MASK:
                return False
            quiet = enter and event.state & Gdk.ModifierType.CONTROL_MASK
            # Done here, not by the entry's key binding: bindings are matched
            # by key code, and a virtual keyboard (wtype, on-screen keyboards)
            # brings keymaps of its own that GTK 3's bindings do not always follow.
            if enter and isinstance(focus, Gtk.Button):
                if quiet and isinstance(focus, Item) and focus.what[0] == "run":
                    self.run_command(focus.what[1], quiet=True)
                else:
                    focus.clicked()
                return True
            if enter and focus is self.entry:
                command = startcommands.command_of(self.entry.get_text())
                if quiet and command is not None:
                    self.run_command(command, quiet=True)
                else:
                    self.open_first()
                return True
            if key in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab, Gdk.KEY_KP_Tab):
                return self.on_tab(key == Gdk.KEY_ISO_Left_Tab or bool(event.state & Gdk.ModifierType.SHIFT_MASK))
            way = ARROWS.get(Gdk.keyval_name(key))
            if way is not None and not event.state & Gdk.ModifierType.CONTROL_MASK and self.arrow(way, focus):
                return True
            if key == Gdk.KEY_F2 and pane is not None:
                pane.edit()
                return True
            if key == Gdk.KEY_Menu or (key == Gdk.KEY_F10 and event.state & Gdk.ModifierType.SHIFT_MASK):
                if isinstance(focus, Item):
                    return self.on_button(focus, None)
                if focus is not None and focus.is_ancestor(self.foot):
                    self.foot.menu()
                    return True
            # Typing anywhere searches (it folds an open folder). A space presses
            # what has the focus.
            if focus is not self.entry and event.string and event.string.isprintable() \
                    and not event.state & Gdk.ModifierType.CONTROL_MASK \
                    and not (event.string == " " and isinstance(focus, Gtk.Button)):
                # Put the character in ourselves: when the keyboard arrives
                # with this very key (Start opened by a click on the bar),
                # the entry is not focused yet and would drop it.
                self.entry.grab_focus_without_selecting()
                pos = self.entry.get_position()
                self.entry.insert_text(event.string, pos)
                self.entry.set_position(pos + len(event.string))
                return True
            return False

        def stops(self):
            """What the arrow keys walk through: the buttons on show, with where
            they are."""
            out = []

            def look(widget):
                if not widget.get_mapped() or not widget.get_sensitive():
                    return
                if isinstance(widget, Gtk.Button):
                    spot = widget.translate_coordinates(self.area, 0, 0)
                    if widget.get_can_focus() and spot is not None:
                        out.append((widget, (spot[0], spot[1], widget.get_allocated_width(), widget.get_allocated_height())))
                elif isinstance(widget, Gtk.Container):
                    widget.forall(look)
            pane = self.home.pane
            look(self.results if self.results.get_visible() else self.home if pane is None or pane.folding else pane.ground)
            return out

        def focus_on(self, widget):
            self.keyed = True
            widget.grab_focus()
            self.window.set_focus_visible(True)
            if widget.is_ancestor(self.area):
                self.show_whole(widget)
            return True

        def arrow(self, way, focus):
            """An arrow key: down from the search box to the first thing, then to
            the nearest one that way; up from the top back to the search box.
            False: GTK's (the text cursor in the box)."""
            index = self.home.index
            if focus is index:
                if way in ("up", "down"):
                    index.step(1 if way == "down" else -1)
                elif way == "left" and self.home.first_of(index.at) is not None:
                    self.focus_on(self.home.first_of(index.at))
                return True
            if focus is self.entry and (way in ("left", "right") or way == "up"):
                return False
            if focus is not None and focus.is_ancestor(self.foot):
                return False
            stops = self.stops()
            if not stops:
                return False
            here = next((n for n, (w, _r) in enumerate(stops) if w is focus), None)
            pane = self.home.pane
            if here is None:
                first = pane.cells.shown_items() if pane is not None and not pane.folding else None
                return way != "up" and self.focus_on(first[0] if first else stops[0][0])
            found = startdata.nearest([r for _w, r in stops], here, way)
            if pane is not None and way in ("left", "right") and focus.is_ancestor(pane.cells) \
                    and (found is None or not stops[found][0].is_ancestor(pane.cells)) and pane.turn(1 if way == "right" else -1):
                return True
            if found is not None:
                return self.focus_on(stops[found][0])
            if way == "up" and pane is None:
                self.entry.grab_focus_without_selecting()
                self.scroll.get_vadjustment().set_value(0)
            return True

        def on_tab(self, back):
            """Tab goes from part to part: the search box, the pinned apps,
            Recent, All Apps, the letters, each button of the foot; in an open
            folder only through that. In a command it writes out the first program."""
            focus = self.window.get_focus()
            command = startcommands.command_of(self.entry.get_text())
            completion = startcommands.completion(command, self.results.programs) if command else None      # of what is written now
            if focus is self.entry and not back and completion:
                self.set_words(">" + completion + " ")
                return True
            stops = [w for w, _r in self.stops()]
            home, parts = self.home, [[self.entry]]
            if self.results.get_visible():
                parts.append(stops)
            elif home.pane is not None and not home.pane.folding:
                parts = [[w for w in stops if w.is_ancestor(home.pane.cells)]]
                parts = [p for p in parts + [[w] for w in stops if not w.is_ancestor(home.pane.cells)] if p]
                at = next((n for n, p in enumerate(parts) if focus in p), None)
                return self.focus_on(parts[(-1 if back else 0) if at is None else (at + (-1 if back else 1)) % len(parts)][0])
            else:
                parts.append([w for w in stops if w.is_ancestor(home.cards)])
                parts.append([w for w in stops if w.is_ancestor(home.recent)])
                parts.append([w for w in stops if w.is_ancestor(home.list) or w.is_ancestor(home.phones)])
                parts.append([home.index])
            buttons = []

            def look(widget):
                if isinstance(widget, Gtk.Button) and widget.get_mapped() and widget.get_sensitive():
                    buttons.append([widget])
                elif isinstance(widget, Gtk.Container):
                    widget.forall(look)
            look(self.foot)
            parts = [p for p in parts + buttons if p]
            at = next((n for n, p in enumerate(parts) if focus in p), None)
            to = parts[(0 if back else 1) if at is None else (at + (-1 if back else 1)) % len(parts)][0]
            if to is self.entry:
                self.entry.grab_focus_without_selecting()
                return True
            if to is home.index:
                home.index.step(0)
            return self.focus_on(to)

        def on_focus_widget(self, _window, widget):
            """While searching, the best match is marked whenever the search box
            has the focus: Enter opens it. Elsewhere the ring says what Enter
            presses."""
            if self.results.best is not None:
                mark(self.results.best, "best", widget is None or widget is self.entry)

        def on_active(self, window, *_):
            # GTK on Wayland does not always send focus-out-event when the
            # compositor moves the keyboard to another window; is-active
            # follows it.
            if window.is_active():
                self.was_active = True
            else:
                self.on_focus_out()

        def on_focus_out(self, *_):
            # Another window took the keyboard: close (not while one of its
            # menus, its power menu or a drag is open).
            def check():
                self.focus_id = 0
                if self.is_open and self.was_active and self.busy == 0 and not self.window.is_active():
                    self.close(by_focus=True)
                return False
            if not self.focus_id:
                self.focus_id = GLib.timeout_add(150, check)
            return False

    return Start(app)


def note_use(app_id):
    """An app was opened: Start's Recent begins with it."""
    if _start is not None:
        _start.note_use(app_id)


def start(app):
    """Called once by kite-shell after its application has started."""
    global _start
    if _start is None:
        _start = _make_start(app)
    return _start


def stop(_app=None):
    global _start
    if _start is not None:
        _start.stop()
        _start = None


def main(argv=None):
    argv = sys.argv if argv is None else argv
    if len(argv) > 1 and argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    app = Gtk.Application(application_id=os.environ.get("KITE_SHELL_APP_ID", "org.kiteos.Shell.Test.Start"))

    def startup(a):
        a.hold()
        start(a)
    app.connect("startup", startup)
    app.connect("activate", lambda a: a.activate_action("start", None))
    app.connect("shutdown", stop)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 15, app.quit)
    return app.run(argv[:1])


if __name__ == "__main__":
    sys.exit(main())
