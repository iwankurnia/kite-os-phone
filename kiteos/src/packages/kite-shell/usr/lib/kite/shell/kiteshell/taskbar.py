"""Pinned apps and running windows on the bar, one button per app.

Windows come from Libxfce4windowing, which speaks the compositor's
foreign-toplevel protocol (the library stays although XFCE goes). A window's
app id is matched to a .desktop file: by desktop id, then StartupWMClass,
without regard to case (Brave's web-app windows carry their own id and
StartupWMClass, so each web app gets its own button), then by the name of
the program.

    left click      start the app; or bring all its windows on this desktop
                    to the front (the last used focused), or minimise them
                    all when they already are; windows only on another
                    desktop: that desktop (one window is picked from the
                    hover previews or the right-click menu)
    middle click    a new window
    right click     New window, Pin or Unpin, Move to (another desktop),
                    Close
    drag held on it files, text or a tab held over a button for 700 ms bring
                    the app's most recently used window to the front (on
                    another desktop: that desktop), so the drag goes on
                    into it; a drop on the button itself does nothing

Apps with windows on any desktop have buttons (kiteshell/desktops.py), as
Windows 11's "Show taskbar apps on: All desktops"; `kite-shell
taskbar_all_desktops = false` (Settings > Appearance > Taskbar, read live)
keeps to the desktop on screen. Pinned apps are on every desktop. The hover
previews and the right-click list show the app's windows on every desktop,
those on another desktop with its name in the list; picking one goes there.
While the compositor's preview pop-up (kite-peek) is up for a button, that
button shows no tooltip, as in Windows: it would sit under the pop-up as a
dark band.

A short grey line sits under a running app, a longer accent-coloured one under
the focused one, and a shorter, fainter grey one under an app whose windows
are all on other desktops. Pins are kept in ~/.config/kite/taskbar.json; until the person
pins or unpins something, the pins are KiteOS's own (see DEFAULT_PINS).
Resting the pointer on a button shows its windows' previews through the
compositor's kite-peek plug-in when it is there.

Costs nothing while idle: it waits for the compositor's window events, a
Gio monitor on taskbar.json, the "apps installed or removed" signal, the
desktops model's "changed" (a switch, a new or closed desktop, a moved
window) and the shell's one watch on shell.ini. The 700 ms drag timer runs
only while something is being dragged over a button.
"""
import json
import os
import time

from . import appicon, webapps

# First-run pins: each entry is a list of desktop ids, the first installed
# one is taken (ours, or the XFCE app it replaces while ours is not there).
DEFAULT_PINS = (
    ("kite-install",),
    ("brave-browser",),
    ("onlyoffice-desktopeditors",),
    ("kite-files", "thunar"),
    ("kite-terminal", "xfce4-terminal"),
    ("kite-apps",),
    ("kite-settings",),
)
SUFFIX = ".desktop"
SIGN_IN_S = 20                 # windows this soon after the shell came are the sign-in's own: Start's Recent does not count them
BORN = time.monotonic()
PEEK_DELAY_MS = 400            # resting on a button this long shows its windows' previews
MOVE_TARGET = "application/x-kite-taskbar-button"   # a button dragged along the bar
DRAG_RAISE_MS = 700            # a drag held over a button this long brings its app's window up
ALL_DESKTOPS_KEY = "taskbar_all_desktops"   # kite-shell key: apps of every desktop (default) or this one's


def all_desktops(values):
    """shell.ini's [kite-shell] VALUES: whether the taskbar shows the apps of
    every desktop (the default, as Windows 11) or only the one on screen."""
    value = (values or {}).get(ALL_DESKTOPS_KEY)
    if value is None or str(value).strip() == "":
        return True
    return str(value).strip().lower() in ("true", "1", "yes", "on")


def split_by_desktop(windows, places, current, everywhere=True):
    """WINDOWS (in the order they opened) and PLACES (each one's desktop) ->
    {window: desktop} for those on another desktop that the bar shows, and
    the shown windows in order. Without EVERYWHERE only CURRENT's."""
    away, shown = {}, []
    for window, desktop in zip(windows, places):
        if desktop == current:
            shown.append(window)
        elif everywhere:
            away[window] = desktop
            shown.append(window)
    return shown, away


# ---------------------------------------------------------------- data

def pins_path():
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(home, "kite", "taskbar.json")


def stem(desktop_id):
    """"Thunar.desktop" -> "thunar"."""
    name = desktop_id or ""
    if name.lower().endswith(SUFFIX):
        name = name[:-len(SUFFIX)]
    return name.lower()


def load_pins(path=None):
    """The pinned desktop ids, or None when the person never changed them."""
    try:
        with open(path or pins_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    pins = data.get("pins") if isinstance(data, dict) else None
    if not isinstance(pins, list):
        return None
    out = []
    for pin in pins:
        if isinstance(pin, str) and pin and pin not in out:
            out.append(pin)
    return out


def save_pins(pins, path=None):
    """Write the whole file and rename it into place."""
    path = path or pins_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"pins": list(pins)}, f, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def default_pins(installed, choices=DEFAULT_PINS):
    """KiteOS's pins among the INSTALLED desktop ids (any case)."""
    have = {stem(i): i for i in installed}
    out = []
    for names in choices:
        for name in names:
            if name in have:
                out.append(have[name])
                break
    return out


def toggle_pin(pins, desktop_id):
    """A new list with DESKTOP_ID pinned (at the end) or unpinned."""
    if desktop_id in pins:
        return [p for p in pins if p != desktop_id]
    return list(pins) + [desktop_id]


def program_name(command):
    """The program a .desktop file's Exec line runs: "env A=1 /usr/bin/foo %U"
    -> "foo"."""
    words = (command or "").split()
    while words and (words[0] == "env" or "=" in words[0]):
        words.pop(0)
    return os.path.basename(words[0]).lower() if words else ""


def build_index(entries):
    """ENTRIES: [(desktop id, StartupWMClass or None, Exec or None)], the
    first of two with the same key wins."""
    index = {"ids": {}, "classes": {}, "tails": {}, "programs": {}}
    for desktop_id, wm_class, command in entries:
        key = stem(desktop_id)
        if not key:
            continue
        index["ids"].setdefault(key, desktop_id)
        if wm_class:
            index["classes"].setdefault(wm_class.lower(), desktop_id)
        index["tails"].setdefault(key.rsplit(".", 1)[-1], desktop_id)
        program = program_name(command)
        if program:
            index["programs"].setdefault(program, desktop_id)
    return index


def match_app(app_ids, index):
    """The desktop id for a window with these app ids (Wayland gives one;
    an X11 window gives its instance and class names), or None."""
    for name in app_ids:                # a web app's window (kite-webapps): its app id says whose, whatever page it began with
        web = webapps.of_window(name)
        if web:
            return index["ids"].get(web)
    names = [stem(a) for a in app_ids if a]
    for table in ("ids", "classes"):
        for name in names:
            if name in index[table]:
                return index[table][name]
    for name in names:
        # org.example.App with App.desktop, or app with org.example.App.desktop
        tail = name.rsplit(".", 1)[-1]
        if tail in index["ids"]:
            return index["ids"][tail]
        if name in index["tails"]:
            return index["tails"][name]
    for name in names:
        if name in index["programs"]:
            return index["programs"][name]
    return None


