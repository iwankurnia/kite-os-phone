"""What the screens of Phone, Messages and Contacts share: faces, times, rows of
people, lists that build only what is near the screen, and "this did not work" in
words with a next step."""
import datetime
import os
import sqlite3
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import kitemobile as km  # noqa: E402

km.PhoneWindow                                          # loads GTK and the toolkit
import kiteui  # noqa: E402
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from . import client, conf, numbers  # noqa: E402

RUN_APP = "/usr/lib/kite/shell/kite-run-app"
CSS = os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", "share", "kite", "mobile", "calls.css"))
add_class = kiteui.add_class
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
from kitemobile.metrics import FAR, GAP, HAIR, MARGIN, PICTURE, SMALL, VAST, WIDE  # noqa: E402,F401
from kitemobile.touch import claim  # noqa: E402,F401


# ------------------------------------------------------------------ times --
def local(ms):
    return datetime.datetime.fromtimestamp(ms / 1000.0)


def clock(ms):
    return conf.clock(ms / 1000.0)


def day(ms, today=None):
    """The heading a day has: Today, Yesterday, Monday, 18 December, 18 December 2025."""
    when, today = local(ms).date(), today or datetime.date.today()
    back = (today - when).days
    if back == 0:
        return "Today"
    if back == 1:
        return "Yesterday"
    if 1 < back < 7:
        return DAYS[when.weekday()]
    return "%d %s" % (when.day, when.strftime("%B" if when.year == today.year else "%B %Y"))


def brief(ms):
    """For the end of a row: 10:21, Yesterday, Mon, 18 Dec, 18.12.25."""
    when, today = local(ms), datetime.date.today()
    back = (today - when.date()).days
    if back == 0:
        return clock(ms)
    if back == 1:
        return "Yesterday"
    if 1 < back < 7:
        return when.strftime("%a")
    return "%d %s" % (when.day, when.strftime("%b")) if when.year == today.year else when.strftime("%d.%m.%y")


def abroad(number):
    """The country a number is from, when it is not ours."""
    phone = client.get()
    full = numbers.canonical(number, phone.region)
    code = "+" + (numbers.COUNTRIES.get(phone.region) or numbers.COUNTRIES[numbers.DEFAULT])[0]
    return numbers.country(full) if not full.startswith(code) else ""


def spell(seconds):
    """How long a call was: 45 s, 6 min, 1 h 12 min."""
    seconds = int(seconds)
    if seconds < 60:
        return "%d s" % seconds
    minutes = round(seconds / 60)
    return "%d min" % minutes if minutes < 60 else "%d h %d min" % divmod(minutes, 60)


