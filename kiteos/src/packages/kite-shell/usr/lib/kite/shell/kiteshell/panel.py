"""The taskbar: a bar along the bottom of the main screen, 40 px high unless
Settings > Appearance > Taskbar size says otherwise (`kite-shell taskbar_size`,
32 to 72 px: its buttons, icons, clock and tray follow, bar_metrics).

    .......... Start | Task view | pinned and running apps ..... tray | (net vol bat) | (clock bell) |

Start, Task view and the app buttons are one group in the true centre of the
bar (as on Windows 11); the tray, the quick-settings pill and the clock stay
at the right edge. When the group grows so wide that it would touch them, it
moves left just enough. `"taskbar_align": "left"` in ~/.config/kite/desktop.json
puts the group at the left end instead (re-read when the file changes).

Start activates the shell's own `start` action when the shell has one (Start
is a part of the shell), else it runs `kite-start`. Task view is the shell's
`task-view` action (kiteshell/taskview.py: the compositor's kite-overview
with a search field), or `scale/toggle` alone without it; resting the
pointer on it shows the desktops flyout (kiteshell/deskflyout.py), which any
press on the bar closes. The
quick-settings pill always shows the network and volume icons, and the
battery's when there is one. The clock and the notification bell are one
button (as on Windows 11): it opens the calendar with the notifications above
it; the bell shows how many came since that was last opened, and is crossed
out while Do not disturb is on. At the very end a thin Show desktop sliver
runs the compositor's wm-actions toggle_showdesktop (a second click brings
the windows back).

The bar is a layer-shell surface (namespace `kite-panel`, exclusive zone
its height)
with a 1 px line along its top. It is on the main screen (kiteshell.screens:
the one chosen in Settings > Display, else the first) and moves when that
changes or its screen goes away.

Auto-hide (kiteshell/autohide.py, `kite-shell taskbar_autohide`; the dock's
own `dock_autohide`): the bar
gives up its exclusive zone and slides down out of sight, leaving a 2 px
see-through strip along the bottom edge; the pointer on that strip brings it
back. It stays up while something holds it (its pop-ups, Start, a menu, the
keyboard, notification cards) and, in "overlap" mode, while the focused window
does not cover its place (the compositor's window events say when that may
have changed). In "maximized" mode it hides while the focused window is
maximised or full screen (the same events). Its exclusive zone, kept as
without auto-hide, goes while any window on its screen's desktop is maximised
or full screen, so those windows keep their size when the focus moves; a
smaller window focused beside them has the bar over its foot. A
swipe up from a touch screen's bottom edge brings a hidden bar up
(autohide.reveal_by_touch); it stays autohide.TOUCH_MS after the last touch.

Flight mode (kiteshell/flight.py) puts a plane in the quick-settings pill.

The tablet layout (kiteshell/tabletlayout.py, owner 2026-12-13): while it is
in force the right end (tray, quick settings, clock and bell) and the Show
desktop sliver leave the bar for a status bar along the top
(kiteshell/statusbar.py), which this bar makes, hands the tray to and keeps
up to date (time, status icons, notifications); the bar becomes a dock, as
on a Mac (owner: "make the taskbar into dock like mac os"): a rounded glass
box only as wide as Start, Task view and the apps, DOCK_GAP above the
bottom edge, with larger icons and the taskbar's own glass (the compositor's
blur under the 85 % tint; owner: "why dont use one like the taskbar"); the
keyboard button floats on its own at the bottom left. It all comes back as
it was when the layout ends.

Costs while idle: the clock's wake once a minute; everything else waits for
signals (windows, tray items, network, battery, volume, desktop.json,
shell.ini, the notification history, Do not disturb). Auto-hide adds one
timer of half a second after the pointer leaves the bar; "overlap" and
"maximized" modes add the compositor's window events, read 100 ms after they
settle; a bar brought up by a finger, one 3 s timer.
"""
import json
import os
import time

ALIGNS = ("center", "left")


def config_path():
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(home, "kite", "desktop.json")


