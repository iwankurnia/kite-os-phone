"""The dial pad and the PIN pad: twelve keys in three equal columns, the same
distance between all of them and centred on the screen. PadPage is Phone's
keypad with the number, who it is, and the call button."""
from . import ui
from .ui import GAP, Gdk, Gtk, HAIR, MARGIN, PICTURE, SMALL, WIDE, add_class, km

LETTERS = {"1": "", "2": "ABC", "3": "DEF", "4": "GHI", "5": "JKL", "6": "MNO", "7": "PQRS", "8": "TUV", "9": "WXYZ", "*": "", "0": "+", "#": ""}
KEYS = "123456789*0#"
SAID = {"*": "Star", "#": "Hash", "0": "0, hold for plus"}


def drop_class(widget, name):
    widget.get_style_context().remove_class(name)


class Key(Gtk.Button):
    """A key 88 wide and 64 high. Its digit and letters grow with the text size to 130 %: the pad
    keeps its shape."""

    def __init__(self, key, pressed, letters=True, held=None):
        super().__init__()
        box = self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        self.under = None
        digit = Gtk.Label(label={"*": "∗"}.get(key, key))
        km.pill_text(digit, "title")
        box.pack_start(digit, False, False, 0)
        if letters:
            under = self.under = Gtk.Label(label=LETTERS[key])
            add_class(under, "kc-letters")
            km.pill_text(under, "hint")
            box.pack_start(under, False, False, 0)
        self.add(box)
        add_class(self, "kc-key")
        km.set_name(self, SAID.get(key, key + (", " + LETTERS[key] if letters and LETTERS[key] else "")))
        self.connect("clicked", lambda *_: pressed(key))
        if held:
            km.on_long_press(self, held)

    def flat(self, yes, letters=True):
        """The letters beside the digit instead of under it, or none."""
        self.box.set_orientation(Gtk.Orientation.HORIZONTAL if yes else Gtk.Orientation.VERTICAL)
        self.box.set_spacing(HAIR if yes else 0)
        if self.under is not None:
            some = bool(self.under.get_text()) and letters
            self.under.set_size_request(PICTURE if yes and some else -1, -1)    # digits under digits
            self.under.set_xalign(0.0 if yes else 0.5)
            self.under.set_no_show_all(yes and not some)
            self.under.set_visible(some or not yes)