def running(ms):
    """A call's clock: 02:14, 1:02:14."""
    seconds = max(0, int(ms / 1000))
    hours, rest = divmod(seconds, 3600)
    return "%d:%02d:%02d" % (hours, rest // 60, rest % 60) if hours else "%02d:%02d" % (rest // 60, rest % 60)


# ------------------------------------------------------------------ faces --
_photos = {}


def photo(uid, size, scale):
    key = (uid, size, scale)
    if key not in _photos:
        data, picture = client.get().people().photo(uid), None
        if data:
            try:
                loader = GdkPixbuf.PixbufLoader()
                loader.set_size(size * scale, size * scale)
                loader.write(data)
                loader.close()
                picture = loader.get_pixbuf()
            except GLib.Error:
                pass
        _photos[key] = picture
        if len(_photos) > 200:
            _photos.pop(next(iter(_photos)))
    return _photos[key]


def forget_photos():
    _photos.clear()


class Face(km.Avatar):
    """A person's photo, or their initials on their colour; a grey figure for
    somebody unknown."""

    def __init__(self, name, size=km.PICTURE, uid="", photo=False, known=True, letters=2):
        super().__init__(name if known else "?", size)
        self.uid, self.photo, self.known = uid, photo, known
        words = [w for w in (name or "").split() if w[:1].isalpha()]
        self.initials = ("".join(w[0] for w in (words[0], words[-1])) if len(words) > 1 and letters > 1 else
                         words[0][0] if words else "").upper()
        km.set_name(self, name or "Unknown")

    def _draw(self, _widget, cr):
        size, scale = self.size, self.get_scale_factor()
        if self.photo and self.uid:
            picture = photo(self.uid, size, scale)
            if picture is not None:
                surface = Gdk.cairo_surface_create_from_pixbuf(picture, scale, None)
                cr.arc(size / 2, size / 2, size / 2, 0, 6.2832)
                cr.clip()
                cr.set_source_surface(surface, 0, 0)
                cr.paint()
                return False
        if not self.known or not self.initials:
            return self._figure(cr, scale)
        import cairo
        from gi.repository import PangoCairo
        from kitemobile.widgets import AVATAR_COLOURS, kiteui_colour
        pair = [kiteui_colour(c) for c in AVATAR_COLOURS[sum(map(ord, self.words)) % 5]]
        fill = cairo.LinearGradient(0, 0, size, size)
        fill.add_color_stop_rgb(0, *pair[0])
        fill.add_color_stop_rgb(1, *pair[1])
        cr.arc(size / 2, size / 2, size / 2, 0, 6.2832)
        cr.set_source(fill)
        cr.fill()
        layout = self.create_pango_layout(self.initials)
        font = self.get_style_context().get_font(self.get_state_flags()).copy()
        font.set_weight(Pango.Weight.SEMIBOLD)
        font.set_absolute_size(size * (0.36 if len(self.initials) > 1 else 0.42) * Pango.SCALE)
        layout.set_font_description(font)
        ink = layout.get_pixel_extents()[0]                 # centred by what is seen, not by the font's box
        cr.set_source_rgb(1, 1, 1)
        cr.move_to(size / 2 - ink.x - ink.width / 2, size / 2 - ink.y - ink.height / 2)
        PangoCairo.show_layout(cr, layout)
        return False

    def _figure(self, cr, scale):
        size = self.size
        cr.arc(size / 2, size / 2, size / 2, 0, 6.2832)
        cr.set_source_rgb(0x74 / 255, 0x80 / 255, 0x96 / 255)
        cr.fill()
        inner = int(size * 0.28) * 2
        found = Gtk.IconTheme.get_default().lookup_icon_for_scale("avatar-default-symbolic", inner, scale, 0)
        if found is not None:
            picture = found.load_symbolic(Gdk.RGBA(1, 1, 1, 1), None, None, None)[0]
            surface = Gdk.cairo_surface_create_from_pixbuf(picture, scale, None)
            cr.set_source_surface(surface, (size - inner) / 2, (size - inner) / 2)
            cr.paint()
        return False


Face.__name__ = "Avatar"                # which it is, for whoever asks a widget what it is (tests/mobile)


# ------------------------------------------------------------------- rows --
class PersonRow(km.Row):
    """Somebody, what about them, and at the end up to one button: the kit's Row with
    MARK, a symbol before the second line, END, a word at the end of the first (a
    time), BUTTON (icon, name, callback), and BADGE, a number in the accent."""

    def __init__(self, face, title, second=None, mark=None, end=None, button=None, on_activate=None, menu=None, badge=0, bold=False,
                 danger=False, second_lines=1):
        super().__init__(title, second or (" " if badge else None), icon=face, on_activate=on_activate, chevron=False, lines=1,
                         control=km.IconButton(*button) if button else None)
        if numbers.is_number(numbers.plain(title)):     # a number is told by its end
            self.title.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.subtitle.set_line_wrap(second_lines > 1)
        self.subtitle.set_lines(second_lines)
        if danger:
            add_class(self.title, "kc-danger")
        if bold:
            add_class(self.title, "kc-unread")
            add_class(self.subtitle, "kc-unread")
        if button:
            add_class(self.control, "kc-act")
        words = self.title.get_parent()
        if end:
            stamp = km.Label(end, use="hint")
            stamp.set_ellipsize(Pango.EllipsizeMode.NONE)
            self._beside(words, self.title, None, stamp, SMALL)
        if mark or badge:
            image = kiteui.icon_image(mark, 16) if mark else None
            if image is not None:
                add_class(image, "kc-mark", "kc-danger" if danger else None)
                image.set_valign(Gtk.Align.START if second_lines > 1 else Gtk.Align.CENTER)
            count = None
            if badge:
                count = Gtk.Label(label=str(min(badge, 99)))
                add_class(count, "kc-badge")
            self._beside(words, self.subtitle, image, count, HAIR)
        if menu is not None:
            box = self.get_child()                          # a list row has no window to feel a finger with
            self.remove(box)
            holder = Gtk.EventBox(visible_window=False)
            holder.add(box)
            km.on_long_press(holder, menu)
            self.add(holder)
            self.connect("popup-menu", lambda *_: menu() or True)
        km.set_name(self, ", ".join(t for t in (title, second, end, "%d new" % badge if badge else None) if t))

    @staticmethod
    def _beside(words, label, before, after, gap):
        """LABEL in WORDS gets something on its line."""
        at = words.get_children().index(label)
        words.remove(label)
        line = Gtk.Box(spacing=gap)
        if before is not None:
            line.pack_start(before, False, False, 0)
        line.pack_start(label, True, True, 0)
        if after is not None:
            after.set_valign(Gtk.Align.CENTER)
            line.pack_end(after, False, False, 0)
        words.pack_start(line, False, False, 0)
        words.reorder_child(line, at)


def is_wide(widget):
    """The phone lies on its side."""
    top = widget.get_toplevel()
    width, height = top.get_allocated_width(), top.get_allocated_height()
    monitor = Gdk.Display.get_default().get_monitor(0)
    area = monitor.get_geometry() if monitor is not None else None
    if area is not None and (not isinstance(top, Gtk.Window) or height < 100):
        width, height = area.width, area.height
    elif area is not None:                  # what stands upright still may make the window higher than the screen
        height = min(height, area.height)
    return width > height * 1.2


class Halves(Gtk.Box):
    """UPPER over LOWER; side by side when the phone lies on its side, so that nothing
    is out of reach there."""

    def __init__(self, upper, lower):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=SMALL)
        self.lower, self.wide = lower, None
        self.pack_start(upper, True, True, 0)
        self.pack_start(lower, False, True, 0)          # beside UPPER it has all of its half
        self.connect("size-allocate", lambda *_: is_wide(self) != self.wide and GLib.idle_add(self.turn))
        self.turn()

    def turn(self):
        self.wide = is_wide(self)
        self.set_orientation(Gtk.Orientation.HORIZONTAL if self.wide else Gtk.Orientation.VERTICAL)
        self.set_homogeneous(self.wide)
        self.lower.set_valign(Gtk.Align.CENTER if self.wide else Gtk.Align.END)
        return False


