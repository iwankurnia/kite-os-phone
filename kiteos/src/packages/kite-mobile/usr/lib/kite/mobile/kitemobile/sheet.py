"""Sheets: menus, short choices and questions that come up from the foot.

    Sheet(window, "Sort", content).open()
    ActionSheet(window, "Weekend plans.md", [("edit-delete-symbolic", "Delete", delete, "danger"), ...]).open()
    choose(window, "Sort by", [("name", "Name"), ("date", "Date")], "name", self.sort)
    if confirm(window, "Leave without saving?", ok="Leave", danger=True): ...
    name = ask_text(window, "New folder", ok="Create")

A sheet has a grabber, a title and a visible Close; a drag down, a tap
outside and Back close it too. Never a sheet on a sheet: a second one takes
the first one's place until it is done. A long form or several steps is a
page, not a sheet.

With the plug-in kite-mobile-motion a sheet is a window of its own that the
compositor brings up, moves under the finger and dims the app for; without
it the sheet lies in the app's own window (docs/MOTION-CONTRACT.md).
"""
import gi

gi.require_version("Gtk", "3.0")
import kiteui  # noqa: E402
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import curves, glass, metrics, motion, widgets, window as win  # noqa: E402
from .oskclient import ask as ask_keyboard  # noqa: E402
from .scroll import Scroller  # noqa: E402
from .touch import claim, lead, when  # noqa: E402
from .widgets import BigButton, Card, IconButton, Label, Row, _role, icon_image, set_name  # noqa: E402

add_class = kiteui.add_class
KEEP = 56                       # what a sheet leaves of the page above it


def window_of(widget):
    """The phone window WIDGET is in (one with a Frame), else the window it is
    in, or None."""
    if widget is None:
        return None
    top = widget if isinstance(widget, Gtk.Window) else widget.get_toplevel()
    while isinstance(top, Gtk.Window) and not hasattr(top, "kite_phone") and top.get_transient_for():
        top = top.get_transient_for()
    return top if isinstance(top, Gtk.Window) else None