def group_key(app_ids, index):
    """What groups windows on one button: the desktop id, or the app id for
    windows of an app without a launcher."""
    found = match_app(app_ids, index)
    if found:
        return found
    for name in app_ids:
        if name:
            return "window:" + name.lower()
    return "window:"


def arranged_pins(saved, pins, keys, moved, pinnable=True):
    """The pins after a button was dragged to a new place (owner,
    2026-12-08: arrange the taskbar's icons with drag and drop). KEYS: the
    buttons on the bar from left to right as the drag left them; MOVED: the
    one dragged. Pins keep KEYS' order; MOVED, when not pinned, is pinned if
    it was left among the pins, a pin after it (and can be: PINNABLE; let go
    after the pins it stays unpinned). Pins not on the bar (an app not
    installed now) keep their places after the rest."""
    pinned = set(pins)
    want = [k for k in keys if k in pinned]
    if moved not in pinned and pinnable and moved in keys:
        at = keys.index(moved)
        if any(k in pinned for k in keys[at + 1:]):
            want.insert(len([k for k in keys[:at] if k in pinned]), moved)
    return want + [p for p in saved if p not in want and p not in keys]


def order(pins, running):
    """The buttons from left to right: the pins, then the other running apps
    in the order they were opened."""
    out = list(pins)
    for key in running:
        if key not in out:
            out.append(key)
    return out


def match_views(windows, views, aligned=False):
    """The compositor's view ids for the taskbar's WINDOWS ([(app ids, title,
    pid)], as Libxfce4windowing gives them), in that order, from VIEWS
    (wf.views(): dicts with "id", "app-id", "title", "pid"). Matched on app id
    and pid and title; a window without an exact match takes a view of the
    same app (and pid when known) that is still free. Each view is used once;
    windows that match nothing are left out (ALIGNED: None in their place,
    so the list lines up with WINDOWS)."""
    free = list(views or [])
    ids = []

    def same_app(window_ids, view):
        app = (view.get("app-id") or "").lower()
        return bool(app) and any((a or "").lower() == app for a in window_ids)

    def same_pid(pid, view):
        return not pid or not view.get("pid") or int(view["pid"]) == int(pid)

    unmatched = []
    for app_ids, title, pid in windows:
        hit = next((v for v in free if same_app(app_ids, v) and same_pid(pid, v)
                    and (v.get("title") or "") == (title or "")), None)
        if hit is None:
            unmatched.append((len(ids), app_ids, pid))
            ids.append(None)
        else:
            free.remove(hit)
            ids.append(hit["id"])
    for position, app_ids, pid in unmatched:
        hit = next((v for v in free if same_app(app_ids, v) and same_pid(pid, v)), None)
        if hit is not None:
            free.remove(hit)
            ids[position] = hit["id"]
    return ids if aligned else [i for i in ids if i is not None]


def from_touch(event):
    """True for an enter or leave that GTK made from a finger on the touch
    screen (GDK 3 sends an enter when a finger goes down and a leave when it
    lifts, mode TOUCH_BEGIN / TOUCH_END, its source device the touch screen).
    The hover previews and the desktops flyout start only for a mouse, a
    touchpad or a pen (owner, 2026-12-07: no hover from touch); a tap still
    clicks. kite-touchpad's virtual pointer (Touchpad mode, the long-press
    right click) is a pointer, not touch."""
    try:
        from gi.repository import Gdk
    except ImportError:
        return False
    mode = getattr(event, "mode", None)
    try:
        if mode in (Gdk.CrossingMode.TOUCH_BEGIN, Gdk.CrossingMode.TOUCH_END):
            return True
    except AttributeError:
        pass
    try:
        device = event.get_source_device()
        return device is not None and device.get_source() == Gdk.InputSource.TOUCHSCREEN
    except (AttributeError, TypeError):
        return False


def peek_labels(windows, ids, desktop_name):
    """kite-peek's "labels": {view id (text): desktop name} for the WINDOWS
    (lined up with their view IDS) that are on another desktop; the pop-up
    draws it after the title ("Title · Desktop 2")."""
    out = {}
    for window, view in zip(windows, ids):
        name = desktop_name(window) if view is not None else None
        if name:
            out[str(view)] = name
    return out


def wf_apps(views):
    """App windows of the compositor's list, the most recently used first."""
    from . import wf
    return wf.order_views(views if isinstance(views, list) else [])


def group_action(mine, here_mru, stamps):
    """What a left click on an app's button does to its windows on this
    desktop (owner, 2026-12-02: "bring all window to the front, like when
    only 1 window").

    MINE: [(view id or None, minimised)] the app's windows, in the bar's
    order; HERE_MRU: the view ids of every window on this desktop that is
    not minimised, the most recently used first (the compositor raises what
    it focuses, so this is the stacking order); STAMPS: {view id: last
    focus time}.

    Returns ("minimise", [indices into MINE]) when the app's windows are
    already the top ones and none is minimised (the same toggle a single
    window has), else ("raise", [indices]) in the order to bring them
    forward: the least recently used first, so that they keep their own
    order among themselves and the most recently used ends on top, focused."""
    ids = [v for v, _m in mine]
    known = [v for v in ids if v is not None]
    minimised = any(m for _v, m in mine)
    top = list(here_mru[:len(mine)])
    if mine and not minimised and len(known) == len(mine) and set(top) == set(known):
        return "minimise", list(range(len(mine)))
    order = sorted(range(len(mine)), key=lambda i: (ids[i] is not None, stamps.get(ids[i], -1)))
    return "raise", order


def drag_target(placed, current):
    """Which window a drag held over an app's button brings forward
    (Windows: hover a dragged file over a taskbar button and the app comes
    up, so the drag goes on into it).

    PLACED: [(view id, desktop, last focus time)] for the app's windows,
    desktop -1 for a window on every desktop; CURRENT: the desktop on screen.
    Returns (view id, desktop to switch to or None): the most recently used
    window on this desktop, else the most recently used one elsewhere, with
    its desktop; (None, None) when the app has no window."""
    here = [p for p in placed if p[1] in (current, -1)]
    pool = here or [p for p in placed if p[1] >= 0]
    if not pool:
        return None, None
    view, desktop, _stamp = max(pool, key=lambda p: p[2])
    return view, (None if here else desktop)


class DragHover:
    """The timer behind "hold a drag over a taskbar button and its app comes
    up": the first drag-motion over a button starts one DRAG_RAISE_MS
    timer; moving within the button leaves it running; another button
    starts it again; drag-leave (and the drop) stops it. FIRE(key) runs once
    per stay on a button. No timer while nothing is dragged.

    ADD(ms, callback) and REMOVE(source) are GLib's timeout_add and
    source_remove (given so the logic can be tested without a main loop)."""

    def __init__(self, fire, add, remove, delay=None):
        self.fire = fire
        self.add, self.remove = add, remove
        self.delay = DRAG_RAISE_MS if delay is None else delay
        self.key = None                         # the button the drag is over
        self.due = 0                            # the running timer, 0 for none

    def motion(self, key):
        if key == self.key:
            return
        self.stop()
        self.key = key
        self.due = self.add(self.delay, self.on_due)

    def leave(self, key=None):
        if key is None or key == self.key:
            self.stop()
            self.key = None

    def stop(self):
        if self.due:
            self.remove(self.due)
            self.due = 0

    def on_due(self, *_args):
        self.due = 0
        if self.key is not None:
            self.fire(self.key)
        return False                            # one-shot