class Lazy(Gtk.Box):
    """A long list as cards under headings, of which only what is near the screen
    exists: 2,000 contacts cost no more than 40. fill([(heading or None,
    [item, ...])]); MAKE(item) makes a row, all rows as high as the first."""
    PIECE = 12

    def __init__(self, page, make):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=WIDE)
        self.page, self.make = page, make
        self.pieces, self.heads = [], {}
        self.height = 0
        self.waiting = 0
        adj = page.scroller.get_vadjustment()
        links = [adj.connect("value-changed", self._soon), adj.connect("changed", self._soon)]
        self.connect("destroy", lambda *_: ([adj.disconnect(i) for i in links], self.pieces.clear()))

    def fill(self, parts):
        for child in self.get_children():
            child.destroy()
        self.pieces, self.heads = [], {}
        for heading, items in parts:
            holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SMALL)
            if heading:
                holder.pack_start(km.Section(heading), False, False, 0)
            self.heads[heading] = holder
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            for start in range(0, len(items), self.PIECE):
                piece = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                piece.items = items[start:start + self.PIECE]
                piece.place = "kc-only" if len(items) <= self.PIECE else "kc-first" if start == 0 else \
                    "kc-last" if start + self.PIECE >= len(items) else "kc-middle"
                column.pack_start(piece, False, False, 0)
                self.pieces.append(piece)
            holder.pack_start(column, False, False, 0)
            self.pack_start(holder, False, False, 0)
        if self.pieces:
            self._build(self.pieces[0])
            self.show_all()
            self.height = max(40, self.pieces[0].get_preferred_height()[0] / len(self.pieces[0].items))
        for piece in self.pieces[1:]:
            piece.set_size_request(-1, int(self.height * len(piece.items)))
        self.show_all()
        self._look()

    def _build(self, piece):
        card = km.Card(*[self.make(item) for item in piece.items])
        add_class(card, piece.place)
        piece.pack_start(card, False, False, 0)
        piece.set_size_request(-1, -1)

    def _soon(self, *_):
        if not self.waiting:
            self.waiting = GLib.idle_add(self._look, priority=GLib.PRIORITY_DEFAULT_IDLE)

    def _look(self):
        """Build what is within a screen of the view, drop what is far from it."""
        self.waiting = 0
        adj = self.page.scroller.get_vadjustment()
        view = max(adj.get_page_size(), km.SCREEN[1])
        low, high = adj.get_value() - view, adj.get_value() + 2 * view
        y = self.page.column.get_margin_top()
        for piece in self.pieces:
            if piece.get_allocated_height() > 1:
                spot = piece.translate_coordinates(self.page.column, 0, 0)
                y = spot[1] if spot else y
            height = self.height * len(piece.items)
            near = y + height >= low and y <= high
            built = bool(piece.get_children())
            if near and not built:
                self._build(piece)
                piece.show_all()
            elif built and (y + height < low - view or y > high + view):
                now = piece.get_allocated_height()
                for child in piece.get_children():
                    child.destroy()
                piece.set_size_request(-1, now)
            y += height
        return False

    def jump(self, heading):
        holder = self.heads.get(heading)
        spot = holder.translate_coordinates(self.page.column, 0, 0) if holder is not None else None
        if spot:
            self.page.scroller.kinetic.stop(settle=True)
            adj = self.page.scroller.get_vadjustment()
            adj.set_value(max(0, min(spot[1], adj.get_upper() - adj.get_page_size())))
            self._look()