class Sheet:
    """CONTENT under TITLE. ON_CLOSED(reason) once it is away: "drag",
    "outside", "back", "client" (close() was called). DISMISS False: only its
    own buttons close it (a question that must be answered)."""

    def __init__(self, parent, title="", content=None, on_closed=None, dismiss=True, close_button=True, text=None):
        self.parent = window_of(parent)
        self.frame = getattr(self.parent, "kite_phone", None)
        self.on_closed, self.dismiss = on_closed, dismiss
        self.result = None
        self.is_open = self.closed = False
        self.loop = None
        self.host = None
        body = self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_class(body, "km-sheet")
        glass.behind(body, glass.Glass(metrics.ROUND_SHEET, 0, light=0.90, dark=0.86, colour="kite_page"))
        head = self.head = Gtk.EventBox()
        head.set_visible_window(False)
        head.set_above_child(False)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.grabber = add_class(Gtk.Box(), "km-grabber")
        self.grabber.set_halign(Gtk.Align.CENTER)
        rows.pack_start(self.grabber, False, False, 0)
        line = Gtk.Box()
        self.title_label = Label(title, "km-sheet-title", lines=3, use="head")
        self.title_label.set_valign(Gtk.Align.CENTER)
        line.pack_start(self.title_label, True, True, 0)
        self.close_button = None
        if close_button and dismiss:
            self.close_button = IconButton("window-close-symbolic", "Close", lambda: self.dismissed("client"), side="end")
            line.pack_end(self.close_button, False, False, 0)
        else:
            line.set_size_request(-1, metrics.TARGET)
        rows.pack_start(line, False, False, 0)
        head.add(rows)
        body.pack_start(head, False, False, 0)
        if text:
            words = Label(text, "km-sheet-text", lines=12)
            body.pack_start(words, False, False, 0)
        self.scroller = Scroller()
        self.scroller.set_propagate_natural_height(True)
        self.scroller.kinetic.sheet = self._pull if dismiss else None
        self.column = widgets.Column()
        add_class(self.column, "km-sheet-column")
        self.scroller.add(self.column)
        body.pack_start(self.scroller, True, True, 0)
        self.foot = Gtk.Box()
        add_class(self.foot, "km-sheet-foot")
        body.pack_start(self.foot, False, False, 0)
        if content is not None:
            self.add(content)
        drag = self.drag = Gtk.GestureDrag.new(head)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-update", self._head_dragged)
        body.get_accessible().set_role(_role("DIALOG"))
        set_name(body, title or text or "")

    def add(self, *widgets):
        for widget in widgets:
            self.column.put(widget)
        return self

    def set_foot(self, widget):
        """Buttons that stay in sight under the content."""
        self.foot.pack_start(widget, True, True, 0)

    # -- open, close
    def open(self):
        if self.is_open or metrics.elsewhere(self.open):
            return self
        if self.body.in_destruction() or self.closed:
            metrics.misuse("a sheet is opened once: make a new one")
            return self
        self.is_open = True
        self.body.show_all()
        self.scroller.set_visible(bool(self.column.get_children()))
        if metrics.text_scale() > metrics.CUT_SCALE + 0.01:
            add_class(self.body, "km-large")
        frame = self.frame
        # a surface of the shell cannot be a window's parent: it makes one of its own kind for them (phoneshell/surface.py)
        host = getattr(frame, "sheet_host", None) if motion.client() is not None else None
        if host is not None:
            self.host = host(self)
        elif frame is None or (motion.client() is not None and not getattr(frame, "inline_sheets", False)):
            self.host = _OwnWindow(self)
        else:
            self.host = _InWindow(self)
        if frame is not None:
            if frame.sheets:
                frame.sheets[-1].host.cover(True)
            frame.sheets.append(self)
        self.fit()
        if isinstance(self.host, _OwnWindow) and frame is not None:
            frame.when_seen(self._show)
        else:
            self._show()
        return self

    def _show(self):
        if self.is_open:                        # (it may have been put away before anybody saw it)
            self.fit()
            self.host.show()

    def _screen(self):
        """(width, height) of the window it belongs to; GTK says 1 x 1 of one that is not there yet."""
        width, height = (self.parent.get_allocated_width(), self.parent.get_allocated_height()) if self.parent is not None else (0, 0)
        return (width, height) if width > 1 and height > 1 else metrics.SCREEN

    def run(self):
        """Open it and wait until it is closed; returns `result`."""
        self.open()
        if not self.is_open:                    # wrongly used: there is nobody who would answer
            return self.result
        self.loop = GLib.MainLoop()
        ended = None
        if self.parent is not None:             # its window closed: nobody will answer, and the program could not end
            ended = self.parent.connect("destroy", lambda *_: self.loop.quit())
        self.loop.run()
        if ended and self.parent.handler_is_connected(ended):
            self.parent.disconnect(ended)       # it holds the sheet, with what was typed in it
        return self.result

    def close(self, result=None):
        if result is not None:
            self.result = result
        self.dismissed("client")

    def dismissed(self, reason):
        """The person, Back or the app puts it away."""
        if not self.is_open or (not self.dismiss and reason in ("drag", "outside")):
            return
        self.is_open, self.closed = False, True
        self.host.hide(self._gone, reason)
        frame = self.frame
        if frame is not None and self in frame.sheets:
            frame.sheets.remove(self)
            if frame.sheets:
                frame.sheets[-1].host.cover(False)
        # what the sheet was for happens now, not when it has left the screen
        if self.on_closed:
            callback, self.on_closed = self.on_closed, None
            GLib.idle_add(lambda: callback(reason) and False)
        if self.loop is not None:
            self.loop.quit()

    def _gone(self):
        self.body.destroy()

    # -- room
    def fit(self):
        """The sheet's height: its content's, at most the screen less KEEP. With the
        keyboard on a screen that lies on its side a question's buttons go (Enter
        says what the main one does, Back is the other), or no field would be seen."""
        bottom = self.frame.get_insets()[2] if self.frame is not None else metrics.GESTURE_BAR
        width, height = self._screen()
        if getattr(self.host, "insets", None) is not None:      # the shell's: its parent keeps its height
            bottom = self.host.insets[2]
            height -= self.host.covered()
        low = self.frame is not None and self.frame.low()
        self.foot.set_no_show_all(low)
        self.foot.set_visible(not low)
        self.foot.set_margin_bottom(bottom + (metrics.SMALL if self.foot.get_children() else 0))
        style = self.body.get_style_context()
        sides = style.get_padding(style.get_state())
        inside = width - sides.left - sides.right           # as it wraps on the screen, not as it would like to
        others = sum(w.get_preferred_height_for_width(inside)[1] for w in self.body.get_children()
                     if w is not self.scroller and w.get_visible()) + sides.top + sides.bottom
        room = max(56 if low else 96, height - (metrics.STATUS_BAR if low else KEEP) - others)
        if self.scroller.get_max_content_height() != room:
            if self.scroller.get_min_content_height() > room:
                self.scroller.set_min_content_height(-1)
            self.scroller.set_max_content_height(room)

    # -- the finger
    def _head_dragged(self, gesture, dx, dy):
        if self.dismiss and dy > metrics.SLOP and dy > abs(dx):
            claim(gesture)
            self.host.follow(gesture, metrics.SLOP, dy)

    def _pull(self, dy):
        """The content is at its top and is pulled further down."""
        self.host.follow(self.scroller.kinetic.drag, metrics.SLOP, dy)


