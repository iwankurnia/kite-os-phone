"""The left shade: the time, the week, what runs in the background, and the
notifications. Cards of glass on the frosted wallpaper; built once, brought
up to date when it arrives, touched only where something changed."""
import datetime

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

import kitedate  # noqa: E402
import kitemobile as km  # noqa: E402
from kiteshell import clock as laptop_clock  # noqa: E402

from . import glance, look, notes  # noqa: E402
from .surface import Surface  # noqa: E402

ROWS = 60                       # notifications built at most: nobody reads the 61st in a shade


def words(text, *classes, lines=1, xalign=0.0):
    label = km.Label(text, *classes, lines=lines, xalign=xalign)
    return label


def app_image(record, size=24):
    """The sending app's icon, in its colours."""
    from kiteshell.statusbar import note_icon
    return note_icon(record, size)


def note_picture(record, size=44):
    """The notification's own picture (a face, a cover), round-cornered, or None."""
    picture = record.get("pixbuf")
    if picture is None and record.get("image"):
        from kiteshell.notify import icon_path
        path = icon_path(record["image"])
        try:
            picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, size * 3, size * 3, True) if path else None
        except GLib.Error:
            picture = None
    if picture is None:
        return None
    area = Gtk.DrawingArea()
    area.set_size_request(size, size)
    area.set_valign(Gtk.Align.START)

    def draw(_w, cr):
        from gi.repository import Gdk
        part = max(size / picture.get_width(), size / picture.get_height())
        look.rounded(cr, 0, 0, size, size, 8)
        cr.clip()
        cr.translate((size - picture.get_width() * part) / 2, (size - picture.get_height() * part) / 2)
        cr.scale(part, part)
        Gdk.cairo_set_source_pixbuf(cr, picture, 0, 0)
        cr.paint()
        return False
    area.connect("draw", draw)
    return area


class NoteBody(Gtk.Box):
    """One notification's words and buttons (in a card or on its own over an app)."""

    def __init__(self, shell, record, on_open, on_reply_field=None, lines=3):
        super().__init__(spacing=16)
        self.shell, self.record = shell, record
        self.reply_box = self.refused = None
        context = self.get_style_context()
        context.add_class("ms-note")
        if record.get("read"):
            context.add_class("read")
        icon = app_image(record)
        icon.set_valign(Gtk.Align.START)
        self.pack_start(icon, False, False, 0)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        head = Gtk.Box(spacing=8)
        head.pack_start(words(record.get("app_name") or "App", "ms-from"), True, True, 0)
        self.when = words(notes.ago(record.get("time", 0)), "ms-when", xalign=1.0)
        self.when.set_ellipsize(Pango.EllipsizeMode.NONE)
        head.pack_end(self.when, False, False, 0)
        column.pack_start(head, False, False, 0)
        if record.get("summary"):
            column.pack_start(words(" ".join(record["summary"].split()), "ms-title", lines=2), False, False, 0)
        if record.get("body"):
            text, each = notes.body_of(record, lines)
            column.pack_start(words(text, "ms-body", lines=each), False, False, 0)
        actions, reply = notes.actions_of(record)
        if actions or reply:
            row = Gtk.Box(spacing=8)
            if reply:
                row.pack_start(self.chip("Reply", lambda: self.show_reply(on_reply_field), "main"), False, False, 0)
            for key, label in actions[:2 if reply else 3]:
                row.pack_start(self.chip(label, lambda k=key: self.press(k)), False, True, 0)
            row.set_margin_top(4)
            column.pack_start(row, False, False, 0)
        self.column = column
        self.pack_start(column, True, True, 0)
        picture = note_picture(record)
        if picture is not None:
            self.pack_end(picture, False, False, 0)
        self.on_open = on_open

    @staticmethod
    def chip(text, call, *classes):
        button = Gtk.Button()
        button.add(km.Label(text, xalign=0.5))
        for name in ("ms-chip",) + classes:
            button.get_style_context().add_class(name)
        button.get_accessible().set_name(text)
        button.connect("clicked", lambda *_a: call())
        return button

    def press(self, key):
        self.shell.notes.invoke(self.record["id"], key)
        self.on_open(False)

    def show_reply(self, on_field=None):
        if self.reply_box is not None:
            self.reply_box.entry.grab_focus()
            return
        box = self.reply_box = Gtk.Box(spacing=8)
        entry = box.entry = Gtk.Entry(placeholder_text="Answer %s" % (self.record.get("summary") or "")[:30])
        entry.get_style_context().add_class("km-field")
        entry.get_accessible().set_name("Your answer")
        send = km.IconButton("document-send-symbolic", "Send", lambda: self.send(entry.get_text()))
        entry.connect("activate", lambda e: self.send(e.get_text()))
        box.pack_start(entry, True, True, 0)
        box.pack_end(send, False, False, 0)
        box.set_margin_top(6)
        self.column.pack_start(box, False, False, 0)
        box.show_all()
        if on_field:
            on_field()
        entry.grab_focus()

    def send(self, text):
        text = text.strip()
        if text:
            self.reply_box.entry.set_text("")           # nothing to be kept any more: the list may change
            self.reply_box.entry.set_sensitive(False)
            if not self.shell.notes.reply(self.record["id"], text):
                # its app has ended while this was typed: the words are not lost, and nothing pretends that they went
                self.reply_box.entry.set_text(text)
                self.reply_box.entry.set_sensitive(True)
                if self.refused is None:
                    self.refused = words("%s takes no answer here any more. Open it to write there."
                                         % (self.record.get("app_name") or "The app"), "ms-body", lines=3)
                    self.column.pack_start(self.refused, False, False, 0)
                    self.refused.show()
                return
            self.on_open(False)

    def answering(self):
        """Somebody types an answer here, or is about to."""
        entry = self.reply_box.entry if self.reply_box is not None else None
        return entry is not None and entry.get_sensitive() and (bool(entry.get_text()) or entry.is_focus())