def search_page(window, title, placeholder, show, purpose=None):
    """A page whose one purpose is typing: the field is ready, the keyboard comes
    with it. SHOW(page, words) fills it, also for no words."""
    field = km.SearchField(placeholder)
    if purpose:
        field.set_input_purpose(purpose)
    page = km.Page(title, top=field)
    page.field = field
    field.connect("search-changed", lambda e: show(page, e.get_text().strip()))
    page.on_shown = lambda: field.grab_focus()
    show(page, "")
    window.push(page)
    field.grab_focus()
    return page


def pick_tone(window, chosen, now, usual=None):
    """The page of ringtones, as loud as it rings."""
    from . import sound, tones, tonesui
    return tonesui.choose(window, "Ringtone", "ring", tones.RINGTONES, sound.tone, now, chosen, usual,
                          client.get().Settings.get("ring_volume", 60) / 100.0)


# ------------------------------------------------ what a person may do --
def tell(window, title, text, action=None):
    """Something went wrong, or has to be known: words and at most one next step
    (words, callback)."""
    sheet = km.Sheet(window, title, text=text, close_button=False)
    close = km.BigButton("Close", lambda: sheet.close(), kind="plain" if action else "main")
    foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
    if action:
        foot.pack_start(km.BigButton(action[0], lambda: (sheet.close(), GLib.idle_add(lambda: action[1]() and False))), False, False, 0)
    foot.pack_start(close, False, False, 0)
    sheet.set_foot(foot)
    return sheet.open()


def way_out(window):
    """(words, callback) for what stands in the way of calls and texts, or None."""
    why = client.get().Line.get("why")
    if why in ("pin", "puk"):
        return ("Enter PIN" if why == "pin" else "Enter PUK"), lambda: start(["kite-calls", "--sim"], window)
    if why == "flight":
        return "Switch it off", lambda: start(["kite-shell-action", "flight-mode", "off"])
    return None


def problem(window, trouble, title="No call possible"):
    tell(window, title, trouble[1], way_out(window) if trouble[0] == "Line" else None)


def start(command, window=None):
    """Another part: in this window when it can (`window.open_part`), else as a program."""
    part = getattr(window, "open_part", None)
    if part is not None and part(command):
        return
    if os.path.exists(RUN_APP):                 # in a scope of its own: it must not end with the call's screen
        command = [RUN_APP, *command]
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        print("kite-calls: %s: %s" % (command[0], e.strerror), file=sys.stderr)