class _OwnWindow:
    """The sheet as a window of its own, moved by the compositor."""

    def __init__(self, sheet):
        self.sheet = sheet
        self.window = w = self.make()
        w.set_decorated(False)
        w.set_app_paintable(True)
        visual = w.get_screen().get_rgba_visual()
        if visual is not None:
            w.set_visual(visual)
        add_class(w, "km-sheet-window", "km-window")
        w.kite_at_foot = True
        win.never_pale(w)
        self.belong()
        w.add(sheet.body)
        w.set_title(sheet.title_label.get_text())
        self.motion = motion.Motion(w)
        self.motion.role("sheet")
        self.motion.dismiss("all" if sheet.dismiss else "back")
        self.motion.on_dismissed = sheet.dismissed
        w.connect("delete-event", lambda *_: sheet.dismissed("back") or True)
        w.connect("key-press-event", self._key)
        self.size, self.links = None, []
        w.connect_after("check-resize", lambda *_: self._fit())
        self._fit()

    def make(self):
        return Gtk.Window(type=Gtk.WindowType.TOPLEVEL)

    def belong(self):
        if self.sheet.parent is not None:
            self.window.set_transient_for(self.sheet.parent)
            self.window.set_modal(True)

    def _fit(self):
        """As high as the content is at the screen's width, also when that
        changes. (By itself GTK takes the height of a narrow column of words, and
        keeps the first one.)"""
        width = self.sheet._screen()[0]
        self.window.set_size_request(width, -1)     # else GTK's least height is that of the narrowest column
        size = (width, self.sheet.body.get_preferred_height_for_width(width)[1])
        if size != self.size:
            self.size = size
            self.window.set_default_size(*size)
            self.window.resize(*size)

    def _key(self, _w, event):
        if event.keyval in (Gdk.KEY_Escape, Gdk.KEY_Back):
            self.sheet.dismissed("back")
            return True
        return False

    def show(self):
        self._fit()
        self.window.show()

    def cover(self, _covered):
        """The compositor hides a sheet under a sheet by itself."""

    def follow(self, gesture, already, dy):
        """The compositor takes the finger, and the touch is cancelled. An app that stalled asks too late: the finger has
        lifted already, nobody takes it, and it is for us to say what becomes of the sheet."""
        if self.links:
            return
        speed = curves.Speed()

        def moved(_gesture, _dx, way):
            speed.add(GLib.get_monotonic_time() / 1e6, way)

        def over(*_):
            for link in self.links:
                gesture.disconnect(link)
            self.links = []

        def lifted(_gesture, _dx, way):
            over()
            end = curves.projected(way - already, speed.value(GLib.get_monotonic_time() / 1e6))
            if end > self.window.get_allocated_height() / 2:
                self.sheet.dismissed("drag")
        moved(gesture, 0, dy)
        self.links = [gesture.connect("drag-update", moved), gesture.connect("drag-end", lifted), gesture.connect("cancel", over)]
        self.motion.follow_finger()

    def hide(self, gone, _reason):
        self.window.hide()

        def later():
            gone()
            self.window.destroy()
            return False
        GLib.idle_add(later)