def taskbar_align(path=None):
    """desktop.json's "taskbar_align": "center" (the default) or "left"."""
    try:
        with open(path or config_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return "center"
    value = data.get("taskbar_align") if isinstance(data, dict) else None
    value = value.strip().lower() if isinstance(value, str) else ""
    if value == "centre":
        value = "center"
    return value if value in ALIGNS else "center"


PLANE = "airplane-mode-symbolic"
PHONE_ICON = "phone-symbolic"     # KiteOS Phone's phone (kiteshell.phonelink)


def status_icons(network, volume, battery, flight=False, phone=None):
    """The quick-settings pill's icons, left to right: the network and the
    volume always (offline or muted when there is no such service), the
    battery only with one. In flight mode a plane takes the network's place,
    or stands before it when a connection is up again (Wi-Fi switched back
    on in flight mode, a cable). PHONE (kiteshell.phonelink's state): the
    KiteOS Phone phone's icon first, left of the network's, only while it
    is connected (owner, 2026-12-08)."""
    net = network["icon"] if network else "network-offline-symbolic"
    if flight:
        connected = bool(network) and network.get("detail") not in ("Off", "Not connected", "Connecting")
        icons = [PLANE, net] if connected else [PLANE]
    else:
        icons = [net]
    if phone and phone.get("connected"):
        icons.insert(0, PHONE_ICON)
    icons.append(volume["icon"] if volume else "audio-volume-muted-symbolic")
    if battery:
        icons.append(battery["icon"])
    return icons


def status_size(name, size):
    """The px for the icon NAME among status icons of SIZE. The speaker fills
    its square (16 px of 20) where Wi-Fi is 11 high and the battery 10 to 13,
    so it looked larger than they do (owner, 2026-12-24): it takes the next
    smaller of Fluent's drawings, 12 px high beside those."""
    return symbolsize.nearest(size * .8) if name.startswith("audio-volume-") else size


BATTERY_KEY = "battery_percentage"       # kite-shell key: Settings > Battery > Show battery percentage


def battery_label(battery, on):
    """The words beside the battery's icon, "87 %" (the taskbar's and the
    status bar's), or "": switched off (ON False, the default), or no battery."""
    return "%d %%" % battery["percent"] if on and battery else ""


LANGUAGES = {"us": "ENG", "gb": "ENG", "au": "ENG", "ca": "ENG", "ie": "ENG", "nz": "ENG",
             "de": "DEU", "at": "DEU", "ch": "DEU", "fr": "FRA", "be": "FRA", "es": "ESP",
             "latam": "ESP", "it": "ITA", "pt": "POR", "br": "POR", "nl": "NLD", "id": "IND",
             "my": "MSA", "ru": "RUS", "ua": "UKR", "pl": "POL", "cz": "CES", "se": "SWE",
             "no": "NOR", "dk": "DAN", "fi": "FIN", "tr": "TUR", "gr": "ELL", "jp": "JPN",
             "kr": "KOR", "cn": "CHN", "th": "THA", "vn": "VIE", "ara": "ARA", "il": "HEB",
             "in": "HIN", "hu": "HUN", "ro": "RON"}


def layout_labels(value):
    """Wayfire's xkb_layout ("us,de") as the bar's short names (["ENG",
    "DEU"]), as Windows writes them."""
    out = []
    for code in (value or "").split(","):
        code = code.strip().lower()
        if code:
            out.append(LANGUAGES.get(code, code.upper()[:3]))
    return out


def layout_view(codes, state=None):
    """What the bar's layout button shows. CODES: the compositor's
    xkb_layout ("us,de"); STATE: kite-keyboard/state's answer ({"index",
    "layouts": names}) or None without that plug-in. Returns a dict:
    "visible" (more than one layout), "label" (the layout in use, "ENG"),
    "next" (the one a click switches to, or None), "tip" (the layout's
    name: the label is only its first three letters)."""
    labels = layout_labels(codes)
    names = []
    index = -1
    if isinstance(state, dict):
        names = [str(n) for n in state.get("layouts") or [] if isinstance(n, str)]
        try:
            index = int(state.get("index", -1))
        except (TypeError, ValueError):
            index = -1
    # A keyboard with a keymap of its own (an on-screen or test keyboard) may
    # have other layouts than the compositor was given: then its names count.
    if names and len(names) != len(labels):
        labels = [(n.split()[0][:3] if n.split() else "?").upper() for n in names]
    count = len(labels)
    live = names and 0 <= index < count
    current = index if live else 0
    out = {"visible": count > 1, "label": labels[current] if labels else "",
           "next": None, "tip": ""}
    if count > 1:
        name = names[current] if live and current < len(names) else labels[current]
        if live:
            nxt = (current + 1) % count
            out["next"] = labels[nxt]
            out["tip"] = name
        else:
            out["tip"] = "Keyboard layout"
    return out


def wayfire_layouts(path=None):
    """The keyboard layouts the compositor was given (~/.config/kite/wayfire.ini)."""
    import configparser
    if path is None:
        home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        path = os.path.join(home, "kite", "wayfire.ini")
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(path, encoding="utf-8")
        return parser.get("input", "xkb_layout", fallback="us")
    except (configparser.Error, OSError, UnicodeDecodeError):
        return "us"


def unread_count(history, seen):
    """How many notifications in HISTORY (records with a "time") came after
    SEEN (seconds since the epoch, when the list was last opened) and are
    unread (those read stay in the list, a history)."""
    from .notify import is_unread
    return sum(1 for record in history if record.get("time", 0) > seen and is_unread(record))


def badge_text(count):
    """The bell's badge: "" for none, "1".."9", "9+"."""
    if count <= 0:
        return ""
    return str(count) if count < 10 else "9+"


EDGE_GAP = 8                    # the least room between the group and the right end (or screen edge)


def app_room(bar_width, right_width, fixed_width, gap=EDGE_GAP):
    """The width the app buttons may fill: the bar less the right end
    (tray, quick settings, clock, Show desktop), Start and Task view, and a
    gap at each side of the group (left alignment's 8 px margin is one)."""
    return max(0, int(bar_width) - int(right_width) - int(fixed_width) - 2 * gap)


def look_args(rgba, scale):
    """kite-shell-config look's arguments for an accent colour (anything
    with red, green and blue from 0 to 1) and a text scale: ("#rrggbb",
    "1.25"), or None without a colour."""
    if rgba is None:
        return None
    parts = [max(0, min(255, int(round(v * 255)))) for v in (rgba.red, rgba.green, rgba.blue)]
    try:
        scale = float(scale)
    except (TypeError, ValueError):
        scale = 1.0
    if not 0.5 <= scale <= 3.0:
        scale = 1.0
    return ("#%02x%02x%02x" % tuple(parts), "%g" % round(scale, 2))


ACCENT_TOOL = os.environ.get("KITE_ACCENT", "/usr/lib/kite/desktop/kite-accent")


def qt_look(interface):
    """What Qt apps need told besides the accent and the mode."""
    return ("highcontrast" in interface.get_string("gtk-theme").lower(), round(interface.get_double("text-scaling-factor"), 2),
            interface.get_string("font-name"), interface.get_string("monospace-font-name"), interface.get_string("icon-theme"))


def on_button(widget):
    """Whether WIDGET (the one a press on the bar went to) is a button or
    inside one; False on the bar's empty space."""
    while widget is not None:
        if isinstance(widget, Gtk.Button):
            return True
        widget = widget.get_parent()
    return False


def pick_icon(theme, names):
    """The first of NAMES the icon theme has (THEME: anything with
    has_icon()), else the last one."""
    for name in names:
        if theme.has_icon(name):
            return name
    return names[-1]


# ---------------------------------------------------------------- GTK

import gi  # noqa: E402
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, Gio, GLib, Gtk, GtkLayerShell  # noqa: E402

from . import appicon, autohide, oskmodel, popup, shellconf, symbolsize  # noqa: E402

NAMESPACE = "kite-panel"
HEIGHT = 40
# Settings > Appearance > Taskbar size, a slider (owner, 2026-12-16): kite-shell
# taskbar_size is the desktop layout's bar height in px, BAR_MIN..BAR_MAX;
# everything on the bar follows it (bar_metrics). HEIGHT is the default and is
# what shell.css draws, so it needs no style sheet of its own.
BAR_MIN, BAR_MAX = 32, 72
BAR_SIZE_KEY = "taskbar_size"
DOCK_HEIGHT = 60                # the tablet layout's dock (owner, 2026-12-13: "make the taskbar into dock like mac os")
# Settings > Appearance > Dock size, a slider (owner, 2026-12-13): kite-shell
# dock_size is the dock's height in px, DOCK_MIN..DOCK_MAX (the earlier words
# small/medium/large still read); the tiles are the height less 4 px all round
# and everything else follows the height (dock_metrics)
DOCK_MIN, DOCK_MAX = 44, 88
DOCK_WORDS = {"small": 52, "medium": 60, "large": 72}
DOCK_SIZE_KEY = "dock_size"
DOCK_GAP = 8                    # ... floating this far above the screen's bottom edge
DOCK_ICON = 36                  # ... with larger app icons
DOCK_SIDE = 96                  # px kept free at each side when working out how many apps fit (room for the keyboard button)
DOCK_INSIDE = 22                # px of the dock's padding, border and divider
KEY_BUTTON = 52                 # the floating keyboard button's size (tablet layout)
KEY_BUTTON_BAR = 44             # its size over a hidden taskbar (desktop layout)
# The compositor's events after which a window may cover the bar ("overlap").
COVER_EVENTS = ["view-focused", "view-mapped", "view-unmapped", "view-geometry-changed",
                "view-minimized", "view-fullscreen", "view-tiled", "view-set-output",
                "wset-workspace-changed", "view-workspace-changed"]
ICON = 16
APP_ICON = 24
KEYS_MODE = getattr(GtkLayerShell.KeyboardMode, "ON_DEMAND", GtkLayerShell.KeyboardMode.EXCLUSIVE)
STATUS_ICON = 20                # the quick-settings button's icons: the size Fluent draws them for (16 looked small, 18 is between two)
# The group's own buttons look like the apps beside them: 24 px icons from
# the KiteOS theme, the first of these names the theme has. Start is three
# dots and a magnifier for the fourth, as Android 17's desktop taskbar shows
# its apps, in KiteOS's blue to violet (owner, 2026-12-15).
START_ICONS = ("kite-launcher", "kite-start", "kiteos", "kite-start-symbolic")
TASKVIEW_ICONS = ("kite-taskview", "kite-taskview-symbolic", "view-grid-symbolic")


def bar_height(value):
    """Settings' Taskbar size from shell.ini: the bar's height in px, kept
    within BAR_MIN..BAR_MAX; anything else, or nothing, is HEIGHT."""
    try:
        return max(BAR_MIN, min(BAR_MAX, int(round(float(str(value or "").strip())))))
    except (ValueError, OverflowError):
        return HEIGHT


def bar_metrics(height):
    """Everything about the taskbar that follows its HEIGHT. The app buttons
    and their icons grow with it; the right end (clock, tray, quick settings)
    at half that rate, so a tall bar is not all clock. Icons are an even
    number of px, to sit on whole pixels in the middle of their buttons, and
    the one-colour ones a size they are drawn for (symbolsize)."""
    height = int(height)
    grow = height / HEIGHT
    soft = 1 + (grow - 1) / 2

    def even(px):
        return 2 * int(round(px / 2))
    return {"height": height, "tile_w": height, "tile_h": height - 4, "icon": even(APP_ICON * grow),
            "pill": int(round(5 * grow)), "mark": grow, "row": height - 8, "soft": soft,
            "glyph": symbolsize.nearest(ICON * soft), "status": symbolsize.nearest(STATUS_ICON * soft)}


def bar_css(m):
    """The style sheet for the taskbar at metrics M (bar_metrics): shell.css's
    own sizes, scaled; none at HEIGHT, which shell.css draws."""
    if m["height"] == HEIGHT:
        return ""
    soft = m["soft"]
    v = dict(m, time=9 * soft, date=9 * soft, count=6.5 * soft, dot=int(round(12 * soft)),
             bell=m["glyph"] + 8, tray=int(round(32 * soft)), more=int(round(28 * soft)),
             running=int(round(16 * m["mark"])), elsewhere=int(round(6 * m["mark"])),
             focused=int(round(20 * m["mark"])))
    return ("window.kite-panel button { min-height: %(row)dpx; }\n"
            "window.kite-panel .panel-group button.task, window.kite-panel button.hide-keyboard,\n"
            ".kite-taskbar-more button.task "
            "{ min-width: %(tile_w)dpx; min-height: %(tile_h)dpx; border-radius: %(pill)dpx; }\n"
            "window.kite-panel button.task.running .mark, window.kite-panel button.task.more.focused .mark,\n"
            ".kite-taskbar-more button.task.running .mark { min-width: %(running)dpx; }\n"
            "window.kite-panel button.task.elsewhere .mark,\n"
            ".kite-taskbar-more button.task.elsewhere .mark { min-width: %(elsewhere)dpx; }\n"
            "window.kite-panel button.task.focused .mark,\n"
            ".kite-taskbar-more button.task.focused .mark { min-width: %(focused)dpx; }\n"
            "window.kite-panel button.tray-item { min-width: %(tray)dpx; }\n"
            "window.kite-panel button.tray-more { min-width: %(more)dpx; }\n"
            "window.kite-panel button.layout, window.kite-panel .clock-time { font-size: %(time).2fpt; }\n"
            "window.kite-panel .clock-date, window.kite-panel .phone-speed,\n"
            "window.kite-panel .battery-percentage { font-size: %(date).2fpt; }\n"
            "window.kite-panel .clock-bell { min-width: %(bell)dpx; min-height: %(row)dpx; }\n"
            "window.kite-panel .clock-badge "
            "{ min-width: %(dot)dpx; min-height: %(dot)dpx; font-size: %(count).2fpt; }\n"
            "window.kite-panel button.show-desktop { min-height: 0; }\n" % v)


def dock_height(value):
    """Settings' Dock size from shell.ini: the dock's height in px, kept
    within DOCK_MIN..DOCK_MAX; the words small/medium/large read as before;
    anything else, or nothing, is the medium dock."""
    text = str(value or "").strip().lower()
    if text in DOCK_WORDS:
        return DOCK_WORDS[text]
    try:
        return max(DOCK_MIN, min(DOCK_MAX, int(round(float(text)))))
    except ValueError:
        return DOCK_WORDS["medium"]


def dock_metrics(height):
    """Everything about the dock that follows its HEIGHT: its tiles (4 px in
    all round), icons, the hover pill's radius and its own (concentric: the
    pill's + 4)."""
    height = int(height)
    tile = height - 8
    pill = max(8, int(round(tile * 0.23)))
    return {"height": height, "tile": tile, "icon": max(20, int(round(height * 0.6))),
            "pill": pill, "radius": pill + 4}


def dock_css(m):
    """The style sheet for the dock at metrics M (dock_metrics)."""
    return ("window.kite-panel .panel-bar.dock { border-radius: %(radius)dpx; }\n"
            "window.kite-panel .panel-bar.dock .panel-group button,\n"
            "window.kite-panel .panel-bar.dock .panel-group button.task,\n"
            ".kite-taskbar-more button.task "
            "{ min-width: %(tile)dpx; min-height: %(tile)dpx; border-radius: %(pill)dpx; }\n" % m)


def split_button_place(path=None):
    """Where the on-screen keyboard's split button is while the keyboard is
    up in the tablet layout, as the keyboard writes it to
    $XDG_RUNTIME_DIR/kite/osk-split-button: (ABOVE, RADIUS, SIDE) in px, its
    centre ABOVE px over the top of the keyboard's strip, its radius, its gap
    from the screen's right edge; None when there is no such file or line."""
    if path is None:
        runtime = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
        path = os.path.join(runtime, "kite", "osk-split-button")
    try:
        with open(path, encoding="utf-8") as f:
            parts = f.read().split()
        above, radius, side = (float(v) for v in parts[:3])
    except (OSError, ValueError):
        return None
    if radius <= 0 or above <= 0 or side < 0:
        return None
    return above, radius, side


def clear_window(_widget, cr):
    """Start a redraw of a see-through shell window from clear (the part to
    redraw only: CR is clipped to it), before its widgets draw."""
    import cairo
    cr.save()
    cr.set_operator(cairo.OPERATOR_CLEAR)
    cr.paint()
    cr.restore()
    return False


def symbolic(name, size=ICON):
    image = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.MENU)
    image.set_pixel_size(size)
    image.set_property("use-fallback", True)
    return image