def call(window, number):
    """Call NUMBER. The call's screen comes by itself; what stands in the way is
    said here. A code (*123#) is sent, an emergency number asks first."""
    phone = client.get()
    if not number:
        return
    if numbers.is_code(number):
        send_code(window, number)
        return

    def done(_answer, trouble):
        if trouble is None:
            return
        if trouble[0] == "Confirm":
            from . import emergencyui
            emergencyui.ask(window, numbers.clean(number))
        else:
            problem(window, trouble)
    phone.do("Dial", "(sa{sv})", numbers.clean(number), {}, done=done)


def send_code(window, code):
    """A code for the network, its answer, and the way to answer back."""
    phone = client.get()
    sheet = km.Sheet(window, code)
    busy = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
    spinner = Gtk.Spinner(active=True)
    spinner.set_size_request(36, 36)
    busy.pack_start(spinner, False, False, MARGIN)
    busy.pack_start(km.Label("Asking the network", xalign=0.5), False, False, 0)
    sheet.add(busy)
    sheet.going = True
    sheet.on_closed = lambda _r: phone.do("CancelCode") if sheet.going else None

    def answered(answer, trouble):
        sheet.going = bool(answer and answer[1])
        if not sheet.is_open:
            return
        for child in sheet.column.get_children():
            child.destroy()
        sheet.add(km.Label(trouble[1] if trouble else answer[0], "kc-code-answer", lines=24))
        if sheet.going:
            field = km.Field("Your answer", purpose="phone", on_done=send)
            sheet.add(field, km.BigButton("Send", lambda: send(field.get_text())))
        sheet.column.show_all()
        sheet.fit()

    def send(text):
        if text.strip():
            for child in sheet.column.get_children():
                child.set_sensitive(False)
            phone.do("Code", "(s)", text.strip(), done=answered)
    if code == "*#06#":                                 # what a phone answers itself
        answered(("This phone's IMEI is in Settings, About.", False), None)
    else:
        phone.do("Code", "(s)", code, done=answered)
    sheet.open()
    return sheet


def write_to(window, number):
    start(["kite-messages", "--to", number], window)


def open_person(window, uid=None, number=None):
    """Somebody's page: known by UID, or only a NUMBER."""
    from . import contactsui
    contactsui.open_person(window, uid, number)


def copy(window, text, words="Copied"):
    """To the clipboard, kept by the clipboard's own service when we go."""
    board = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    board.set_text(numbers.plain(text), -1)
    board.store()
    window.snack(words)


class Window(km.PhoneWindow):
    """The three apps' window: says what the service has to say."""

    def __init__(self, **how):
        super().__init__(**how)
        self.phone = client.get()
        self.phone.follow(self._heard, self)

    def _heard(self, what):
        if what.startswith("said:") and self.is_active():
            self.snack(what[5:])


class App(kiteui.Application):
    """One window for all starts of the program: MAKE(app) makes it, the window's
    `arrive(arguments)` is called each time the program is started."""

    def __init__(self, app_id, make, name):
        super().__init__(application_id=app_id, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.make, self.window = make, None
        GLib.set_prgname(name)
        before, sys.excepthook = sys.excepthook, lambda *what: (before(*what), self.no_room(what[1]))

    def no_room(self, error):
        """A button that writes something and could not: said here for all of them, for a full storage
        strikes anywhere."""
        if not isinstance(error, sqlite3.OperationalError) or self.window is None:
            return
        if client.stores.busy(error):
            self.window.snack("That did not work just now. Try again.")
        else:
            tell(self.window, "Not saved", "The phone's storage may be full. Free some space, then try again.",
                 ("Storage", lambda: start(["kite-settings", "storage"])))

    def do_command_line(self, line):
        arguments = line.get_arguments()[1:]
        if self.window is None:
            kiteui.init()
            from kitemobile import look
            look.load()
            look.app_css(CSS)
            self.window = self.make(self)
            self.window.connect("destroy", lambda *_: setattr(self, "window", None))
        self.window.arrive(arguments)
        self.window.present()
        return 0


def option(arguments, name):
    """What follows NAME in ARGUMENTS, or None."""
    return arguments[arguments.index(name) + 1] if name in arguments and arguments.index(name) + 1 < len(arguments) else None