class Group(look.Glass):
    """One app's notifications: the newest, and the others behind "3 more"."""

    def __init__(self, shade, group, opened):
        super().__init__("card", 24)
        self.shade, self.group = shade, group
        self.ids = [n["id"] for n in group["notes"]]
        found = group["notes"]
        shown = found if opened else found[:1]
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rows.get_style_context().add_class("ms-notes")
        for record in shown[:20]:
            body = NoteBody(shade.shell, record, lambda leave, r=record: shade.done_with(r, leave))
            gone = [record["id"]] if opened or len(found) == 1 else self.ids
            row = km.SwipeRow(body, left=("edit-delete-symbolic", "Clear", lambda g=gone: shade.clear(g)),
                              right=("edit-delete-symbolic", "Clear", lambda g=gone: shade.clear(g)))
            row.record = record
            row.set_activatable(True)
            row.get_accessible().set_name(", ".join(t for t in (record.get("app_name"), record.get("summary"),
                                                                record.get("body"), notes.ago(record.get("time", 0))) if t))
            km.on_long_press(row, lambda r=record: shade.menu(r))
            rows.add(row)
        rows.connect("row-activated", lambda _l, row: shade.open_note(row.record))
        self.pack_start(rows, False, False, 0)
        if len(found) > 1:
            body.get_style_context().add_class("ms-tight")      # the line below has room of its own
            text = "Show less" if opened else "%d more from %s" % (len(found) - 1, group["app"])
            more = km.TextButton(text, lambda: shade.fold(group["key"]), "main")
            more.set_halign(Gtk.Align.START)
            more.get_style_context().add_class("ms-flush")
            more.set_margin_start(56)           # under the words: 16, icon 24, 16
            self.pack_start(more, False, False, 0)


