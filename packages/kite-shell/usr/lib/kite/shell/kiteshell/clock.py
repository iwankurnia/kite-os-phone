"""The clock at the end of the bar and its calendar pop-up.

The clock shows the time over the date and wakes once a minute, on the
minute (one timer, set anew each time, so it never drifts and a long sleep
cannot leave it a minute behind: logind's "woke up" signal sets it again).
12 or 24 hours follows GSettings org.gnome.desktop.interface clock-format.

The pop-up (as on Windows 11) has the notifications on top, one row each,
newest first, not grouped (owner, 2026-12-15): each row says which app sent
it, with that app's own icon and name over its text; with Clear all and Do
not disturb. A click on a notification in the list does what it does (its
action, or its app) and the pop-up stays open (owner, 2026-12-15); in the
tablet layout's shade it closes, as on Android. The list is a history (owner,
2026-12-16): a notification stays in it after it is opened, until its x (the
row's top right corner), a swipe or Clear all takes it out. An unread one has
a bold title and a tick beside its x that marks it as read ("Mark all as read"
does all of them); opening it does too. The calendar is under them: the shell's own month grid, today
filled with the accent as a circle (A2-27, A5-26), the day picked with a
quiet ring, so today keeps its mark whatever is clicked. While the pop-up is
open one timer waits for midnight, when today's mark moves on;
it also listens to the notification history (kiteshell.notify); closed, to
nothing. Without the notify module the calendar is shown alone.

Dates (A2-16): the order of day, month and year is `kite-shell date_order`
in shell.ini (Settings > Region): dmy (the default, 02/12/2026), mdy
(12/02/2026) or ymd (2026-12-02), followed through the shell's one shell.ini
watch; the names of months and days are the language's (LC_TIME, which
kite-session takes from ~/.config/kite/locale.conf), English without one.
The calendar's weeks start on Sunday with mdy (as in the United States) and
on Monday otherwise (owner, 2026-12-02); an open calendar follows a change
at once (its own shellconf watch, only while it is open).

Windows 11's layout (owner, 2026-12-07): the pop-up is as tall as the room
above the bar on any screen, the calendar at the bottom and the
notifications filling everything above it up to the top (the list scrolls
when it is long). It slides in from the screen's right edge, whether the
clock opened it or a finger swiped in from that edge (kite-edge; it then
follows the finger, kiteshell/popup.py drag_*); with Reduce motion it fades.

The month pages one month at a time, snapping: the arrows; the mouse wheel
(one month a notch); a touchpad's two-finger scroll (one month per gesture,
however far it goes: MonthPager adds up its small steps and pages once,
until the fingers lift or rest a moment); a finger swiped up or down over
the month (one month per swipe, up: the next).

Paging slides (owner, 2026-12-07: "paginated scrolling"): the old month
slides out and the new one in, up for the next month and down for the
previous, in SLIDE_MS. A finger drags the days with it (the neighbouring
month comes into view behind them) and on the lift they snap to the next
or previous month once the swipe went far enough (swipe_months), or back.
Only the days move; the day names and the month's title stay. The
neighbour is a picture of the days drawn once when a slide starts; the
frames come from GTK's frame clock and stop with the slide. With Reduce
motion (the shell's, or GTK's animations off) the month changes at once
and a finger's swipe does not drag the days.

Costs while idle: one wake a minute.
"""
import datetime
import os
import sys
import time

_UI = os.environ.get("KITE_UI_LIB") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "ui")
if _UI not in sys.path:
    sys.path.append(_UI)
import kitedate  # noqa: E402

DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December")
ORDERS = ("dmy", "mdy", "ymd")
_REFERENCE_MONDAY = datetime.date(2001, 1, 1)          # a Monday


def date_order(value=None):
    """shell.ini's date_order (or VALUE): "dmy", "mdy" or "ymd"; the region's where none is chosen."""
    if value is None:
        try:
            from . import shellconf
            value = shellconf.values().get("date_order")
        except Exception:
            value = None
    value = str(value or "").strip().lower()
    return value if value in ORDERS else kitedate.region_order()


def _locale_name(fmt, when, fallback):
    """strftime's name in the language in use; FALLBACK when it gives none
    (or bytes it cannot decode)."""
    try:
        text = when.strftime(fmt).strip()
    except (ValueError, UnicodeError):
        text = ""
    return text or fallback


def month_name(month):
    return _locale_name("%B", datetime.date(2001, month, 1), MONTH_NAMES[month - 1])


def month_abbr(month):
    return _locale_name("%b", datetime.date(2001, month, 1), MONTH_NAMES[month - 1][:3])


def weekday_name(weekday):
    """Monday is 0."""
    return _locale_name("%A", _REFERENCE_MONDAY + datetime.timedelta(days=weekday), DAY_NAMES[weekday])


def weekday_abbr(weekday):
    """The language's short name of a weekday ("Sun"), as on a status bar."""
    return _locale_name("%a", _REFERENCE_MONDAY + datetime.timedelta(days=weekday), DAY_NAMES[weekday][:3])


def weekday_short(weekday):
    """The calendar's column head: two letters where the language writes
    in Latin letters ("Mo"), the language's own short name otherwise."""
    name = _locale_name("%a", _REFERENCE_MONDAY + datetime.timedelta(days=weekday), DAY_NAMES[weekday][:3])
    name = name.rstrip(".")
    return name[:2] if name.isascii() else name


# ---------------------------------------------------------------- data

WEEK_STARTS = {"monday": 0, "sunday": 6, "saturday": 5}


def region_weekday():
    """The first day of the week in the region whose formats are in use
    (LC_TIME; Monday is 0), or None where none is set (the C locale)."""
    import ctypes
    import locale
    try:
        if (locale.setlocale(locale.LC_TIME) or "C").split(".")[0] in ("C", "POSIX"):
            return None
        libc = ctypes.CDLL(None)
        libc.nl_langinfo.restype = ctypes.c_void_p
        # glibc's own items, as GtkCalendar reads them: a date the count begins
        # at (the number itself, in 32 bits), and which day after it is the first
        base = {19971130: 6, 19971201: 0}.get((libc.nl_langinfo(0x20066) or 0) & 0xffffffff)
        day = ctypes.string_at(libc.nl_langinfo(0x20068), 1)[0]
    except (AttributeError, OSError, ValueError, TypeError, locale.Error):
        return None
    return (base + day - 1) % 7 if base is not None and 1 <= day <= 7 else None


def first_weekday(order=None, chosen=None):
    """The calendar's first column (0 is Monday): the day chosen in Settings
    (kite-shell week_start), else Sunday for mdy, else the region's."""
    if chosen is None:
        try:
            from . import shellconf
            chosen = shellconf.values().get("week_start")
        except Exception:
            chosen = None
    chosen = WEEK_STARTS.get(str(chosen or "").strip().lower())
    if chosen is not None:
        return chosen
    if date_order(order) == "mdy":
        return 6
    return region_weekday() or 0


def time_text(now, twenty_four=True):
    """"14:05", or "2:05 pm" on a 12-hour clock."""
    if twenty_four:
        return "%02d:%02d" % (now.hour, now.minute)
    hour = now.hour % 12 or 12
    return "%d:%02d %s" % (hour, now.minute, "am" if now.hour < 12 else "pm")


def date_text(now, order=None):
    """The short date under the time: 01/12/2026 (dmy), 12/01/2026 (mdy),
    2026-12-01 (ymd)."""
    order = date_order(order)
    if order == "mdy":
        return "%02d/%02d/%04d" % (now.month, now.day, now.year)
    if order == "ymd":
        return "%04d-%02d-%02d" % (now.year, now.month, now.day)
    return "%02d/%02d/%04d" % (now.day, now.month, now.year)


def clock_text(now, twenty_four=True, order=None):
    return time_text(now, twenty_four), date_text(now, order)


def day_text(now):
    return weekday_name(now.weekday())


def long_date_text(now, order=None):
    """The date in words as the region writes it: "1 December 2026",
    "December 1, 2026" (mdy), "1. Dezember 2026", "2026年12月1日" (kitedate.py)."""
    return kitedate.date(now, date_order(order))