OwnWindow = _OwnWindow                          # what the shell's are made from


class _InWindow:
    """The sheet in the app's own window, over a dimmed page (no plug-in)."""
    RISE = metrics.WIDE

    def __init__(self, sheet):
        self.sheet = sheet
        self.frame = sheet.frame
        self.window = sheet.parent
        self.offset = self.RISE
        self.stop = None
        self.scrim = Gtk.EventBox()
        add_class(self.scrim, "km-scrim")
        set_name(self.scrim, "Close")
        self.scrim.connect("button-press-event", lambda *_: sheet.dismissed("outside") or True)
        self.scrim.connect("touch-event", self._touched)
        self.holder = Gtk.EventBox()             # a window of its own: taps on the sheet stay in it
        self.holder.set_visible_window(False)
        self.holder.set_valign(Gtk.Align.END)
        self.holder.add(sheet.body)
        self.holder.connect("button-press-event", lambda *_: True)
        self.speed = curves.Speed()
        self.start = None

    def _touched(self, _w, event):
        if event.type == Gdk.EventType.TOUCH_END:
            self.sheet.dismissed("outside")
        return True

    def _place(self, layers, child, rect):
        if child is not self.holder:
            return False
        area = layers.get_allocation()
        height = min(self.holder.get_preferred_height_for_width(area.width)[1], area.height - KEEP)
        rect.x, rect.y = 0, area.height - height + int(self.offset)
        rect.width, rect.height = area.width, height
        return True

    def _move(self, offset):
        self.offset = max(0, offset)
        self.frame.layers.queue_allocate()
        self.frame.layers.queue_draw()

    def show(self):
        layers = self.frame.layers
        self.handler = layers.connect("get-child-position", self._place)
        layers.add_overlay(self.scrim)
        layers.add_overlay(self.holder)
        self.frame.base.covered = True
        self.focus = self.window.get_focus()
        self.scrim.show()
        self.holder.show()
        self.sheet.body.child_focus(Gtk.DirectionType.TAB_FORWARD)
        self._run(self.RISE, 0, 0.0, 1.0, metrics.QUICK)

    def _run(self, start, end, faint, full, ms, done=None):
        if self.stop:
            self.stop()

        def step(t):
            for part in (self.scrim, self.holder):      # the page darkens with it, not in one step before it
                part.set_opacity(faint + (full - faint) * t)
            self._move(start + (end - start) * t)
        self.stop = metrics.animate(self.window, ms, step, done)

    def cover(self, covered):
        self.holder.set_visible(not covered)
        self.scrim.set_visible(not covered)

    def follow(self, gesture, already, dy):
        """The finger has come dy down, already of it before the sheet had to follow."""
        if self.start is not None:
            return
        # On the screen, not on the sheet: the gesture's own way shrinks again by what the sheet has moved under the
        # finger, and the sheet jumped to and fro
        self.start = self._finger(gesture) - dy + already
        self.speed = curves.Speed()
        self.links = [gesture.connect("drag-update", self._pulled), gesture.connect("drag-end", self._let_go),
                      gesture.connect("cancel", lambda g, _s: self._let_go(g, 0, 0))]
        # When the app stalled, the whole pull can come as this one movement, with nothing after it but the end
        self._pulled(gesture, 0, dy)

    @staticmethod
    def _finger(gesture):
        return gesture.get_last_event(gesture.get_last_updated_sequence()).get_root_coords()[-1]

    def _pulled(self, gesture, _dx, _dy):
        y = self._finger(gesture)
        self.speed.add(when(gesture), y)
        self._move(y - self.start)

    def _let_go(self, gesture, _dx, _dy):
        for link in self.links:
            gesture.disconnect(link)
        self.start = None
        height = self.holder.get_allocated_height()
        end = curves.projected(self.offset, self.speed.value(when(gesture)))
        if end > height / 2:
            self.sheet.dismissed("drag")
        else:
            self._run(self.offset, 0, 1.0, 1.0, 180)

    def hide(self, gone, reason):
        def done():
            layers = self.frame.layers
            layers.disconnect(self.handler)
            self.scrim.destroy()
            gone()
            self.holder.destroy()
            if not self.frame.sheets:
                self.frame.base.covered = False
            if self.focus is not None and self.focus.get_mapped():
                self.focus.grab_focus()
        self.scrim.set_sensitive(False)         # it goes with the sheet, and is not asked again
        further = self.holder.get_allocated_height() if reason == "drag" else self.offset + self.RISE
        self._run(self.offset, further, 1.0, 0.0, 120, done)


