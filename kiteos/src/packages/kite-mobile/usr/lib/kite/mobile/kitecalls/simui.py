"""The SIM card's PIN, and its PUK when the PIN was wrong three times."""
from . import pad, ui
from .ui import Gtk, MARGIN, SMALL, km


class SimPage(km.Page):
    def __init__(self, window):
        super().__init__("SIM card", scroll=False)
        self.of, self.phone = window, ui.client.get()
        self.puk = self.new = ""
        self.busy = False
        self.step = None
        self.phone.follow(self.heard, self)
        self.show_step()

    def heard(self, what):
        if what == "Line" and not self.busy:
            self.show_step()

    def show_step(self):
        why = self.phone.Line.get("why")
        step = "pin" if why == "pin" else ("puk" if not self.puk else "new" if not self.new else "again") if why == "puk" else "done"
        left = self.phone.Line.get("pin_left" if step == "pin" else "puk_left", -1)
        if (step, left) == self.step:
            return
        self.step = (step, left)
        self.clear()
        self.set_state("ready")
        if step == "done":
            self.set_state("empty", "The SIM card is open" if not why else "Nothing to unlock", "" if not why else self.phone.Line["words"],
                           icon="auth-sim-symbolic", button=("Done", lambda: self.of.pop() or self.of.leave()))
            return
        title, text = {
            "pin": ("Enter the SIM card's PIN", "It came with the card from your operator."),
            "puk": ("The SIM card is blocked", "The PIN was wrong three times. Enter the PUK, eight digits: your operator has it."),
            "new": ("Choose a new PIN", "Four to eight digits."), "again": ("The new PIN once more", "To be sure it is right.")}[step]
        box, keys = Gtk.Box(orientation=Gtk.Orientation.VERTICAL), Gtk.Box()
        box.pack_start(Gtk.Box(), True, True, 0)
        box.pack_start(km.Label(title, use="head", lines=2, xalign=0.5), False, False, 0)
        box.pack_start(km.Label(text, use="body", lines=4, xalign=0.5), False, False, SMALL)
        self.said = km.Label(self.tries(step, left), "kc-danger" if 0 <= left <= 1 else None, lines=2, xalign=0.5, use="tab")
        box.pack_start(self.said, False, False, 0)
        for label in box.get_children()[1:]:
            label.set_justify(Gtk.Justification.CENTER)
        last = Gtk.Box()
        box.pack_start(last, False, True, 0)
        self.pin = pad.PinPad(self.entered, 8 if step == "puk" else 4, 8)
        keys.pack_start(self.pin, True, True, 0)
        halves = ui.Halves(box, keys)
        halves.set_margin_start(MARGIN)
        halves.set_margin_end(MARGIN)
        halves.set_margin_bottom(MARGIN)
        halves.connect("notify::orientation", lambda *_: turned())

        def turned():
            """On its side the keys take all of the height, the dots go to the words."""
            flat = halves.get_orientation() == Gtk.Orientation.HORIZONTAL
            self.pin.pad.flat(flat)
            box.set_child_packing(last, flat, True, 0, Gtk.PackType.START)
            dots, wanted = self.pin.dots, box if flat else self.pin
            if dots.get_parent() is not wanted:
                dots.get_parent().remove(dots)
                wanted.pack_start(dots, False, False, MARGIN if flat else 0)
                wanted.reorder_child(dots, 4 if flat else 0)
        turned()
        self.fill(halves)
        self.on_shown = self.pin.grab_focus
        self.pin.grab_focus()

    @staticmethod
    def tries(step, left):
        if step not in ("pin", "puk") or left < 0:
            return ""
        if left == 1:
            return "1 try left. " + ("After that the card asks for its PUK." if step == "pin" else "After that the card is useless.")
        return "%d tries left" % left

    def entered(self, digits):
        step = self.step[0]
        if step == "puk":
            self.puk = digits
            self.show_step()
        elif step == "new":
            self.new = digits
            self.show_step()
        elif step == "again" and digits != self.new:
            self.new, self.step = "", None
            self.show_step()
            self.of.snack("The two PINs were not the same")
        else:
            self.busy = True
            self.pin.set_sensitive(False)
            self.said.set_text("One moment")
            if step == "pin":
                self.phone.do("Unlock", "(s)", digits, done=self.answered)
            else:
                self.phone.do("Unblock", "(ss)", self.puk, digits, done=self.answered)

    def answered(self, _answer, trouble):
        self.busy = False
        self.puk = self.new = ""
        self.pin.set_sensitive(True)
        self.pin.set("")
        if trouble is None:
            self.said.set_text("")
            self.show_step()
            return
        self.pin.wrong()
        self.step = None
        self.show_step()
        self.of.snack(trouble[1])
        self.pin.grab_focus()
