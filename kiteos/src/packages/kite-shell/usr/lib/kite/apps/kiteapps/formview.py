"""The fields of a PDF's form on Preview's pages, and the marks that can be moved there (words, signatures). GTK.

The page draws the fields as a soft tint; only the one that is being filled in is a control of GTK's own, laid over
its place: that makes 300 fields on a page no slower than none, and yet typing, the on-screen keyboard, a finger, the
keyboard alone and a screen reader find what they are used to. When it goes, it stays to be seen until the worker
thread has drawn the page with the new value (a "ghost"): the words do not blink. Nothing here runs by itself."""
import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Atk", "1.0")
from gi.repository import Atk, Gdk, GLib, Gtk, Pango  # noqa: E402

import kiteui  # noqa: E402

from . import pdfform, preview as pv  # noqa: E402

HANDLE = 5.0                        # pixels: a corner to pull a mark by
REACH = 14                          # pixels around it that take a finger or the pointer
NEAR = 6                            # pixels beside a small field that still mean it
STEP, BIG = 2.0, 1.06               # an arrow key moves a mark by so many points, or makes it so much larger
CONTROL_MOST = 60000                # letters a control is given (0.2 s; an entry takes 65,535 and cuts the rest off)
BATCH = 1000                        # lines of a list that are made at a time
PIECE = 20000                       # letters of a longer text that are shown at a time
SIGN_WIDTH = 160.0                  # points: a signature that has no box to fit


class Live:
    """The control over the field, or the words on the page, being filled in."""

    def __init__(self, pos, widget, entry, start, field=None):
        self.pos, self.widget, self.entry, self.start, self.field = pos, widget, entry, start, field
        self.typing = False                 # the last change goes on: the next letter is part of the same step
        self.before = start if isinstance(start, str) else ""
        self.set = lambda value: None       # shows VALUE in the control
        self.mark = None                    # words on the page: their number among the annotations, None until there are any
        self.placed = 0                     # the handler that waits for the control to have its place
        self.rect = None                    # its place on the page, when asked