def spawn(argv):
    try:
        GLib.spawn_async(argv, flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL |
                         GLib.SpawnFlags.STDERR_TO_DEV_NULL)
    except GLib.Error as e:
        print("kiteshell.panel: %s" % e.message)


class Panel:
    def __init__(self, app):
        self.app = app
        self.display = Gdk.Display.get_default()
        self.monitor = None
        self.taskbar = None
        self.tray = None
        self.clock = None
        self.status = None
        self.phone = None           # kiteshell.phonelink: the paired phone, when there is one
        self.battery_words = None   # the charge beside the battery's icon (a label, made when first needed)
        self.phone_speed = None     # its link's response time beside its icon (a label, made when first needed)
        self.align = None
        self.config_monitor = None
        self.group_icons = []
        self.theme_handler = 0
        self.notes_server = None
        self.notes_handler = 0
        self.seen = 0.0                  # when the notifications were last on screen
        self.flight = shellconf.get_bool("flight_mode")
        self.statusbar = None            # kiteshell.statusbar, while the tablet layout is in force
        self.height = HEIGHT             # the window's height: the taskbar's, or the dock's with its gap
        self.glyph, self.status_icon = ICON, STATUS_ICON     # the right end's icons (bar_metrics)
        self.dock = False
        self.key_button = None           # the floating keyboard button (tablet layout)
        self.key_lift = 0                # its own lift above the keyboard while the bar hides
        self.key_tick = 0

        self.window = Gtk.Window()
        self.window.set_decorated(False)
        self.window.set_title("KiteOS taskbar")
        self.window.get_style_context().add_class("kite-panel")
        self.window.set_size_request(-1, HEIGHT)
        # See-through, so that the hidden bar (auto-hide) is an invisible
        # strip; the bar's own box carries the colour. Every redraw starts
        # from clear (clear_window): GTK keeps the window's last picture and
        # draws a redrawn part over it, so a see-through part piled up (the
        # dock's ring, a hover left as a patch: owner, 2026-12-13).
        self.window.set_app_paintable(True)
        self.window.connect("draw", clear_window)
        self.window.connect("notify::scale-factor", lambda *_a: self.refresh_group_icons())
        visual = self.window.get_screen().get_rgba_visual()
        if visual is not None:
            self.window.set_visual(visual)
        GtkLayerShell.init_for_window(self.window)
        GtkLayerShell.set_namespace(self.window, NAMESPACE)
        GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.TOP)
        for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT, GtkLayerShell.Edge.BOTTOM):
            GtkLayerShell.set_anchor(self.window, edge, True)
        GtkLayerShell.set_exclusive_zone(self.window, HEIGHT)
        GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.NONE)
        self.window.connect("delete-event", lambda *_a: True)

        # GtkBox's centre widget is centred on the whole bar and only pushed
        # aside when it would overlap the ends: just what the group needs.
        self.bar = Gtk.Box()
        self.bar.get_style_context().add_class("panel-bar")
        self.bar.set_size_request(-1, HEIGHT)
        # With auto-hide the whole surface slides down past the screen's edge,
        # AUTOHIDE.TRIGGER px of it left on screen to bring it back (slide_to): it
        # keeps its size, so nothing is laid out again or resized while it moves
        # (owner: "make taskbar and dock animation show hide smoothher"; a revealer
        # had re-laid the bar out every frame, and the surface had to grow back
        # from the strip as the slide began, losing its first frames).
        self.reveal = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.NONE,
                                   reveal_child=True, valign=Gtk.Align.END)
        self.reveal.add(self.bar)
        self.bar_up = True               # shown, or on its way up
        self.slide_pos = 0.0             # 0 in place .. 1 out of sight
        self.slide_tick = 0
        # The bar sits at the foot of a stack whose spacer lifts it above the on-screen
        # keyboard (follow_keyboard); the window is made as tall as the lift needs.
        self.stack = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.END)
        self.stack.pack_start(self.reveal, False, False, 0)
        # Shown only while it lifts: GTK 3 gives every visible widget at least
        # 1 px, so an empty spacer made the window 41 px with the bar on top,
        # a see-through line under the taskbar.
        self.spacer = Gtk.Box()
        self.spacer.set_size_request(-1, 0)
        self.spacer.set_no_show_all(True)
        self.stack.pack_start(self.spacer, False, False, 0)
        self.window.add(self.stack)
        self.stack.show()
        self.lift = 0
        self.lift_tick = 0
        self.lift_line = None
        self.window.connect("size-allocate", lambda *_a: self.on_window_size())
        self.hide_mode = "off"
        self.osk_line = oskmodel.Line()        # what the on-screen keyboard is doing (osk.py)
        self.pointer_in = False
        self.dwell_due = 0
        self.shared = False                      # another screen lies below this one (place)
        self.covered = False
        self.filled = False                     # "maximized": some window fills the screen
        self.hide_due = 0
        self.cover_due = 0
        self.cover_watch = None
        self.touch_due = 0
        self.window.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.window.connect("enter-notify-event", self.on_pointer, True)
        self.window.connect("leave-notify-event", self.on_pointer, False)
        # Hidden, the strip left on screen is the bar's own top edge: a press
        # there is for none of its buttons.
        self.deaf = Gtk.GestureMultiPress.new(self.window)
        self.deaf.set_button(0)
        self.deaf.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.deaf.connect("pressed", lambda g, *_a: self.out_of_sight() and g.set_state(Gtk.EventSequenceState.CLAIMED))
        # A menu of the bar (an app's, the tray's) takes a grab while it is
        # open: the bar stays up until it closes.
        self.bar.connect("grab-notify", lambda _w, was: autohide.hold("menu", not was))

        # The keyboard button (owner, 2026-12-10: "when on screen keyboard is active,
        # put a toggle on the left side of the taskbar"): the very left of the bar,
        # while the on-screen keyboard is switched on (kite-osk running: the
        # Keyboard tile, tablet mode or no keyboard attached); it opens the board
        # anywhere, also with no text field, and closes it. In the centred layout
        # the group is the bar's centre widget, which GTK centres on the whole bar,
        # so this lone button never moves it.
        self.kb_available = False
        self.hide_kb = Gtk.Button()
        self.hide_kb.set_valign(Gtk.Align.CENTER)
        self.hide_kb.get_style_context().add_class("panel-button")
        self.hide_kb.get_style_context().add_class("hide-keyboard")
        kb_icon = Gtk.Image.new_from_icon_name("input-keyboard-symbolic", Gtk.IconSize.BUTTON)
        kb_icon.set_pixel_size(ICON)
        self.hide_kb.add(kb_icon)
        self.kb_icon = kb_icon
        self.hide_kb.connect("clicked", self.on_hide_keyboard)
        self.hide_kb.set_no_show_all(True)
        kb_icon.show()
        self.show_keyboard_words(False)
        self.bar.pack_start(self.hide_kb, False, False, 0)

        self.group = Gtk.Box(spacing=2)
        self.group.get_style_context().add_class("panel-group")
        self.start_button = self.group_button(START_ICONS, "Start", self.on_start)
        self.start_button.get_style_context().add_class("start")
        self.taskview_button = self.group_button(TASKVIEW_ICONS, "Task view", self.on_task_view)
        self.group.pack_start(self.start_button, False, False, 0)
        self.group.pack_start(self.taskview_button, False, False, 0)
        # Resting on the Task view button: the desktops flyout (kiteshell/deskflyout.py).
        self.flyout = None
        try:
            from . import deskflyout
            self.flyout = deskflyout.Flyout(app, self.taskview_button)
        except Exception as e:
            self.part_failed("desktops flyout", e)
        try:
            from . import taskbar
            self.taskbar = taskbar.Taskbar(app)
            self.group.pack_start(self.taskbar.widget, False, False, 0)
        except Exception as e:
            self.part_failed("taskbar", e)

        # Show desktop: a thin sliver at the very end, as on Windows 11
        # (packed first, so it is the last thing on the right).
        self.desktop_button = Gtk.Button()
        self.desktop_button.get_style_context().add_class("show-desktop")
        self.desktop_button.set_valign(Gtk.Align.FILL)
        self.desktop_button.set_tooltip_text("Show desktop")
        self.desktop_button.connect("clicked", self.on_show_desktop)
        self.bar.pack_end(self.desktop_button, False, False, 0)

        right = Gtk.Box(spacing=6)
        right.get_style_context().add_class("panel-right")
        self.bar.pack_end(right, False, False, 0)
        self.right = right
        self.room_due = 0
        try:
            from . import tray
            self.tray = tray.Tray(app)
            right.pack_start(self.tray.widget, False, False, 0)
        except Exception as e:
            self.part_failed("tray", e)

        # The keyboard layout, only when there is more than one (as Windows'
        # "ENG"). The compositor's kite-keyboard plug-in says which one is in
        # use and tells us when it changes (an event, no polling); a click
        # switches to the next, a right-click opens Settings > Keyboard.
        # Without the plug-in the bar shows the first and a click opens Settings.
        self.layout_button = Gtk.Button()
        self.layout_button.set_valign(Gtk.Align.CENTER)
        self.layout_button.get_style_context().add_class("panel-button")
        self.layout_button.get_style_context().add_class("layout")
        self.layout_label = Gtk.Label()
        self.layout_button.add(self.layout_label)
        self.layout_button.set_no_show_all(True)
        self.layout_label.show()
        self.layout_button.connect("clicked", self.on_layout_clicked)
        self.layout_button.connect("button-press-event", self.on_layout_press)
        right.pack_start(self.layout_button, False, False, 0)
        self.layout_monitor = None
        self.layout_state = None
        self.layout_watch = None
        self.watch_layout()
        self.show_layouts()
        try:
            home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
            self.layout_monitor = Gio.File.new_for_path(os.path.join(home, "kite", "wayfire.ini")).monitor_file(
                Gio.FileMonitorFlags.NONE, None)
            self.layout_monitor.set_rate_limit(500)
            self.layout_monitor.connect("changed", lambda *_a: self.show_layouts())
        except GLib.Error as e:
            print("kiteshell.panel: %s" % e.message)

        self.quick_button = Gtk.Button()
        self.quick_button.set_valign(Gtk.Align.CENTER)
        self.quick_button.get_style_context().add_class("panel-button")
        self.quick_button.get_style_context().add_class("quick")
        self.icons_box = Gtk.Box(spacing=8)
        self.status_images = []
        self.quick_button.add(self.icons_box)
        self.quick_button.connect("clicked", self.on_quick)
        right.pack_start(self.quick_button, False, False, 0)

        self.clock_button = Gtk.Button()
        self.clock_button.set_valign(Gtk.Align.CENTER)
        self.clock_button.get_style_context().add_class("panel-button")
        self.clock_button.get_style_context().add_class("clock")
        lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.time_label = Gtk.Label(xalign=1)
        self.time_label.get_style_context().add_class("clock-time")
        self.date_label = Gtk.Label(xalign=1)
        self.date_label.get_style_context().add_class("clock-date")
        lines.pack_start(self.time_label, False, False, 0)
        lines.pack_start(self.date_label, False, False, 0)
        # The bell in the same button: the notifications open with the
        # calendar, so they are one thing to click (Windows 11).
        clock_group = Gtk.Box(spacing=8)
        clock_group.pack_start(lines, False, False, 0)
        bell = Gtk.Overlay(valign=Gtk.Align.CENTER)
        bell_space = Gtk.Box()
        bell_space.get_style_context().add_class("clock-bell")
        self.bell = symbolic("notifications-symbolic", ICON)
        # Left and centred in a box as high as the bar's 32 px row (shell.css),
        # so it is centred on the time and date and the badge, in the box's
        # top right corner, only covers the bell's top right corner.
        self.bell.set_halign(Gtk.Align.START)
        self.bell.set_valign(Gtk.Align.CENTER)
        bell_space.pack_start(self.bell, True, True, 0)
        bell.add(bell_space)
        self.badge = Gtk.Label(halign=Gtk.Align.END, valign=Gtk.Align.START)
        self.badge.get_style_context().add_class("clock-badge")
        self.badge.set_no_show_all(True)
        bell.add_overlay(self.badge)
        bell.set_overlay_pass_through(self.badge, True)
        clock_group.pack_start(bell, False, False, 0)
        self.clock_button.add(clock_group)
        self.clock_button.connect("clicked", self.on_clock)
        right.pack_start(self.clock_button, False, False, 0)

        try:
            from . import clock
            self.clock = clock.Clock(self.on_time)
        except Exception as e:
            self.part_failed("clock", e)
        try:
            from . import quick
            self.status = quick.status()
            self.status.listen(self.on_status)
            from . import phonelink
            self.phone = phonelink.PhoneLink(self.on_status)
        except Exception as e:
            self.part_failed("quick settings", e)
        self.on_status()

        # The bell follows kiteshell.notify, which starts after the bar: its
        # do-not-disturb action appearing is the sign that it is there.
        self.app.connect("action-added::do-not-disturb", lambda *_a: GLib.idle_add(self.watch_notes))
        self.app.connect("action-state-changed::do-not-disturb", lambda *_a: self.show_bell())
        popup.opened_hooks.append(self.on_popup_opened)
        popup.closed_hooks.append(lambda _p: autohide.hold("popup", popup.current() is not None))
        self.watch_notes()

        # A press anywhere on the bar closes an open pop-up and Task view;
        # the button under the pointer then acts as usual (see
        # popup.pressed_on_bar, TaskView.pressed_on_bar).
        self.press = Gtk.GestureMultiPress.new(self.window)
        self.press.set_button(0)
        self.press.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.press.connect("pressed", self.on_bar_press)
        self.press.connect("released", lambda *_a: GLib.idle_add(self.press_over))
        self.press.connect("cancel", lambda *_a: GLib.idle_add(self.press_over))

        self.set_align(taskbar_align())
        self.watch_config()
        self.look_sent = None
        self.qt_sent = None
        self.look_due = 0
        self.interface = None
        self.watch_look()

        # The taskbar on the keyboard (Super+T, kite-shell-action taskbar):
        # the bar takes the keys until Escape, a button is used or the focus
        # goes elsewhere.
        self.keyboard = False
        action = Gio.SimpleAction.new("taskbar", None)
        action.connect("activate", lambda *_a: self.take_keys())
        app.add_action(action)
        self.window.connect("key-press-event", self.on_key)
        self.window.connect("focus-out-event", lambda *_a: self.drop_keys() or False)
        from . import screens
        screens.watch(self.place)
        shellconf.watch(self.on_choices)
        autohide.set_handler(self.update_shown)
        autohide.set_revealer(self.reveal_by_touch)
        # How many app buttons fit is worked out after each layout of the bar
        # (its width, the right end's), never on a timer.
        self.bar.connect("size-allocate", lambda *_a: self.room_soon())
        self.reveal.show_all()
        self.size_dock()                        # Settings' Taskbar size
        self.place()
        self.apply_autohide()
        from . import tabletlayout
        tabletlayout.listeners.append(self.apply_layout)
        self.apply_layout()

    @staticmethod
    def part_failed(name, error):
        print("kiteshell.panel: %s left out (%s: %s)" % (name, type(error).__name__, error), flush=True)

    def on_bar_press(self, gesture, _n, _x, _y):
        if popup.on_keyboard_button(gesture):
            return                              # for typing into the card that is open
        popup.pressed_on_bar()
        if self.touch_due:
            self.touch_soon()                   # a bar up for a finger stays while it is used
        if self.flyout is not None:
            self.flyout.pressed()
        view = self.app.parts.get("taskview") if hasattr(self.app, "parts") else None
        if view is not None:
            event = gesture.get_last_event(gesture.get_current_sequence())
            target = Gtk.get_event_widget(event) if event is not None else None
            view.pressed_on_bar(on_button=on_button(target))

    def press_over(self):
        popup.press_done()
        view = self.app.parts.get("taskview") if hasattr(self.app, "parts") else None
        if view is not None:
            view.press_done()
        return False

    def group_button(self, names, tip, handler):
        """Start and Task view: the same button as an app's (class "task",
        a 24 px icon over the place of the mark)."""
        button = Gtk.Button()
        button.get_style_context().add_class("task")
        button.set_valign(Gtk.Align.CENTER)
        overlay = Gtk.Overlay()
        image = Gtk.Image()
        image.set_pixel_size(APP_ICON)
        overlay.add(image)
        mark = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.END)
        mark.get_style_context().add_class("mark")
        overlay.add_overlay(mark)
        overlay.set_overlay_pass_through(mark, True)
        button.add(overlay)
        button.set_tooltip_text(tip)
        button.connect("clicked", handler)
        self.group_icons.append((image, names))
        self.set_group_icon(image, names)
        if self.theme_handler == 0:
            # The icon theme may gain kite-start later (or the theme change).
            theme = Gtk.IconTheme.get_default()
            self.theme_handler = theme.connect("changed", lambda *_a: self.refresh_group_icons())
        return button

    def set_group_icon(self, image, names):
        size = image.get_pixel_size()           # kept: the bar's or the dock's (size_dock)
        appicon.show(image, Gio.ThemedIcon.new(pick_icon(Gtk.IconTheme.get_default(), names)), size, self.dock)

    def refresh_group_icons(self):
        """Another icon theme, or the screen's scale: the dock's icons are pictures, which GTK does not draw anew."""
        appicon.forget()
        for image, names in self.group_icons:
            self.set_group_icon(image, names)
        if self.dock and self.taskbar is not None:
            self.taskbar.show_icons()

    def button(self, icon, tip, handler):
        button = Gtk.Button()
        button.get_style_context().add_class("panel-button")
        button.set_valign(Gtk.Align.CENTER)
        button.add(symbolic(icon))
        button.set_tooltip_text(tip)
        button.connect("clicked", handler)
        return button

    def place(self):
        """On the main screen; hidden while there is none."""
        from . import screens
        first = screens.main_monitor()
        if first is None:
            self.monitor = None
            self.window.hide()
            return
        if first != self.monitor:
            self.monitor = first
            self.window.hide()
            GtkLayerShell.set_monitor(self.window, first)
            if self.statusbar is not None:
                self.statusbar.set_monitor(first)
        shared = screens.screen_below(first)
        if shared != self.shared:
            self.shared = shared
            if self.slide_pos:                   # hidden: the strip it leaves is another
                self.set_slide(self.slide_pos)
                self.update_input()
        self.window.show()

    # ---- the tablet layout ----
    def apply_layout(self):
        """The status bar along the top (tablet layout) or the right end of
        this bar (desktop layout), whichever tabletlayout says is in force."""
        from . import tabletlayout
        on = tabletlayout.active()
        if on == (self.statusbar is not None):
            return
        popup.close_all()                       # a card opens again in the new layout's way
        if on:
            try:
                from . import statusbar
                self.statusbar = statusbar.StatusBar(self.app, self.monitor)
            except Exception as e:
                self.part_failed("status bar", e)
                self.statusbar = None
                return
            if self.tray is not None:
                self.statusbar.take_tray(self.tray.widget)
            self.right.hide()
            self.desktop_button.hide()
            self.set_dock(True)
            if self.clock is not None:
                self.statusbar.set_clock(twenty_four=self.clock.twenty_four())
            self.on_status()
            self.show_bell()
            if self.monitor is not None:
                self.statusbar.show()
        else:
            bar, self.statusbar = self.statusbar, None
            widget = bar.give_tray()
            if widget is not None:
                self.right.pack_start(widget, False, False, 0)
                self.right.reorder_child(widget, 0)
            bar.destroy()
            self.right.show()
            self.desktop_button.show()
            self.set_dock(False)
        self.room_soon()

    def set_dock(self, on):
        """The bar as the tablet layout's dock (ON) or the taskbar again."""
        on = bool(on)
        if on == self.dock:
            return
        self.dock = on
        autohide.set_docked(on)         # the dock has its own Hide choice (dock_autohide)
        self.size_dock()
        self.bar.set_halign(Gtk.Align.CENTER if on else Gtk.Align.FILL)
        self.bar.set_margin_bottom(DOCK_GAP if on else 0)
        ctx = self.bar.get_style_context()
        (ctx.add_class if on else ctx.remove_class)("dock")
        if on:
            self.align_before_dock = self.align
            self.set_align("center")
        elif getattr(self, "align_before_dock", None):
            self.set_align(taskbar_align())
        if self.taskbar is not None:
            self.taskbar.set_docked(on)
        self.show_key_button()
        self.apply_autohide()           # the dock's Hide choice may differ from the taskbar's
        self.apply_zone()
        self.update_input()
        self.bar.queue_draw()

    def dock_size(self):
        """(dock height, icon size) from Settings' Dock size."""
        metrics = dock_metrics(dock_height(shellconf.get(DOCK_SIZE_KEY, "")))
        return metrics["height"], metrics["icon"]

    def size_dock(self):
        """The window, the bar, the tiles' class and the icons for the dock
        at its size, or for the taskbar at its own (owner: "resize the dock in
        the setting", "adjust taskbar size on setting"); read again when Dock
        size or Taskbar size changes."""
        on = self.dock
        dock_h, dock_icon = self.dock_size()
        bar = bar_metrics(bar_height(shellconf.get(BAR_SIZE_KEY, "")))
        extra = getattr(self, "tall", self.height) - self.height     # room to lift into, kept (settle_window)
        if on:
            self.style_dock(dock_h)
        # the status bar draws its own icons in the tablet layout; the tray's
        # are the bar's, lent to it
        self.style_bar(None if on else bar)
        self.glyph, self.status_icon = (ICON, STATUS_ICON) if on else (bar["glyph"], bar["status"])
        self.kb_icon.set_pixel_size(self.glyph)
        self.bell.set_pixel_size(self.glyph)
        for image in self.status_images:
            image.set_pixel_size(status_size(image.get_icon_name()[0] or "", self.status_icon))
        if self.tray is not None:
            self.tray.set_icon_size(self.glyph)
        bar_h = self.bar_room()
        self.height = dock_h + DOCK_GAP if on else bar_h
        autohide.HEIGHT = self.height               # its zone, room and cover tests follow
        self.bar.set_size_request(-1, dock_h if on else bar_h)
        self.tall = None
        self.settle_window(extra)                   # shrinks the surface too
        icon = dock_icon if on else bar["icon"]
        if self.taskbar is not None:
            self.taskbar.set_icon_size(icon, evened=on)
        for image, names in self.group_icons:
            image.set_pixel_size(icon)
            self.set_group_icon(image, names)
        if getattr(self, "key_button", None) is not None:
            self.place_key_button()
        self.apply_zone()
        self.update_input()
        self.room_soon()
        desktop = self.app.parts.get("desktop") if hasattr(self.app, "parts") else None
        if desktop is not None:
            desktop.reserve_bar()                   # its icons keep clear of the bar's new height

    def bar_room(self):
        """The taskbar's height: Settings' Taskbar size, or what the clock's
        two lines need when large text makes them taller than that (the bar
        grew over the foot of the windows: its place was still the old height)."""
        line = 1                                    # the bar's own, along its top
        return max(bar_height(shellconf.get(BAR_SIZE_KEY, "")), self.right.get_preferred_height()[1] + line)

    def style_bar(self, metrics):
        """The taskbar's sizes for METRICS (bar_metrics) as a style sheet of
        its own, over shell.css; empty for the dock (None) and at HEIGHT."""
        css = bar_css(metrics) if metrics else ""
        if css == getattr(self, "bar_style", ""):
            return
        self.bar_style = css
        if getattr(self, "bar_provider", None) is None:
            self.bar_provider = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_screen(self.window.get_screen(), self.bar_provider,
                                                     Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        try:
            self.bar_provider.load_from_data(css.encode("utf-8"))
        except GLib.Error as e:
            print("kiteshell.panel: taskbar style: %s" % e.message)

    def style_dock(self, height):
        """The dock's tiles and corners for its height, as a style sheet of
        its own (a slider gives any size)."""
        css = dock_css(dock_metrics(height))
        if getattr(self, "dock_provider", None) is None:
            self.dock_provider = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_screen(self.window.get_screen(), self.dock_provider,
                                                     Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        try:
            self.dock_provider.load_from_data(css.encode("utf-8"))
        except GLib.Error as e:
            print("kiteshell.panel: dock style: %s" % e.message)

    # ---- the floating keyboard button (tablet layout) ----
    def show_key_button(self):
        """In the dock's layout the keyboard button floats at the bottom
        left (owner: first "on the right side", then "on the left"), shown while the
        on-screen keyboard is switched on; on the bar otherwise, and floating
        above the keyboard too while an auto-hiding taskbar is out of sight
        under it (owner: "please also inspect with taskbar, i think the
        behaviour is the same"), and at the bottom left whenever the auto-hiding
        taskbar is hidden (owner: "make keyboard button floating like in tablet
        mode"); it goes as the taskbar comes back with its own."""
        up = oskmodel.hide_button_visible(self.osk_line.state)
        if self.dock:
            want = self.kb_available or up
        else:
            want = (self.kb_available or up) and self.zone() == 0 and (up or self.bar_hidden())
        if self.dock:
            self.hide_kb.hide()
        else:
            self.hide_kb.set_visible(self.kb_available or oskmodel.hide_button_visible(self.osk_line.state))
        if not want:
            if self.key_button is not None:
                self.key_button.hide()
            return
        if self.key_button is None:
            self.key_button = self.make_key_button()
        self.place_key_button()
        self.raise_key_button()
        self.key_button.show_all()

    def raise_key_button(self):
        """Start and the cards lie over the whole screen: the button goes over
        them, or a press on it would close what is to be typed in. Not over a
        shade, unless one of its text fields has the focus."""
        if self.key_button is None:
            return
        held = autohide.held()
        card = popup.current()
        over = "start" in held or "field" in held or (card is not None and not card.shade)
        layer = GtkLayerShell.Layer.OVERLAY if over else GtkLayerShell.Layer.TOP
        if GtkLayerShell.get_layer(self.key_button) != layer:
            GtkLayerShell.set_layer(self.key_button, layer)

    def bar_hidden(self):
        """The auto-hiding bar is out of sight, or on its way out."""
        return not getattr(self, "bar_up", True)

    def make_key_button(self):
        win = Gtk.Window()
        win.set_decorated(False)
        win.set_title("KiteOS keyboard button")
        win.get_style_context().add_class("kite-key-float")
        visual = win.get_screen().get_rgba_visual()
        if visual is not None:
            win.set_visual(visual)
        GtkLayerShell.init_for_window(win)
        GtkLayerShell.set_namespace(win, "kite-panel")
        GtkLayerShell.set_layer(win, GtkLayerShell.Layer.TOP)
        GtkLayerShell.set_anchor(win, GtkLayerShell.Edge.BOTTOM, True)
        GtkLayerShell.set_anchor(win, GtkLayerShell.Edge.LEFT, True)
        GtkLayerShell.set_exclusive_zone(win, -1)            # its margins from the screen's edges
        GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)
        win.connect("delete-event", lambda *_a: True)
        button = Gtk.Button()
        button.set_can_focus(False)
        button.get_style_context().add_class("key-float")
        # the keyboard's outline; filled while the keyboard is up (owner,
        # 2026-12-13: "use fills icon when keyboard is open")
        self.key_image = Gtk.Image.new_from_icon_name("input-keyboard-symbolic", Gtk.IconSize.BUTTON)
        self.key_image.set_pixel_size(24)
        button.add(self.key_image)
        button.set_size_request(KEY_BUTTON, KEY_BUTTON)
        button.connect("clicked", self.on_hide_keyboard)
        win.add(button)
        self.key_float = button
        # the keyboard rewrites where its split button is as it opens, splits
        # or turns: one inotify watch on that file, read when it changes
        try:
            runtime = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
            self.split_watch = Gio.File.new_for_path(os.path.join(runtime, "kite", "osk-split-button")) \
                .monitor_file(Gio.FileMonitorFlags.NONE, None)
            self.split_watch.connect("changed", lambda *_a: self.place_key_button())
        except GLib.Error as e:
            print("kiteshell.panel: split button place: %s" % e.message)
        self.show_keyboard_words(self.hide_kb.get_style_context().has_class("keyboard-up"))
        return win

    def set_key_icon(self, up):
        """The floating button's glyph: the keyboard filled while it is up,
        its outline otherwise. The filled one is the shell's own
        (icons/keyboard-filled-symbolic.svg, drawn in the text colour as a
        symbolic icon)."""
        image = getattr(self, "key_image", None)
        if image is None:
            return
        if up:
            from . import app
            path = os.path.join(app.SHARE, "icons", "keyboard-filled-symbolic.svg")
            if os.path.isfile(path):
                image.set_from_gicon(Gio.FileIcon.new(Gio.File.new_for_path(path)), Gtk.IconSize.BUTTON)
            else:
                image.set_from_icon_name("input-keyboard-symbolic", Gtk.IconSize.BUTTON)
        else:
            image.set_from_icon_name("input-keyboard-symbolic", Gtk.IconSize.BUTTON)
        image.set_pixel_size(24)

    def place_key_button(self):
        """At the bottom left (owner: "keyboard button should be on the
        left"): on the dock's middle line while the keyboard is hidden; while
        it is up, level with the keyboard's split button and as big, mirrored
        at the left edge (owner: "align with split keyboard button when
        show"), from the place the keyboard publishes (split_button_place);
        on the dock's line, lifted above the keyboard, when it publishes none."""
        if self.key_button is None:
            return
        if self.monitor is not None:
            GtkLayerShell.set_monitor(self.key_button, self.monitor)
        up = oskmodel.hide_button_visible(self.osk_line.state)
        place = split_button_place() if up else None
        lift = self.lift or self.key_lift       # the bar's, or its own while the bar hides
        if place is not None:
            above, radius, side = place
            size = max(28, int(round(2 * radius)))
            left, bottom = side, int(round(lift + above - radius))
        elif not self.dock:
            # over a hidden taskbar: just above the keyboard, at the left
            size = KEY_BUTTON_BAR
            left, bottom = 16, DOCK_GAP + lift
        else:
            # as big as the dock's tiles (owner: "change dock size also change
            # keyboard toggle size"), on its middle line
            dock_h = self.dock_size()[0]
            size = dock_metrics(dock_h)["tile"]
            left, bottom = 16, DOCK_GAP + (dock_h - size) // 2 + lift
        float_button = getattr(self, "key_float", None)
        if float_button is not None:
            float_button.set_size_request(size, size)
            if getattr(self, "key_image", None) is not None:
                self.key_image.set_pixel_size(symbolsize.nearest(size * 0.48))
        GtkLayerShell.set_margin(self.key_button, GtkLayerShell.Edge.LEFT, left)
        GtkLayerShell.set_margin(self.key_button, GtkLayerShell.Edge.BOTTOM, max(0, bottom))

    # ---- the keyboard ----
    def take_keys(self):
        """Super+T: the keyboard goes to the bar, the focus ring on Start;
        Left and Right (or Tab) move along the bar, Enter or Space uses the
        button, the Menu key or Shift+F10 opens an app's menu, Escape gives
        the keyboard back."""
        if self.keyboard:
            self.drop_keys()
            return
        popup.close_all()
        self.keyboard = True
        autohide.hold("keys", True)
        GtkLayerShell.set_keyboard_mode(self.window, KEYS_MODE)
        self.window.set_focus_visible(True)
        self.start_button.grab_focus()

    def drop_keys(self):
        if not self.keyboard:
            return
        self.keyboard = False
        self.window.set_focus(None)
        GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.NONE)
        autohide.hold("keys", False)

    def on_key(self, _window, event):
        if not self.keyboard:
            return False
        key = event.keyval
        if key == Gdk.KEY_Escape:
            self.drop_keys()
            return True
        focus = self.window.get_focus()
        if key in (Gdk.KEY_Left, Gdk.KEY_Right):
            self.window.child_focus(Gtk.DirectionType.LEFT if key == Gdk.KEY_Left else Gtk.DirectionType.RIGHT)
            return True
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space) and focus is not None:
            # The button acts, then the keyboard goes back (to what it opens).
            self.drop_keys()
            if isinstance(focus, Gtk.Button):
                focus.clicked()
            return True
        if (key == Gdk.KEY_Menu or (key == Gdk.KEY_F10 and event.state & Gdk.ModifierType.SHIFT_MASK)) \
                and focus is not None:
            fake = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
            fake.button.button = 3
            fake.button.window = self.window.get_window()
            fake.button.time = event.time
            fake.button.device = event.get_device()
            self.drop_keys()
            focus.emit("button-press-event", fake)      # (fake.button is refused: no menu came)
            return True
        return False

    # ---- the compositor's colours and fonts follow ours ----
    def watch_look(self):
        """Alt+Tab's frame, the snap preview and the compositor's fonts
        (A3-11, A3-12) follow the accent and the text scale: told to
        kite-shell-config once at start and after the theme or the text
        size changes (signals only)."""
        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.connect("notify::gtk-theme-name", lambda *_a: self.look_soon())
        source = Gio.SettingsSchemaSource.get_default()
        if source is not None and source.lookup("org.gnome.desktop.interface", True) is not None:
            self.interface = Gio.Settings.new("org.gnome.desktop.interface")
            for key in ("text-scaling-factor", "font-name", "monospace-font-name", "icon-theme"):
                self.interface.connect("changed::" + key, lambda *_a: self.look_soon())
        self.look_soon()

    def look_soon(self):
        if not self.look_due:
            # after the new theme's style has been loaded
            self.look_due = GLib.timeout_add(300, self.send_look)

    def send_look(self):
        self.look_due = 0
        found, colour = self.window.get_style_context().lookup_color("theme_selected_bg_color")
        scale = self.interface.get_double("text-scaling-factor") if self.interface is not None else 1.0
        look = look_args(colour if found else None, scale)
        if look is not None and look != self.look_sent:
            self.look_sent = look
            spawn(["kite-shell-config", "look"] + list(look))
        # Qt apps read the text size, fonts and high contrast from a file
        # (kite-accent writes it with every new accent by itself, and at login)
        if self.interface is not None:
            qt = qt_look(self.interface)
            if self.qt_sent is not None and qt != self.qt_sent:
                spawn([ACCENT_TOOL, "--qt"])
            self.qt_sent = qt
        return False

    # ---- how many app buttons fit ----
    def room_soon(self):
        if not self.room_due:
            self.room_due = GLib.idle_add(self.update_room)

    def update_room(self):
        """Tell the taskbar how many buttons fit between the left edge (or
        the bar's centre line) and the right end, so that the right end
        never leaves the screen (A2-1)."""
        self.room_due = 0
        if not self.dock and self.bar_room() != self.height:
            self.size_dock()                # the text size changed, or the new style has come into force
        if self.taskbar is None:
            return False
        width = self.bar.get_allocated_width()
        if self.monitor is not None:
            width = min(width, self.monitor.get_geometry().width) if width > 1 else \
                self.monitor.get_geometry().width
        if width <= 1:
            return False
        right = 0 if self.statusbar is not None else \
            self.right.get_preferred_width()[1] + self.desktop_button.get_preferred_width()[1]
        if self.dock and self.monitor is not None:
            # the dock grows with its apps: the room is the screen less a margin each side
            # (less the dock's own padding and its divider)
            width = max(1, self.monitor.get_geometry().width - 2 * DOCK_SIDE - DOCK_INSIDE)
        button = self.start_button.get_preferred_width()[1]
        fixed = (self.start_button.get_preferred_width()[1] + self.taskview_button.get_preferred_width()[1]
                 + 2 * self.group.get_spacing())
        room = app_room(width, right, fixed)
        from . import taskbar
        self.taskbar.set_slots(taskbar.slots_for(room, button, self.taskbar.inline.get_spacing()))
        return False

    # ---- centre or left ----
    def set_align(self, align):
        if getattr(self, "dock", False) and align != "center":
            # the dock is always centred (a Mac's, an iPad's); Settings' choice
            # waits for the taskbar (owner: "taskbar alignment toggling give
            # extra space on the left side" of the dock)
            self.align_before_dock = align
            align = "center"
        if align == self.align:
            return
        self.align = align
        if self.group.get_parent() is not None:
            if self.bar.get_center_widget() is self.group:
                self.bar.set_center_widget(None)       # drops GTK's reference
            else:
                self.bar.remove(self.group)
        if align == "left":
            self.group.set_margin_start(8)     # the bar has no padding of its own
            self.bar.pack_start(self.group, False, False, 0)
        else:
            self.group.set_margin_start(0)
            self.bar.set_center_widget(self.group)
        self.group.show_all()

    def watch_config(self):
        """desktop.json: the wallpaper's watch tells us when it has one."""
        wallpaper = getattr(self.app, "parts", {}).get("wallpaper")
        listeners = getattr(wallpaper, "listeners", None)
        if isinstance(listeners, list):
            listeners.append(lambda: self.set_align(taskbar_align()))
            return
        path = config_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            self.config_monitor = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.NONE, None)
            self.config_monitor.set_rate_limit(200)
            self.config_monitor.connect("changed", lambda *_a: self.set_align(taskbar_align()))
        except (OSError, GLib.Error) as e:
            print("kiteshell.panel: %s" % e)

    # ---- the buttons ----
    def on_start(self, _button):
        if self.app.lookup_action("start") is not None:
            self.app.activate_action("start", None)
        else:
            spawn(["kite-start"])

    def on_task_view(self, _button):
        from . import wf
        popup.close_all()
        if self.app.lookup_action("task-view") is not None:
            self.app.activate_action("task-view", None)
            return
        wf.order("scale/toggle")

    def on_quick(self, button):
        from . import quick
        quick.toggle(self.app, button)

    def on_clock(self, button):
        from . import clock
        clock.toggle(self.app, button)

    def on_show_desktop(self, _button):
        from . import wf
        popup.close_all()
        wf.order("wm-actions/toggle_showdesktop")

    # ---- the bell ----
    def watch_notes(self):
        """Listen to the notification history once kiteshell.notify runs."""
        if self.notes_handler:
            return False
        try:
            from . import notify
            server = notify.server()
        except Exception:
            server = None
        if server is not None:
            self.notes_server = server
            self.notes_handler = server.connect("history-changed", lambda *_a: self.show_bell())
        self.show_bell()
        return False

    def on_popup_opened(self, pop):
        autohide.hold("popup", True)
        if getattr(pop, "name", "") == "calendar":
            self.seen = time.time()
            self.show_bell()

    def show_bell(self):
        history = self.notes_server.history() if self.notes_server is not None else []
        calendar = popup.current()
        if calendar is not None and getattr(calendar, "name", "") == "calendar":
            self.seen = time.time()          # on screen now: nothing is unread
        count = unread_count(history, self.seen)
        dnd = False
        if self.app.lookup_action("do-not-disturb") is not None:
            state = self.app.get_action_state("do-not-disturb")
            dnd = bool(state.get_boolean()) if state is not None else False
        self.bell.set_from_icon_name("notifications-disabled-symbolic" if dnd else "notifications-symbolic",
                                     Gtk.IconSize.MENU)
        self.bell.set_pixel_size(self.glyph)
        self.badge.set_text(badge_text(count))
        self.badge.set_visible(count > 0)
        if self.statusbar is not None:
            self.statusbar.set_notes(history, dnd, count)
        tips = []
        if count:
            tips.append("%d new notification%s" % (count, "" if count == 1 else "s"))
        if dnd:
            tips.append("Do not disturb is on")
        popup.set_tip(self.clock_button, "\n".join(tips) or None)

    def watch_layout(self):
        """Follow the layout in use through the kite-keyboard plug-in."""
        from . import wf
        if "kite-keyboard/watch" not in wf.methods():
            return
        try:
            self.layout_state = wf.call("kite-keyboard/state")
        except wf.Error as e:
            print("kiteshell.panel: keyboard layout: %s" % e)
            return
        self.layout_watch = wf.Watch(self.on_layout_event, method="kite-keyboard/watch", again=self.layout_again)

    def layout_again(self):
        from . import wf
        self.layout_state = wf.call("kite-keyboard/state")
        self.show_layouts()

    def on_layout_event(self, event):
        if event.get("event") == "kite-keyboard/changed":
            self.layout_state = event
            self.show_layouts()

    def on_layout_clicked(self, _button):
        from . import wf
        view = layout_view(wayfire_layouts(), self.layout_state)
        if view["next"] is None:
            spawn(["kite-settings", "keyboard"])
            return
        wf.order("kite-keyboard/next", then=self.layout_changed)

    def layout_changed(self, state):
        if state is not None:
            self.layout_state = state
            self.show_layouts()

    def on_layout_press(self, _button, event):
        if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 3:
            popup.close_all()
            spawn(["kite-settings", "keyboard"])
            return True
        return False

    def show_layouts(self):
        view = layout_view(wayfire_layouts(), self.layout_state)
        self.layout_label.set_text(view["label"])
        self.layout_button.set_tooltip_text(view["tip"] or None)
        self.layout_button.set_visible(view["visible"])

    # ---- what the right end shows ----
    def on_time(self, time_text, date_text):
        self.time_label.set_text(time_text)
        self.date_label.set_text(date_text)
        if self.statusbar is not None:
            self.statusbar.set_clock(twenty_four=self.clock.twenty_four() if self.clock else True)

    def on_status(self):
        status = self.status
        phone = self.phone.state if self.phone else None
        names = status_icons(status.network if status else None, status.volume if status else None,
                             status.battery if status else None, self.flight, phone)
        while len(self.status_images) < len(names):
            image = symbolic("image-missing", self.status_icon)
            self.icons_box.pack_start(image, False, False, 0)
            self.status_images.append(image)
        for i, image in enumerate(self.status_images):
            if i < len(names):
                image.set_from_icon_name(names[i], Gtk.IconSize.MENU)
                image.set_pixel_size(status_size(names[i], self.status_icon))
                image.show()
            else:
                image.hide()
        self.show_phone_speed(names, phone)
        charge = battery_label(status.battery if status else None, shellconf.get_bool(BATTERY_KEY))
        self.show_battery_words(charge)
        tip = status.tooltip() if status else "Quick settings"
        if phone and phone.get("connected"):
            from . import phonelink
            tip += "\n" + phonelink.tooltip_line(phone)
        if self.flight:
            tip = "Flight mode is on\n" + tip
        popup.set_tip(self.quick_button, tip)
        if self.statusbar is not None:
            self.statusbar.set_status(names, tip, charge)

    def show_battery_words(self, text):
        """TEXT (battery_label) after the battery's icon, the last one."""
        if self.battery_words is None:
            if not text:
                return
            self.battery_words = Gtk.Label(label="")
            self.battery_words.get_style_context().add_class("battery-percentage")
            self.icons_box.pack_start(self.battery_words, False, False, 0)
        self.battery_words.set_text(text)
        self.battery_words.set_visible(bool(text))
        self.icons_box.reorder_child(self.battery_words, -1)        # an icon made since went after it

    def show_phone_speed(self, names, phone):
        """The phone link's response time beside its icon (kiteshell.phonelink)."""
        from . import phonelink
        text = phonelink.response_text(phone) if PHONE_ICON in names else ""
        if self.phone_speed is None:
            if not text:
                return
            self.phone_speed = Gtk.Label(label="")
            self.phone_speed.get_style_context().add_class("phone-speed")
            self.icons_box.pack_start(self.phone_speed, False, False, 0)
        self.phone_speed.set_text(text)
        self.phone_speed.set_visible(bool(text))
        if text:
            self.icons_box.reorder_child(self.phone_speed,
                                         self.icons_box.get_children().index(self.status_images[names.index(PHONE_ICON)]) + 1)

    # ---- the shell's choices (shell.ini) ----
    def on_choices(self, keys):
        if "flight_mode" in keys:
            self.flight = shellconf.get_bool("flight_mode")
            self.on_status()
        if BATTERY_KEY in keys:
            self.on_status()
        if keys & set(autohide.KEYS):
            self.apply_autohide()
        if (DOCK_SIZE_KEY if self.dock else BAR_SIZE_KEY) in keys:
            self.size_dock()

    # ---- order against the on-screen keyboard (osk.py, oskmodel) ----
    def follow_keyboard(self, line):
        """What the keyboard is doing (a Line, oskmodel). It never reserves space; the
        bar is lifted above it on the keyboard's own curve and clock, and carries its
        space once it is up: the windows resize once on opening and once on closing,
        and the bar never jumps."""
        self.osk_line = line
        up = oskmodel.hide_button_visible(line.state)
        self.show_key_button()
        self.show_keyboard_words(up)
        self.apply_zone()
        autohide.set_keyboard(int(line.h) if line.state == oskmodel.SHOWN else 0)
        self.move_lift(line)

    def move_lift(self, line):
        if self.lift_tick:
            self.window.remove_tick_callback(self.lift_tick)
            self.lift_tick = 0
        if self.zone() == 0:
            if self.lift:                # "maximized": a window took the place of a lifted bar
                self.set_lift(0)
                self.settle_window(0)
            # an auto-hiding bar is not lifted: it is out of the way; the floating
            # keyboard button still rides above the keyboard (owner: "when dock
            # hide and I open keyboard, the keyboard toggle button is missing")
            self.move_key_lift(line)
            return
        self.move_key_lift(None)
        if line.state == oskmodel.HIDDEN:
            self.set_lift(0)
            self.settle_window(0)
        elif line.state == oskmodel.SHOWN:
            self.settle_window(int(line.h))
            self.set_lift(int(line.h))
        else:
            self.settle_window(int(line.h))
            self.lift_line = line
            self.lift_tick = self.window.add_tick_callback(self.lift_step)

    def lift_step(self, _window, clock):
        k = self.lift_line
        now = clock.get_frame_time()
        self.set_lift(round(oskmodel.lift_at(k.h, k.start, k.end, k.ms, k.t0, now)))
        if k.ms <= 0 or now >= k.t0 + k.ms * 1000.0:
            self.lift_tick = 0
            if k.state == oskmodel.CLOSING:
                self.set_lift(0)
                self.settle_window(0)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def move_key_lift(self, line):
        """The floating keyboard button's own lift, on the keyboard's curve and
        clock (LINE), for when the bar is not lifted; None: back to the bar's."""
        if self.key_tick:
            self.window.remove_tick_callback(self.key_tick)
            self.key_tick = 0
        if line is None or line.state == oskmodel.HIDDEN:
            self.set_key_lift(0)
        elif line.state == oskmodel.SHOWN:
            self.set_key_lift(int(line.h))
        else:
            self.key_line = line
            self.key_tick = self.window.add_tick_callback(self.key_lift_step)

    def key_lift_step(self, _window, clock):
        k = self.key_line
        now = clock.get_frame_time()
        self.set_key_lift(round(oskmodel.lift_at(k.h, k.start, k.end, k.ms, k.t0, now)))
        if k.ms <= 0 or now >= k.t0 + k.ms * 1000.0:
            self.key_tick = 0
            if k.state == oskmodel.CLOSING:
                self.set_key_lift(0)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def set_key_lift(self, v):
        if v == self.key_lift:
            return
        self.key_lift = v
        self.place_key_button()

    def settle_window(self, extra):
        """The surface is the bar's height plus EXTRA (the room to lift into)."""
        want = self.height + extra
        if getattr(self, "tall", self.height) == want:
            return
        self.tall = want
        self.window.set_size_request(-1, want)
        self.window.resize(1, want)
        self.update_input()

    def on_window_size(self):
        if self.slide_pos > 0 and not self.slide_tick:
            self.set_slide(self.slide_pos)      # a new height: still just the strip on screen
        self.update_input()
        if self.dock:
            self.room_soon()        # the screen turned: how many apps fit is counted again

    def set_lift(self, v):
        if v == self.lift:
            return
        self.lift = v
        self.spacer.set_size_request(-1, v)
        self.spacer.set_visible(v > 0)
        self.update_input()
        self.place_key_button()

    def update_input(self):
        """Only the bar takes the pointer: the see-through room above it, which the lift
        needs, passes it to what is beneath."""
        import cairo
        gdk = self.window.get_window()
        if gdk is None:
            return
        height = self.window.get_allocated_height()
        if height <= self.height + 0 and self.lift == 0 and not self.dock:
            # The whole bar takes the pointer: clear the shape. Gdk.Window's binding
            # refuses None (TypeError on every size-allocate since 2.0.3); the
            # widget's own call takes None and clears the window's shape.
            self.window.input_shape_combine_region(None)
            return
        width = self.window.get_allocated_width()
        top = max(0, height - (self.height + self.lift))
        if self.dock:
            if not self.bar_up and self.slide_pos >= 1.0:
                # hidden: the whole strip along the edge feels the pointer and
                # brings the dock back (owner: "when autohide on, I cant bring
                # dock back with mouse": the dock's own shape was out of sight)
                self.window.input_shape_combine_region(None)
                return
            # the dock takes the pointer, with the gap below it down to the edge
            # (a pointer resting on the edge keeps it up) and the edge's strip;
            # the clear room either side of it is the desktop's
            alloc = self.bar.get_allocation()
            spot = self.bar.translate_coordinates(self.window, 0, 0) or (alloc.x, alloc.y)
            shape = cairo.Region(cairo.RectangleInt(spot[0], spot[1], max(1, alloc.width),
                                                    max(1, height - spot[1] - self.lift)))
            strip = autohide.strip(self.shared)
            shape.union(cairo.RectangleInt(0, max(0, height - self.lift - strip), width, strip))
            gdk.input_shape_combine_region(shape, 0, 0)
            return
        gdk.input_shape_combine_region(cairo.Region(cairo.RectangleInt(0, top, width, height - top)), 0, 0)

    def keyboard_available(self, on):
        """The on-screen keyboard is switched on (kite-osk runs) or off (osk.available)."""
        self.kb_available = bool(on)
        self.show_key_button()

    def show_keyboard_words(self, up):
        words = "Hide keyboard" if up else "Show keyboard"
        self.hide_kb.set_tooltip_text(words)
        self.hide_kb.get_accessible().set_name(words)
        ctx = self.hide_kb.get_style_context()
        (ctx.add_class if up else ctx.remove_class)("keyboard-up")
        float_button = getattr(self, "key_float", None)
        if float_button is not None:
            float_button.set_tooltip_text(words)
            fctx = float_button.get_style_context()
            (fctx.add_class if up else fctx.remove_class)("keyboard-up")
            self.set_key_icon(up)

    def on_hide_keyboard(self, _button):
        from . import osk
        osk.toggle_keyboard()

    def zone(self):
        """The place the bar keeps (autohide.zone): its height or 0. In "maximized"
        mode it goes while ANY window fills the screen, not only the focused
        one, so maximised windows do not resize at every change of focus."""
        return autohide.zone(self.hide_mode, self.filled)

    def apply_zone(self):
        zone = self.zone()
        autohide.note_zone(zone)
        GtkLayerShell.set_exclusive_zone(self.window, oskmodel.taskbar_zone(self.osk_line.state, zone, self.osk_line.h))
        if not self.dock and getattr(self, "hide_kb", None) is not None:
            self.show_key_button()      # the floating button goes with an auto-hiding taskbar's place

    # ---- auto-hide ----
    def apply_autohide(self):
        mode = autohide.mode()
        if mode == self.hide_mode:
            return
        self.hide_mode = mode
        self.apply_zone()
        if mode in ("overlap", "maximized"):
            from . import wf
            if self.cover_watch is None:
                self.cover_watch = wf.Watch(lambda _e: self.cover_soon(), COVER_EVENTS, again=self.cover_soon)
            self.cover_soon()
        else:
            if self.cover_watch is not None:
                self.cover_watch.close()
                self.cover_watch = None
            self.covered = False
            self.filled = False
        self.apply_zone()
        self.update_shown()

    def on_pointer(self, _window, event, inside):
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False                         # into or out of a button of the bar
        if self.dwell_due:
            GLib.source_remove(self.dwell_due)
            self.dwell_due = 0
        if inside and self.shared and not self.bar_up:
            self.dwell_due = GLib.timeout_add(autohide.DWELL_MS, self.on_dwelt)
            return False
        self.pointer_in = inside
        self.update_shown()
        return False

    def on_dwelt(self):
        """The pointer stayed at an edge that leads to another screen."""
        self.dwell_due = 0
        self.pointer_in = True
        self.update_shown()
        return False

    def update_shown(self):
        """Up or down, from the pointer, the holds and the windows."""
        self.raise_key_button()
        want = autohide.should_show(self.hide_mode, self.pointer_in, autohide.held(), self.covered)
        if want:
            if self.hide_due:
                GLib.source_remove(self.hide_due)
                self.hide_due = 0
            self.show_bar()
        elif not self.hide_due and self.bar_up:
            self.hide_due = GLib.timeout_add(autohide.HIDE_DELAY_MS, self.hide_bar)

    def show_bar(self):
        if self.bar_up:
            return
        self.bar_up = True
        self.stack.set_opacity(1.0)
        self.update_input()                     # the dock's own shape again
        self.slide_to(0.0, autohide.SHOW_MS)
        if not self.dock:
            self.show_key_button()              # the bar's own button is back

    def hide_bar(self):
        self.hide_due = 0
        if autohide.should_show(self.hide_mode, self.pointer_in, autohide.held(), self.covered):
            return False
        self.bar_up = False
        self.slide_to(1.0, autohide.HIDE_MS)
        return False

    def slide_to(self, end, ms):
        """Slide the surface to END (0 in place, 1 out of sight) over MS ms:
        decelerating as it comes up, accelerating as it goes (ease out, ease
        in), on the frame clock; at once with Reduce motion."""
        from . import motion
        if self.slide_tick:
            self.window.remove_tick_callback(self.slide_tick)
            self.slide_tick = 0
        start = self.slide_pos
        if motion.reduced() or ms <= 0 or start == end or not self.window.get_mapped():
            self.set_slide(end)
            self.slide_done()
            return
        span = ms * 1000.0 * abs(end - start)   # turning back midway takes the part left
        t0 = None

        def step(_widget, clock):
            nonlocal t0
            now = clock.get_frame_time()
            if t0 is None:
                t0 = now
            t = min(1.0, (now - t0) / span)
            eased = autohide.ease_out(t) if end < start else autohide.ease_in(t)
            self.set_slide(start + (end - start) * eased)
            if t >= 1.0:
                self.slide_tick = 0
                self.slide_done()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE
        self.slide_tick = self.window.add_tick_callback(step)

    def set_slide(self, pos):
        """The surface POS of the way out of sight (layer-shell's bottom margin,
        negative: autohide.strip() px stay on screen)."""
        self.slide_pos = pos
        travel = max(0, self.window.get_allocated_height() - autohide.strip(self.shared))
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.BOTTOM, -int(round(pos * travel)))

    def out_of_sight(self):
        return not self.bar_up and self.slide_pos >= 1.0

    def slide_done(self):
        if self.slide_pos >= 1.0:
            # out of sight: the strip left on screen shows nothing, takes the
            # pointer, and the taskbar's keyboard button floats
            self.stack.set_opacity(0.0)
            self.update_input()
            if not self.dock:
                self.show_key_button()

    def cover_soon(self):
        if not self.cover_due:
            self.cover_due = GLib.timeout_add(100, self.check_cover)

    def check_cover(self):
        """Overlap mode: does the focused window cover the bar's place on its
        screen? Maximized mode: does it fill that screen?"""
        from . import wf
        self.cover_due = 0
        covered = filled = False
        try:
            outputs = wf.call("window-rules/list-outputs")
            views = wf.call("window-rules/list-views")
        except wf.Error:
            outputs, views = [], []
        mine = self.output_info(outputs)
        views = [v for v in views if isinstance(v, dict)] if isinstance(views, list) else []
        view = autohide.focused(views)
        if mine is not None:
            test = autohide.fills if self.hide_mode == "maximized" else autohide.covers
            covered = view is not None and test(view, mine)
            filled = any(autohide.fills(v, mine) for v in views)
        if filled != self.filled:
            self.filled = filled
            if self.hide_mode == "maximized":
                # maximised windows grow into the bar's place as it goes, and
                # give it back before the bar comes up
                self.apply_zone()
                self.move_lift(self.osk_line)
        if covered != self.covered:
            self.covered = covered
            self.update_shown()
        return False

    def reveal_by_touch(self):
        """A swipe up from the bottom edge (kiteshell/gestures.py): a hidden
        bar comes up and stays TOUCH_MS after the last touch on it. False
        when it was already up, so the swipe opens Task view."""
        if self.hide_mode == "off" or (self.bar_up and not self.hide_due):
            return False
        autohide.hold("touch", True)
        self.touch_soon()
        return True

    def touch_soon(self):
        if self.touch_due:
            GLib.source_remove(self.touch_due)
        self.touch_due = GLib.timeout_add(autohide.TOUCH_MS, self.touch_over)

    def touch_over(self):
        self.touch_due = 0
        autohide.hold("touch", False)
        return False

    def output_info(self, outputs):
        """The compositor's entry for the bar's screen."""
        if not isinstance(outputs, list) or not outputs:
            return None
        if self.monitor is not None:
            geo = self.monitor.get_geometry()
            for o in outputs:
                g = o.get("geometry") or {}
                if g.get("x") == geo.x and g.get("y") == geo.y:
                    return o
        return outputs[0]


def start(app):
    return Panel(app)


if __name__ == "__main__":
    import sys
    from kiteshell import app as _app
    sys.exit(_app.run_alone("panel"))
