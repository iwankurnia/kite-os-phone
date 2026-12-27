"""Calculator on a phone (docs/design/screens/Calculator): the sum on a card,
the answer as you go, the keys under the thumb. The sums are kiteapps.calcparse's.

The line can be edited like any other (a tap puts the cursor there) but does
not bring up the keyboard: the keys are already there. What is on it and the
history survive the app being ended.
"""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from kiteapps import calcparse, common  # noqa: E402

from kitemobile import window  # noqa: E402

from . import look, share, space  # noqa: E402
from .kept import Kept  # noqa: E402
from .parts import LowPage  # noqa: E402

HISTORY = 50
SIZES = (42, 21, 13.5, 9)       # pt (56, 28, 18, 12 px): a long sum gets smaller type before it scrolls
NAMES = {"C": "Clear", "⌫": "Delete", "(": "Open bracket", ")": "Close bracket", "√": "Square root", "^": "Power",
         "%": "Per cent", "÷": "Divide", "×": "Multiply", "−": "Minus", "+": "Plus", "ans": "Previous answer",
         ".": "Decimal point", "=": "Equals"}
KIND = dict({k: "fn" for k in ("C", "⌫", "(", ")", "√", "^", "%", "ans")}, **{k: "op" for k in "÷×−+"}, **{"=": "equals"})
UPRIGHT = ("C ⌫ ( )", "√ ^ % ÷", "7 8 9 ×", "4 5 6 −", "1 2 3 +", "ans 0 . =")
ACROSS = ("7 8 9 ÷ ( )", "4 5 6 × √ ^", "1 2 3 − % ⌫", "ans 0 . + C =")


def typed(name):
    """What the key NAME puts into the sum: the region's decimal mark (1,5 in much of the world, where 1.125 is over a thousand)."""
    return calcparse.decimal_mark() if name == "." else "√(" if name == "√" else name


