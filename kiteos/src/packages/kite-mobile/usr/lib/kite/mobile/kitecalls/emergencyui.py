"""Emergency calls: the numbers of this country and of the SIM card, or one typed in,
then one large button. Two touches at different places with a pause between them, so
that no pocket calls; and it says plainly when this phone cannot call at all.

EmergencyView works without a window of its own, for the lock screen as well."""
from . import emergency, helpinfo, pad, ui
from .ui import GLib, Gtk, MARGIN, SMALL, add_class, km

ARMED_AFTER = 700               # ms the last button is dead: two quick taps are one


def known():
    phone = ui.client.get()
    return emergency.known(phone.region, phone.Line.get("urgent") or ())


class EmergencyView(Gtk.Stack):
    """The list, a pad, and the question. DONE() when the call has begun or the person
    goes back from the list. INFO(info) shows what the owner wrote for a helper (helpui.py)."""

    def __init__(self, done, number=None, info=None):
        super().__init__(transition_type=Gtk.StackTransitionType.NONE, homogeneous=False)
        self.info = info
        self.done, self.phone = done, ui.client.get()
        self.asking = self.on_step = None
        self.phone.follow(lambda what: what == "Line" and self.asking is None and self.show_list(), self)
        self.ask(number) if number else self.show_list()

    def _show(self, widget):
        for child in self.get_children():
            child.destroy()
        if self.on_step:
            self.on_step(bool(self.asking))
        self.add(widget)
        widget.show_all()

    def back(self):
        """One step back; False from the list."""
        if self.asking is None:
            return False
        self.asking = None
        self.show_list()
        return True

    def warning(self):
        line = self.phone.Line
        if line.get("emergency_note"):                      # it can be tried, and nobody may rely on it
            return add_class(km.Card(km.Row("There may be no way to call", line["emergency_note"], icon="dialog-warning-symbolic", lines=6)),
                             "kc-warning")
        if line.get("emergency"):
            return None
        words = line.get("words", "") if line.get("why") else ""
        card = km.Card(km.Row("This phone cannot make an emergency call right now", (words + " Use another phone.").strip(),
                              icon="dialog-warning-symbolic", lines=4))
        return add_class(card, "kc-warning")

    def show_list(self):
        self.asking = None
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=MARGIN)
        warning = self.warning()
        if warning is not None:
            box.pack_start(warning, False, False, 0)
        about = helpinfo.shown() if self.info else None
        if about is not None:
            from . import helpui
            box.pack_start(km.Card(helpui.way_in(about, lambda: self.info(about))), False, False, 0)
        card = km.Card()
        for number, what in known():
            row = ui.PersonRow(None, number, what, on_activate=lambda n=number: self.ask(n))
            add_class(row, "kc-urgent", "km-picture")
            card.add_row(row)
        box.pack_start(card, False, False, 0)
        box.pack_start(km.BigButton("Another number", self.show_pad, kind="plain"), False, False, 0)
        box.pack_start(km.Label("Emergency calls work without credit. Without 2G coverage this phone may not be able to call.",
                                use="second", lines=4), False, False, 0)
        self._show(box)

    def show_pad(self):
        self.asking = ""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=MARGIN)
        shown = km.Label("", "kc-number", xalign=0.5)
        shown.set_size_request(-1, 48)
        said = km.Label("Only emergency numbers can be called here.", use="second", lines=2, xalign=0.5)
        said.set_justify(Gtk.Justification.CENTER)

        def press(key):
            shown.set_text((shown.get_text() + key)[-6:])
            if emergency.is_one(shown.get_text(), self.phone.region, self.phone.Line.get("urgent") or ()):
                number = shown.get_text()
                GLib.timeout_add(250, lambda: self.asking == "" and self.ask(number) and False)
            elif len(shown.get_text()) == 6:
                shown.set_text("")
        box.pack_start(shown, False, False, 0)
        box.pack_start(said, False, False, 0)
        box.pack_start(pad.Pad(press, letters=False, low=pad.low_screen()), False, False, 0)
        self._show(box)

    def ask(self, number):
        self.asking = number
        what = dict(known()).get(number, "Emergency")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=MARGIN)
        warning = self.warning()
        if warning is not None:
            box.pack_start(warning, False, False, 0)
        box.pack_start(Gtk.Box(), True, True, 0)
        box.pack_start(km.Number(number), False, False, 0)
        box.pack_start(km.Label(what, use="head", xalign=0.5), False, False, 0)
        box.pack_start(Gtk.Box(), False, False, SMALL)
        go = add_class(km.BigButton("Call %s now" % number, lambda: self.go(number, go), icon="call-start-symbolic", kind="danger"), "kc-urgent-go")
        go.set_sensitive(False)
        GLib.timeout_add(ARMED_AFTER, lambda: go.get_parent() is not None and go.set_sensitive(True) and False)
        box.pack_start(go, False, False, 0)
        box.pack_start(km.BigButton("Not now", lambda: self.back(), kind="plain"), False, False, 0)
        self.said = km.Label("", use="second", lines=4, xalign=0.5)
        self.said.set_justify(Gtk.Justification.CENTER)
        box.pack_start(self.said, False, False, 0)
        box.pack_start(Gtk.Box(), True, True, 0)
        self._show(box)
        return False

    def go(self, number, button):
        if self.phone.Near:                                 # in a pocket, or something covers the sensor
            self.said.set_text("Something covers the sensor over the screen. If nothing does, press the power key, then call.")
            return
        button.set_sensitive(False)

        def done(_answer, trouble):
            if trouble is None:
                self.done()
            elif self.get_mapped():
                self.said.set_text(trouble[1])
                button.set_sensitive(True)
        self.phone.do("Dial", "(sa{sv})", number, {"confirmed": GLib.Variant("b", True)}, done=done)


class EmergencyPage(km.Page):
    def __init__(self, window, number=None):
        self.of = window
        super().__init__("Emergency call")
        self.view = EmergencyView(window.pop, number, info=self.show_info)
        self.quiet_back = True
        self.on_back = lambda: number is None and self.view.back()
        self.add(self.view)
        self.view.on_step = self.step
        self.step(bool(number))

    def show_info(self, about):
        from . import helpui
        self.of.push(helpui.HelpPage(self.of, about))

    def step(self, asking):
        """The question stands in the middle of what is free."""
        room = (self.of.get_allocated_height() if self.of.get_allocated_height() > 1 else km.SCREEN[1]) - 200
        self.view.set_size_request(-1, room if asking else -1)


def ask(window, number):
    window.push(EmergencyPage(window, number))