# ------------------------------------------------------ ready-made ones --
class ActionSheet(Sheet):
    """What can be done with one thing. ACTIONS: (icon, words, callback[, how])
    with HOW "danger", "off" (stays, greyed) or None; a None between them
    starts a new group. The callback runs once the sheet closes."""

    def __init__(self, parent, title, actions, text=None):
        super().__init__(parent, title, text=text)
        groups = [[]]
        for action in actions:
            if action is None:
                groups.append([])
            else:
                groups[-1].append(action)
        for group in groups:
            if not group:
                continue
            card = Card()
            for action in group:
                icon, words, callback = action[:3]
                how = action[3] if len(action) > 3 else None
                row = Row(words, icon=icon, on_activate=lambda c=callback: self._do(c), chevron=False,
                          destructive=how == "danger")
                row.set_sensitive(how != "off")
                card.add_row(row)
            self.add(card)

    def _do(self, callback):
        self.close()
        if callback:
            GLib.idle_add(lambda: callback() and False)


def choose(parent, title, items, active=None, on_choice=None):
    """One of ITEMS [(id, words[, second line])]; ON_CHOICE(id) for another
    one than ACTIVE."""
    sheet = Sheet(parent, title)
    card = Card()

    def pick(item_id):
        sheet.close(item_id)
        if on_choice and item_id != active:
            GLib.idle_add(lambda: on_choice(item_id) and False)
    chosen = None
    for item in items:
        on = item[0] == active
        tick = icon_image("object-select-symbolic")
        add_class(tick, "km-tick")
        tick.set_opacity(1.0 if on else 0.0)
        row = Row(item[1], item[2] if len(item) > 2 else None, control=tick,
                  on_activate=lambda i=item[0]: pick(i), chevron=False)
        set_name(row, item[1] + (", chosen" if on else ""))
        if on:
            add_class(row, "km-chosen")
            chosen = row
        card.add_row(row)
    sheet.add(card)
    sheet.open()
    if chosen is not None:
        GLib.idle_add(lambda: chosen.get_mapped() and win.reveal(chosen) and False)
    return sheet


def _buttons(*buttons):
    """Two buttons side by side when their words fit, else one over the other
    with the main one first."""
    half = (metrics.SCREEN[0] - 2 * metrics.MARGIN - metrics.GAP) // 2
    beside = all(b.get_preferred_width()[1] <= half and b.words.get_layout().get_pixel_size()[0] < half - 40
                 for b in buttons)
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if beside else Gtk.Orientation.VERTICAL, spacing=metrics.GAP,
                  homogeneous=beside)
    for button in buttons if beside else reversed(buttons):
        box.pack_start(button, True, True, 0)
    return box


def confirm(parent, title, text=None, ok="OK", cancel="Cancel", danger=False, destructive=False):
    """Ask, for what cannot be undone; True when the person agreed. (What can
    be undone is done, and window.snack(..., undo=...) offers the way back.)"""
    sheet = Sheet(parent, title, close_button=False, text=text)
    sheet.set_foot(_buttons(BigButton(cancel, lambda: sheet.close(False), kind="plain"),
                            BigButton(ok, lambda: sheet.close(True), kind="danger" if danger or destructive else "main")))
    return bool(sheet.run())


def message(parent, title, text=None, error=False, ok="OK"):
    """Say something that must be read."""
    sheet = Sheet(parent, title, close_button=False, text=text)
    sheet.set_foot(BigButton(ok, lambda: sheet.close(True)))
    sheet.run()