class Pad(Gtk.Grid):
    """PRESSED(key). HELD: {key: callback} for a long press. LOW: a screen of 640 or
    less, or a call's screen where there is less room. flat(True): the phone lies on its side."""

    def __init__(self, pressed, letters=True, held=None, keys=KEYS, low=False):
        super().__init__(column_homogeneous=True, row_homogeneous=True, column_spacing=SMALL if low else GAP, row_spacing=SMALL if low else GAP)
        self.set_halign(Gtk.Align.CENTER)
        self.low = low
        add_class(self, "kc-pad", "kc-low" if low else None)
        self.keys = {}
        for i, key in enumerate(keys):
            if key != " ":
                self.keys[key] = Key(key, pressed, letters, (held or {}).get(key))
                self.attach(self.keys[key], i % 3, i // 3, 1, 1)

    def flat(self, yes, letters=True):
        for key in self.keys.values():
            key.flat(yes, letters)
        (add_class if yes else drop_class)(self, "kc-flat")
        (add_class if yes and not letters else drop_class)(self, "kc-narrow")
        self.set_row_spacing(SMALL if yes or self.low else GAP)
        self.set_column_spacing(SMALL if yes or self.low else GAP)


def low_screen():
    display = Gdk.Display.get_default()
    monitor = display.get_monitor(0) if display is not None else None
    if monitor is None:
        return False
    area = monitor.get_geometry()
    return max(area.width, area.height) < 700       # whichever way it lies now


class PadPage(km.Page):
    """Dial. The keyboard of a computer works as well."""

    def __init__(self, window, number=""):
        super().__init__("Keypad", scroll=False)
        self.of, self.number = window, ""
        phone = ui.client.get()
        self.place, keys = Gtk.Box(orientation=Gtk.Orientation.VERTICAL), Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        halves = ui.Halves(self.place, keys)
        halves.set_margin_start(MARGIN)
        halves.set_margin_end(MARGIN)
        self.banner = Gtk.Box()
        self.place.pack_start(self.banner, False, False, 0)
        self.place.pack_start(Gtk.Box(), True, True, 0)
        self.shown = km.Label("", "kc-number", xalign=0.5, use="title")
        self.shown.set_ellipsize(ui.Pango.EllipsizeMode.START)
        self.shown.set_justify(Gtk.Justification.CENTER)
        holder = Gtk.EventBox()
        holder.set_visible_window(False)
        holder.set_size_request(-1, 48)
        holder.add(self.shown)
        km.on_long_press(holder, self.paste)
        self.place.pack_start(holder, False, False, 0)
        self.match = Gtk.Box()                      # always 64 high, so that the pad never moves
        self.match.set_size_request(-1, 64)
        self.match.set_halign(Gtk.Align.CENTER)
        self.place.pack_start(self.match, False, False, HAIR)
        self.pad = Pad(self.press, held={"0": lambda: self.press("+"), "1": lambda: window.voicemail()}, low=low_screen())
        keys.pack_start(self.pad, False, False, 0)
        foot = Gtk.Grid(column_homogeneous=True, column_spacing=SMALL if low_screen() else GAP)
        foot.set_halign(Gtk.Align.CENTER)
        add_class(foot, "kc-pad")
        self.save = km.IconButton("contact-new-symbolic", "Add to contacts", lambda: window.add_number(self.number))
        self.go = add_class(km.IconButton("call-start-symbolic", "Call", self.call), "kc-call")
        self.wipe = km.IconButton("kite-osk-backspace-symbolic", "Delete the last digit", self.back_space)
        km.on_long_press(self.wipe, lambda: self.set(""))
        for i, button in enumerate((self.save, self.go, self.wipe)):
            button.set_halign(Gtk.Align.CENTER)
            slot = Gtk.Box()
            slot.set_size_request(80 if low_screen() else 88, 72)
            slot.set_center_widget(button)
            foot.attach(slot, i, 0, 1, 1)
        self.foot_line = foot
        keys.pack_start(foot, False, False, MARGIN if not low_screen() else SMALL)
        self.fill(halves)
        self.halves, self.keys = halves, keys
        halves.connect("notify::orientation", lambda *_: self.turned())
        self.turned()
        self.connect("key-press-event", self.typed)
        phone.follow(self.heard, self)
        self.heard("Line")
        self.set(number)
        self.on_shown = lambda: self.go.grab_focus()

    def turned(self):
        """On its side the keys take all of the height, the call button goes to the number."""
        flat = self.halves.get_orientation() == Gtk.Orientation.HORIZONTAL
        self.pad.flat(flat)
        wanted = self.place if flat else self.keys
        if self.foot_line.get_parent() is not wanted:
            self.foot_line.get_parent().remove(self.foot_line)
            wanted.pack_start(self.foot_line, False, False, SMALL)

    def heard(self, what):
        if what == "Line":
            for child in self.banner.get_children():
                child.destroy()
            words = line_card(self.of)
            if words is not None:
                self.banner.pack_start(words, True, True, 0)
                self.banner.show_all()
        elif what == "people":
            self.set(self.number)

    def press(self, key):
        if key == "+" and self.number == "0":       # the press before the long one took hold
            self.number = ""
        self.set(self.number + key if key != "+" or not self.number else self.number)

    def back_space(self):
        self.set(self.number[:-1])

    def set(self, number):
        self.number = number[:40]
        phone = ui.client.get()
        words = number if ui.numbers.is_code(number) or number[:1] in ("*", "#") or len(number) <= 6 else ui.numbers.plain(phone.pretty(number))
        self.shown.set_text(ui.numbers.apart(words))
        ctx = self.shown.get_style_context()
        (ctx.add_class if len(words) > 16 else ctx.remove_class)("kc-long")
        some = bool(self.number)
        self.wipe.set_opacity(1.0 if some else 0.0)
        self.wipe.set_sensitive(some)
        for child in self.match.get_children():
            child.destroy()
        found = phone.people().search(number, 20, with_number=True) if len(number) >= 3 and "*" not in number and "#" not in number else []
        exact = phone.who(number)[1] if len(number) >= 3 else None
        show = len(number) >= 3 and exact is None and "#" not in number
        self.save.set_opacity(1.0 if show else 0.0)
        self.save.set_sensitive(show)
        if found:
            first = next((r for r in found if exact is not None and r["uid"] == exact["uid"]), found[0])
            words = first["name"] if exact is not None else "%s, %s" % (first["name"], phone.pretty(first["number"]))
            chip = Gtk.Button()
            box = Gtk.Box(spacing=SMALL)
            box.pack_start(ui.Face(first["name"], 32, first["uid"], bool(first["photo"])), False, False, 0)
            box.pack_start(km.Label(words, use="tab"), True, True, 0)
            chip.add(box)
            add_class(chip, "kc-chip")
            km.set_name(chip, "%s, %s" % (first["name"], phone.pretty(first["number"])))
            chip.connect("clicked", lambda *_: self.set(ui.numbers.clean(first["number"])))
            chip.set_valign(Gtk.Align.CENTER)
            self.match.pack_start(chip, False, False, 0)
            if len(found) > 1:
                more = km.TextButton("%d more" % (len(found) - 1), lambda: self.of.search(self.number), kind="main")
                self.match.pack_start(more, False, False, 0)
        elif len(number) >= 3 and ui.numbers.canonical(number, phone.region).startswith("+"):
            country = ui.abroad(number)
            if country:
                self.match.pack_start(km.Label(country, use="second"), False, False, 0)
        self.match.show_all()

    def paste(self):
        def got(_board, text):
            number = ui.numbers.dialable(text or "")
            if number:
                self.set(number)
            else:
                self.of.snack("There is no number on the clipboard")
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).request_text(got)

    def typed(self, _w, event):
        key = Gdk.keyval_to_unicode(event.keyval)
        if key and chr(key) in "0123456789*#+":
            self.press(chr(key))
            return True
        if event.keyval == Gdk.KEY_BackSpace:
            self.back_space()
            return True
        return False

    def call(self):
        if self.number:
            ui.call(self.of, self.number)
            return
        last = next((r for r in ui.client.get().store().calls(20) if not r["incoming"] and r["number"]), None)
        if last is not None:                        # as every phone does: the last number again
            self.set(ui.numbers.clean(last["number"]))