class NoteShade(Surface):
    def __init__(self, shell):
        super().__init__(shell, "kite-notifications", "shade_left", keys=True)
        context = self.get_style_context()
        context.add_class("ms-shade")
        look.backdrop().follow(self)
        look.backdrop().listeners.append(self._ink)
        self.opened = set()
        self.built = None
        self.month = False
        self.running = []
        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.scroller = self.glides(look.scroller(self.column))
        over = Gtk.Overlay()
        over.add(self.scroller)
        self.veil = look.Veil(self.scroller, "shade")
        over.add_overlay(self.veil)
        over.set_overlay_pass_through(self.veil, True)
        self.foot_veil = look.Veil(self.scroller, "shade", foot=True)
        over.add_overlay(self.foot_veil)
        over.set_overlay_pass_through(self.foot_veil, True)
        self.kite_phone.base.pack_start(over, True, True, 0)
        self.time = words("", "ms-time", "ms-on-ground")
        self.date = words("", "ms-date", "ms-on-ground", lines=2)
        clock = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        clock.pack_start(self.time, False, False, 0)
        clock.pack_start(self.date, False, False, 0)
        clock.set_margin_bottom(8)
        self.column.pack_start(clock, False, False, 0)
        self.week = look.Glass("card", 24)
        self.column.pack_start(self.week, False, False, 0)
        self.background = look.Glass("card", 24)
        self.background.set_no_show_all(True)
        self.column.pack_start(self.background, False, False, 0)
        head = self.head = Gtk.Box()
        self.title = words("Notifications", "ms-heading", "ms-on-ground")
        head.pack_start(self.title, True, True, 0)
        self.all = NoteBody.chip("Clear all", self.clear_all, "on-ground")
        head.pack_end(self.all, False, False, 0)
        self.column.pack_start(head, False, False, 0)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.column.pack_start(self.list, False, False, 0)
        self.kite_phone.on_fit.append(self._fit)
        self._fit()
        self._ink()
        self.tick()
        self.kite_phone.base.show_all()

    def ground(self, cr):
        look.backdrop().paint(cr, 0, 0)
        look.tint(cr, "shade")

    def _ink(self):
        context = self.get_style_context()
        dark = not look.dark()
        context.remove_class("paper" if dark else "ink")
        context.add_class("ink" if dark else "paper")

    def _fit(self):
        top, right, bottom, left = self.get_insets()
        self.column.set_margin_top(top + 16)
        self.veil.cover(top)
        self.foot_veil.cover(bottom)
        self.column.set_margin_bottom(bottom + 24)
        self.column.set_margin_start(16 + left)
        self.column.set_margin_end(max(16 + right, look.output()[1] - 456))     # on its side: the left part

    # -- the clock and the week
    def tick(self):
        now = datetime.datetime.now()
        text = self.shell.time_text(now)
        if self.time.get_text() != text:
            self.time.set_text(text)
        date = glance.date_text(now)
        if self.date.get_text() != date:
            self.date.set_text(date)
            self._week(now.date())

    def _week(self, today):
        for child in self.week.get_children():
            child.destroy()
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        inner.set_margin_start(16)
        inner.set_margin_end(16)
        inner.set_margin_bottom(16)
        head = Gtk.Box()
        head.pack_start(words(kitedate.month(today.year, today.month), "ms-title"), True, True, 0)
        turn = km.IconButton("pan-up-symbolic" if self.month else "pan-down-symbolic",
                             "Show the week" if self.month else "Show the month", self._turn_month, size=20)
        turn.get_style_context().add_class("ms-to-edge")
        head.pack_end(turn, False, False, 0)
        inner.pack_start(head, False, False, 0)
        grid = Gtk.Grid(column_homogeneous=True, row_spacing=0)
        def begins(day):                        # Monday, or Sunday where the region has it so
            return day - datetime.timedelta(days=(day.weekday() - laptop_clock.first_weekday()) % 7)
        first = begins(today)
        weeks = 1
        if self.month:
            start = today.replace(day=1)
            first = begins(start)
            end = (start + datetime.timedelta(days=32)).replace(day=1)
            weeks = ((end - first).days + 6) // 7
        for i in range(7):
            day = first + datetime.timedelta(days=i)
            name = day.strftime("%a")
            label = words(name if look.text_scale() < 1.3 else name[:1], "ms-weekday", xalign=0.5)
            label.get_accessible().set_name(day.strftime("%A"))
            grid.attach(label, i, 0, 1, 1)
        for i in range(7 * weeks):
            day = first + datetime.timedelta(days=i)
            label = words(str(day.day), "ms-day", xalign=0.5)
            label.set_halign(Gtk.Align.CENTER)
            if day == today:
                label.get_style_context().add_class("today")
            elif day.month != today.month:
                label.get_style_context().add_class("other")
            grid.attach(label, i % 7, 1 + i // 7, 1, 1)
        inner.pack_start(grid, False, False, 0)
        event = glance.read("event")
        if event:
            box = Gtk.Box(spacing=12)
            box.set_margin_top(4)
            box.get_style_context().add_class("ms-event")
            stripe = Gtk.Box()
            stripe.get_style_context().add_class("ms-stripe")
            box.pack_start(stripe, False, False, 0)
            box.pack_start(words(event["text"], "ms-title", lines=2), True, True, 0)
            inner.pack_start(box, False, False, 0)
        self.week.pack_start(inner, True, True, 0)
        self.week.show_all()

    def _turn_month(self):
        self.month = not self.month
        self._week(datetime.date.today())

    # -- what runs behind
    def set_running(self, found):
        """FOUND: org.kiteos.Life1's Running, [(app id, kind, words)]."""
        if found == self.running and self.background.get_children():
            return
        self.running = found
        for child in self.background.get_children():
            child.destroy()
        if found:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            box.set_border_width(16)
            box.get_style_context().add_class("ms-running")
            box.pack_start(words("Running in the background", "ms-heading"), False, False, 0)
            for app_id, name, why, _kind in found[:6]:
                row = Gtk.Box(spacing=16)
                image = Gtk.Image.new_from_surface(self.shell.apps.icon(app_id, 24, self.get_scale_factor())) \
                    if app_id in self.shell.apps.all else Gtk.Image.new_from_icon_name("application-x-executable", Gtk.IconSize.DND)
                row.pack_start(image, False, False, 0)
                both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                both.set_valign(Gtk.Align.CENTER)
                both.pack_start(words(name, "ms-name"), False, False, 0)
                both.pack_start(words(why, "ms-why"), False, False, 0)
                row.pack_start(both, True, True, 0)
                stop = NoteBody.chip("Stop", lambda a=app_id, n=name: self.shell.stop_app(a, n))
                stop.get_accessible().set_name("Stop %s" % name)
                row.pack_end(stop, False, False, 0)
                box.pack_start(row, False, False, 0)
            self.background.pack_start(box, True, True, 0)
            box.show_all()
        self.background.set_visible(bool(found))

    # -- the notifications
    def update(self):
        """The list as it is now, unless it looks the same already."""
        records = self.shell.notes.history()
        if self.built is not None and notes.same_list(records, self.built):
            return
        if self.built is not None and {r["id"] for r in self.built} <= {r["id"] for r in records} and \
                any(body.answering() for body in _notes_in(self.list)):
            return                                      # what came in meanwhile stands there once the answer is sent, or next time
        self.built = records
        for child in self.list.get_children():
            child.destroy()
        left = ROWS
        for group in notes.groups(records):
            if left <= 0:
                break
            opened = group["key"] in self.opened
            card = Group(self, group, opened)
            left -= len(group["notes"]) if opened else 1
            self.list.pack_start(card, False, False, 0)
        self.all.set_visible(bool(records))
        self.title.set_text("Notifications" if records else "No notifications")
        self.list.show_all()

    def fold(self, key):
        self.opened.symmetric_difference_update({key})
        self.built = None
        self.update()

    def clear(self, ids):
        gone = [r for r in self.shell.notes.history() if r["id"] in set(ids) and not self.shell.notes.is_ringing(r["id"])]
        if not gone:                                    # what rings stays until it is answered
            return
        self.shell.notes.dismiss(ids)
        self.kite_phone.snack("Cleared" if len(gone) == 1 else "%d cleared" % len(gone),
                              undo=lambda: self.shell.notes.restore(gone))

    def clear_all(self):
        self.clear([r["id"] for r in self.shell.notes.history()])

    def open_note(self, record):
        self.shell.show_app_of(record, self.shell.notes.invoke(record["id"]))
        self.put_away()

    def done_with(self, _record, leave):
        if leave:
            self.put_away()
        else:
            self.update()

    def menu(self, record):
        app = self.shell.apps.for_note(record)
        items = [("emblem-ok-symbolic", "Mark as read", lambda: self.shell.notes.mark_read([record["id"]])),
                 ("notifications-disabled-symbolic", "Turn off for %s" % (record.get("app_name") or "this app"),
                  lambda: self.shell.mute_app(record))]
        if app is not None:
            items.append(("preferences-system-notifications-symbolic", "Notification settings",
                          lambda: self.shell.settings("notifications")))
        items.append(("edit-delete-symbolic", "Clear", lambda: self.clear([record["id"]])))
        km.ActionSheet(self, record.get("app_name") or "Notification", items).open()

    # -- in and out
    def arriving(self):
        self.tick()
        self.update()
        for group in self.list.get_children():
            for row in _notes_in(group):
                row.when.set_text(notes.ago(row.record.get("time", 0)))

    def parked(self):
        self.scroller.get_vadjustment().set_value(0)
        for sheet in list(self.kite_phone.sheets):
            sheet.dismissed("back")
        for body in _notes_in(self.list):
            if body.reply_box is not None:              # not sent: it goes with the shade, and the list is as it is again
                body.reply_box.entry.set_text("")
                self.built = None
        if self.opened or self.month or self.built is None:
            self.opened.clear()
            self.month = False
            self.built = None
            self._week(datetime.date.today())
            self.set_focus(None)
            self.update()
        self.set_focus(None)


def _notes_in(widget):
    if isinstance(widget, NoteBody):
        yield widget
    elif isinstance(widget, Gtk.Container):
        found = []
        widget.forall(found.append)
        for child in found:
            yield from _notes_in(child)