def ask_text(parent, title, text=None, value="", ok="OK", placeholder=None, password=False, multiline=False,
             purpose=None, select=-1):
    """Ask for a line of text (MULTILINE: several); None when it was put away. SELECT: so many letters of VALUE
    are chosen, for what is typed to take their place (a file's name without its ending); -1 all."""
    sheet = Sheet(parent, title, close_button=False, text=text)
    if multiline:
        view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        for side in ("left", "right", "top", "bottom"):
            getattr(view, "set_%s_margin" % side)(metrics.MARGIN)
        view.get_buffer().set_text(value or "")
        entry = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        entry.set_size_request(-1, 144)
        entry.add(view)
        kiteui.lines_field(entry, view)
        focus = view

        def read():
            buf = view.get_buffer()
            return buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
    else:
        from .widgets import Field
        field = Field("", value or "", placeholder, "password" if password else purpose, enter=ok if len(ok) <= 6 else "Done")
        field.name_label.set_no_show_all(True)
        entry, focus, read = field, field.entry, field.get_text
        focus.connect("activate", lambda *_: sheet.close(read()))
    set_name(focus, title)
    sheet.add(entry)
    sheet.set_foot(_buttons(BigButton("Cancel", lambda: sheet.close(), kind="plain"),
                            BigButton(ok, lambda: sheet.close(read()))))
    sheet.open()
    focus.grab_focus()
    ask_keyboard("Show")                        # a question for words: there is nothing else to do here
    if not multiline and value:
        focus.select_region(0, select)
    return sheet.run()


# ------------------------------------------------------- menus of GTK's --
def _walk(widget, visit):
    visit(widget)
    if isinstance(widget, Gtk.Container):
        widget.forall(lambda child: _walk(child, visit))


def words_in(widget):
    """The first words in a row, an entry or a button."""
    if isinstance(widget, Gtk.MenuItem) and widget.get_label():
        return widget.get_label().replace("_", "", 1) if widget.get_use_underline() else widget.get_label()
    found = []

    def visit(w):
        if isinstance(w, Gtk.Label) and w.get_visible() and w.get_text() and \
                not w.get_style_context().has_class("kite-menu-key"):
            found.append(w.get_text())
    _walk(widget, visit)
    return found[0] if found else ""


def icon_in(widget):
    """The name of the first icon in WIDGET, or None."""
    found = []

    def visit(w):
        if isinstance(w, Gtk.Image) and w.get_storage_type() == Gtk.ImageType.ICON_NAME and w.get_icon_name()[0]:
            found.append(w.get_icon_name()[0])
    _walk(widget, visit)
    return found[0] if found else None


def menu_sheet(menu, parent=None, title=None):
    """The entries of the Gtk.Menu MENU as a sheet: the same callbacks run.
    An entry with a menu of its own opens that as the next sheet."""
    attached = menu.get_attach_widget()
    parent = parent or attached
    parts = [item for item in menu.get_children() if item.get_visible() or not item.get_no_show_all()]
    sheet = Sheet(parent, title or menu_title(attached))
    menu.emit("show")
    card = None

    def pick(item):
        sheet.close(True)
        if item.get_submenu() is not None:
            GLib.idle_add(lambda: menu_sheet(item.get_submenu(), parent, words_in(item)) and False)
        else:
            GLib.idle_add(lambda: item.activate() and False)
    for item in parts:
        if isinstance(item, Gtk.SeparatorMenuItem):
            card = None
            continue
        words = words_in(item)
        if not words:
            continue
        if card is None:
            card = Card()
            sheet.add(card)
        icon, tick = icon_in(item), None
        if isinstance(item, Gtk.CheckMenuItem):
            tick = add_class(icon_image("object-select-symbolic"), "km-tick")
            tick.set_opacity(1.0 if item.get_active() else 0.0)
        row = Row(words, icon=icon, control=tick, on_activate=lambda i=item: pick(i),
                  chevron=item.get_submenu() is not None)
        row.set_sensitive(item.get_sensitive())
        card.add_row(row)
    sheet.on_closed = lambda _reason: menu.emit("deactivate")
    return sheet.open()


def menu_title(widget):
    if widget is None:
        return ""
    title = widget.get_accessible().get_name() or widget.get_tooltip_text() or ""
    return title if len(title) < 60 else ""