def ms_to_midnight(now):
    """Milliseconds from NOW (a datetime) to just past the next midnight."""
    tomorrow = (now + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((tomorrow - now).total_seconds() * 1000) + 50


def month_grid(year, month, first_weekday=0):
    """The days a month page shows: six weeks of seven dates, starting on
    FIRST_WEEKDAY (0 Monday), the month's own and its neighbours' around it.
    [[(date, in this month), ... 7], ... 6]."""
    first = datetime.date(year, month, 1)
    start = first - datetime.timedelta(days=(first.weekday() - first_weekday) % 7)
    weeks = []
    for w in range(6):
        week = []
        for d in range(7):
            day = start + datetime.timedelta(days=w * 7 + d)
            week.append((day, day.month == month))
        weeks.append(week)
    return weeks


def step_month(year, month, delta):
    """(year, month) DELTA months on."""
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def month_title(year, month, order=None):
    return kitedate.month(year, month, date_order(order))


# ------------------------------------------------- paging the month

WHEEL_STEP = 1.0        # a mouse wheel notch, in GDK's smooth scroll units
PAGE_AT = 1.0           # a touchpad gesture pages once it went this far
GESTURE_GAP_MS = 250    # a pause this long ends a gesture (wheels send no stop)
SWIPE_PX = 40           # a finger swipe over the month pages from this far ...
SWIPE_RATIO = 1.5       # ... when it is this much more up-and-down than sideways


class MonthPager:
    """Scrolling turned into whole months (pure: no GTK). Each call gives
    the months to turn: -1 (back), 0 or 1 (on). Scrolling down turns on.

    A mouse wheel turns one month a notch. Anything else that scrolls
    smoothly (a touchpad's two fingers) adds up its small steps and turns ONE
    month per gesture: once it has gone PAGE_AT, the rest of that gesture
    does nothing, so a long or quick swipe never skips several months. A
    gesture ends with GDK's scroll stop (the fingers lift) or a pause of
    GESTURE_GAP_MS between events (event times, no timer)."""

    def __init__(self):
        self.total = 0.0
        self.paged = False
        self.last = None

    def _new_gesture(self, time_ms):
        if self.last is None or time_ms < self.last or time_ms - self.last > GESTURE_GAP_MS:
            self.total = 0.0
            self.paged = False
        self.last = time_ms

    def notch(self, down):
        """A wheel's discrete step (GDK_SCROLL_UP / DOWN)."""
        return 1 if down else -1

    def smooth(self, dy, time_ms, wheel=False, stop=False):
        self._new_gesture(time_ms)
        if stop:
            self.total, self.paged = 0.0, False
            return 0
        if wheel:
            self.total += dy
            if abs(self.total) >= WHEEL_STEP:
                step = 1 if self.total > 0 else -1
                self.total -= step * WHEEL_STEP
                return step
            return 0
        if self.paged:
            return 0
        self.total += dy
        if abs(self.total) >= PAGE_AT:
            self.paged = True
            return 1 if self.total > 0 else -1
        return 0


SLIDE_MS = 200          # a page's slide
SLIDE_MIN_MS = 60       # ... and the shortest snap that is left of one
SWIPE_START_PX = 14     # a finger drags the days once it went this far up or down (the touch slop)


def slide_ease(t):
    """Ease-out (cubic) for the month's slide, T in 0..1."""
    t = min(1.0, max(0.0, t))
    return 1.0 - (1.0 - t) ** 3


def slide_layout(dy, height):
    """Where the days are while they slide: the shown month at DY (px; up is
    negative), and the neighbour that comes into view: (shown_y, side,
    neighbour_y) with SIDE 1 for the next month (below), -1 for the previous
    (above), 0 for none (at rest)."""
    if not dy or height <= 0:
        return 0.0, 0, 0.0
    dy = max(-float(height), min(float(height), float(dy)))
    side = 1 if dy < 0 else -1
    return dy, side, dy + side * height


def slide_settle(dx, dy, height):
    """Where a finger's drag of the days goes on the lift: (months, target
    offset). Far enough up or down (swipe_months): a month on, the days
    sliding all the way out; else back to rest."""
    months = swipe_months(dx, dy)
    return months, -months * float(height)


def slide_duration(start, target, height):
    """How long the rest of a slide from START to TARGET takes (ms)."""
    if height <= 0:
        return 0
    part = abs(target - start) / float(height)
    return int(max(SLIDE_MIN_MS, min(1.0, part) * SLIDE_MS))


SHADE_CALENDAR = 380          # px: the calendar's column in the landscape shade
CAL_PADDING = 32              # px: the calendar card's padding, both sides
PORTRAIT_DAY_MAX = 72         # px: the largest day cell in the portrait shade
SHADE_NOTES = 560             # px: the notifications' column in the landscape shade
DROP_CALENDAR = 470           # px: the calendar card, gap and list head under a dropped list
NOTES_HEAD = 72               # px: the notifications card's head and padding
PORTRAIT_CALENDAR = 150       # px: the date and one week, over the list in the portrait shade


ROWS = 30                     # the list's rows made at first, and more each time its end comes near
SWIPE_DISMISS = 0.35          # a notification swiped this share of its width away goes
SWIPE_FLICK = 0.8             # ... or flicked this fast (px/ms)


def swipe_dismisses(dx, width, speed=0.0):
    """Does a notification let go DX px sideways (WIDTH px wide, the finger
    at SPEED px/ms in the swipe's direction) go away?"""
    if dx and speed * (1 if dx > 0 else -1) >= SWIPE_FLICK:
        return True
    return abs(dx) >= SWIPE_DISMISS * max(1, width)


def portrait_day_side(screen_width):
    """The side of a day cell in the portrait shade on a screen SCREEN_WIDTH
    px wide: a seventh of the calendar's column (popup.PORTRAIT_SHARE of the
    screen, less the card's padding and the grid's gaps), a little smaller so
    the cells breathe, never past PORTRAIT_DAY_MAX; -1 when it cannot tell."""
    from . import popup
    if screen_width <= 0:
        return -1
    inner = popup.portrait_width(screen_width) - 2 * popup.GAP - CAL_PADDING - 6 * 2
    return max(32, min(PORTRAIT_DAY_MAX, int(inner / 7.0 * 0.82)))


def week_row(days, day):
    """The row (0..) of a month grid's DAYS, flattened (date, inside) pairs
    seven to a row, that holds DAY; 0 when it is not on the page."""
    for i, (d, _inside) in enumerate(days):
        if d == day:
            return i // 7
    return 0


def swipe_months(dx, dy):
    """A finger's swipe of DX, DY px over the month: 1 (up: the next
    month), -1 (down) or 0 (too short, or sideways)."""
    if abs(dy) < SWIPE_PX or abs(dy) < SWIPE_RATIO * abs(dx):
        return 0
    return 1 if dy < 0 else -1


def ms_to_next_minute(now_seconds):
    """Milliseconds from NOW (seconds since the epoch, a float) to just past
    the next full minute: never 0, at most a minute and a bit."""
    left = 60.0 - (now_seconds % 60.0)
    return int(left * 1000) + 20


def is_24h(value):
    """GSettings' clock-format ("24h" or "12h"); anything else is 24 hours."""
    return value != "12h"


# ---------------------------------------------------------------- the clock

class Clock:
    """Keeps a button's two lines up to date."""

    def __init__(self, on_change):
        from gi.repository import Gio
        self.on_change = on_change
        self.source = 0
        self.settings = None
        self.bus = None
        self.subscriptions = []
        self.last = None
        source = Gio.SettingsSchemaSource.get_default()
        if source is not None and source.lookup("org.gnome.desktop.interface", True) is not None:
            self.settings = Gio.Settings.new("org.gnome.desktop.interface")
            self.settings.connect("changed::clock-format", lambda *_a: self.refresh())
        Gio.bus_get(Gio.BusType.SYSTEM, None, self.on_system_bus)
        from . import shellconf
        shellconf.watch(self.on_choices)
        self.refresh()

    def on_choices(self, keys):
        """Settings > Region changed the order of the date."""
        if "date_order" in keys:
            self.refresh()

    def twenty_four(self):
        return is_24h(self.settings.get_string("clock-format")) if self.settings else True

    def text(self):
        return clock_text(datetime.datetime.now(), self.twenty_four())

    def refresh(self):
        """Show the time now and wake again on the next minute."""
        from gi.repository import GLib
        if self.source:
            GLib.source_remove(self.source)
        self.source = GLib.timeout_add(ms_to_next_minute(time.time()), self.on_minute)
        text = self.text()
        if text != self.last:
            self.last = text
            self.on_change(*text)

    def on_minute(self):
        self.source = 0
        self.refresh()
        return False

    def on_system_bus(self, _source, result):
        from gi.repository import Gio, GLib
        try:
            self.bus = Gio.bus_get_finish(result)
        except GLib.Error:
            return
        # Back from sleep: the timer did not count the time asleep.
        self.subscriptions.append(self.bus.signal_subscribe(
            "org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForSleep",
            "/org/freedesktop/login1", None, Gio.DBusSignalFlags.NONE, self.on_sleep))
        # The time zone or the clock was set (Settings > Date and time).
        self.subscriptions.append(self.bus.signal_subscribe(
            "org.freedesktop.timedate1", "org.freedesktop.DBus.Properties", "PropertiesChanged",
            "/org/freedesktop/timedate1", None, Gio.DBusSignalFlags.NONE, self.on_time_set))

    def on_sleep(self, _bus, _sender, _path, _iface, _signal, params):
        if not params.unpack()[0]:
            self.refresh()

    def on_time_set(self, *_args):
        time.tzset()
        self.refresh()

    def stop(self):
        from gi.repository import GLib
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0
        for sub in self.subscriptions:
            self.bus.signal_unsubscribe(sub)
        self.subscriptions = []


# ---------------------------------------------------------------- notification text

def ago_text(then, now, twenty_four=True, order=None):
    """When a notification came, as the list shows it: "Now", "12 min ago",
    "14:05" (earlier today), "Yesterday", "28 Nov" ("Nov 28" for mdy)."""
    seconds = now - then
    if seconds < 60:
        return "Now"
    if seconds < 3600:
        return "%d min ago" % int(seconds // 60)
    a = datetime.datetime.fromtimestamp(then)
    b = datetime.datetime.fromtimestamp(now)
    if a.date() == b.date():
        return time_text(a, twenty_four)
    if (b.date() - a.date()).days == 1:
        return "Yesterday"
    return kitedate.date(a, date_order(order), short=True, year=False)


def app_label(note):
    """The sender's name for a history entry, or "Notification"."""
    return (note.get("app") or note.get("app_name") or "").strip() or "Notification"


def app_key(note):
    """Which app a history entry is from (the tablet status bar shows one
    icon per app, kiteshell/statusbar.py)."""
    return ((note.get("desktop_entry") or "").strip() or app_label(note)).lower()


# ---------------------------------------------------------------- the pop-up

_calendar = None


def notify_xalign(text):
    from .notify import text_xalign
    return text_xalign(text)


def note_clickable(note):
    """Whether a click on a note in the list can do anything: it has a
    default action its sender still hears, or the app that sent it is known."""
    from .notify import finished
    keys = [k for k, _t in (note.get("actions") or [])]
    return bool(note.get("desktop_entry")) or ("default" in keys and not finished(note))


def note_buttons(note):
    """The buttons a note in the list shows, [(key, label)], at most three
    (a Reply counts, which goes before them): none once its sender has finished with it (they would do nothing)."""
    from .notify import finished
    if finished(note):
        return []
    return [(k, t) for k, t in (note.get("actions") or []) if k != "default" and t][:2 if note.get("reply") else 3]


def _make_calendar(app):
    import os
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango
    from . import appicon, popup, replybox, tips

    def image(name, size=16):
        img = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.MENU)
        img.set_pixel_size(size)
        img.set_property("use-fallback", True)
        return img

    def on_button(widget):
        while widget is not None and not isinstance(widget, (Gtk.Button, Gtk.Entry)):
            widget = widget.get_parent()
        return widget is not None

    def note_icon(text, size=24):
        """A notification's icon: a name, a file or file:// address."""
        text = (text or "").strip()
        if text.startswith("file://"):
            text = Gio.File.new_for_uri(text).get_path() or ""
        if text and os.path.isabs(text):
            try:
                return appicon.pictures().file_image(text, size)
            except GLib.Error:
                text = ""
        return image(text or "preferences-system-notifications-symbolic", size)

    def note_picture(note, size=32):
        """A history entry's own picture (image-data kept as a pixbuf, or an
        image file), or None."""
        pixbuf = note.get("pixbuf")
        if pixbuf is not None:
            try:
                kitepic = appicon.pictures()
                px = size * kitepic.scale_of()
                if max(pixbuf.get_width(), pixbuf.get_height()) > px:
                    ratio = px / float(max(pixbuf.get_width(), pixbuf.get_height()))
                    pixbuf = pixbuf.scale_simple(max(1, int(pixbuf.get_width() * ratio)),
                                                 max(1, int(pixbuf.get_height() * ratio)),
                                                 GdkPixbuf.InterpType.BILINEAR)
                return Gtk.Image.new_from_surface(kitepic.surface(pixbuf, size))
            except Exception:
                return None
        path = (note.get("image") or "").strip()
        if path.startswith("file://"):
            path = Gio.File.new_for_uri(path).get_path() or ""
        if path and os.path.isabs(path) and os.path.isfile(path):
            try:
                return appicon.pictures().file_image(path, size)
            except GLib.Error:
                return None
        return None

    def notifications():
        """kiteshell.notify's server, or None (then the calendar is alone)."""
        try:
            from . import notify
        except Exception:
            return None
        server = getattr(notify, "server", None)
        return server() if callable(server) else None

    class Calendar(popup.Popup):
        """Notifications on top (newest first), the calendar under them: two
        cards in one pop-up, as on Windows 11: as tall as the screen
        allows, sliding in from the right."""
        name = "calendar"
        slide_from = "right"
        fill_height = True

        def __init__(self, app):
            super().__init__(app)
            self.server = None
            self.history_handler = 0
            self.dnd_handler = 0
            self.midnight = 0
            self.today = None
            self.picked = None
            self.page = None                    # (year, month) shown
            self.pager = MonthPager()
            self.month_slide, self.month_anim, self.month_tick = None, None, 0     # the month's slide (build_month)
            self.swiping, self.swiped = None, False
            self.rows = ROWS                    # how many of the list's rows are made
            self.made = {}                      # note id -> (what its row says, the row)
            self.unfolded = set()               # ids of the notes shown in full
            self.compact = False                # the portrait shade: only the week, until expanded

        def build(self):
            self.card.get_style_context().add_class("kite-stack")
            stack = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=popup.GAP)
            self.stack_box = stack

            # -- notifications --
            self.notes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.notes.get_style_context().add_class("kite-subcard")
            self.notes.get_style_context().add_class("kite-notes")
            self.notes.set_no_show_all(True)
            head = Gtk.Box(spacing=6)
            head.get_style_context().add_class("notes-head")
            title = Gtk.Label(label="Notifications", xalign=0)
            title.get_style_context().add_class("notes-title")
            head.pack_start(title, True, True, 0)
            self.dnd = Gtk.ToggleButton()
            self.dnd.get_style_context().add_class("round")
            self.dnd.get_style_context().add_class("dnd")
            self.dnd_icon = image("preferences-system-notifications-symbolic")
            self.dnd.add(self.dnd_icon)
            self.dnd.connect("toggled", self.on_dnd_toggled)
            head.pack_end(self.dnd, False, False, 0)
            self.clear = Gtk.Button(label="Clear all")
            self.clear.get_style_context().add_class("pill")
            self.clear.connect("clicked", self.on_clear)
            head.pack_end(self.clear, False, False, 0)
            self.read_all = Gtk.Button(label="Mark all as read")
            self.read_all.get_style_context().add_class("pill")
            self.read_all.connect("clicked", lambda _b: self.mark_read())
            head.pack_end(self.read_all, False, False, 0)
            self.notes.pack_start(head, False, False, 0)
            self.scroller = Gtk.ScrolledWindow()
            self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            # It takes all the height the calendar leaves (the card is as
            # tall as the screen allows); a long list scrolls in it.
            self.scroller.set_vexpand(True)
            self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            self.list.get_style_context().add_class("notes-list")
            self.scroller.add(self.list)
            self.scroller.get_vadjustment().connect("value-changed", self.on_list_scrolled)
            self.notes.pack_start(self.scroller, True, True, 0)
            self.empty = Gtk.Label(label="No new notifications")
            self.empty.get_style_context().add_class("notes-empty")
            self.empty.set_vexpand(True)
            self.empty.set_valign(Gtk.Align.CENTER)
            self.notes.pack_start(self.empty, True, True, 0)
            # The shade's clock (owner, 2026-12-13: "put time on top of
            # notification in notification shade, like iOS"): the time large
            # and the date over the notifications, on the shade's backdrop;
            # only in a shade showing the notifications.
            self.notes_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=popup.GAP)
            self.shade_clock = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.shade_clock.get_style_context().add_class("shade-clock")
            self.shade_time = Gtk.Label(xalign=0)
            self.shade_time.get_style_context().add_class("shade-time")
            self.shade_date = Gtk.Label(xalign=0)
            self.shade_date.get_style_context().add_class("shade-date")
            self.shade_clock.pack_start(self.shade_time, False, False, 0)
            self.shade_clock.pack_start(self.shade_date, False, False, 0)
            self.shade_clock.set_no_show_all(True)
            self.shade_time.show()
            self.shade_date.show()
            self.shade_tick = 0
            self.notes_col.pack_start(self.shade_clock, False, False, 0)
            self.notes_col.pack_start(self.notes, True, True, 0)
            stack.pack_start(self.notes_col, True, True, 0)

            # -- the calendar --
            self.cal_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.cal_card.get_style_context().add_class("kite-subcard")
            self.cal_card.get_style_context().add_class("kite-calendar-box")
            self.day = Gtk.Label(xalign=0)
            self.day.get_style_context().add_class("calendar-day")
            self.date = Gtk.Label(xalign=0)
            self.date.get_style_context().add_class("calendar-date")
            self.cal_card.pack_start(self.day, False, False, 0)
            self.cal_card.pack_start(self.date, False, False, 0)
            self.cal_card.pack_start(self.build_month(), False, False, 0)
            stack.pack_end(self.cal_card, False, False, 0)
            return stack

        # ---- the month ----
        def build_month(self):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            box.get_style_context().add_class("kite-month")
            self.month_box = box
            head = Gtk.Box(spacing=4)
            head.get_style_context().add_class("month-head")
            self.month_label = Gtk.Label(xalign=0)
            self.month_label.get_style_context().add_class("month-title")
            head.pack_start(self.month_label, True, True, 0)
            # The portrait shade shows one week; this shows the month (and back).
            self.expand = Gtk.Button()
            self.expand.get_style_context().add_class("month-step")
            self.expand_icon = image("pan-down-symbolic")
            self.expand.add(self.expand_icon)
            self.expand.set_tooltip_text("Show the month")
            self.expand.connect("clicked", lambda _b: self.set_compact(not self.compact))
            self.expand.set_no_show_all(True)
            self.expand_icon.show()
            head.pack_start(self.expand, False, False, 0)
            for icon, tip, delta in (("go-up-symbolic", "Previous month", -1),
                                     ("go-down-symbolic", "Next month", 1)):
                button = Gtk.Button()
                button.get_style_context().add_class("month-step")
                button.add(image(icon))
                button.set_tooltip_text(tip)
                button.connect("clicked", lambda _b, d=delta: self.turn(d))
                head.pack_start(button, False, False, 0)
            box.pack_start(head, False, False, 0)
            # the day names stay; the days slide (in a window of their own,
            # which clips them: see on_slide_draw)
            names = Gtk.Grid(column_homogeneous=True, column_spacing=2)
            names.get_style_context().add_class("month-grid")
            names.get_style_context().add_class("month-names")
            self.heads = []
            for col in range(7):
                lab = Gtk.Label()
                lab.get_style_context().add_class("month-dayname")
                names.attach(lab, col, 0, 1, 1)
                self.heads.append(lab)
            box.pack_start(names, False, False, 0)
            self.grid = Gtk.Grid(column_homogeneous=True, row_spacing=2, column_spacing=2)
            self.grid.get_style_context().add_class("month-grid")
            self.cells = []
            for row in range(6):
                for col in range(7):
                    cell = Gtk.Button()
                    cell.get_style_context().add_class("month-day")
                    cell.set_halign(Gtk.Align.CENTER)
                    cell.add(Gtk.Label())
                    cell.connect("clicked", self.on_day)
                    self.grid.attach(cell, col, row, 1, 1)
                    self.cells.append(cell)
            self.slider = Gtk.EventBox()
            self.slider.set_visible_window(True)
            self.slider.get_style_context().add_class("kite-month-events")
            self.slider.add(self.grid)
            self.slider.connect("draw", self.on_slide_draw)
            box.pack_start(self.slider, False, False, 0)
            # Scrolling and a finger's swipe page the month (MonthPager,
            # swipe_months); the day buttons and arrows keep their clicks.
            # The event box has a window of its own (visible_window): GTK 3
            # gives an input-only event box a window BELOW its children, so a
            # scroll over a day button skipped it and went to the popup (the
            # month did not turn on the Fujitsu, 2026-12-07). Its window is
            # the children's parent, so their scrolls reach it; the CSS keeps
            # it see-through.
            pages = Gtk.EventBox()
            pages.set_visible_window(True)
            pages.get_style_context().add_class("kite-month-events")
            pages.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
            pages.connect("scroll-event", self.on_scroll)
            pages.add(box)
            # A finger's swipe: the gesture watches in the capture phase (so
            # the day buttons under the finger keep their own taps) and never
            # claims the touch, so a day button always gets its lift too (a
            # swipe ends off the button: no click).
            self.swipe = Gtk.GestureDrag.new(pages)
            self.swipe.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            self.swipe.connect("drag-begin", self.on_swipe_begin)
            self.swipe.connect("drag-update", self.on_swipe_update)
            self.swipe.connect("drag-end", self.on_swipe)
            self.swipe.connect("cancel", self.on_swipe_cancel)
            self.month_slide = None          # [offset, side, neighbour picture]: the days are sliding
            self.month_anim = None     # (start µs, ms, from, to, months) of a slide running on
            self.month_tick = 0
            self.swiping = None        # a finger drags the days: True; recognised as no swipe: False
            return pages

        def on_scroll(self, _widget, event):
            """The wheel and the touchpad page one month at a time."""
            if event.direction == Gdk.ScrollDirection.SMOOTH:
                ok, _dx, dy = event.get_scroll_deltas()
                if not ok:
                    return True
                device = event.get_source_device()
                source = device.get_source() if device is not None else None
                wheel = source == Gdk.InputSource.MOUSE and dy != 0 and float(dy).is_integer()
                try:
                    stop = bool(event.is_scroll_stop_event())     # the fingers lifted
                except (AttributeError, TypeError):
                    stop = False
                step = self.pager.smooth(dy, event.time, wheel=wheel, stop=stop)
            elif event.direction in (Gdk.ScrollDirection.UP, Gdk.ScrollDirection.DOWN):
                step = self.pager.notch(event.direction == Gdk.ScrollDirection.DOWN)
            else:
                step = 0
            if step:
                self.turn(step)
            return True

        # ---- a finger's swipe (it drags the days, then snaps) ----
        @staticmethod
        def _finger(gesture):
            """The gesture follows a finger on the touch screen (its master
            device reads as a mouse: the event's source device tells)."""
            try:
                event = gesture.get_last_event(gesture.get_last_updated_sequence())
                device = event.get_source_device() if event is not None else None
                return device is not None and device.get_source() == Gdk.InputSource.TOUCHSCREEN
            except (AttributeError, TypeError):
                return False

        def on_swipe_begin(self, gesture, _x, _y):
            self.swiping = None if self._finger(gesture) else False
            self.swiped = False

        def on_swipe_update(self, gesture, dx, dy):
            if self.swiping is False:
                return
            if self.swiping is None:
                if abs(dy) < SWIPE_START_PX or abs(dy) < SWIPE_RATIO * abs(dx):
                    if abs(dx) >= SWIPE_START_PX:
                        self.swiping = False          # sideways: not a page
                    return
                self.swiping = True
                self.swiped = True                    # no day click from this touch
                self.finish_slide()
            if not self.reduced():
                self.follow(dy)

        def on_swipe(self, gesture, dx, dy):
            """The finger lifted: on to the next month (up) or the previous
            (down) when it went far enough, else back."""
            swiping, self.swiping = self.swiping, None
            if not swiping:
                return
            months, target = slide_settle(dx, dy, self.slide_height())
            if self.reduced() or self.month_slide is None:
                self.drop_slide()
                if months:
                    self.turn(months, animate=False)
                return
            self.settle(target, months)

        def on_swipe_cancel(self, _gesture, _sequence):
            """The touch was taken back (an edge swipe, the compositor's held
            lift): the days go back, no month turns."""
            if self.swiping:
                self.swiping = None
                if self.month_slide is not None:
                    self.settle(0.0, 0)

        # ---- the slide ----
        def reduced(self):
            try:
                from . import motion
                if motion.reduced():
                    return True
            except Exception:
                pass
            settings = Gtk.Settings.get_default()
            return settings is not None and not settings.get_property("gtk-enable-animations")

        def slide_height(self):
            return max(1, self.grid.get_allocated_height() + self.grid.get_row_spacing())

        def picture(self, page):
            """The days of PAGE drawn once (the neighbour that comes into
            view), or None. The live days are put back at once."""
            try:
                import cairo
                alloc = self.grid.get_allocation()
                window = self.slider.get_window()
                if window is None or alloc.width <= 0 or alloc.height <= 0:
                    return None
                scale = self.slider.get_scale_factor()
                surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, alloc.width * scale, alloc.height * scale)
                surface.set_device_scale(scale, scale)
                # the days' looks (today's mark, the other month's days) are
                # taken at once, without their CSS transitions ("month-picture")
                self.month_box.get_style_context().add_class("month-picture")
                self.fill_days(*page)
                self.restyle_days()
                self.grid.size_allocate(alloc)        # the new numbers laid out now (GTK draws nothing before)
                self.grid.draw(cairo.Context(surface))
                return surface
            except Exception as e:
                print("kiteshell.clock: the month's picture: %s" % e)
                return None
            finally:
                self.fill_days(*self.page)
                try:
                    self.restyle_days()
                    self.grid.size_allocate(self.grid.get_allocation())
                except (AttributeError, TypeError):
                    pass
                self.month_box.get_style_context().remove_class("month-picture")

        def restyle_days(self):
            for cell in self.cells:
                cell.reset_style()
                cell.get_child().set_attributes(None)     # its text laid out again in the new weight

        def follow(self, dy, keep_title=False):
            """The days at DY px (up is negative), the neighbour month in view
            behind them."""
            height = self.slide_height()
            dy, side, _ny = slide_layout(dy, height)
            if side == 0:
                if self.month_slide is not None:
                    self.month_slide[0] = 0.0
                    self.slider.queue_draw()
                return
            if self.month_slide is None or self.month_slide[1] != side:
                self.month_slide = [dy, side, self.picture(step_month(self.page[0], self.page[1], side))]
            self.month_slide[0] = dy
            self.slider.queue_draw()

        def settle(self, target, months):
            """Slide on from where the days are to TARGET (px), then turn
            MONTHS (0: back to rest)."""
            start = self.month_slide[0] if self.month_slide is not None else 0.0
            ms = slide_duration(start, target, self.slide_height())
            self.month_anim = (None, ms, start, target, months)
            if not self.month_tick:
                self.month_tick = self.slider.add_tick_callback(self.on_slide_tick)

        def on_slide_tick(self, _widget, clock):
            if self.month_anim is None:
                self.month_tick = 0
                return False
            start, ms, begin, target, months = self.month_anim
            now = clock.get_frame_time()
            if start is None:
                start = now
                self.month_anim = (start, ms, begin, target, months)
            t = slide_ease((now - start) / 1000.0 / max(1, ms))
            if t >= 1.0:
                self.month_tick = 0
                self.finish_slide()
                return False
            if self.month_slide is not None:
                self.month_slide[0] = begin + (target - begin) * t
            self.slider.queue_draw()
            return True

        def finish_slide(self):
            """A slide still running ends at once where it was going."""
            anim, self.month_anim = self.month_anim, None
            if self.month_tick:
                self.slider.remove_tick_callback(self.month_tick)
                self.month_tick = 0
            if anim is not None and anim[4]:
                self.page = step_month(self.page[0], self.page[1], anim[4])
                self.show_month()
            self.drop_slide()

        def drop_slide(self):
            if self.month_slide is not None:
                self.month_slide = None
                self.slider.queue_draw()

        def on_slide_draw(self, widget, cr):
            """While the days slide: the live days moved by the offset, the
            neighbour's picture beside them (the slider's window clips both)."""
            if self.month_slide is None:
                return False
            dy, side, picture = self.month_slide
            cr.save()
            cr.translate(0, dy)
            widget.propagate_draw(self.grid, cr)
            cr.restore()
            if picture is not None and side:
                alloc = self.grid.get_allocation()
                cr.set_source_surface(picture, alloc.x, alloc.y + dy + side * self.slide_height())
                cr.paint()
            return True

        def show_month(self):
            year, month = self.page
            first = first_weekday()
            for col, lab in enumerate(self.heads):
                lab.set_text(weekday_short((first + col) % 7))
            self.month_label.set_text(month_title(year, month))
            self.fill_days(year, month)

        def fill_days(self, year, month):
            first = first_weekday()
            days = [d for week in month_grid(year, month, first) for d in week]
            for cell, (day, inside) in zip(self.cells, days):
                cell.kite_date = day
                cell.get_child().set_text(str(day.day))
                ctx = cell.get_style_context()
                for name, on in (("today", day == self.today), ("picked", day == self.picked and day != self.today),
                                 ("other-month", not inside)):
                    if on:
                        ctx.add_class(name)
                    else:
                        ctx.remove_class(name)
                cell.set_tooltip_text(None)
            row = week_row(days, self.picked or self.today) if self.compact else None
            for i, cell in enumerate(self.cells):
                cell.set_visible(row is None or i // 7 == row)

        # ---- the shade (the tablet layout, popup.py) ----
        def arrange(self, shade, portrait):
            """Desktop: notifications over the calendar (Windows 11). The
            shade, landscape: the notifications on the left, the calendar on
            the right (owner, 2026-12-13, after trying it the other way round);
            portrait: the date and this week on top (the month on request),
            the notifications under them."""
            stack = self.stack_box
            self.shade_clock.hide()
            self.notes_col.show()
            if not shade:
                self.size_days(False)
                stack.set_orientation(Gtk.Orientation.VERTICAL)
                stack.child_set_property(self.notes_col, "pack-type", Gtk.PackType.START)
                stack.child_set_property(self.cal_card, "pack-type", Gtk.PackType.END)
                self.cal_card.set_size_request(-1, -1)
                self.cal_card.set_valign(Gtk.Align.FILL)
                self.notes_col.set_valign(Gtk.Align.FILL)
                self.notes_col.set_halign(Gtk.Align.FILL)
                self.notes_col.set_size_request(-1, -1)
                self.expand.hide()
                self.compact = False
                part = getattr(self, "drop_part", None) if getattr(self, "from_top", False) else None
                self.cal_card.set_no_show_all(part == "notes")
                self.notes_alone = part
                if part == "notes":
                    self.cal_card.hide()
                elif self.cal_card.get_no_show_all() is False:
                    self.cal_card.show()
                if getattr(self, "from_top", False):
                    # dropped from the status bar: only as tall as what it
                    # holds, the list scrolling past the room
                    self.scroller.set_vexpand(False)
                    self.empty.set_vexpand(False)
                    self.scroller.set_propagate_natural_height(True)
                    self.scroller.set_max_content_height(max(120, (getattr(self, "room", 0) or 600)
                                                             - (NOTES_HEAD if part == "notes" else DROP_CALENDAR)))
                    return
                self.scroller.set_propagate_natural_height(False)
                self.scroller.set_max_content_height(-1)
                self.scroller.set_vexpand(True)
                self.empty.set_vexpand(True)
                return
            # the left of the status bar pulls down the notifications alone,
            # its middle the calendar alone (owner, landscape and portrait)
            part = getattr(self, "shade_part", None)
            self.notes_alone = part
            if part != "calendar":
                self.shade_clock.show()
            self.size_days(portrait and part != "notes")
            self.cal_card.set_no_show_all(part == "notes")
            if part == "notes":
                self.cal_card.hide()
            else:
                self.cal_card.show()
            # The notifications card is only as tall as what it holds (and
            # scrolls past the room), as Android's shade.
            self.notes_col.set_valign(Gtk.Align.START)
            self.scroller.set_vexpand(False)
            self.empty.set_vexpand(False)
            self.scroller.set_propagate_natural_height(True)
            room = getattr(self, "shade_room", 0) or 600
            list_room = room - NOTES_HEAD
            if portrait and part is None:
                list_room -= PORTRAIT_CALENDAR
            self.scroller.set_max_content_height(max(120, list_room))
            stack.child_set_property(self.notes_col, "pack-type", Gtk.PackType.START)
            stack.child_set_property(self.cal_card, "pack-type", Gtk.PackType.START)
            first, second = (self.cal_card, self.notes_col) if portrait else (self.notes_col, self.cal_card)
            stack.reorder_child(first, 0)
            stack.reorder_child(second, 1)
            if portrait:
                # one centred column (shade_geometry); both parts: the date and
                # this week over the list, the month on request
                stack.set_orientation(Gtk.Orientation.VERTICAL)
                self.notes_col.set_halign(Gtk.Align.FILL)
                self.notes_col.set_size_request(-1, -1)
                self.cal_card.set_size_request(-1, -1)
                self.cal_card.set_valign(Gtk.Align.START)
                if part is None:
                    self.expand.show()
                    self.set_compact(True, refill=False)
                else:
                    self.expand.hide()
                    self.compact = False
            else:
                # Two columns: the notifications a readable column at the
                # left, the calendar at the right, the frosted wallpaper
                # between them (a list across the whole screen reads badly).
                stack.set_orientation(Gtk.Orientation.HORIZONTAL)
                self.notes_col.set_halign(Gtk.Align.START)
                self.notes_col.set_size_request(SHADE_NOTES, -1)
                self.cal_card.set_size_request(SHADE_CALENDAR, -1)
                self.cal_card.set_valign(Gtk.Align.START)
                self.expand.hide()
                self.compact = False
            stack.child_set_property(self.cal_card, "expand", False)
            stack.child_set_property(self.cal_card, "fill", True)
            stack.child_set_property(self.notes_col, "expand", True)
            stack.child_set_property(self.notes_col, "fill", True)

        def size_days(self, grow):
            """In the portrait shade the calendar is as wide as the column:
            its day cells grow with it and stay square (owner: "make the
            calendar higher in potrait, maintain aspect ratio"); else they
            keep the style sheet's size."""
            side = -1
            if grow:
                try:
                    from . import screens
                    monitor = screens.main_monitor()
                    width = monitor.get_geometry().width if monitor is not None else 0
                except Exception:
                    width = 0
                side = portrait_day_side(width)
            for cell in self.cells:
                cell.set_size_request(side, side)

        def set_compact(self, on, refill=True):
            self.compact = bool(on)
            self.expand_icon.set_from_icon_name("pan-down-symbolic" if self.compact else "pan-up-symbolic",
                                                Gtk.IconSize.MENU)
            self.expand.set_tooltip_text("Show the month" if self.compact else "Show this week")
            if refill and self.page is not None:
                self.finish_slide()
                self.show_month()

        def shade_geometry(self, width, height):
            """Landscape: across the whole screen (both parts), or one part
            alone: the notifications at the left, the calendar under the
            clock. Portrait: one column in the middle, 90 % of the width
            (owner: not the whole width, then "more wider")."""
            gap = popup.GAP
            h = max(1, height - 2 * gap)
            room = max(1, width - 2 * gap)
            part = getattr(self, "notes_alone", None)
            portrait = height > width
            if portrait:
                # one column in the middle, PORTRAIT_SHARE of the width (owner:
                # "make the content more wider"), whatever the part
                w = min(max(SHADE_NOTES if part != "calendar" else SHADE_CALENDAR,
                            popup.portrait_width(width)), room)
                return max(gap, (width - w) // 2), w, h
            if part == "calendar":
                w = min(SHADE_CALENDAR, room)
                return max(gap, (width - w) // 2), w, h
            if part == "notes":
                return gap, min(SHADE_NOTES, room), h
            return gap, room, h

        def shade_solid(self):
            return [self.notes, self.cal_card]

        def shade_own_swipes(self):
            """A swipe up over the month pages it; it does not lift the shade."""
            return [getattr(self, "month_box", None)]

        def turn(self, delta, animate=True):
            """DELTA months on (the arrows, the wheel, a touchpad, a swipe):
            the old month slides out and the new one in (up for the next),
            unless motion is reduced. The title changes at once."""
            self.finish_slide()
            if not delta:
                return
            if self.compact:
                self.set_compact(False, refill=False)     # paging shows the month
                animate = False
            if not animate or self.reduced() or not self.slider.get_mapped():
                self.page = step_month(self.page[0], self.page[1], delta)
                self.show_month()
                return
            side = 1 if delta > 0 else -1
            self.month_slide = [0.0, side, self.picture(step_month(self.page[0], self.page[1], delta))]
            self.month_label.set_text(month_title(*step_month(self.page[0], self.page[1], delta)))
            self.settle(-side * float(self.slide_height()), delta)

        def on_day(self, cell):
            day = getattr(cell, "kite_date", None)
            if day is None or getattr(self, "swiped", False) or self.month_slide is not None:
                return                                # the finger swiped the month: no day click
            self.finish_slide()
            self.picked = day
            if (day.year, day.month) != tuple(self.page):
                self.page = (day.year, day.month)
            self.show_month()

        def set_today(self):
            now = datetime.datetime.now()
            self.today = now.date()
            self.day.set_text(day_text(now))
            self.date.set_text(long_date_text(now))

        def on_midnight(self):
            """Today's mark moves on at midnight (one timer while open)."""
            self.midnight = 0
            before = self.today
            self.set_today()
            if self.page == (before.year, before.month) and self.page != (self.today.year, self.today.month) \
                    and self.picked in (None, before):
                self.page = (self.today.year, self.today.month)
            self.show_month()
            self.midnight = GLib.timeout_add(ms_to_midnight(datetime.datetime.now()), self.on_midnight)
            return False

        def on_choices(self, keys):
            """Settings > Region changed the date order while the calendar
            is open: the long date, the month's title and the first day of
            the week follow at once."""
            if ("date_order" in keys or "week_start" in keys) and self.page is not None:
                self.set_today()
                self.show_month()

        # ---- opening and closing ----
        def shown(self):
            popup.shade_toasts(True)               # the list is on show: cards would say it twice, over it
            try:
                from . import shellconf
                shellconf.watch(self.on_choices)
            except Exception as e:
                print("kiteshell.clock: %s" % e)
            self.set_today()
            self.picked = None
            self.month_anim = None
            self.drop_slide()
            self.page = (self.today.year, self.today.month)
            self.show_month()
            if self.midnight:
                GLib.source_remove(self.midnight)
            self.midnight = GLib.timeout_add(ms_to_midnight(datetime.datetime.now()), self.on_midnight)
            self.show_shade_clock()
            if getattr(self, "notes_alone", None) == "calendar":
                self.notes_col.hide()                   # the calendar alone
            self.server = notifications()
            if self.server is None or getattr(self, "notes_alone", None) == "calendar":
                self.notes.hide()                       # no server, or the clock's card: the calendar alone
                return
            self.notes.show()
            for child in self.notes.get_children():
                child.show_all()
            try:
                self.history_handler = self.server.connect("history-changed", lambda *_a: self.fill())
            except TypeError:
                self.history_handler = 0
            if self.app.lookup_action("do-not-disturb") is not None:
                self.dnd_handler = self.app.connect("action-state-changed::do-not-disturb",
                                                    lambda *_a: self.show_dnd())
            self.show_dnd()
            self.fill()

        def default_anchor(self):
            """A finger's swipe opens it as the clock does (its pill marked)."""
            panel = getattr(self.app, "parts", {}).get("panel")
            return getattr(panel, "clock_button", None)

        def show_shade_clock(self):
            """The shade's large time and date, and a wake on the next minute
            while it shows (only while a shade with the clock is open)."""
            if self.shade_tick:
                GLib.source_remove(self.shade_tick)
                self.shade_tick = 0
            if not self.shade_clock.get_visible():
                return False
            now = datetime.datetime.now()
            settings = getattr(getattr(self.app, "parts", {}).get("panel"), "clock", None)
            twenty_four = settings.twenty_four() if settings is not None else True
            self.shade_time.set_text(time_text(now, twenty_four))
            self.shade_date.set_text("%s, %s" % (day_text(now), long_date_text(now)))
            self.shade_tick = GLib.timeout_add(ms_to_next_minute(time.time()), self.show_shade_clock)
            return False

        def hidden(self):
            popup.shade_toasts(False)
            if self.shade_tick:
                GLib.source_remove(self.shade_tick)
                self.shade_tick = 0
            try:
                from . import shellconf
                shellconf.unwatch(self.on_choices)
            except Exception:
                pass
            self.swiping = None
            self.rows = ROWS
            self.finish_slide()                    # no frame callback outlives the open calendar
            if self.midnight:
                GLib.source_remove(self.midnight)
                self.midnight = 0
            if self.server is not None and self.history_handler:
                self.server.disconnect(self.history_handler)
            self.history_handler = 0
            if self.dnd_handler:
                self.app.disconnect(self.dnd_handler)
                self.dnd_handler = 0
            self.server = None

        # ---- the list ----
        def fill(self):
            """The list as the history is now. A row that says the same as
            before is the same row: the button under the pointer stays."""
            from .notify import is_unread
            notes = self.history()
            self.unfolded &= {n.get("id") for n in notes}
            self.show_rows(notes[:self.rows])
            self.scroller.set_visible(bool(notes))
            self.empty.set_visible(not notes)
            self.clear.set_visible(bool(notes))
            self.read_all.set_visible(any(is_unread(n) for n in notes))

        def history(self):
            try:
                return list(self.server.history()) if self.server is not None else []
            except Exception as e:
                print("kiteshell.clock: notifications: %s" % e)
                return []

        def show_rows(self, notes):
            """A row each for NOTES (newest first)."""
            settings = getattr(getattr(self.app, "parts", {}).get("panel"), "clock", None)
            twenty_four = settings.twenty_four() if settings is not None else True
            now = time.time()
            old, made = self.made, {}
            for position, note in enumerate(notes):
                key = note.get("id")
                said = {k: v for k, v in note.items() if k != "pixbuf"}, ago_text(note.get("time") or now, now, twenty_four)
                # (the one an answer is typed in stays as it is, too)
                row = old.pop(key)[1] if key in old and (old[key][0] == said or self.typed_in(old[key][1])) else None
                if row is None:
                    row = self.row(note, now, twenty_four)
                    self.list.pack_start(row, False, False, 0)
                    row.show_all()
                self.list.reorder_child(row, position)
                made[key] = said, row
            for _said, row in old.values():
                row.destroy()
            self.made = made

        def on_list_scrolled(self, adjustment):
            """Near the end of the rows made so far: the next ROWS of them (a
            long history opens as fast as a short one)."""
            page = adjustment.get_page_size()
            if adjustment.get_value() + 2 * page < adjustment.get_upper():
                return
            if len(self.history()) > self.rows:
                self.rows += ROWS
                self.fill()

        def app_icon(self, note):
            """The sending app's own icon (16 px), from its desktop entry,
            its icon or its name (kiteshell.notify.app_gicon)."""
            gicon = None
            try:
                from .notify import app_gicon
                gicon = app_gicon(note.get("app_name") or note.get("app") or "", note.get("desktop_entry") or "",
                                  note.get("app_icon") or "")
            except Exception as e:
                print("kiteshell.clock: app icon: %s" % e)
            icon = Gtk.Image.new_from_gicon(gicon, Gtk.IconSize.MENU) if gicon is not None else \
                image("preferences-system-notifications-symbolic")
            icon.set_pixel_size(16)
            return icon

        def row(self, note, now, twenty_four):
            box = Gtk.Box(spacing=10)
            box.get_style_context().add_class("note")
            from .notify import is_unread
            unread = is_unread(note)
            if not unread:
                box.get_style_context().add_class("read")
            # The app's icon is in the row's head line; the left shows only
            # a picture of its own (a photo, a contact's face).
            picture = note_picture(note)
            if picture is not None:
                picture.set_valign(Gtk.Align.START)
                box.pack_start(picture, False, False, 0)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            # Which app it is from: its own icon and name, and when.
            top = Gtk.Box(spacing=6)
            top.get_style_context().add_class("note-head")
            top.pack_start(self.app_icon(note), False, False, 0)
            who = Gtk.Label(label=app_label(note), xalign=0, ellipsize=Pango.EllipsizeMode.END,
                            max_width_chars=1)
            who.get_style_context().add_class("note-app")
            tips.when_cut(who, who)
            top.pack_start(who, True, True, 0)
            when = Gtk.Label(label=ago_text(note.get("time") or now, now, twenty_four), xalign=1)
            when.get_style_context().add_class("note-time")
            top.pack_end(when, False, False, 0)
            text.pack_start(top, False, False, 0)
            summary = note.get("summary") or ""
            summary_label = None
            if summary:
                label = Gtk.Label(label=summary, xalign=notify_xalign(summary),
                                  ellipsize=Pango.EllipsizeMode.END)
                label.set_max_width_chars(26)
                label.get_style_context().add_class("note-summary")
                text.pack_start(label, False, False, 0)
                summary_label = label
            body = " ".join((note.get("body") or "").split())
            body_label = None
            if body:
                label = Gtk.Label(label=body, xalign=notify_xalign(body), wrap=True, lines=3,
                                  ellipsize=Pango.EllipsizeMode.END)
                tips.long_words(label)
                label.set_max_width_chars(34)
                label.get_style_context().add_class("note-body")
                text.pack_start(label, False, False, 0)
                body_label = label
            # The note's own buttons, as on its pop-up (A2-7).
            actions = note_buttons(note)
            if actions or note.get("reply"):
                row = Gtk.Box(spacing=6, margin_top=6)
                if note.get("reply"):
                    button = Gtk.Button(label="Reply")
                    button.get_style_context().add_class("pill")
                    button.connect("clicked", lambda _b, w=text, r=row: self.start_reply(note, w, r))
                    row.pack_start(button, False, False, 0)
                for key, title in actions:
                    button = Gtk.Button()
                    words = Gtk.Label(label=title, ellipsize=Pango.EllipsizeMode.END, max_width_chars=14)
                    button.add(words)
                    tips.when_cut(button, words)
                    button.get_style_context().add_class("pill")
                    button.connect("clicked", lambda _b, i=note.get("id"), k=key: self.act(i, k))
                    row.pack_start(button, False, False, 0)
                text.pack_start(row, False, False, 0)
            if summary_label is not None:
                tips.when_cut(summary_label, summary_label)
            box.pack_start(text, True, True, 0)
            if note.get("reply") and self.server.drafts.get(note.get("id")):
                self.start_reply(note, text, row, focus=False)      # begun already
            close = Gtk.Button()
            close.get_style_context().add_class("note-close")
            close.get_style_context().add_class("note-delete")
            close.add(image("window-close-symbolic", 16))
            close.set_tooltip_text("Delete")
            close.set_valign(Gtk.Align.START)
            close.connect("clicked", lambda _b, i=note.get("id"): self.dismiss(i))
            side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            side.pack_start(close, False, False, 0)
            if unread:
                tick = Gtk.Button()
                tick.get_style_context().add_class("note-close")
                tick.get_style_context().add_class("note-tick")
                tick.add(image("object-select-symbolic", 16))
                tick.set_tooltip_text("Mark as read")
                tick.set_valign(Gtk.Align.START)
                tick.connect("clicked", lambda _b, i=note.get("id"): self.mark_read([i]))
                top.pack_end(tick, False, False, 0)
                top.reorder_child(tick, 0)
            if body_label is not None and len(body) > 90:
                # A long text: a chevron shows all of it (A2-7).
                more = Gtk.Button()
                more.get_style_context().add_class("note-close")
                arrow = image("pan-down-symbolic", 12)
                more.add(arrow)
                more.set_tooltip_text("Show all")
                more.connect("clicked", self.on_expand, body_label, arrow, note.get("id"))
                if note.get("id") in self.unfolded:
                    self.unfold(more, body_label, arrow, True)
                side.pack_start(more, False, False, 0)
            box.pack_end(side, False, False, 0)
            # A click on the note does what a click on its pop-up does: its
            # default action, or its app (A2-7). It stays in the list. One
            # with nothing to open is marked as read.
            opens = note_clickable(note)
            if opens or unread:
                events = Gtk.EventBox()
                events.add(box)
                events.get_style_context().add_class("note-click")
                events.connect("button-release-event",
                               lambda _w, e, i=note.get("id"): e.button == 1 and
                               not on_button(Gtk.get_event_widget(e)) and
                               not getattr(events, "kite_swiped", False) and
                               (self.act(i, "default") if opens else self.mark_read([i])))
                return self.swipeable(events, note.get("id"))
            return self.swipeable(box, note.get("id"))

        def typed_in(self, row):
            window = row.get_toplevel()
            focus = window.get_focus() if isinstance(window, Gtk.Window) else None
            return isinstance(focus, Gtk.Entry) and focus.is_ancestor(row)

        def start_reply(self, note, text, row, focus=True):
            """The field in the place of the note's buttons (kiteshell.replybox).
            What is typed is kept with the note until it is sent or given up."""
            note_id, drafts = note.get("id"), self.server.drafts

            def send(said):
                field.get_toplevel().set_focus(None)        # the row may change now
                self.server.reply(note_id, said)
                if self.shade:
                    self.close()

            def cancel():
                drafts.pop(note_id, None)
                field.destroy()
                row.show()
            field = replybox.make(note.get("reply"), note.get("summary"), drafts.get(note_id), send, cancel)
            field.set_margin_top(6)
            field.entry.connect("changed", lambda e: drafts.__setitem__(note_id, e.get_text()))
            row.set_no_show_all(True)
            row.hide()
            text.pack_start(field, False, False, 0)
            field.show_all()
            if focus:
                field.entry.grab_focus_without_selecting()

        def on_key(self, window, event):
            focus = window.get_focus()
            if isinstance(focus, Gtk.Entry):
                return False                    # Escape gives up the answer first (replybox)
            return super().on_key(window, event)

        def swipeable(self, widget, note_id):
            """A finger (or the mouse) swipes a notification sideways to
            dismiss it, as on Android: it follows and fades; let go past
            SWIPE_DISMISS of its width (or flicked) it goes, else it comes back."""
            holder = Gtk.EventBox()
            holder.set_visible_window(False)
            holder.add(widget)
            drag = Gtk.GestureDrag.new(holder)
            drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            state = {"on": False, "t": 0, "dx": 0.0, "speed": 0.0}

            def begin(_g, _x, _y):
                state.update(on=False, t=GLib.get_monotonic_time() // 1000, dx=0.0, speed=0.0)
                widget.kite_swiped = False

            def update(g, dx, dy):
                if not state["on"]:
                    if abs(dx) < 16 or abs(dx) < abs(dy) * 1.5:
                        return
                    state["on"] = True
                    widget.kite_swiped = True
                    g.set_state(Gtk.EventSequenceState.CLAIMED)
                    widget.set_size_request(widget.get_allocated_width(), -1)
                now = GLib.get_monotonic_time() // 1000
                if now > state["t"]:
                    state["speed"] = (dx - state["dx"]) / float(now - state["t"])
                state["t"], state["dx"] = now, dx
                width = max(1, widget.get_allocated_width())
                widget.set_margin_start(int(max(0, dx)))
                widget.set_margin_end(int(max(0, -dx)))
                widget.set_opacity(max(0.15, 1.0 - abs(dx) / float(width)))

            def end(_g, dx, _dy):
                if not state["on"]:
                    return
                state["on"] = False
                width = max(1, widget.get_allocated_width() or 1)
                if swipe_dismisses(dx, width, state["speed"]):
                    self.dismiss(note_id)
                    return
                widget.set_margin_start(0)
                widget.set_margin_end(0)
                widget.set_opacity(1.0)
                widget.set_size_request(-1, -1)

            drag.connect("drag-begin", begin)
            drag.connect("drag-update", update)
            drag.connect("drag-end", end)
            holder.kite_drag = drag                 # kept with the row
            return holder

        def on_expand(self, button, label, arrow, note_id):
            open_ = note_id not in self.unfolded
            (self.unfolded.add if open_ else self.unfolded.discard)(note_id)
            self.unfold(button, label, arrow, open_)

        def unfold(self, button, label, arrow, open_):
            label.set_lines(-1 if open_ else 3)
            label.set_ellipsize(Pango.EllipsizeMode.NONE if open_ else Pango.EllipsizeMode.END)
            arrow.set_from_icon_name("pan-up-symbolic" if open_ else "pan-down-symbolic", Gtk.IconSize.MENU)
            arrow.set_pixel_size(12)
            button.set_tooltip_text("Show less" if open_ else "Show all")

        def act(self, note_id, key):
            """A note's action (or "default") from the list: its sender
            hears it, or its app starts. The pop-up stays open (owner,
            2026-12-15: a click on the list must not hide it); a shade
            closes, as on Android."""
            server = self.server
            if server is None or note_id is None:
                return False
            try:
                server.invoke(note_id, key)
            except Exception as e:
                print("kiteshell.clock: notification: %s" % e)
            if self.shade:
                self.close()
            return True

        def mark_read(self, ids=None):
            """These notifications (None: all) are read; they stay."""
            if self.server is not None:
                self.server.mark_read([n.get("id") for n in self.history()] if ids is None else ids)
            return True

        def dismiss(self, note_id):
            server = self.server
            if server is None:
                return
            for name in ("dismiss", "forget"):
                method = getattr(server, name, None)
                if callable(method):
                    method(note_id)
                    break

        def on_clear(self, _button):
            if self.server is not None and callable(getattr(self.server, "clear_history", None)):
                self.server.clear_history()

        # ---- do not disturb ----
        def dnd_on(self):
            if self.app.lookup_action("do-not-disturb") is None:
                return None
            state = self.app.get_action_state("do-not-disturb")
            return bool(state.unpack()) if state is not None and state.is_of_type(GLib.VariantType.new("b")) else False

        def show_dnd(self):
            on = self.dnd_on()
            self.dnd.set_visible(on is not None)
            if on is None:
                return
            self.dnd_busy = True
            self.dnd.set_active(on)
            self.dnd_busy = False
            self.dnd_icon.set_from_icon_name("notifications-disabled-symbolic" if on else
                                             "preferences-system-notifications-symbolic", Gtk.IconSize.MENU)
            self.dnd.set_tooltip_text("Do not disturb")

        def on_dnd_toggled(self, button):
            if getattr(self, "dnd_busy", False) or self.app.lookup_action("do-not-disturb") is None:
                return
            if button.get_active() != self.dnd_on():
                if self.app.get_action_parameter_type("do-not-disturb") is None:
                    self.app.activate_action("do-not-disturb", None)
                else:
                    self.app.change_action_state("do-not-disturb", GLib.Variant("b", button.get_active()))
            self.show_dnd()

    return Calendar(app)


def calendar(app):
    global _calendar
    if _calendar is None:
        _calendar = _make_calendar(app)
    return _calendar


def toggle(app, anchor=None):
    """Open or close the calendar (by the clock when the panel is there)."""
    if anchor is None:
        panel = getattr(app, "parts", {}).get("panel")
        anchor = getattr(panel, "clock_button", None)
    calendar(app).toggle(anchor)


def start(app):
    """Run alone (python3 -m kiteshell.clock): just the calendar."""
    toggle(app)
    return calendar(app)


if __name__ == "__main__":
    import sys
    from kiteshell import app as _app
    sys.exit(_app.run_alone("clock"))