def wrap_tip(text):
    from .tips import wrap
    return wrap(text)


def short(title, limit=48):
    title = " ".join((title or "").split())
    return title if len(title) <= limit else title[:limit - 1].rstrip() + "…"


def window_label(title, desktop, fallback):
    """A window's row in the right-click list: its title, and the name of
    the other desktop it is on."""
    text = short(title) or fallback
    return "%s (%s)" % (text, desktop) if desktop else text


def button_tip(name, windows):
    """An app button's tooltip. WINDOWS: [(title, the other desktop's name or
    None)], this desktop's first. One window: its whole title (GTK wraps a
    long tooltip, A5-20); several: how many, and how many are elsewhere."""
    if not windows:
        return name
    if len(windows) == 1:
        title = " ".join((windows[0][0] or "").split())
        tip = title or name
        return "%s (%s)" % (tip, windows[0][1]) if windows[0][1] else tip
    away = [d for _t, d in windows if d]
    if not away:
        return "%s (%d windows)" % (name, len(windows))
    where = away[0] if len(set(away)) == 1 else "other desktops"
    return "%s (%d windows, %d on %s)" % (name, len(windows), len(away), where)


def slots_for(room, button, spacing=0):
    """How many buttons BUTTON px wide, SPACING px apart, fit in ROOM px
    (at least one); None (no limit) when the room is not known yet."""
    if room is None or button <= 0:
        return None
    return max(1, (int(room) + spacing) // (button + spacing))


def split_overflow(keys, slots, focused=None):
    """(on the bar, in the overflow card) for the buttons KEYS when SLOTS
    buttons fit (None: no limit). With too many, the last slot is the "…"
    button and the rest go into its card, in order; the FOCUSED app is never
    hidden there: it takes the last place on the bar (as Windows 11 does) and
    the button it replaces goes first in the card."""
    keys = list(keys)
    if slots is None or len(keys) <= slots:
        return keys, []
    shown = max(0, slots - 1)
    bar, rest = keys[:shown], keys[shown:]
    if focused in rest and bar:
        rest.remove(focused)
        rest.insert(0, bar[-1])
        bar[-1] = focused
    return bar, rest


MORE_COLUMNS = 6                # the overflow card's grid


# ---------------------------------------------------------------- the bar's part

class Taskbar:
    ICON = 24
    evened = False                              # icons of one size to the eye (appicon.even): in the dock

    def set_icon_size(self, px, evened=False):
        """The apps' icon size (the tablet layout's dock draws them larger, and
        EVENED: a round icon no larger to the eye than a narrow one)."""
        self.ICON, self.evened = int(px), evened
        self.show_icons()

    def show_icons(self):
        """All again: another size, icon theme or screen scale."""
        for item in list(self.buttons.values()):
            if hasattr(item, "set_icon"):
                item.set_icon()

    def set_docked(self, on):
        """The tablet layout's dock: a divider between the pinned apps and
        the other open ones, as the macOS and iPadOS Docks keep recent apps
        apart (owner: "learn ios, macos and android doc")."""
        self.docked = bool(on)
        self.sync()

    def __init__(self, app):
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Libxfce4windowing", "0.0")
        from gi.repository import Gio, Gtk, Libxfce4windowing as Xfw
        self.app = app
        self.Gtk, self.Gio = Gtk, Gio
        self.widget = Gtk.Box(spacing=2)
        self.widget.get_style_context().add_class("tasks")
        # The buttons on the bar, then "…" when they do not all fit: it opens
        # a card with the rest (Windows 11's taskbar overflow). The panel
        # says how many fit (set_slots); the right end never moves.
        self.inline = Gtk.Box(spacing=2)
        self.widget.pack_start(self.inline, False, False, 0)
        self.docked = False
        self.split = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        self.split.get_style_context().add_class("dock-split")
        self.split.set_no_show_all(True)
        self.slots = None
        self.tucked = []                        # group keys in the overflow card
        self.card = None
        self.more = self.make_more_button()
        self.widget.pack_start(self.more, False, False, 0)
        self.buttons = {}                       # group key -> AppButton
        self.windows = []                       # in the order they opened
        self.handlers = {}                      # window -> [handler ids]
        self.index = build_index([])
        self.infos = {}                         # desktop id -> Gio.DesktopAppInfo
        self.saved = None
        self.pins = []
        self.moving = None                      # the button being dragged to a new place
        self.path = pins_path()
        self.read_apps()
        self.read_pins()

        self.app_monitor = Gio.AppInfoMonitor.get()
        self.app_monitor.connect("changed", self.on_apps_changed)
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
        except OSError:
            pass
        self.pin_monitor = Gio.File.new_for_path(self.path).monitor_file(Gio.FileMonitorFlags.NONE, None)
        self.pin_monitor.connect("changed", self.on_pins_changed)

        self.peek = None                        # kite-peek in the compositor? (asked on first hover)
        self.peek_watch = None
        self.peek_for = None                    # the button the pop-up is up for
        self.hover_due = 0
        from gi.repository import GLib
        self.drag = DragHover(self.on_drag_due, GLib.timeout_add, GLib.source_remove)
        from . import desktops, shellconf
        self.away = {}                          # window on another desktop -> that desktop
        self.uncounted = set()                  # new windows whose app Start's Recent has not been told of
        self.everywhere = all_desktops(shellconf.values())
        shellconf.watch(self.on_choices)
        self.desktops = desktops.get()
        self.desktops.connect(self.sync)
        self.screen = Xfw.Screen.get_default()
        self.screen.connect("window-opened", self.on_opened)
        self.screen.connect("window-closed", self.on_closed)
        self.screen.connect("active-window-changed", lambda *_a: self.on_active_changed())
        for window in self.screen.get_windows() or []:
            self.track(window)
        self.sync()

    # ---- the overflow ("…" and its card) ----
    def make_more_button(self):
        Gtk = self.Gtk
        button = Gtk.Button()
        button.get_style_context().add_class("task")
        button.get_style_context().add_class("more")
        button.set_valign(Gtk.Align.CENTER)
        overlay = Gtk.Overlay()
        image = Gtk.Image.new_from_icon_name("view-more-horizontal-symbolic", Gtk.IconSize.MENU)
        image.set_pixel_size(16)
        image.set_property("use-fallback", True)
        overlay.add(image)
        mark = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.END)
        mark.get_style_context().add_class("mark")
        overlay.add_overlay(mark)
        overlay.set_overlay_pass_through(mark, True)
        button.add(overlay)
        button.set_tooltip_text("More apps")
        button.connect("clicked", self.on_more)
        button.connect("size-allocate", lambda *_a: self.tucked_geometry())
        button.set_no_show_all(True)
        overlay.show_all()
        return button

    def set_slots(self, slots):
        """How many buttons fit on the bar (None: all of them)."""
        if slots != self.slots:
            self.slots = slots
            self.sync()

    def overflow_card(self):
        if self.card is None:
            self.card = _make_overflow(self)
        return self.card

    def on_more(self, button):
        self.hide_peek(now=True)
        if self.tucked:
            self.overflow_card().toggle(button)

    def on_active_changed(self):
        from . import popup
        if popup.current() is not None and self.screen.get_active_window() is not None:
            # A window came forward (Settings opened from quick settings,
            # say): the open card steps aside, as Windows' do (A1-23).
            popup.close_all()
        if self.slots is not None and len(self.buttons) > self.slots:
            self.sync()                         # the focused app comes out of the card
        else:
            self.update_states()

    def tucked_geometry(self):
        for key in self.tucked:
            item = self.buttons.get(key)
            if item is not None:
                item.geometry_soon()

    def place_buttons(self, shown, tucked):
        """Buttons SHOWN on the bar in that order, TUCKED in the card."""
        Gtk = self.Gtk
        card = self.overflow_card() if tucked else self.card
        for key in tucked:
            button = self.buttons[key].button
            parent = button.get_parent()
            if parent is not None and parent is not card.grid:
                parent.remove(button)
        for position, key in enumerate(shown):
            button = self.buttons[key].button
            parent = button.get_parent()
            if parent is not self.inline:
                if parent is not None:
                    parent.remove(button)
                self.inline.pack_start(button, False, False, 0)
            self.inline.reorder_child(button, position)
        # the dock's divider after the pins, when there are pins and others
        pinned = len([k for k in shown if k in self.pins])
        if self.docked and 0 < pinned < len(shown):
            if self.split.get_parent() is not self.inline:
                self.inline.pack_start(self.split, False, False, 0)
            self.inline.reorder_child(self.split, pinned)
            self.split.show()
        else:
            self.split.hide()
        if card is not None:
            for child in card.grid.get_children():
                card.grid.remove(child)
            columns = max(1, min(MORE_COLUMNS, len(tucked)))
            for i, key in enumerate(tucked):
                card.grid.attach(self.buttons[key].button, i % columns, i // columns, 1, 1)
            card.grid.show_all()
        moved = set(tucked) ^ set(self.tucked)
        self.tucked = list(tucked)
        for key in moved:
            item = self.buttons.get(key)
            if item is not None:
                item.geometry_soon()
        self.more.set_visible(bool(tucked))
        if not tucked and card is not None and card.is_open:
            card.close(animate=False)
        elif card is not None and card.is_open:
            card.fit()
        self.widget.queue_resize()

    def update_more(self):
        """The "…" button's mark: grey while an app in its card runs."""
        context = self.more.get_style_context()
        running = any(self.buttons[k].windows for k in self.tucked if k in self.buttons)
        focused = any(self.buttons[k].active() is not None for k in self.tucked if k in self.buttons)
        for name, on in (("running", running), ("focused", focused)):
            if on:
                context.add_class(name)
            else:
                context.remove_class(name)

    # ---- apps and pins ----
    def read_apps(self):
        entries = []
        self.infos = {}
        # (a stable order: of two launchers for one window the one people see comes first, not a hidden helper)
        for info in sorted(self.Gio.AppInfo.get_all(), key=lambda i: not i.should_show()):
            desktop_id = info.get_id()
            if not desktop_id or desktop_id in self.infos:
                continue
            self.infos[desktop_id] = info
            entries.append((desktop_id, info.get_startup_wm_class(), info.get_commandline()))
        self.index = build_index(entries)

    def read_pins(self):
        self.saved = load_pins(self.path)
        if self.saved is None:
            self.pins = default_pins(self.infos)
        else:
            self.pins = [p for p in self.saved if p in self.infos]

    def on_apps_changed(self, _monitor):
        self.read_apps()
        self.read_pins()
        self.sync()

    def on_pins_changed(self, *_args):
        if load_pins(self.path) != self.saved:
            self.read_pins()
            self.sync()

    def on_choices(self, keys):
        """shell.ini changed: follow "Show taskbar apps on" at once."""
        if ALL_DESKTOPS_KEY not in keys:
            return
        from . import shellconf
        everywhere = all_desktops(shellconf.values())
        if everywhere != self.everywhere:
            self.everywhere = everywhere
            self.sync()

    # ---- arranging the buttons (drag and drop) ----
    def start_move(self, key):
        self.moving = key
        self.hide_peek(now=True)

    def move_over(self, key):
        """The dragged button takes the place of the one it is over, live."""
        if self.moving is None or key == self.moving:
            return
        dragged, over = self.buttons.get(self.moving), self.buttons.get(key)
        if dragged is None or over is None or over.button.get_parent() is not self.inline \
                or dragged.button.get_parent() is not self.inline:
            return
        children = self.inline.get_children()
        self.inline.reorder_child(dragged.button, children.index(over.button))

    def finish_move(self):
        """Keep the order the drag left (save the pins), once."""
        key, self.moving = self.moving, None
        if key is None:
            return
        keys = [k for c in self.inline.get_children() for k, b in self.buttons.items() if b.button is c]
        self.saved = arranged_pins(self.saved or [], self.pins, keys, key, key in self.infos)
        try:
            save_pins(self.saved, self.path)
        except OSError as e:
            print("kiteshell.taskbar: %s" % e)
        self.pins = [p for p in self.saved if p in self.infos]
        self.sync()

    def cancel_move(self):
        if self.moving is not None:
            self.moving = None
            self.sync()                         # the buttons back where they were

    def toggle_pin(self, desktop_id):
        self.saved = toggle_pin(self.pins, desktop_id)
        try:
            save_pins(self.saved, self.path)
        except OSError as e:
            print("kiteshell.taskbar: %s" % e)
        self.pins = [p for p in self.saved if p in self.infos]
        self.sync()

    # ---- windows ----
    def track(self, window):
        if window in self.handlers:
            return
        self.windows.append(window)
        self.handlers[window] = [
            window.connect("class-changed", lambda *_a: (self.count_use(window), self.sync())),
            window.connect("name-changed", lambda *_a: self.update_states()),
            window.connect("state-changed", lambda *_a: self.sync()),
        ]

    def on_opened(self, _screen, window):
        self.track(window)
        if time.monotonic() - BORN > SIGN_IN_S:
            self.uncounted.add(window)
            self.count_use(window)
        self.sync()

    def count_use(self, window):
        """A new window: its app is the newest in Start's Recent, whoever opened it. A window says what
        it is as it opens or a moment later."""
        if window not in self.uncounted or window.is_skip_tasklist():
            return
        key = self.key_of(window)
        if key in self.infos:
            self.uncounted.discard(window)
            self.note_use(key)

    @staticmethod
    def note_use(key):
        from . import start
        start.note_use(key)

    def on_closed(self, _screen, window):
        self.uncounted.discard(window)
        webapps.left_with(window.get_class_ids() or [], window.get_name() or "")
        for handler in self.handlers.pop(window, []):
            window.disconnect(handler)
        if window in self.windows:
            self.windows.remove(window)
        self.sync()

    def key_of(self, window):
        return group_key(list(window.get_class_ids() or []), self.index)

    def sync(self):
        """Make the buttons match the pins and the windows."""
        groups = {}
        listed = [w for w in self.windows if not w.is_skip_tasklist()]
        current, places = self.desktops.where(listed)
        shown, self.away = split_by_desktop(listed, places, current, self.everywhere)
        for window in shown:
            groups.setdefault(self.key_of(window), []).append(window)
        wanted = order(self.pins, list(groups))
        for key in [k for k in self.buttons if k not in wanted]:
            gone = self.buttons.pop(key)
            if self.peek_for is gone:
                self.hide_peek(now=True)
            gone.quiet = False
            if gone.menu is not None:
                gone.menu.destroy()
                gone.menu = None
            gone.button.destroy()
        focused = None
        for key in wanted:
            item = self.buttons.get(key)
            if item is None:
                item = AppButton(self, key)
                self.buttons[key] = item
                item.button.show_all()
            mine = groups.get(key, [])
            item.set_windows([w for w in mine if w not in self.away], [w for w in mine if w in self.away])
            if focused is None and item.active() is not None:
                focused = key
        shown, tucked = split_overflow(wanted, self.slots, focused)
        self.place_buttons(shown, tucked)
        self.update_states()

    def update_states(self):
        for item in self.buttons.values():
            item.update()
        self.update_more()

    # ---- the compositor's preview pop-up (kite-peek) ----
    def has_peek(self):
        """Whether the compositor has kite-peek (asked once, again after an
        error); its events are watched from then on."""
        if self.peek is None:
            from . import wf
            offered = wf.methods()
            if not offered:                     # busy: asked again at the next button
                return False
            self.peek = "kite-peek/show" in offered
            if self.peek and self.peek_watch is None:
                self.peek_watch = wf.Watch(self.on_peek_event, method="kite-peek/watch",
                                           again=lambda: self.set_peek_for(None))
        return self.peek

    def hover(self, item):
        """The pointer came onto a button with windows: the pop-up after
        PEEK_DELAY_MS, or at once when it is already up (moving along the bar)."""
        from gi.repository import GLib
        self.cancel_hover()
        view = getattr(self.app, "parts", {}).get("taskview")
        if getattr(view, "open", False) or not self.has_peek():
            return                              # (Task view shows every window already)
        if self.peek_for is not None:
            self.show_peek(item)
        else:
            self.hover_due = GLib.timeout_add(PEEK_DELAY_MS, self.on_hover_due, item)

    def on_hover_due(self, item):
        self.hover_due = 0
        self.show_peek(item)
        return False

    def unhover(self, _item):
        self.cancel_hover()
        if self.peek_for is not None:
            self.hide_peek(now=False)           # the compositor waits 300 ms, and not while it is pointed at

    def cancel_hover(self):
        from gi.repository import GLib
        if self.hover_due:
            GLib.source_remove(self.hover_due)
            self.hover_due = 0

    def show_peek(self, item):
        from . import wf
        windows = item.all_windows()
        aligned = match_views(item.window_facts(), wf.views(), aligned=True) if windows else []
        ids = [i for i in aligned if i is not None]
        rect = item.output_rect()
        if not ids or rect is None:
            self.hide_peek(now=True)
            return
        data = {"view_ids": ids, "anchor": rect}
        labels = peek_labels(windows, aligned, item.desktop_name)
        if labels:
            data["labels"] = labels                 # "Title · Desktop 2" (kite-wayfire-plugins 0.5.6)
        def shown(answer):
            if answer is None:                      # no such plug-in any more: looked for again at the next one
                self.peek = None
                self.set_peek_for(None)
        self.set_peek_for(item)
        if not wf.order("kite-peek/show", data, shown):
            shown(None)

    def hide_peek(self, now=True):
        self.cancel_hover()
        if self.peek_for is None:
            return
        from . import wf
        if now:
            self.set_peek_for(None)
        if not wf.order("kite-peek/hide", {"now": bool(now)}, lambda answer: answer is None and self.set_peek_for(None)):
            self.set_peek_for(None)

    def on_peek_event(self, event):
        if event.get("event") in ("kite-peek/closed", "kite-peek/clicked"):
            self.set_peek_for(None)
        if event.get("event") == "kite-peek/clicked" and self.away:
            # A window on another desktop: the compositor raises it; the
            # desktop it is on comes on screen with it.
            self.go_to_view(event.get("view_id"))

    def go_to_view(self, view_id):
        """Switch to the desktop of the compositor's view VIEW_ID when it is
        not the one on screen."""
        if view_id is None:
            return
        current = self.desktops.current()
        for view, desktop in self.desktops.placed_views():
            if view.get("id") == view_id and desktop >= 0 and desktop != current:
                self.desktops.switch(desktop)
                return

    def on_drag_due(self, key):
        """A drag has rested DRAG_RAISE_MS on KEY's button."""
        item = self.buttons.get(key)
        if item is not None:
            self.hide_peek(now=True)
            item.raise_for_drag()

    def set_peek_for(self, item):
        """The button the pop-up is up for: it keeps its tooltip down until
        the pop-up has gone (or moved to another button)."""
        before, self.peek_for = self.peek_for, item
        if before is not None and before is not item:
            before.set_quiet(False)
        if item is not None:
            item.set_quiet(True)


class AppButton:
    def __init__(self, bar, key):
        Gtk = bar.Gtk
        self.bar = bar
        self.key = key
        self.windows = []                       # its windows on the desktop on screen
        self.elsewhere = []                     # ... and on the other desktops (all-desktops bar)
        self.info = bar.infos.get(key)
        self.menu = None
        self.tip = None
        self.quiet = False                      # kite-peek is up for it: no tooltip
        self.button = Gtk.Button()
        self.button.set_valign(Gtk.Align.CENTER)
        self.button.get_style_context().add_class("task")
        overlay = Gtk.Overlay()
        self.image = Gtk.Image()
        self.image.set_pixel_size(bar.ICON)
        overlay.add(self.image)
        self.mark = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.END)
        self.mark.get_style_context().add_class("mark")
        overlay.add_overlay(self.mark)
        overlay.set_overlay_pass_through(self.mark, True)
        self.button.add(overlay)
        self.button.connect("clicked", self.on_clicked)
        self.button.connect("button-press-event", self.on_press)
        self.button.connect("enter-notify-event", self.on_enter)
        self.button.connect("leave-notify-event", self.on_leave)
        # A drag (files, text, a tab) held over the button brings the app's
        # window up (Taskbar.drag). The button is a drop site that accepts
        # nothing, so it hears the drag without a drop on it doing anything.
        self.button.drag_dest_set(0, [], 0)
        # ... and a drag source: dragged along the bar, it takes a new place
        # (Taskbar.move_over / finish_move). Only after the pointer moved a
        # few pixels, so a click stays a click.
        from gi.repository import Gdk
        import kitetouch                        # (app.py has put the ui folder on the path)
        kitetouch.safe_drag(self.button)
        self.button.drag_source_set(Gdk.ModifierType.BUTTON1_MASK,
                                    [Gtk.TargetEntry.new(MOVE_TARGET, Gtk.TargetFlags.SAME_APP, 0)],
                                    Gdk.DragAction.MOVE)
        self.button.connect("drag-begin", self.on_move_begin)
        self.button.connect("drag-failed", self.on_move_failed)
        self.button.connect("drag-end", lambda *_a: self.bar.finish_move())
        self.button.connect("drag-motion", self.on_drag_motion)
        self.button.connect("drag-leave", self.on_drag_leave)
        self.button.connect("drag-drop", self.on_drag_drop)
        self.button.connect("destroy", lambda *_a: self.bar.drag.leave(self.key))
        # Where the button is, for the compositor's minimise animation (the
        # window shrinks towards it): sent after each move of the button.
        self.geometry_due = 0
        self.button.connect("size-allocate", lambda *_a: self.geometry_soon())
        self.button.connect("destroy", lambda *_a: self.cancel_geometry())
        self.set_icon()

    # ---- the minimise target ----
    def geometry_soon(self):
        from gi.repository import GLib
        if not self.geometry_due:
            self.geometry_due = GLib.idle_add(self.send_geometry)

    def cancel_geometry(self):
        from gi.repository import GLib
        if self.geometry_due:
            GLib.source_remove(self.geometry_due)
            self.geometry_due = 0

    @property
    def tucked(self):
        """In the overflow card rather than on the bar."""
        return self.key in self.bar.tucked

    def send_geometry(self):
        from gi.repository import Gdk, GLib
        self.geometry_due = 0
        # A window of an app in the overflow card minimises towards "…".
        widget = self.bar.more if self.tucked else self.button
        top = widget.get_toplevel()
        surface = top.get_window() if top is not None else None
        spot = widget.translate_coordinates(top, 0, 0) if surface is not None else None
        if spot is None or not widget.get_mapped():
            return False
        rect = Gdk.Rectangle()
        rect.x, rect.y = spot
        rect.width = widget.get_allocated_width()
        rect.height = widget.get_allocated_height()
        for window in self.all_windows():
            try:
                window.set_button_geometry(surface, rect)
            except (GLib.Error, AttributeError, TypeError) as e:
                print("kiteshell.taskbar: button geometry: %s" % e)
                break
        return False

    # ---- looks ----
    def name(self):
        if self.info is not None:
            return self.info.get_display_name() or self.info.get_name()
        for window in self.all_windows():
            ids = window.get_class_ids() or []
            if ids:
                return ids[-1]
        return "Window"

    def set_icon(self):
        icon = appicon.of(self.info)
        if icon is None:
            for window in self.all_windows():
                try:
                    # (without one of its own the library gives an outline of a window)
                    icon = None if window.icon_is_fallback() else window.get_gicon()
                except Exception:
                    icon = None
                if icon is not None:
                    break
        icon = icon or self.bar.Gio.ThemedIcon.new("application-x-executable")
        appicon.show(self.image, icon, self.bar.ICON, self.bar.evened)

    def set_windows(self, windows, elsewhere=()):
        """WINDOWS on the desktop on screen, ELSEWHERE on the others."""
        had = self.all_windows()
        new = [w for w in list(windows) + list(elsewhere) if w not in had]
        self.windows = list(windows)
        self.elsewhere = list(elsewhere)
        if self.info is None and not had and self.all_windows():
            self.set_icon()
        if new:
            self.geometry_soon()

    def all_windows(self):
        """Its windows on every desktop the bar shows, this desktop's first."""
        return self.windows + self.elsewhere

    def desktop_name(self, window):
        """The name of the other desktop WINDOW is on, or None."""
        index = self.bar.away.get(window)
        if index is None:
            return None
        names = self.bar.desktops.names()
        return names[index] if 0 <= index < len(names) else None

    def active(self):
        for window in self.windows:
            if window.is_active():
                return window
        return None

    def update(self):
        context = self.button.get_style_context()
        for name, on in (("running", bool(self.windows)), ("focused", self.active() is not None),
                         ("elsewhere", not self.windows and bool(self.elsewhere))):
            if on:
                context.add_class(name)
            else:
                context.remove_class(name)
        self.tip = button_tip(self.name(), [(w.get_name(), self.desktop_name(w)) for w in self.all_windows()])
        if not self.quiet:
            self.button.set_tooltip_text(wrap_tip(self.tip))

    def set_quiet(self, on):
        """No tooltip while the preview pop-up is up for this button (it
        would show under the pop-up); back once the pop-up has gone."""
        if on == self.quiet:
            return
        self.quiet = on
        try:
            if on:
                self.button.set_has_tooltip(False)
                self.button.trigger_tooltip_query()      # take down one already up
            elif self.tip is not None:
                self.button.set_tooltip_text(wrap_tip(self.tip))
        except Exception as e:                           # the button may be going
            print("kiteshell.taskbar: tooltip: %s" % e)

    # ---- doing ----
    def launch(self, new_window=False):
        if self.info is None:
            return
        from gi.repository import Gdk, GLib
        from . import appscope
        # The app runs in a scope of its own, apart from the desktop.
        context = appscope.hook(Gdk.Display.get_default().get_app_launch_context(), self.info)
        context.set_timestamp(self.bar.Gtk.get_current_event_time())
        try:
            if new_window and "new-window" in (self.info.list_actions() or []):
                self.info.launch_action("new-window", context)
            else:
                self.info.launch([], context)
            self.bar.note_use(self.key)
        except GLib.Error as e:
            print("kiteshell.taskbar: %s: %s" % (self.key, e.message))

    def focus(self, window):
        stamp = self.bar.Gtk.get_current_event_time()
        from gi.repository import GLib
        try:
            if window.is_minimized():
                window.set_minimized(False)
            seats = self.bar.screen.get_seats() or []
            if seats:
                window.activate(seats[0], stamp)
        except GLib.Error as e:
            print("kiteshell.taskbar: %s" % e.message)

    def minimise(self, window):
        from gi.repository import GLib
        try:
            window.set_minimized(True)
        except GLib.Error as e:
            print("kiteshell.taskbar: %s" % e.message)

    def close_windows(self):
        """Close window(s). A window whose program does not respond gets the
        shell's "not responding" dialog instead (kiteshell/hang.py asks the
        compositor's kite-hang, which also pings the others with the close)."""
        from gi.repository import GLib
        from . import hang
        stamp = self.bar.Gtk.get_current_event_time()
        hung = hang.close_checks(self.window_facts())
        for i, window in enumerate(self.all_windows()):
            if i < len(hung) and hung[i]:
                continue
            try:
                window.close(stamp)
            except GLib.Error as e:
                print("kiteshell.taskbar: %s" % e.message)

    def on_clicked(self, _button):
        """A left click (owner, 2026-12-02): the app as one thing. Its
        windows on this desktop all come to the front, in their own order,
        the last used focused; when they are already the top ones they all
        minimise. An app whose windows are only on other desktops: that
        desktop, and its windows there in front. No windows: start it. One
        window of several is picked from the hover previews or the
        right-click menu."""
        bar = self.bar
        if self.tucked and bar.card is not None:
            bar.card.close()
        bar.hide_peek(now=True)
        if not self.windows:
            if not self.go_elsewhere():
                self.launch()
        elif len(self.windows) == 1:
            window = self.windows[0]
            if window.is_active() and not window.is_minimized():
                self.minimise(window)
            else:
                self.focus(window)
        else:
            self.toggle_group()

    def my_views(self, views):
        """The compositor's app windows of this button's app (several
        windows of one app often share their title and process, so they
        are told apart by the compositor's ids, not matched one by one)."""
        index = self.bar.index
        return [v for v in wf_apps(views) if group_key([v.get("app-id") or ""], index) == self.key]

    def toggle_group(self, raise_only=False):
        """Bring the app's windows on this desktop forward (the least used
        first, so they keep their order and the last used ends on top,
        focused), or minimise them all when they already are the top ones
        (never with RAISE_ONLY). Through the compositor's IPC; without it,
        through the windows themselves."""
        from . import wf
        try:
            views = wf.call("window-rules/list-views")
            outputs = wf.call("window-rules/list-outputs")
        except wf.Error:
            views = None
        if views is None:
            windows = list(self.windows)
            active = any(w.is_active() for w in windows) and not any(w.is_minimized() for w in windows)
            for window in windows:
                if active and not raise_only:
                    self.minimise(window)
                else:
                    self.focus(window)
            return
        apps = wf_apps(views)
        widths = {o.get("id"): (o.get("geometry") or {}).get("width", 0) for o in outputs or []}

        def here(v):
            width = widths.get(v.get("output-id"), 0)
            g = v.get("geometry") or {}
            return not width or 0 <= g.get("x", 0) + g.get("width", 0) / 2.0 < width
        on_screen = [v["id"] for v in apps if not v.get("minimized") and here(v)]
        mine = [v for v in self.my_views(apps) if here(v)]
        if not mine:
            return
        stamps = {v["id"]: v.get("last-focus-timestamp", 0) for v in apps}
        how, order = group_action([(v["id"], bool(v.get("minimized"))) for v in mine], on_screen, stamps)
        if how == "minimise" and not raise_only:
            for i in order:
                wf.order("wm-actions/set-minimized", {"view_id": mine[i]["id"], "state": True})
            return
        for i in order:
            if mine[i].get("minimized"):
                wf.order("wm-actions/set-minimized", {"view_id": mine[i]["id"], "state": False})
            wf.order("window-rules/focus-view", {"id": mine[i]["id"]})

    def go_elsewhere(self):
        """The app has no window here but has some on another desktop: go
        to the desktop of the one used last and bring them forward there.
        False when it has none anywhere."""
        from . import wf
        model = self.bar.desktops
        try:
            apps = wf_apps(wf.call("window-rules/list-views"))
        except wf.Error:
            return False
        mine = {v["id"]: v for v in self.my_views(apps)}
        if not mine:
            return False
        placed = [(mine[v["id"]].get("last-focus-timestamp", 0), d) for v, d in model.placed_views()
                  if v["id"] in mine and d >= 0]
        if not placed:
            return False
        target = max(placed)[1]
        model.switch(target)
        from gi.repository import GLib
        from . import desktops
        GLib.timeout_add(desktops.SWITCH_MS + 40, lambda: (self.toggle_group(raise_only=True), False)[1])
        return True

    # ---- dragged to a new place on the bar ----
    def on_move_begin(self, button, context):
        self.bar.start_move(self.key)
        info = self.info
        if info is not None and info.get_icon() is not None:
            button.drag_source_set_icon_gicon(appicon.of(info))

    def on_move_failed(self, _button, _context, _result):
        self.bar.cancel_move()                  # let go off the bar: nothing changes
        return True                             # no slide-back animation

    # ---- a drag held over the button ----
    def on_drag_motion(self, _button, context, _x, _y, time):
        from gi.repository import Gdk
        if self.bar.moving is not None:         # a taskbar button being arranged
            Gdk.drag_status(context, Gdk.DragAction.MOVE, time)
            self.bar.move_over(self.key)
            return True
        Gdk.drag_status(context, 0, time)       # no drop here
        if self.bar.drag.key != self.key:
            self.button.set_state_flags(self.bar.Gtk.StateFlags.PRELIGHT, False)
            self.set_quiet(True)                # no tooltip over the window the drag goes to
        self.bar.drag.motion(self.key)
        return True

    def on_drag_leave(self, _button, _context, _time):
        self.button.unset_state_flags(self.bar.Gtk.StateFlags.PRELIGHT)
        if self.bar.peek_for is not self:
            self.set_quiet(False)
        self.bar.drag.leave(self.key)

    def on_drag_drop(self, _button, context, _x, _y, time):
        if self.bar.moving is not None:
            self.bar.Gtk.drag_finish(context, True, False, time)    # drag-end keeps the order
            return True
        self.on_drag_leave(None, context, time)
        self.bar.Gtk.drag_finish(context, False, False, time)
        return True

    def raise_for_drag(self):
        """Bring the app's most recently used window forward, on this
        desktop if it has one here, else on the desktop of its most recently
        used one (that desktop comes on screen), so the drag can go on into
        it. Nothing for an app without windows."""
        from gi.repository import GLib
        from . import desktops, wf
        model = self.bar.desktops
        placed = model.placed_views()
        if not placed:
            window = self.active() or (self.windows[0] if self.windows else None)
            if window is not None:
                self.focus(window)
            return
        mine = {v["id"]: v for v in self.my_views([v for v, _d in placed])}
        view_id, desktop = drag_target([(v["id"], d, v.get("last-focus-timestamp", 0))
                                        for v, d in placed if v["id"] in mine], model.current())
        if view_id is None:
            return

        def bring():
            if mine[view_id].get("minimized"):
                wf.order("wm-actions/set-minimized", {"view_id": view_id, "state": False})
            wf.order("window-rules/focus-view", {"id": view_id})
            return False
        if desktop is None:
            bring()
        else:
            model.switch(desktop)
            GLib.timeout_add(desktops.SWITCH_MS + 40, bring)

    # ---- the preview pop-up (kite-peek) ----
    def on_enter(self, _button, event):
        if from_touch(event):
            return False                        # a finger: no preview (it clicks)
        if self.all_windows() and not self.tucked:
            self.bar.hover(self)
        return False

    def on_leave(self, _button, _event):
        self.bar.unhover(self)
        return False

    def window_facts(self):
        """[(app ids, title, pid)] for match_views, this desktop's first."""
        out = []
        for window in self.all_windows():
            pid = 0
            try:
                application = window.get_application()
                pid = application.get_pid() if application is not None else 0
            except (AttributeError, TypeError):
                pid = 0
            out.append((list(window.get_class_ids() or []), window.get_name() or "", pid or 0))
        return out

    def output_rect(self):
        """The button's rectangle in its output's logical coordinates."""
        from gi.repository import Gdk
        top = self.button.get_toplevel()
        surface = top.get_window() if top is not None else None
        spot = self.button.translate_coordinates(top, 0, 0) if surface is not None else None
        if spot is None:
            return None
        monitor = Gdk.Display.get_default().get_monitor_at_window(surface)
        height = monitor.get_geometry().height if monitor is not None else top.get_allocated_height()
        # The bar is anchored to the bottom, left and right edges of the output.
        return {"x": int(spot[0]), "y": int(height - top.get_allocated_height() + spot[1]),
                "width": self.button.get_allocated_width(), "height": self.button.get_allocated_height()}

    def on_press(self, _button, event):
        if event.button in (2, 3):
            self.bar.hide_peek(now=True)
        if event.button == 2:
            self.launch(new_window=True)
            return True
        if event.button == 3:
            self.show_menu(self.context_menu(), event)
            return True
        return False

    # ---- the small lists ----
    def new_menu(self):
        Gtk = self.bar.Gtk
        menu = Gtk.Menu()
        menu.get_style_context().add_class("kite-menu")
        menu.set_reserve_toggle_size(False)
        menu.attach_to_widget(self.button, None)
        top = menu.get_toplevel()
        if top is not None and top is not menu:
            top.get_style_context().add_class("kite-menu-window")
        return menu

    def window_list(self):
        Gtk = self.bar.Gtk
        menu = self.new_menu()
        for window in self.windows:
            item = Gtk.MenuItem(label=short(window.get_name()) or self.name())
            if window.is_active():
                item.get_style_context().add_class("current")
            item.connect("activate", lambda _i, w=window: self.focus_from_list(w))
            menu.append(item)
        return menu

    def focus_from_list(self, window):
        if self.tucked and self.bar.card is not None:
            self.bar.card.close()
        desktop = self.bar.away.get(window)
        if desktop is None:
            self.focus(window)
            return
        # On another desktop: go there, then bring it forward.
        from gi.repository import GLib
        from . import desktops
        self.bar.desktops.switch(desktop)
        GLib.timeout_add(desktops.SWITCH_MS + 40, lambda: (self.focus(window), False)[1])

    def menu_row(self, label, icon=None, gicon=None):
        """A menu row with a 16 px icon before its label, as the desktop's
        menus (A2-25)."""
        Gtk = self.bar.Gtk
        item = Gtk.MenuItem()
        box = Gtk.Box(spacing=12)
        if gicon is not None:
            image = Gtk.Image.new_from_gicon(gicon, Gtk.IconSize.MENU)
        else:
            image = Gtk.Image.new_from_icon_name(icon or "", Gtk.IconSize.MENU)
        image.set_pixel_size(16)
        image.set_size_request(16, 16)
        box.pack_start(image, False, False, 0)
        box.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0)
        item.add(box)
        return item

    def context_menu(self):
        menu = self.new_menu()
        windows = self.all_windows()
        if len(windows) > 1 or self.elsewhere:
            # Several windows, or one on another desktop: each one by its
            # title (and that desktop's name), to pick just that one (a left
            # click brings this desktop's all).
            Gtk = self.bar.Gtk
            for window in windows:
                item = self.menu_row(window_label(window.get_name(), self.desktop_name(window), self.name()),
                                     "application-x-executable",
                                     gicon=appicon.of(self.info))
                if window.is_active():
                    item.get_style_context().add_class("current")
                item.connect("activate", lambda _i, w=window: self.focus_from_list(w))
                menu.append(item)
            menu.append(Gtk.SeparatorMenuItem())
        if self.info is not None:
            # First the app itself (its own icon): a new window, or open it.
            item = self.menu_row("New window" if windows else "Open %s" % short(self.name()),
                                 gicon=appicon.of(self.info))
            item.connect("activate", lambda _i: self.launch(new_window=True))
            menu.append(item)
            pinned = self.key in self.bar.pins
            item = self.menu_row("Unpin from taskbar" if pinned else "Pin to taskbar", "view-pin-symbolic")
            item.connect("activate", lambda _i: self.bar.toggle_pin(self.key))
            menu.append(item)
        move = self.move_menu()
        if move is not None:
            item = self.menu_row("Move to", "go-next-symbolic")
            item.set_submenu(move)
            menu.append(item)
        if windows:
            item = self.menu_row("Close window" if len(windows) == 1 else "Close all windows",
                                 "window-close-symbolic")
            item.connect("activate", lambda _i: self.close_windows())
            menu.append(item)
        return menu

    def sub_menu(self):
        Gtk = self.bar.Gtk
        menu = Gtk.Menu()
        menu.get_style_context().add_class("kite-menu")
        menu.set_reserve_toggle_size(False)
        top = menu.get_toplevel()
        if top is not None and top is not menu:
            top.get_style_context().add_class("kite-menu-window")
        return menu

    def desktop_items(self, menu, window):
        """The desktops WINDOW can go to, as items of MENU."""
        Gtk = self.bar.Gtk
        model = self.bar.desktops
        ids = list(window.get_class_ids() or [])
        title = window.get_name() or ""
        for index, name in model.targets(ids, title):
            item = Gtk.MenuItem(label=name)
            item.connect("activate", lambda _i, i=index: model.move_window(ids, title, i))
            menu.append(item)

    def move_menu(self):
        """Move to: the other desktops and a new one. With several windows,
        one entry per window, each with its own list."""
        windows = self.all_windows()
        if not windows:
            return None
        menu = self.sub_menu()
        if len(windows) == 1:
            self.desktop_items(menu, windows[0])
        else:
            Gtk = self.bar.Gtk
            for window in windows:
                sub = self.sub_menu()
                self.desktop_items(sub, window)
                if not sub.get_children():
                    continue
                item = Gtk.MenuItem(label=window_label(window.get_name(), self.desktop_name(window), self.name()))
                item.set_submenu(sub)
                menu.append(item)
        return menu if menu.get_children() else None

    def show_menu(self, menu, event=None):
        from gi.repository import Gdk
        if self.menu is not None:
            self.menu.destroy()
        self.menu = menu
        if not menu.get_children():
            return
        menu.show_all()
        menu.connect("hide", self.on_menu_hidden)
        menu.set_property("rect-anchor-dy", -4)
        menu.popup_at_widget(self.button, Gdk.Gravity.NORTH_WEST, Gdk.Gravity.SOUTH_WEST, event)

    def on_menu_hidden(self, menu):
        from gi.repository import GLib
        # The menu took the pointer away without a "leave": the button would
        # keep its hover fill.
        self.button.unset_state_flags(self.bar.Gtk.StateFlags.PRELIGHT | self.bar.Gtk.StateFlags.ACTIVE)
        # after the chosen item has been delivered
        GLib.idle_add(self.drop_menu, menu)

    def drop_menu(self, menu):
        if self.menu is menu:
            self.menu = None
        menu.destroy()
        return False


def _make_overflow(taskbar):
    """The "…" button's card: the apps that do not fit on the bar, in rows of
    MORE_COLUMNS, the same buttons as on the bar (click, middle click, right
    click and the running marks work as there). It scrolls when it would be
    taller than the room above the bar."""
    from gi.repository import Gtk
    from . import popup

    class Overflow(popup.Popup):
        name = "taskbar-more"

        def __init__(self, app):
            super().__init__(app)
            self.grid = Gtk.Grid(column_spacing=2, row_spacing=2)
            self.scroller = None

        def build(self):
            self.scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                               vscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
            self.scroller.set_propagate_natural_height(True)
            self.scroller.set_propagate_natural_width(True)
            self.scroller.add(self.grid)
            return self.scroller

        def open(self, anchor=None, dragging=False, shade=False):
            super().open(anchor, dragging, shade)       # over its button in the dock too, never a shade

        def shown(self):
            taskbar.hide_peek(now=True)
            self.fit()

        def fit_room(self):
            super().fit_room()
            self.fit()

        def fit(self):
            if self.scroller is not None:
                self.scroller.set_max_content_height(max(80, self.room - 24))

    return Overflow(taskbar.app)