class Calculator(km.PhoneWindow):
    def _nought(self, entry, cr):
        """GTK takes the placeholder away from a field that has the focus: the "0" went out as the app came to the front."""
        if entry.get_text() or not entry.has_focus():
            return False
        layout = entry.create_pango_layout("0")
        ctx = entry.get_style_context()
        colour, room = ctx.get_color(ctx.get_state()), ctx.get_padding(ctx.get_state()).right
        wide, high = layout.get_pixel_size()
        cr.move_to(entry.get_allocated_width() - room - wide - 2, (entry.get_allocated_height() - high) / 2.0)
        cr.set_source_rgba(colour.red, colour.green, colour.blue, 0.55)
        PangoCairo.show_layout(cr, layout)
        return False

    def __init__(self, app):
        super().__init__(application=app, title="Calculator")
        self.kept = Kept("calc", {"text": "", "ans": None, "history": []})
        self.busy = False
        self.across = None
        self.last = None
        page = self.page = LowPage("Calculator", scroll=False, actions=[
            km.IconButton("document-open-recent-symbolic", "History", self.show_history),
            km.IconButton("edit-copy-symbolic", "Copy the answer", self.copy)])
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.CARD_GAP)
        for side in ("start", "end", "bottom"):         # the keys keep one distance to all three edges
            getattr(column, "set_margin_" + side)(space.MARGIN)
        self.column = column
        display = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        entry = self.entry = Gtk.Entry(xalign=1.0, has_frame=False, max_length=200, placeholder_text="0")
        entry.set_property("im-module", "gtk-im-context-simple")        # no keyboard: the keys are here
        kiteui.add_class(entry, "kk-sum")
        entry.connect_after("draw", self._nought)
        km.set_name(entry, "The sum")
        entry.connect("changed", self.changed)
        entry.connect("activate", lambda *_: self.equals())
        entry.connect("size-allocate", lambda *_: self.fit())
        self.answer = km.Label("", "kk-answer", xalign=1.0, use="head")
        self.answer.set_ellipsize(Pango.EllipsizeMode.START)
        display.pack_start(entry, False, False, 0)
        display.pack_start(self.answer, False, False, 0)
        card = self.card = Gtk.Box()
        kiteui.add_class(card, "kite-card", "kk-display")
        card.pack_start(display, True, True, 0)
        self.keys = Gtk.Grid(row_homogeneous=True, column_homogeneous=True, row_spacing=space.KEY_GAP,
                             column_spacing=space.KEY_GAP)
        self.buttons = {name: self.key(name) for name in " ".join(UPRIGHT).split()}
        column.pack_start(card, False, False, 0)
        column.pack_start(self.keys, True, True, 0)
        page.fill(column)
        self.push(page)
        self._arrange(False)
        self.connect("size-allocate", self._sized)
        self.connect("focus-out-event", lambda *_: self.kept.now() and False)
        self.busy = True
        entry.set_text(self.kept["text"])
        self.busy = False
        self.changed()

    # -- the keys
    def key(self, name):
        button = Gtk.Button()
        button.add(Gtk.Label(label=typed(name) if name == "." else name))
        kiteui.add_class(button, "kite-key", "kk-key", "kite-key-" + KIND.get(name, "num"))
        button.set_can_focus(False)
        km.set_name(button, "Decimal comma" if name == "." and typed(name) == "," else NAMES.get(name, name))
        button.connect("clicked", lambda *_: self.press(name))
        if name == "⌫":
            km.on_long_press(button, self.clear)
        return button

    def _sized(self, _w, area):
        across = area.width > area.height
        if across != self.across:
            GLib.idle_add(self._arrange, across)

    def _arrange(self, across):
        """Upright six rows of four; across four rows of six, a low display and
        no title: the screen is only 360 high then, and says what it is."""
        self.across = across
        page = self.page
        home = page.actions.get_parent()
        if (home is self.card) != across:
            home.remove(page.actions)
            if across:
                self.card.pack_start(page.actions, False, False, 0)
                self.card.reorder_child(page.actions, 0)
            else:
                page.bar.pack_end(page.actions, False, False, 0)
            for n, button in enumerate(page.actions.get_children()):
                button.at_side("end" if n and not across else None)
            page.words.set_visible(not across)
            page.bar.set_size_request(-1, -1 if across else window.BAR)
        self.column.set_margin_bottom(space.HEAD_GAP if across else space.MARGIN)
        self.column.set_spacing(space.HEAD_GAP if across else space.CARD_GAP)
        for child in self.keys.get_children():
            self.keys.remove(child)
        for row, names in enumerate(ACROSS if across else UPRIGHT):
            for column, name in enumerate(names.split()):
                self.keys.attach(self.buttons[name], column, row, 1, 1)
        ctx = self.card.get_style_context()
        (ctx.add_class if across else ctx.remove_class)("kk-lying")
        self.answer.set_visible(not across)
        self.keys.show_all()
        return False

    def press(self, name):
        if name == "=":
            self.equals()
        elif name == "C":
            self.clear()
        elif name == "⌫":
            self.delete()
        else:
            self.type(typed(name))
        self.entry.grab_focus_without_selecting()

    def delete(self):
        """What is chosen, or the last thing typed: "ans" and "√(" go as they came."""
        bounds = self.entry.get_selection_bounds()
        at = self.entry.get_position()
        if bounds:
            self.entry.delete_text(*bounds)
        elif at > 0:
            before = self.entry.get_text()[:at]
            self.entry.delete_text(at - (3 if before.endswith("ans") else 2 if before.endswith("√(") else 1), at)

    def type(self, text):
        bounds = self.entry.get_selection_bounds()
        if bounds:
            self.entry.delete_text(*bounds)
        at = self.entry.get_position()
        self.entry.insert_text(text, at)
        self.entry.set_position(at + len(text))

    # -- the sum
    @property
    def ans(self):
        """The last answer as calcparse wants it, or None."""
        try:
            return calcparse.evaluate(self.kept["ans"]) if self.kept["ans"] else None
        except calcparse.CalcError:
            return None

    def changed(self, *_):
        if self.busy:
            return
        text = self.entry.get_text()
        pretty = text.replace("*", "×").replace("/", "÷")
        if pretty != text:
            self.busy = True
            at = self.entry.get_position()
            self.entry.set_text(pretty)
            self.entry.set_position(at)
            self.busy = False
        self.kept["text"] = pretty
        self.last, words = None, ""
        if pretty.strip():
            try:
                self.last = calcparse.format_number(calcparse.evaluate(pretty, ans=self.ans, lenient=True))
                words = self.last if number(pretty) else "= " + self.last
            except calcparse.CalcError:
                pass
        self.say(words)
        self.fit()

    def say(self, text, wrong=False):
        self.answer.set_text(text)
        ctx = self.answer.get_style_context()
        (ctx.add_class if wrong else ctx.remove_class)("error")

    def equals(self):
        text = self.entry.get_text().strip()
        if not text:
            return
        try:
            result = calcparse.format_number(calcparse.evaluate(text, ans=self.ans, lenient=True))
        except calcparse.CalcError as e:
            if self.across:                     # the line under the sum is not there
                self.snack(str(e))
            self.say(str(e), wrong=True)
            km.haptic("error")
            return
        self.kept["ans"] = result
        if text != result:
            self.kept["history"] = ([[text, result]] + self.kept["history"])[:HISTORY]
        self.busy = True
        self.entry.set_text(result)
        self.busy = False
        self.kept["text"] = result
        self.entry.set_position(-1)
        self.say(text + " =" if text != result else "")
        self.last = result
        self.fit()

    def clear(self):
        self.entry.set_text("")
        self.entry.grab_focus_without_selecting()

    def fit(self):
        """The largest type in which the sum fits its line."""
        room = self.entry.get_allocated_width() - space.SMALL
        if room <= 0:
            return
        layout = self.entry.create_pango_layout(self.entry.get_text() or "0")
        font = self.entry.get_pango_context().get_font_description().copy()
        chosen = len(SIZES) - 1
        for n, points in enumerate(SIZES):
            if n == 0 and self.across:          # a line of 48
                continue
            font.set_size(int(points * Pango.SCALE))
            layout.set_font_description(font)
            if layout.get_pixel_size()[0] <= room:
                chosen = n
                break
        ctx = self.entry.get_style_context()
        for n in range(1, len(SIZES)):
            if ctx.has_class("kk-s%d" % n) != (n == chosen):
                (ctx.add_class if n == chosen else ctx.remove_class)("kk-s%d" % n)
        self.fit_answer(room)

    def fit_answer(self, room):
        """An answer that loses its first figures would be a wrong one."""
        words, scale = self.answer.get_text(), 1.0
        for scale in (1.0, 0.78, 0.67, 0.55):
            layout = self.answer.create_pango_layout(words)
            marks = Pango.AttrList()
            marks.insert(Pango.attr_scale_new(scale))
            layout.set_attributes(marks)
            if layout.get_pixel_size()[0] <= room:
                break
        if scale != getattr(self, "answer_scale", 1.0):
            self.answer_scale = scale
            marks = Pango.AttrList()
            marks.insert(Pango.attr_scale_new(scale))
            self.answer.set_attributes(marks)

    def copy(self):
        if self.last:
            share.copy_text(self, self.last)
        else:
            self.snack("There is no answer to copy yet")

    # -- what was worked out
    def show_history(self):
        if not self.kept["history"]:
            km.Sheet(self, "History", text="Nothing yet. Answers you work out are kept here.").open()
            return
        sheet = km.Sheet(self, "History")
        card = km.Card()
        for text, result in self.kept["history"]:
            card.add_row(km.Row("= " + result, text, chevron=False, on_activate=lambda r=result: (sheet.close(), self.type(r))))
        sheet.add(card)

        def back(old):
            self.kept["history"] = old

        def forget():
            old, self.kept["history"] = self.kept["history"], []
            sheet.close()
            self.snack("History cleared", undo=lambda: back(old))
        sheet.set_foot(km.BigButton("Clear history", forget, kind="plain"))
        sheet.open()


def number(text):
    try:
        float(text.replace(" ", ""))
        return True
    except ValueError:
        return False


class App(kiteui.Application):
    def __init__(self):
        super().__init__(application_id="org.kiteos.Calculator", flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)

    def do_command_line(self, line):
        window = self.get_active_window() or Calculator(self)
        words = [a for a in line.get_arguments()[1:] if not a.startswith("-")]
        if words:
            window.entry.set_text(" ".join(words))
        window.present()
        window.entry.grab_focus_without_selecting()
        window.entry.set_position(-1)
        return 0


def make_app():
    kiteui.init("kite-calc", common.APPS_CSS)
    look()
    GLib.set_application_name("Calculator")
    Gtk.Window.set_default_icon_name("kite-calc")
    return App()