class Choices(Gtk.TreeView):
    """The options of a drop-down or a list. Drawn as they are scrolled: there may be 30,000. In one that takes SEVERAL a
    click or Space adds and takes away, and the arrows only move. WRAP: the widest it should be; a longer option goes on in
    the next line there, unless there are too many to measure."""

    def __init__(self, options, chosen, several, wrap):
        super().__init__(headers_visible=False, enable_search=False)
        self.options, self.busy, store = options, False, Gtk.ListStore(str)
        words = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END)
        column = Gtk.TreeViewColumn("", words, text=0)
        longest = max(options, key=len, default="")[:400]
        self.wanted = min(wrap, self.create_pango_layout(longest).get_pixel_size()[0] + 36) if wrap else 0
        if wrap and self.wanted == wrap and len(options) <= 300:
            words.set_properties(ellipsize=Pango.EllipsizeMode.NONE, wrap_width=wrap - 30, wrap_mode=Pango.WrapMode.WORD_CHAR)
        else:
            column.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
        self.append_column(column)
        if column.get_sizing() == Gtk.TreeViewColumnSizing.FIXED:
            self.set_fixed_height_mode(True)
        self.set_model(store)
        self._more(BATCH)
        self.work = GLib.idle_add(self._rest, priority=GLib.PRIORITY_LOW) if len(options) > BATCH else 0
        self.connect("destroy", self._gone)
        self.several, self.changed = several, None
        self.choice = self.get_selection()
        self.choice.set_mode(Gtk.SelectionMode.MULTIPLE if several else Gtk.SelectionMode.SINGLE if not wrap else Gtk.SelectionMode.BROWSE)
        self.show_chosen(chosen)
        self.choice.connect("changed", self._changed)
        self.connect("button-press-event", self._press)
        self.connect("key-press-event", self._key)

    def _more(self, upto):
        """The lines up to number UPTO at least."""
        store = self.get_model()
        for option in self.options[len(store):upto]:
            store.append((" ".join(option.split("\n"))[:400] or " ",))

    def _rest(self):
        """The other lines, a batch at a time while nothing else is to be done."""
        self._more(len(self.get_model()) + BATCH)
        self.work = self.work if len(self.get_model()) < len(self.options) else 0
        return self.work != 0

    def _gone(self, _view):
        if self.work:
            GLib.source_remove(self.work)
            self.work = 0

    def chosen(self):
        return tuple(path.get_indices()[0] for path in self.choice.get_selected_rows()[1])

    def show_chosen(self, chosen):
        busy, self.busy = self.busy, True
        self.choice.unselect_all()
        self._more(max(chosen, default=-1) + 1)
        for n in chosen:
            self.choice.select_path(Gtk.TreePath(n))
        self.busy = busy

    def go(self, n, choose=True):
        """The keyboard to line N; CHOOSE: that is a choice, too."""
        if not 0 <= n < len(self.options):
            return
        self._more(n + 1)
        kept, self.busy = self.chosen(), not choose or self.busy
        self.set_cursor(Gtk.TreePath(n), None, False)
        if not choose:
            self.show_chosen(kept)
        self.busy = False
        self.scroll_to_cell(Gtk.TreePath(n), None, False, 0, 0)

    def turn(self, n):
        """Add line N to what is chosen, or take it away."""
        self.go(n, False)
        path = Gtk.TreePath(n)
        (self.choice.unselect_path if self.choice.path_is_selected(path) else self.choice.select_path)(path)

    def _changed(self, _selection):
        if not self.busy and self.changed is not None:
            self.changed(self.chosen())

    def _press(self, _view, event):
        at = self.get_path_at_pos(int(event.x), int(event.y)) if event.window == self.get_bin_window() else None
        if not self.several or event.button != 1 or at is None:
            return False
        self.grab_focus()
        if event.type == Gdk.EventType.BUTTON_PRESS:
            self.turn(at[0].get_indices()[0])
        return True

    def _key(self, _view, event):
        if not self.several or event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK):
            return False
        path = self.get_cursor()[0]
        now, last = path.get_indices()[0] if path else 0, len(self.options) - 1
        if event.keyval in (Gdk.KEY_space, Gdk.KEY_KP_Space, Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.turn(now)
            return True
        to = {Gdk.KEY_Up: now - 1, Gdk.KEY_KP_Up: now - 1, Gdk.KEY_Down: now + 1, Gdk.KEY_KP_Down: now + 1, Gdk.KEY_Home: 0,
              Gdk.KEY_End: last, Gdk.KEY_Page_Up: now - 10, Gdk.KEY_Page_Down: now + 10}.get(event.keyval)
        if to is None:
            return False
        self.go(max(0, min(last, to)), False)
        return True


class Layer:
    def __init__(self, win, view, over):
        self.win, self.view, self.over = win, view, over
        self.live, self.ghosts, self.busy = None, [], False
        self.chosen = None                  # the mark that is chosen: its number among the annotations
        self.down = None                    # what the button or the finger went down on
        self.moving = None                  # the chosen mark's rectangle while it is moved
        over.connect("get-child-position", self._place)
        view.area.set_has_tooltip(True)
        view.area.connect("query-tooltip", self._tooltip)

    def watch(self, above):
        """A finger scrolls the page: GTK's scrolled window takes each touch before the page sees it. ABOVE it, this
        looks where the finger comes down: on the chosen mark it moves the mark."""
        self.finger = Gtk.GestureDrag(widget=above, touch_only=True, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self.finger.connect("begin", self._finger_down, above)

    def _finger_down(self, gesture, sequence, above):
        on, x, y = gesture.get_point(sequence)
        spot = above.translate_coordinates(self.view.area, int(x), int(y)) if on and self.chosen is not None else None
        pos = self.view.page_at(*spot) if spot else None
        self.view.set_kinetic_scrolling(not (pos is not None and (
            self.corner_at(pos, *spot) is not None or self.mark_at(pos, self.view.to_page(pos, *spot)) == self.chosen)))

    # ------------------------------------------------------ what is where --
    def form(self, src):
        return self.win.sources[src]["form"] if src < len(self.win.sources) else None

    def fields(self, pos):
        pages = self.win.pdf_pages()
        if not 0 <= pos < len(pages):
            return ()
        src, idx, _rot = pages[pos]
        form = self.form(src)
        return form.pages.get(idx, ()) if form else ()

    def any(self):
        return any(s["form"] and s["form"].groups for s in self.win.sources)

    def field_at(self, pos, point):
        """The field at POINT of a page, or the nearest one within a few pixels: a check box is small."""
        reach, best = NEAR / self.view.page_scale(pos), None
        for f in self.fields(pos):
            x, y, w, h = f.area
            far = max(x - point[0], point[0] - x - w, y - point[1], point[1] - y - h, 0)
            if far <= reach and (best is None or far < best[0]):
                best = (far, f)
        return best[1] if best else None

    def seen(self, pos, rect):
        """A rectangle of the page -> the same on the page as the person has turned it."""
        w, h, rot = self.view.page_dims(pos)
        x, y, rw, rh = rect
        a, b = pv.rotate_point(x, y, rot, w, h), pv.rotate_point(x + rw, y + rh, rot, w, h)
        return min(a[0], b[0]), min(a[1], b[1]), abs(a[0] - b[0]), abs(a[1] - b[1])

    def unseen(self, pos, rect):
        w, h, rot = self.view.page_dims(pos)
        x, y, rw, rh = rect
        a, b = pv.unrotate_point(x, y, rot, w, h), pv.unrotate_point(x + rw, y + rh, rot, w, h)
        return min(a[0], b[0]), min(a[1], b[1]), abs(a[0] - b[0]), abs(a[1] - b[1])

    def pixels(self, pos, rect):
        """A rectangle of the page -> its place on the drawing area."""
        x, y, w, h = self.seen(pos, rect)
        px, py = self.view.layout[pos][:2]
        k = self.view.page_scale(pos)
        return px + x * k, py + y * k, w * k, h * k

    def reveal(self, pos, rect):
        """Scroll as little as needed for RECT to be seen."""
        if pos >= len(self.view.layout):
            return
        x, y, w, h = self.pixels(pos, rect)
        for adj, at, size in ((self.view.get_vadjustment(), y, h), (self.view.get_hadjustment(), x, w)):
            page, now = adj.get_page_size(), adj.get_value()
            edge = min(40, max(0, (page - size) / 2.0))
            if at - edge < now:
                adj.set_value(max(adj.get_lower(), at - edge))
            elif at + size + edge > now + page:
                adj.set_value(min(adj.get_upper() - page, at + min(size, page) + edge - page))

    def _tooltip(self, _area, x, y, _keyboard, tip):
        pos = self.view.page_at(x, y)
        if pos is None or self.win.slideshow_on:
            return False
        f = self.field_at(pos, self.view.to_page(pos, x, y))
        if f is None:
            return False
        words = f.words()
        if f.unsure:
            words += "\nPreview is not sure what this field is. Fill it in with another program."
        elif f.worked_out:
            words += "\nOther programs work this out. Type it in yourself."
        elif f.readonly:
            words += "\nIt cannot be changed."
        elif f.required:
            words += "\nIt has to be filled in."
        elif f.password:
            words += "\nWhat is typed here is kept in the PDF: whoever has the file can read it."
        tip.set_text(words)
        return True

    # ------------------------------------------------------------ values --
    def value(self, field):
        return self.win.pdf_values().get((field.src, field.group), field.value)

    def shown_values(self):
        """What the page is drawn with: a field that a control covers keeps what it had, so that the page is not
        drawn again with each letter."""
        values, live = self.win.pdf_values(), self.live
        if live is None or live.field is None or live.field.kind in ("check", "radio", "sign"):
            return values
        key = (live.field.src, live.field.group)
        if values.get(key, live.field.value) == live.start:
            return values
        values = dict(values)
        if live.start == live.field.value:
            values.pop(key, None)
        else:
            values[key] = live.start
        return values

    def page_values(self, values, src, idx):
        """Those of VALUES that a page shows, as part of the key of its picture."""
        form = self.form(src)
        if not form or not values:
            return ()
        groups = {f.group for f in form.pages.get(idx, ())}
        return tuple(sorted(((g, v) for (s, g), v in values.items() if s == src and g in groups), key=lambda i: i[0]))

    def fill(self, field, value, more=False):
        """The value of a field; MORE: a letter more of the same word, one step for Undo."""
        values, key = dict(self.win.pdf_values()), (field.src, field.group)
        if value == field.value:
            values.pop(key, None)
        else:
            values[key] = value
        self.win.push_pdf(values=values, amend=more)

    def _typed(self, text, put):
        """TEXT is in the control now. PUT(text, more) keeps it. Undo goes back a word at a time."""
        live = self.live
        if self.busy or live is None:
            return
        less = len(text) < len(live.before)
        more = live.typing and less == (live.typing == "less")
        added = text[len(live.before):] if text.startswith(live.before) else ""
        live.before = text
        put(text, more)
        live.typing = False if added[-1:].isspace() else "less" if less else "more"

    def sync(self):
        """After Undo and Redo, and when the pages were changed: the control shows what there is now."""
        live = self.live
        self.chosen = None if self.chosen is not None and self.chosen >= len(self.win.pdf_annots()) else self.chosen
        if live is None:
            return
        live.typing = False
        if live.field is not None:
            pages = self.win.pdf_pages()
            if live.pos >= len(pages) or pages[live.pos][:2] != (live.field.src, live.field.page):
                self.leave()
                return
            value = self.value(live.field)
        else:
            annots = self.win.pdf_annots()
            if live.mark is None or live.mark >= len(annots) or annots[live.mark][2][0] != "text":
                self.leave()
                return
            value = annots[live.mark][2][3]
        self.busy = True
        live.set(value)
        self.busy = False
        live.before = value if isinstance(value, str) else ""

    # ------------------------------------------------------- the control --
    def _place(self, _over, child, allocation):
        at = getattr(child, "kite_at", None)
        rect = at() if at is not None else None
        if rect is None:
            return False
        least = child.get_preferred_size()[0]
        x, y, w, h = rect
        if h < least.height:                    # a very small page: large enough to type in, over the field's middle
            y, h = y - (least.height - h) / 2.0, least.height
        allocation.x, allocation.y = int(round(x)), int(round(y))
        allocation.width, allocation.height = max(int(round(w)), least.width), int(round(h))
        return True

    def _show(self, live, rect):
        """Lay LIVE's control over RECT() of its page and give it the keyboard."""
        def at():
            if live.pos >= len(self.view.layout):
                return None
            x, y, w, h = self.pixels(live.pos, rect())
            field = live.field
            if field is not None and field.kind in ("text", "combo", "list") and \
                    (field.turn + self.view.page_dims(live.pos)[2]) % 180:
                # its words stand on their side: one types level all the same, over the page beside it
                w, h = h, w
                x = max(0, min(x, self.view.area.get_allocated_width() - w))
            return x, y, w, h
        live.widget.kite_at = at
        self.live, live.rect = live, rect
        self.scaled()
        self.over.add_overlay(live.widget)
        live.widget.show_all()
        self.reveal(live.pos, rect())
        live.entry.grab_focus()

    def _look(self, widget, points, family="sans-serif", colour=(0, 0, 0)):
        """Letters as large as the page's, in its colours: a page is white in dark mode too."""
        if sum(colour) > 2.1:                       # (light words are for the dark ground that their field has)
            colour = (0, 0, 0)
        css = Gtk.CssProvider()
        widget.kite_look = (css, points, family, colour)
        todo = [widget]
        while todo:
            w = todo.pop()
            w.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_USER)
            todo += w.get_children() if isinstance(w, Gtk.Container) else []

    def scaled(self):
        """The page has another size, or a control was just made: its letters go with it."""
        look = getattr(self.live.widget, "kite_look", None) if self.live is not None else None
        if look is None:
            return
        css, points, family, colour = look
        css.load_from_data(("* { font-family: %s; font-size: %dpx; color: rgb(%d,%d,%d); caret-color: black; transition: none; } "
                            "*:selected { color: white; }" % (
                                family, max(9, round(points * self.view.page_scale(self.live.pos))),
                                *(round(c * 255) for c in colour))).encode())

    def _name(self, widget, field, role=None):
        accessible = widget.get_accessible()
        accessible.set_name(field.words())
        accessible.set_description("It has to be filled in." if field.required else "")
        if role is not None:
            accessible.set_role(role)

    def focus(self, pos, field, click=False):
        """Fill in FIELD. CLICK: it was clicked or tapped (a check box changes, a list opens)."""
        live = self.live
        if live is not None and live.field is field and live.pos == pos:
            if click:
                self._clicked(live)
            return
        self.leave(keep_focus=True)
        if not self.win.may_fill():
            return
        self.choose(None)
        make = {"check": self._button, "radio": self._button, "sign": self._sign, "combo": self._combo,
                "list": self._list}.get(field.kind, self._lines if field.multiline else self._line)
        if field.kind == "text" and len(self.value(field)) > CONTROL_MOST:
            make = self._long
        live = make(pos, field)
        self._show(live, lambda: field.area)
        self.view.area.queue_draw()
        if click:
            self._clicked(live)

    def _clicked(self, live):
        if live.field.kind in ("check", "radio"):
            self._press_button(live.field)
        elif live.field.kind == "sign":
            self.win.sign(live.pos, live.field)
        elif live.field.kind == "combo" and not live.field.editable:
            live.open()
        elif isinstance(live.entry, Gtk.Button) and live.field.kind == "text":
            self._show_long(live.field)

    @staticmethod
    def _letters(field):
        """The size of a field's letters in points."""
        h = min(field.area[2:]) if field.turn % 180 or field.area[2] < field.area[3] and not field.multiline else field.area[3]
        return field.size or (12.0 if field.multiline else min(h * 0.7, 16.0))

    def _line(self, pos, field, value=None):
        entry = Gtk.Entry(has_frame=False, visibility=not field.password, max_length=min(field.maxlen or 65535, 65535))
        kiteui.add_class(entry, "kite-form-live")
        entry.set_width_chars(1)
        entry.set_alignment(field.align / 2.0)
        value = self.value(field)
        entry.set_text(pdfform.shown(field, value))
        if field.hint:
            entry.set_placeholder_text(field.hint)
        self._look(entry, self._letters(field), field.family, field.colour)
        self._name(entry, field, Atk.Role.PASSWORD_TEXT if field.password else None)
        live = Live(pos, entry, entry, value, field)
        live.before = entry.get_text()
        live.set = lambda v: entry.set_text(pdfform.shown(field, v)) if entry.get_text() != pdfform.shown(field, v) else None
        entry.connect("changed", lambda e: self._typed(e.get_text(), lambda text, more: self.fill(
            field, text if field.kind == "text" else self._option(field, text), more)))
        entry.connect("activate", lambda *_: self.step(1))
        return live

    @staticmethod
    def _option(field, text):
        """What a drop-down that takes words of one's own has with TEXT in it."""
        return field.options.index(text) if text in field.options else text or None

    def _text_view(self, text, changed):
        view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        view.get_buffer().set_text(text)

        def typed(buf):
            changed(buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False))
        view.get_buffer().connect("changed", typed)
        return view

    @staticmethod
    def _set_lines(view, text):
        buf = view.get_buffer()
        if buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False) != text:
            buf.set_text(text)

    def _lines(self, pos, field):
        value = self.value(field)

        def changed(text):
            if field.maxlen and len(text) > field.maxlen:
                self._set_lines(view, text[:field.maxlen])      # (comes here again)
                return
            self._typed(text, lambda t, more: self.fill(field, t, more))
        view = self._text_view(value, changed)
        view.set_left_margin(2)
        view.set_right_margin(2)
        view.set_justification((Gtk.Justification.LEFT, Gtk.Justification.CENTER, Gtk.Justification.RIGHT)[field.align])
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, min_content_height=10)
        kiteui.add_class(scroller, "kite-form-live")
        scroller.add(view)
        self._look(scroller, self._letters(field), field.family, field.colour)
        self._name(view, field)
        live = Live(pos, scroller, view, value, field)
        live.set = lambda v: self._set_lines(view, v)
        return live

    def _button(self, pos, field):
        """A check box or radio button: the page shows it, this has the focus and says what it is."""
        button = Gtk.ToggleButton()
        kiteui.add_class(button, "kite-form-live", "kite-form-button")
        button.set_active(self._on(field))
        self._name(button, field, Atk.Role.RADIO_BUTTON if field.kind == "radio" else Atk.Role.CHECK_BOX)
        live = Live(pos, button, button, self.value(field), field)
        live.set = lambda _v: button.set_active(self._on(field))

        def toggled(_b):
            if not self.busy:
                self._press_button(field)
        button.connect("toggled", toggled)
        return live

    def _on(self, field):
        return self.form(field.src).is_on(field, self.value(field))

    def _press_button(self, field):
        on = self._on(field)
        if not (on and field.kind == "radio" and field.keep_one):
            self.fill(field, 0 if on else field.id)
        self.sync()

    def _sign(self, pos, field):
        button = Gtk.Button()
        kiteui.add_class(button, "kite-form-live", "kite-form-button")
        self._name(button, field)
        button.get_accessible().set_description("Sign here")
        button.connect("clicked", lambda *_: self.win.sign(pos, field))
        return Live(pos, button, button, None, field)

    def _combo(self, pos, field):
        value = self.value(field)
        if field.editable:
            live = self._line(pos, field)
            entry = live.widget
            entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "pan-down-symbolic")
            entry.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, "Choose (Alt+Down)")
            entry.connect("icon-press", lambda *_: live.open())
        else:
            entry = Gtk.Button()
            kiteui.add_class(entry, "kite-form-live", "kite-form-combo")
            row = Gtk.Box(spacing=2)
            words = Gtk.Label(xalign=field.align / 2.0, ellipsize=Pango.EllipsizeMode.END, label=pdfform.shown(field, value))
            row.pack_start(words, True, True, 0)
            row.pack_end(Gtk.Image.new_from_icon_name("pan-down-symbolic", Gtk.IconSize.MENU), False, False, 0)
            entry.add(row)
            live = Live(pos, entry, entry, value, field)
            self._look(entry, self._letters(field), field.family, field.colour)
            self._name(entry, field, Atk.Role.COMBO_BOX)

            def show(v):
                words.set_text(pdfform.shown(field, v))
                entry.get_accessible().set_name("%s: %s" % (field.words(), pdfform.shown(field, v) or "nothing chosen"))
            live.set = show
            show(value)
            entry.connect("clicked", lambda *_: live.open())
        live.open = lambda: self._options(live)
        return live

    def _options(self, live):
        """The list of a drop-down."""
        field, pop = live.field, Gtk.Popover(relative_to=live.widget, position=Gtk.PositionType.BOTTOM)
        kiteui.add_class(pop, "kite-menu")
        now = self.value(field)
        view = Choices(field.options, (now,) if isinstance(now, int) else (), False, 360)
        kiteui.add_class(view, "kite-form-options")
        view.get_accessible().set_name(field.words())
        view.set_activate_on_single_click(True)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True)
        scroller.set_max_content_height(max(90, min(320, self.win.get_child().get_allocated_height() // 2 - 40)))
        view.set_size_request(max(min(280, live.widget.get_allocated_width()), view.wanted), -1)
        scroller.add(view)
        pop.add(scroller)

        def activated(_view, path, _column):
            pop.popdown()
            self.choose_option(live, path.get_indices()[0])

        def letter(_view, event):
            at = view.get_cursor()[0]
            n = self._begins(field, event, at.get_indices()[0] if at else -1)
            if n is None:
                return False
            view.go(n)
            return True
        view.connect("row-activated", activated)
        view.connect("key-press-event", letter)
        pop.connect("closed", lambda p: GLib.idle_add(lambda: (p.destroy(), False)[1]))
        scroller.show_all()
        pop.popup()
        view.grab_focus()
        GLib.idle_add(lambda: (view.go(now if isinstance(now, int) else 0), False)[1], priority=GLib.PRIORITY_LOW)    # (once it has its size)

    @staticmethod
    def _begins(field, event, now):
        """The next option that begins with the letter that was typed."""
        sign = chr(Gdk.keyval_to_unicode(event.keyval) or 0)
        if not sign.isalnum() or event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK):
            return None
        count = len(field.options)
        return next((n % count for n in range(now + 1, now + 1 + count) if field.options[n % count].lower().startswith(sign.lower())), None)

    def choose_option(self, live, n):
        if self.live is live and 0 <= n < len(live.field.options):
            self.fill(live.field, n)
            self.sync()
            live.entry.grab_focus()

    def _list(self, pos, field):
        value = self.value(field)
        view = Choices(field.options, value, field.several, 0)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, min_content_height=10)
        kiteui.add_class(scroller, "kite-form-live", "kite-form-list")
        scroller.add(view)
        scroller.show_all()
        self._look(scroller, self._letters(field), field.family, field.colour)
        self._name(view, field)
        view.changed = lambda chosen: self.fill(field, chosen)
        live = Live(pos, scroller, view, value, field)
        live.set = view.show_chosen
        return live

    def _long(self, pos, field):
        """A text no control can hold without stopping the window: a button that shows it a piece at a time."""
        button = Gtk.Button()
        kiteui.add_class(button, "kite-form-live", "kite-form-button")
        value = self.value(field)
        self._name(button, field)
        button.get_accessible().set_description("A long text of {:,} letters. Enter shows it.".format(len(value)))
        button.connect("clicked", lambda *_: self._show_long(field))
        return Live(pos, button, button, value, field)

    def _show_long(self, field):
        value = self.value(field)
        dialog = Gtk.Dialog(title=field.words(), transient_for=self.win, modal=True)
        for words, answer in (("Empty the field", 1), ("Copy all of it", 2)):
            dialog.add_button(words, answer)
        kiteui.add_class(dialog.add_button("Close", Gtk.ResponseType.CLOSE), "suggested-action")
        dialog.set_default_response(Gtk.ResponseType.CLOSE)
        box, area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10), dialog.get_content_area()
        box.pack_start(kiteui.label(field.words(), "kite-dialog-title", wrap=True), False, False, 0)
        box.pack_start(kiteui.label("This text has {:,} letters. More of it comes as you scroll. It is too long to be changed here."
                                    .format(len(value)), "kite-muted", wrap=True), False, False, 0)
        view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, editable=False, left_margin=8, right_margin=8, top_margin=6, bottom_margin=6)
        scroller = kiteui.lines_field(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER), view)
        scroller.set_size_request(320, 240)
        scroller.add(view)
        box.pack_start(scroller, True, True, 0)
        shown = [0]

        def more(*_):
            if shown[0] < len(value):
                view.get_buffer().insert(view.get_buffer().get_end_iter(), value[shown[0]:shown[0] + PIECE])
                shown[0] += PIECE
        scroller.connect("edge-reached", lambda _s, edge: more() if edge == Gtk.PositionType.BOTTOM else None)
        more()
        area.set_border_width(20)
        area.pack_start(box, True, True, 0)
        area.show_all()
        kiteui.dialog_look(dialog)
        answer = dialog.run()
        dialog.destroy()
        if answer == 1:
            self.leave()
            self.fill(field, "")
        elif answer == 2:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(value, -1)
            self.win.say("Text copied")

    def leave(self, keep_focus=False):
        """The control goes; what is in it is kept already."""
        live, self.live = self.live, None
        if live is None:
            return
        if live.field is not None and self.value(live.field) != live.start and not pdfform.fits(live.field, self.value(live.field)):
            self.win.say("Not all of it fits into “%s”. Only what is seen on the page is printed" % live.field.words()[:60])
        if live.field is not None and live.field.kind in ("check", "radio", "sign"):
            self._drop(live.widget)
        else:
            self.ghosts.append((live.pos, live.widget))
            self.over.set_overlay_pass_through(live.widget, True)
            GLib.timeout_add(1500, lambda: (self._drop(live.widget), False)[1])     # (once: a page that cannot be drawn)
        if not keep_focus:
            self.view.area.grab_focus()
        self.view.area.queue_draw()

    def drawn(self, pos):
        """Page POS is on the screen with all that was filled in."""
        for ghost in [g for g in self.ghosts if g[0] == pos]:
            self.ghosts.remove(ghost)
            GLib.idle_add(lambda w=ghost[1]: (self._drop(w), False)[1])

    def _drop(self, widget):
        self.ghosts = [g for g in self.ghosts if g[1] is not widget]
        if widget.get_parent() is self.over:
            self.over.remove(widget)
            self.over.queue_draw()              # (its frame was drawn beside its own place)

    def clear(self):
        """Another file, or this one opened again."""
        live, self.live = self.live, None
        for widget in [g[1] for g in self.ghosts] + ([live.widget] if live else []):
            self._drop(widget)
        self.chosen = self.down = self.moving = None

    # ------------------------------------------------- from field to field --
    def stops(self):
        """[(page's place, field)]: where Tab stops. A group of radio buttons is one stop, the arrows go through it."""
        out = []
        for pos, (src, _idx, _rot) in enumerate(self.win.pdf_pages()):
            for f in self.fields(pos) if self.win.sources[src]["may"]["fill"] else ():
                if f.readonly or f.kind == "push" or f.signed:
                    continue
                if f.kind == "radio":
                    value = self.value(f)
                    if (f.id != value) if value else f is not self.form(f.src).groups[f.group][0]:
                        continue
                out.append((pos, f))
        return out

    def step(self, delta):
        """To the next field (or the one before); False at the end: Tab goes on to the window's other controls."""
        stops, live = self.stops(), self.live
        if live is None or live.field is None:
            here = self.view.current_page()
            start = next((n for n, (pos, _f) in enumerate(stops) if pos >= here), None)
            if start is None or delta < 0:
                return False
            self.focus(*stops[start])
            return True
        now = next((n for n, (pos, f) in enumerate(stops) if pos == live.pos and (
            f is live.field or f.kind == "radio" and f.group == live.field.group)), None)
        if now is None or not 0 <= now + delta < len(stops):
            self.leave()
            return False
        self.focus(*stops[now + delta])
        return True

    def _radio(self, delta):
        """The arrows in a group of radio buttons choose, as they do everywhere."""
        live = self.live
        group = [f for f in self.form(live.field.src).groups[live.field.group] if not f.readonly]
        f = group[(group.index(live.field) + delta) % len(group)] if live.field in group else group[0]
        pos = next((p for p, (s, i, _r) in enumerate(self.win.pdf_pages()) if (s, i) == (f.src, f.page)), None)
        if pos is not None:
            self.fill(f, f.id)
            self.focus(pos, f)

    def key(self, event):
        """A key in the window. True: done here; False: it is the control's; None: the window's as ever."""
        k, live = event.keyval, self.live
        ctrl, alt = event.state & Gdk.ModifierType.CONTROL_MASK, event.state & Gdk.ModifierType.MOD1_MASK
        shift, focus = event.state & Gdk.ModifierType.SHIFT_MASK, self.win.get_focus()
        arrow = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0), Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1),
                 Gdk.KEY_KP_Left: (-1, 0), Gdk.KEY_KP_Right: (1, 0), Gdk.KEY_KP_Up: (0, -1), Gdk.KEY_KP_Down: (0, 1)}.get(k)
        if live is not None and focus is not None and (focus is live.widget or focus.is_ancestor(live.widget)):
            if k == Gdk.KEY_Escape:
                self.leave()
                return True
            if k in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab, Gdk.KEY_KP_Tab) and not ctrl:
                if live.field is None:
                    self.leave()
                    return True
                return self.step(-1 if shift or k == Gdk.KEY_ISO_Left_Tab else 1) or None
            if ctrl:
                # Ctrl+C, X, V and A are the control's, the rest the window's
                return False if Gdk.keyval_to_lower(k) in (Gdk.KEY_c, Gdk.KEY_x, Gdk.KEY_v, Gdk.KEY_a) and not shift \
                    or arrow or k in (Gdk.KEY_BackSpace, Gdk.KEY_Delete, Gdk.KEY_Home, Gdk.KEY_End, Gdk.KEY_space) else None
            kind = live.field.kind if live.field is not None else "text"
            if kind == "radio" and arrow:
                self._radio(sum(arrow))
                return True
            if kind == "combo" and arrow and arrow[1]:
                now = self.value(live.field)
                if alt or live.field.editable:
                    live.open()
                else:
                    self.choose_option(live, max(0, now + arrow[1]) if isinstance(now, int) else 0)
                return True
            if kind == "combo" and not live.field.editable:
                now = self.value(live.field)
                n = self._begins(live.field, event, now if isinstance(now, int) else -1)
                if n is not None:
                    self.choose_option(live, n)
                    return True
            if isinstance(live.entry, Gtk.Button):
                return False if k in (Gdk.KEY_space, Gdk.KEY_KP_Space, Gdk.KEY_Return, Gdk.KEY_KP_Enter) else True if arrow else None
            if k in (Gdk.KEY_Page_Up, Gdk.KEY_Page_Down) and isinstance(live.entry, Gtk.Entry):
                return None
            return False if not Gdk.KEY_F1 <= k <= Gdk.KEY_F35 else None
        if focus is not None and not ctrl and focus.get_ancestor(Gtk.Popover) is not None:
            return False                                    # an open list or menu has its own keys
        if focus is not None and focus is not self.view.area or ctrl or alt:
            return None
        if live is not None and k == Gdk.KEY_Escape:        # (a menu that closed took the keyboard from it)
            self.leave()
            return True
        if self.chosen is not None:
            if k in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete, Gdk.KEY_BackSpace):
                self.remove_mark(self.chosen)
            elif k == Gdk.KEY_Escape:
                self.choose(None)
            elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                self.edit_mark(self.chosen)
            elif arrow:
                self._nudge(arrow, shift)
            else:
                return None
            return True
        if k in (Gdk.KEY_Tab, Gdk.KEY_KP_Tab) and not shift and self.any():
            return self.step(1) or None
        return None

    # --------------------------------------------------- marks on the page --
    def marks(self, pos):
        """[(number, mark)] of the words and signatures on a page, the topmost first."""
        pages = self.win.pdf_pages()
        if not 0 <= pos < len(pages):
            return []
        return [(n, a) for n, (s, i, a) in reversed(list(enumerate(self.win.pdf_annots())))
                if (s, i) == pages[pos][:2] and a[0] in pdfform.PLACED]

    def mark_at(self, pos, point):
        reach = NEAR / self.view.page_scale(pos)
        for n, a in self.marks(pos):
            x, y, w, h = a[2][0]
            if x - reach <= point[0] <= x + w + reach and y - reach <= point[1] <= y + h + reach:
                return n
        return None

    def corner_at(self, pos, x, y):
        """Which corner of the chosen mark is under (X, Y) of the drawing area: (right?, bottom?)"""
        mark = next((a for n, a in self.marks(pos) if n == self.chosen), None)
        if mark is None:
            return None
        mx, my, w, h = self.pixels(pos, mark[2][0])
        near = min(((abs(x - (mx + w * r)) + abs(y - (my + h * b)), (r, b)) for r in (0, 1) for b in (0, 1)))
        # (a very small one is moved by its middle all the same)
        return near[1] if near[0] <= REACH and not (mx + w * 0.3 < x < mx + w * 0.7 and my + h * 0.3 < y < my + h * 0.7) else None

    def choose(self, n):
        if n != self.chosen:
            self.chosen = n
            self.view.area.queue_draw()
            self.win.update_ui()

    def _with(self, n, mark, more=False):
        annots = list(self.win.pdf_annots())
        annots[n] = annots[n][:2] + (mark,)
        self.win.push_pdf(annots=annots, amend=more)

    def menu(self, pos, point):
        """The right-click menu's lines for the mark at POINT."""
        n = self.mark_at(pos, point)
        if n is None:
            return []
        self.leave()
        self.choose(n)
        words = self.win.pdf_annots()[n][2][0] == "text"
        return ([("Change the words", lambda: self.edit_mark(n), True, "document-edit-symbolic")] if words else []) + [
            ("Delete the words" if words else "Delete the signature", lambda: self.remove_mark(n), True, "edit-delete-symbolic", "Delete"), None]

    def remove_mark(self, n):
        annots = list(self.win.pdf_annots())
        del annots[n]
        self.choose(None)
        self.win.push_pdf(annots=annots)

    def _kept_on_page(self, pos, rect):
        """RECT moved so that its middle stays on the page."""
        w, h, _rot = self.view.page_dims(pos)
        x, y, rw, rh = rect
        return min(max(x, -rw / 2.0), w - rw / 2.0), min(max(y, -rh / 2.0), h - rh / 2.0), rw, rh

    def _sized(self, mark, rect):
        """MARK in RECT, which has its proportions: words become larger with it."""
        what, turn = mark[4]
        if mark[0] == "text":
            what = round(what * rect[2] / mark[2][0][2], 2)
        return mark[:2] + ((rect,),) + (mark[3], (what, turn))

    def _nudge(self, arrow, larger):
        n = self.chosen
        s, i, mark = self.win.pdf_annots()[n]
        pos = next((p for p, page in enumerate(self.win.pdf_pages()) if page[:2] == (s, i)), None)
        if pos is None:
            return
        x, y, w, h = self.seen(pos, mark[2][0])
        if larger:
            f = BIG if arrow in ((1, 0), (0, -1)) else 1 / BIG
            w, h = max(4.0, w * f), max(4.0, w * f) * h / w
        else:
            x, y = x + arrow[0] * STEP, y + arrow[1] * STEP
        rect = self._kept_on_page(pos, self.unseen(pos, (x, y, w, h)))
        self._with(n, self._sized(mark, rect))
        self.reveal(pos, rect)

    def place_signature(self, art, colour, pos=None, field=None):
        """A signature in FIELD's box, or in the middle of what is seen of the page; it is chosen then."""
        view = self.view
        pos = view.current_page() if pos is None else pos
        src, idx, rot = self.win.pdf_pages()[pos]
        aw, ah = art[1]
        if field is not None:
            x, y, w, h = self.seen(pos, field.area)
            f = min(w / aw, h / ah) * 0.94
        else:
            px, py, pw, ph = view.layout[pos]
            k, v, a = view.page_scale(pos), view.get_vadjustment(), view.get_hadjustment()
            left, top = max(0, a.get_value() - px), max(0, v.get_value() - py)
            right, bottom = min(pw, a.get_value() + a.get_page_size() - px), min(ph, v.get_value() + v.get_page_size() - py)
            x, y, w, h = left / k, top / k, max(1, right - left) / k, max(1, bottom - top) / k
            f = min(SIGN_WIDTH / aw, SIGN_WIDTH / 2.2 / ah, w * 0.8 / aw, h * 0.8 / ah)
        rect = (x + (w - aw * f) / 2.0, y + (h - ah * f) / 2.0, aw * f, ah * f)
        rect = self._kept_on_page(pos, self.unseen(pos, rect))
        self.leave()
        self.win.push_pdf(annots=self.win.pdf_annots() + ((src, idx, ("sign", colour, (rect,), "", (art, -rot % 360))),))
        self.choose(len(self.win.pdf_annots()) - 1)
        view.area.grab_focus()
        self.reveal(pos, rect)

    # -- words --
    def write(self, pos, point, n=None):
        """Type words onto the page at POINT, or go on with those of mark N."""
        self.leave(keep_focus=True)
        if not self.win.may_mark():
            return
        colour, size, text = self.win.settings["text_colour"], float(self.win.settings["text_size"]), ""
        w, h, rot = self.view.page_dims(pos)
        x, y = pv.rotate_point(point[0], point[1], rot, w, h)
        y -= size * 0.6                                     # the click is where the line's middle comes
        if n is not None:
            mark = self.win.pdf_annots()[n][2]
            colour, text, size = mark[1], mark[3], mark[4][0]
            x, y = self.seen(pos, mark[2][0])[:2]
        width = pv.rotated_size(w, h, rot)[0]
        x = max(0.0, min(x, width - 24))
        self.choose(None)
        src, idx = self.win.pdf_pages()[pos][:2]

        def mark_of(words):
            tw, th = pdfform.text_size(words, size, width - x - 4)
            return "text", colour, (self.unseen(pos, (x, y, max(1.0, tw), th)),), words, (size, -rot % 360)

        def put(words, more):
            annots = list(self.win.pdf_annots())
            if live.mark is None and words.strip():
                live.mark = len(annots)
                annots.append((src, idx, mark_of(words)))
            elif live.mark is None:
                return
            elif words.strip():
                annots[live.mark] = (src, idx, mark_of(words))
            else:
                del annots[live.mark]
                live.mark = None
            self.win.push_pdf(annots=annots, amend=more)
            self.over.queue_resize()

        view = self._text_view(text, lambda words: self._typed(words, put))
        kiteui.add_class(view, "kite-form-live", "kite-form-words")
        view.get_accessible().set_name("Words on the page")
        self._look(view, size, pdfform.TEXT_FONT, pv.hex_to_rgb(colour))
        live = Live(pos, view, view, text)
        live.mark = n
        live.set = lambda words: self._set_lines(view, words)

        def rect():
            buf = view.get_buffer()
            words = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
            tw, th = pdfform.text_size(words or "M", size, width - x - 4)
            return self.unseen(pos, (x, y, min(width - x - 2, max(tw + size, 90.0)), th))
        self._show(live, rect)

    def about_words(self):
        """Whether the bar's colour is that of words on the page."""
        if self.live is not None and self.live.field is None or self.win.tool == "text":
            return True
        annots = self.win.pdf_annots()
        return self.chosen is not None and self.chosen < len(annots) and annots[self.chosen][2][0] == "text"

    def edit_mark(self, n):
        s, i, mark = self.win.pdf_annots()[n]
        pos = next((p for p, page in enumerate(self.win.pdf_pages()) if page[:2] == (s, i)), None)
        if mark[0] == "text" and pos is not None:
            self.write(pos, (0, 0), n)

    def recolour(self, key, value):
        """A colour or a size was chosen in the bar: for the words being typed or the chosen mark too."""
        n = self.live.mark if self.live is not None and self.live.field is None else self.chosen
        if n is None or n >= len(self.win.pdf_annots()) or key not in ("text_colour", "text_size"):
            return
        mark, live = self.win.pdf_annots()[n][2], self.live
        if live is not None:
            self.leave(keep_focus=True)
        if key == "text_colour":
            self._with(n, (mark[0], value) + mark[2:])
        elif mark[0] == "text":
            x, y, w, h = mark[2][0]
            f = value / mark[4][0]
            self._with(n, self._sized(mark, (x, y, w * f, h * f)))
        if live is not None:
            self.edit_mark(n)

    # --------------------------------------------- the pointer, the finger --
    def press(self, event, pos, point):
        """The button went down on a page. True when it is about a field or a mark."""
        self.down = None
        tool = self.win.tool
        marking = tool in ("highlight", "underline", "strike", "note")
        corner = self.corner_at(pos, event.x, event.y) if self.chosen is not None else None
        n = self.chosen if corner is not None else None if marking else self.mark_at(pos, point)
        if n is not None:
            mark = self.win.pdf_annots()[n][2]
            if event.type == Gdk.EventType._2BUTTON_PRESS:
                self.edit_mark(n)
                return True
            self.leave()
            self.choose(n)
            self.down = ("corner" if corner is not None else "mark", pos, corner, event.x, event.y, self.seen(pos, mark[2][0]))
            return True
        self.choose(None)
        field = None if marking or tool == "text" else self.field_at(pos, point)
        if field is not None:
            if event.type == Gdk.EventType.BUTTON_PRESS:            # on the lift: a second finger may make it a pinch
                self.down = ("field", pos, field, event.x, event.y, None)
            return True
        self.leave()
        if tool == "text":
            if event.type == Gdk.EventType.BUTTON_PRESS:
                self.down = ("words", pos, point, event.x, event.y, None)
            return True
        return False

    def motion(self, event):
        if self.down is None:
            return False
        kind, pos, corner, x0, y0, rect = self.down
        dx, dy = event.x - x0, event.y - y0
        if kind not in ("mark", "corner") or self.moving is None and abs(dx) + abs(dy) < 4:
            return True
        k = self.view.page_scale(pos)
        x, y, w, h = rect
        if kind == "mark":
            new = (x + dx / k, y + dy / k, w, h)
        else:                                           # in proportion, the corner across stays
            sx, sy = 1 if corner[0] else -1, 1 if corner[1] else -1
            f = max(6.0 / max(w, h), 1 + (sx * dx / k * w + sy * dy / k * h) / (w * w + h * h))
            new = (x if corner[0] else x + w - w * f, y if corner[1] else y + h - h * f, w * f, h * f)
        self.moving = self._kept_on_page(pos, self.unseen(pos, new))
        self.view.area.queue_draw()
        return True

    def release(self, event):
        down, self.down = self.down, None
        if down is None:
            return False
        kind, pos, what, x, y, _rect = down
        moving, self.moving = self.moving, None
        if moving is not None:
            if self.chosen is not None:
                self._with(self.chosen, self._sized(self.win.pdf_annots()[self.chosen][2], moving))
        elif abs(event.x - x) + abs(event.y - y) < 12:
            if kind == "field":
                self.click(pos, what, (event.x, event.y))
            elif kind == "words":
                self.write(pos, what)
            elif kind == "mark" and self.win.tool == "text":
                self.edit_mark(self.chosen)
        self.view.area.queue_draw()
        return True

    def cancel(self):
        """The touch was taken back, or a second finger came."""
        self.down = self.moving = None
        self.view.area.queue_draw()

    def click(self, pos, field, at):
        if field.kind == "push":
            self.win.say("Buttons in a form do nothing in Preview")
        elif field.signed:
            self.win.say("This is signed already")
        elif field.readonly:
            self.win.say("“%s” cannot be changed" % field.words())
        else:
            self.focus(pos, field, click=True)
            live = self.live
            if field.kind in ("text", "list") and live is not None and not live.placed:
                def placed(widget, _allocation):
                    widget.disconnect(live.placed)
                    GLib.idle_add(self._where_clicked, live, at)
                live.placed = live.widget.connect_after("size-allocate", placed)

    def _where_clicked(self, live, at):
        """The click that opened a field also puts the cursor there, or chooses the line of a list."""
        if self.live is not live or live.typing:
            return False
        spot = self.view.area.translate_coordinates(live.widget, int(at[0]), int(at[1]))
        if spot is None:
            return False
        if live.field.kind == "list":
            at = live.entry.get_path_at_pos(*live.entry.convert_widget_to_bin_window_coords(*spot))
            if at is not None:
                (live.entry.turn if live.field.several else live.entry.go)(at[0].get_indices()[0])
        elif isinstance(live.entry, Gtk.TextView):
            x, y = live.entry.window_to_buffer_coords(Gtk.TextWindowType.WIDGET, *spot)
            got = live.entry.get_iter_at_location(x, y)
            buf = live.entry.get_buffer()
            buf.place_cursor((got[1] if isinstance(got, tuple) else got) if not isinstance(got, tuple) or got[0] else buf.get_end_iter())
        elif isinstance(live.entry, Gtk.Entry):
            x, _y = live.entry.get_layout_offsets()
            _inside, index, trailing = live.entry.get_layout().xy_to_index((spot[0] - x) * Pango.SCALE, 0)
            text = live.entry.get_text()
            live.entry.set_position(len(text.encode()[:index].decode(errors="ignore")) + trailing if live.entry.get_visibility() else -1)
        return False

    def cursor(self, pos, point):
        """The pointer's look over what is there, None for the page's own."""
        if self.win.tool in ("highlight", "underline", "strike", "note"):
            return None
        if self.mark_at(pos, point) is not None:
            return "move"
        if self.win.tool == "text":
            return "text"
        field = self.field_at(pos, point)
        if field is None:
            return None
        return "not-allowed" if field.readonly or field.kind == "push" or field.signed else \
            "text" if field.kind == "text" else "pointer"

    # ---------------------------------------------------------- drawing it --
    def mark_shown(self, n, mark):
        """MARK as it is to be drawn now: moved, or not at all while its words are being typed."""
        if self.live is not None and self.live.field is None and self.live.mark == n:
            return None
        if self.moving is not None and n == self.chosen:
            return self._sized(mark, self.moving)
        return mark

    def draw(self, cr, pos):
        """The fields of a page, under the marks: a soft tint, a stronger line where it has to be filled in."""
        k, strong = self.view.page_scale(pos), kiteui.high_contrast()
        signs = [a[2][0] for _n, a in self.marks(pos) if a[0] == "sign"]
        left, top, right, bottom = cr.clip_extents()
        for f in self.fields(pos):
            x, y, w, h = f.area
            if f.readonly or f.kind == "push" or f.signed or x > right or y > bottom or x + w < left or y + h < top:
                continue
            sign = f.kind == "sign"
            if f.covered or sign and any(x <= s[0] + s[2] / 2 <= x + w and y <= s[1] + s[3] / 2 <= y + h for s in signs):
                continue
            cr.set_operator(cairo.OPERATOR_MULTIPLY)        # what is written there stays as black as it is
            cr.rectangle(x, y, w, h)
            cr.set_source_rgb(*((1.0, 0.95, 0.83) if sign else (0.90, 0.935, 0.995)))
            cr.fill()
            cr.set_operator(cairo.OPERATOR_OVER)
            needed = f.required and self.value(f) in ("", None, 0, ())
            if strong or needed:
                width = (2.0 if strong else 1.2) / k
                cr.set_line_width(width)
                cr.set_source_rgb(*((0.80, 0.10, 0.10) if needed else (0.0, 0.20, 0.60)))
                cr.rectangle(x + width / 2, y + width / 2, w - width, h - width)
                cr.stroke()
            if sign and h * k > 14:
                self._sign_here(cr, f)

    def _sign_here(self, cr, field):
        cr.save()
        w, h = pdfform.upright(cr, field.area, field.turn)
        layout = pdfform._layout(cr, "Sign here", min(11.0, h * 0.5), "Inter, sans-serif")
        lw, lh = pdfform._extent(layout)
        if lw < w - 4:
            cr.set_source_rgb(0.42, 0.28, 0.0)
            pdfform.show_layout(cr, layout, 4, (h - lh) / 2)
        cr.restore()

    def draw_chosen(self, cr, pos):
        """The frame and the corners of the chosen mark, a frame round words that are being typed."""
        live = self.live
        if live is not None and live.field is None and live.pos == pos:
            x, y, w, h = live.rect()
            k = 2.0 / self.view.page_scale(pos)
            cr.set_source_rgb(0.05, 0.36, 0.85)
            cr.set_line_width(k)
            cr.rectangle(x - k, y - k, w + 2 * k, h + 2 * k)
            cr.stroke()
            return
        mark = next((a for n, a in self.marks(pos) if n == self.chosen), None)
        if mark is None:
            return
        x, y, w, h = self.moving or mark[2][0]
        k = self.view.page_scale(pos)
        cr.set_source_rgb(0.05, 0.36, 0.85)
        cr.set_line_width(1.2 / k)
        cr.set_dash([4 / k, 3 / k])
        cr.rectangle(x, y, w, h)
        cr.stroke()
        cr.set_dash([])
        for cx, cy in ((x, y), (x + w, y), (x, y + h), (x + w, y + h)):
            cr.arc(cx, cy, HANDLE / k, 0, 6.2832)
            cr.set_source_rgb(1, 1, 1)
            cr.fill_preserve()
            cr.set_source_rgb(0.05, 0.36, 0.85)
            cr.stroke()