def line_card(window):
    """What stands in the way of calls, as a card with its way out; None when nothing does."""
    line = ui.client.get().Line
    if not line.get("why") or line["why"] == "starting":
        return None
    way = ui.way_out(window)
    row = km.Row(line["words"], icon={"flight": "airplane-mode-symbolic", "no-network": "network-cellular-offline-symbolic"}.get(
        line["why"], "auth-sim-missing-symbolic" if "sim" in line["why"] or line["why"] in ("pin", "puk") else "dialog-warning-symbolic"),
        lines=5, on_activate=way[1] if way else None)
    return add_class(km.Card(row), "kc-line")


class PinPad(Gtk.Box):
    """Dots for what is typed, the pad, OK. DONE(digits). Nothing that is typed is ever
    shown or kept."""

    def __init__(self, done, least=4, most=8):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=WIDE)
        self.done, self.least, self.most, self.digits = done, least, most, ""
        self.dots = Gtk.Box(spacing=MARGIN)
        self.dots.set_halign(Gtk.Align.CENTER)
        self.dots.set_size_request(-1, 16)
        self.pack_start(self.dots, False, False, 0)
        low = low_screen()
        self.pad = Pad(self.press, letters=False, keys="123456789 0 ", low=low)
        wipe = km.IconButton("kite-osk-backspace-symbolic", "Delete the last digit", lambda: self.set(self.digits[:-1]))
        wipe.set_halign(Gtk.Align.CENTER)
        self.ok = add_class(km.IconButton("object-select-symbolic", "OK", lambda: self.done(self.digits)), "kc-ok")
        self.ok.set_halign(Gtk.Align.CENTER)
        self.pad.attach(wipe, 0, 3, 1, 1)
        self.pad.attach(self.ok, 2, 3, 1, 1)
        self.pack_start(self.pad, False, False, 0)
        self.set_can_focus(True)
        self.connect("key-press-event", self.typed)
        self.set("")

    def press(self, key):
        if len(self.digits) < self.most:
            self.set(self.digits + key)

    def set(self, digits):
        self.digits = digits
        for child in self.dots.get_children():
            child.destroy()
        for i in range(max(self.least, len(digits))):
            dot = add_class(Gtk.Box(), "kc-dot", "kc-full" if i < len(digits) else None)
            dot.set_valign(Gtk.Align.CENTER)
            self.dots.pack_start(dot, False, False, 0)
        self.dots.show_all()
        km.set_name(self.dots, "%d digits" % len(digits))
        self.ok.set_sensitive(len(digits) >= self.least)

    def typed(self, _w, event):
        key = Gdk.keyval_to_unicode(event.keyval)
        if key and chr(key).isdigit():
            self.press(chr(key))
        elif event.keyval == Gdk.KEY_BackSpace:
            self.set(self.digits[:-1])
        elif event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and len(self.digits) >= self.least:
            self.done(self.digits)
        else:
            return False
        return True

    def wrong(self):
        """Three shakes, with a buzz, and empty again."""
        km.haptic("error")
        self.set("")
        import math
        from kitemobile import metrics

        def step(t):
            shift = int(8 * math.sin(t * math.pi * 6) * (1 - t))
            self.dots.set_margin_start(max(0, 2 * shift))
            self.dots.set_margin_end(max(0, -2 * shift))
        metrics.animate(self, 300, step, lambda: (self.dots.set_margin_start(0), self.dots.set_margin_end(0)))
