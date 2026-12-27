"""The steps themselves. A Step has a title, a text, a main button and
sometimes a quiet one over it; build() fills the body once, enter() begins
what takes time, leave() ends it."""
import datetime
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402
import kitemobile as km  # noqa: E402
import kitedate  # noqa: E402  (kitemobile says where it is)
from kitesetup import helper, net, rules  # noqa: E402
from phoneshell import look, pinpad  # noqa: E402

from . import words  # noqa: E402

AVATARS = "/usr/share/kite/avatars"


def label(text="", *classes, lines=6, xalign=0.0):
    return km.Label(text, *classes, lines=lines, xalign=xalign)


def column(*widgets, spacing=16, scroll=True):
    """WIDGETS under one another between the margins of 16."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    for widget in widgets:
        box.pack_start(widget, False, False, 0)
    for side in ("start", "end"):
        getattr(box, "set_margin_" + side)(16)
    box.set_margin_bottom(16)
    return look.Fading(look.scroller(box)) if scroll else box


class Step:
    title = text = ""
    primary, second = "Next", None
    can_back, centred = True, False

    def __init__(self, setup):
        self.setup = setup

    def build(self, body):
        pass

    def enter(self):
        pass

    def leave(self):
        self.setup.type_into(None)

    def refresh(self):
        self.setup.refresh()

    def ready(self):
        return True

    def on_primary(self):
        self.setup.forward()

    def on_second(self):
        self.setup.forward()

    def on_back(self):
        return False

    def typed(self, _digit):
        return False


class Hello(Step):
    can_back, centred = False, True

    def __init__(self, setup):
        super().__init__(setup)
        self.language = setup.state.get("language") or words.LANGUAGES[0][0]
        self._words()

    def _words(self):
        self.title, self.text, self.primary, self.a11y, self.call, self.more = words.hello(self.language)

    def build(self, body):
        self.card = km.Card()
        self.rows = {}
        for code, name in words.LANGUAGES:
            row = km.Row(name, chevron=False, on_activate=lambda c=code: self.pick(c),
                         control=self._tick())
            self.rows[code] = row
            self.card.add_row(row)
        self.others = km.Row(self.more, on_activate=self.all_languages)
        self.card.add_row(self.others)
        pair = Gtk.Box(spacing=12, homogeneous=True)
        self.a11y_button = km.TextButton(self.a11y, self.accessibility, "main")
        self.call_button = km.TextButton(self.call, self.setup.emergency)
        pair.pack_start(self.a11y_button, True, True, 0)
        pair.pack_start(self.call_button, True, True, 0)
        self.english = label(words.english_only(self.language), "ms-small")
        body.pack_start(column(self.card, self.english, pair), True, True, 0)
        self._mark()

    @staticmethod
    def _tick():
        image = Gtk.Image.new_from_icon_name("object-select-symbolic", Gtk.IconSize.BUTTON)
        image.set_pixel_size(20)
        image.get_style_context().add_class("km-tick")
        return image

    def _mark(self):
        for code, row in self.rows.items():
            row.control.set_opacity(1.0 if code == self.language else 0.0)
            row.get_accessible().set_name("%s%s" % (row.title.get_text(), ", chosen" if code == self.language else ""))

    def pick(self, code):
        self.language = code
        self.setup.save(language=code, formats=code, zone=words.zone_for(code) or self.setup.state.get("zone"))
        self._words()
        self.english.set_text(words.english_only(code))
        self.english.set_visible(bool(self.english.get_text()))
        for button, text in ((self.a11y_button, self.a11y), (self.call_button, self.call)):
            button.get_child().set_text(text)
        self.others.title.set_text(self.more)
        self._mark()
        self.refresh()

    def all_languages(self):
        def read():
            from kitesetup import world
            labels = world.locale_labels()
            return sorted(((code, text) for code, text in labels.items()), key=lambda i: i[1].casefold())

        def show(found):
            km.choose(self.setup.window, self.more, found, self.language, self.pick)
        kiteui.run_async(read, show, lambda e: print("kite-setup: languages: %s" % e, flush=True))

    def accessibility(self):
        sheet = km.Sheet(self.setup.window, self.a11y)
        sheet.add(km.Card(km.SwitchRow("Larger text", "Makes words bigger everywhere", bool(self.setup.state.get("large_text")),
                                       self.setup.large_text),
                          km.SwitchRow("Less movement", "Screens fade instead of sliding", bool(self.setup.state.get("calm")),
                                       self.setup.calm)))
        sheet.open()

    def enter(self):
        self.english.set_visible(bool(self.english.get_text()))

    def on_primary(self):
        if not self.setup.state.get("language"):
            self.pick(self.language)
        self.setup.forward()


class Wifi(Step):
    title, text = "Connect to Wi-Fi", "Pick a network to finish setting up."

    def __init__(self, setup):
        super().__init__(setup)
        self.busy, self.problem, self.timer = None, {}, 0
        self.mobile = ""                        # over the mobile network: "trying", or why it did not work

    def build(self, body):
        self.card = km.Card()
        self.note = label("", "ms-small")
        self.again = km.TextButton("Look again", self.look, "main")
        self.again.set_halign(Gtk.Align.START)
        self.again.get_style_context().add_class("ms-flush")
        self.again.set_no_show_all(True)
        self.again.get_child().show()
        self.without = km.TextButton("Set up without a network", self.go_without, "main")
        self.without.set_halign(Gtk.Align.START)
        self.without.get_style_context().add_class("ms-flush")
        self.without.set_no_show_all(True)
        self.without.get_child().show()
        body.pack_start(column(self.card, self.note, self.again, self.without), True, True, 0)

    def enter(self):
        self.fill()
        self.look()

    def leave(self):
        super().leave()
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def look(self):
        self.note.set_text("Looking for networks…")
        self.again.hide()
        kiteui.run_async(net.look, self.found, lambda _e: self.found(({}, [])))

    def found(self, found):
        if self.setup.step is not self:
            return
        if not self.setup.demo:
            self.setup.devices, self.setup.networks = found
        self.setup.net_changed()
        self.fill()
        if not self.setup.networks and not self.timer:
            self.timer = GLib.timeout_add_seconds(5, self._second_look)     # the radio may just have started

    def _second_look(self):
        self.timer = -1
        self.look()
        self.timer = 0
        return False

    def fill(self):
        for row in self.card.get_children():
            row.destroy()
        nets = self.setup.networks[:12]
        for item in nets:
            text = self.problem.get(item["ssid"]) or ("Connected" if item["in_use"] else "Connecting…"
                                                      if self.busy == item["ssid"] else
                                                      {"none": "Open", "enterprise": "For companies: set up later in Settings",
                                                       "wep": "Too old to be safe"}.get(item["security"], "Secured"))
            lock = None
            if item["security"] != "none":
                lock = Gtk.Image.new_from_icon_name("system-lock-screen-symbolic", Gtk.IconSize.MENU)
                lock.set_pixel_size(16)
            row = km.Row(item["ssid"], text, icon=net.signal_icon(item["signal"]), lines=1, chevron=False, control=lock,
                         on_activate=lambda i=item: self.pick(i))
            if item["in_use"]:
                row.get_style_context().add_class("km-chosen")
            row.set_sensitive(item["security"] not in ("enterprise", "wep"))
            self.card.add_row(row)
        self.card.show_all()
        self.card.set_visible(bool(nets))
        sim = self.setup.facts.get("sim") == "ready"
        if self.setup.facts["online"]:
            here = self.setup.devices
            mobile = sim and not (here.get("wifi_connected") or here.get("wired"))
            self.note.set_text("You are online. Big downloads wait until you are on Wi-Fi." if mobile else "You are online.")
        elif self.mobile:
            self.note.set_text("Connecting over the mobile network…" if self.mobile == "trying" else self.mobile)
        elif nets:
            self.note.set_text("No Wi-Fi? Mobile data works too." if sim else
                               "Without a network you can still set up the phone. Updates and apps then wait.")
        else:
            self.note.set_text("No Wi-Fi here. Move closer to your router, or go on without it.")
            self.again.show()
        self.second = None if self.setup.facts["online"] or self.mobile == "trying" else "Use mobile data" if sim else "Set up without Wi-Fi"
        self.without.set_visible(sim and not self.setup.facts["online"] and self.mobile != "trying")
        self.refresh()

    def ready(self):
        return self.setup.facts["online"]

    def pick(self, item):
        if item["in_use"] or self.busy:
            return
        password = None
        if item["security"] != "none":
            password = self.ask(item)
            if not password:
                return
        self.busy = item["ssid"]
        self.problem.pop(item["ssid"], None)
        self.fill()

        def done(rc, lines):
            self.busy = None
            if rc != 0:
                self.problem[item["ssid"]] = helper.words(lines) or "Could not connect"
            self.look()
        helper.call(["wifi", item["ssid"], item["security"]], done=done, secret=password)

    def ask(self, item):
        """The password, on a sheet with the keyboard under it."""
        field = km.Field("Password", purpose="password")
        sheet = km.Sheet(self.setup.window, item["ssid"], field, close_button=True)

        def go():
            problem = rules.psk_problem(field.get_text(), item["security"])
            if problem:
                field.set_problem(problem)
            else:
                sheet.close(field.get_text())
        field.entry.connect("activate", lambda *_a: go())
        sheet.set_foot(km.BigButton("Connect", go))
        GLib.idle_add(lambda: (self.setup.type_into(field.entry), field.entry.grab_focus()) and False)
        found = sheet.run()
        self.setup.type_into(None)
        return found

    def go_without(self):
        self.setup.forward()

    def on_second(self):
        if self.setup.facts.get("sim") != "ready":
            self.go_without()
            return
        self.mobile = "trying"
        self.fill()

        def done(rc, lines):
            self.mobile = "" if rc == 0 else helper.words(lines)
            if rc == 0:
                self.setup.save(mobile_data=True)
                self.setup.net_changed()
            if self.setup.step is self:         # (nobody has gone back meanwhile)
                self.fill()
                if rc == 0:
                    self.setup.forward()
        helper.call(["mobile", (self.setup.modem.state or {}).get("code") or ""], done=done)


class Clock(Step):
    title, text = "What time is it?", "The phone could not ask the network. It sets itself right once it is online."

    def __init__(self, setup):
        super().__init__(setup)
        now = datetime.datetime.now()
        if not words.clock_ok(now.year):
            now = datetime.datetime(2026, 12, 25, 12, 0)
        self.when = now.replace(second=0, microsecond=0)

    def build(self, body):
        card = km.Card()
        self.shown = {}
        for name, title, step in (("day", "Day", datetime.timedelta(days=1)), ("month", "Month", None), ("hour", "Hour", datetime.timedelta(hours=1)),
                                  ("minute", "Minute", datetime.timedelta(minutes=1))):
            box = Gtk.Box(spacing=0)
            for icon, way, sign in (("list-remove-symbolic", "back", -1), ("list-add-symbolic", "forward", 1)):
                box.pack_start(km.IconButton(icon, "%s %s" % (title, way),
                                             lambda s=step, n=sign: self.turn(s * n) if s else self.turn_month(n)), False, False, 0)
            row = km.Row(title, " ", control=box)
            self.shown[name] = row
            card.add_row(row)
        body.pack_start(column(card), True, True, 0)
        self.show()

    def turn(self, by):
        self.when += by
        self.show()

    def turn_month(self, by):
        self.when = words.month_on(self.when, by)
        self.show()

    def show(self):
        self.shown["day"].set_subtitle("%s %d" % (self.when.strftime("%A"), self.when.day))
        self.shown["month"].set_subtitle(kitedate.month(self.when.year, self.when.month))
        self.shown["hour"].set_subtitle(self.when.strftime("%H"))
        self.shown["minute"].set_subtitle(self.when.strftime("%M"))

    def on_primary(self):
        def done(rc, lines):
            if rc == 0:
                self.setup.facts["clock_ok"] = True
                self.setup.forward()
            else:
                self.setup.frame.snack(helper.words(lines) or "The clock could not be set")
        helper.call(["clock", self.when.strftime("%Y-%m-%dT%H:%M")], done=done)


class Digits(Step):
    """A step with dots and a number pad."""
    count, least = 6, 6
    wordy = False                               # much to say above the pad: smaller keys

    def build(self, body):
        from phonelock.screen import Dots
        self.digits = ""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self.dots = Dots(self.count)
        self.dots.dark_ink = not look.dark()
        self.line = label("", "ms-small", xalign=0.5, lines=4)
        self.line.set_justify(Gtk.Justification.CENTER)
        box.pack_start(self.dots, False, False, 0)
        box.pack_start(self.line, False, False, 0)
        height = look.output()[2]
        size, gap = (72, 16) if height >= 800 else (64, 16) if height >= 700 and not self.wordy else (56, 8)
        self.pad = pinpad.Digits(self.press, self.delete, size, gap)
        self.pad.set_halign(Gtk.Align.CENTER)
        box.pack_start(self.pad, True, False, 0)
        for side in ("start", "end"):
            getattr(box, "set_margin_" + side)(16)
        self.holder = Gtk.Box()                 # on a low screen with large words it scrolls; the button stays
        self.holder.pack_start(look.Fading(look.scroller(box)), True, True, 0)
        body.pack_start(self.holder, True, True, 0)

    def press(self, digit):
        if len(self.digits) < self.count:
            self.digits += digit
            self.changed()

    def delete(self):
        self.digits = self.digits[:-1]
        self.changed()

    def typed(self, digit):
        (self.press if digit else lambda _d: self.delete())(digit)
        return True

    def changed(self):
        self.dots.set_filled(len(self.digits))
        self.refresh()

    def clear(self, wrong=False):
        self.digits = ""
        self.changed()
        if wrong:
            km.haptic("error")
            self.dots.shake()

    def ready(self):
        return len(self.digits) >= self.least


class Sim(Digits):
    """The SIM's PIN, or its PUK and a new PIN, or what to do without a card."""
    count, least = 8, 4
    wordy = True

    def __init__(self, setup):
        super().__init__(setup)
        self.phase, self.puk, self.new = None, "", ""
        self.words_for(setup.facts.get("sim"))

    def words_for(self, sim):
        self.phase = sim if sim in ("pin", "puk", "missing", "failed") else "ready"
        self.primary, self.second = "Unlock", "Skip for now"
        if self.phase == "pin":
            self.title, self.text = "Unlock your SIM card", "Your SIM card has a PIN. It came with the card."
        elif self.phase == "puk":
            if not self.puk:
                self.title = "SIM card is blocked"
                self.text = "Type its PUK code: 8 digits, on the card's papers or from your mobile provider."
            elif not self.new:
                self.title, self.text = "Choose a new SIM PIN", "4 to 8 digits. You need it each time the phone starts."
            else:
                self.title, self.text = "Type the new PIN again", "To make sure you remember it."
        elif self.phase == "missing":
            self.title, self.text = "No SIM card", "Put one in now, or add it later. Wi-Fi works without it; calls and texts need it."
            self.primary, self.second = "Next", None
        elif self.phase == "failed":
            self.title, self.text = "The SIM card does not answer", "Take it out, clean it with a dry cloth and put it back in."
            self.primary, self.second = "Next", None
        else:
            operator = (self.setup.modem.state or {}).get("operator")
            self.title, self.text = "Your SIM card works", "You are with %s." % operator if operator else "Calls and texts are ready."
            self.primary, self.second = "Next", None

    def build(self, body):
        super().build(body)
        self.picture = Gtk.Image.new_from_icon_name("auth-sim-symbolic", Gtk.IconSize.DIALOG)
        self.picture.set_pixel_size(96)
        self.picture.set_valign(Gtk.Align.START)
        self.picture.set_margin_top(48)
        self.picture.get_style_context().add_class("km-state-icon")
        self.picture.set_no_show_all(True)
        body.pack_start(self.picture, True, True, 0)
        self.show_pad()

    def show_pad(self):
        typing = self.phase in ("pin", "puk")
        self.holder.set_no_show_all(not typing)
        self.holder.set_visible(typing)
        self.picture.set_visible(not typing)
        self.picture.set_from_icon_name({"missing": "auth-sim-missing-symbolic", "failed": "dialog-warning-symbolic"}.get(
            self.phase, "auth-sim-symbolic"), Gtk.IconSize.DIALOG)
        self.picture.set_pixel_size(96)
        tries = ((self.setup.modem.state or {}).get("tries") or {})
        left = tries.get(2 if self.phase == "pin" else 4)
        if self.phase == "pin":
            self.line.set_text(("%d %s left. " % (left, "try" if left == 1 else "tries") if left else "") +
                               "After the last wrong one the card needs its PUK code.")
        elif self.phase == "puk" and not self.puk:
            self.line.set_text(("%d tries left. " % left if left else "") + "After the last wrong one the card can never be used again.")
        else:
            self.line.set_text("")

    def ready(self):
        if self.phase == "puk" and not self.puk:
            return len(self.digits) == 8
        return self.phase not in ("pin", "puk") or 4 <= len(self.digits) <= 8

    def refresh(self):
        """The modem says something new: a card came, or the PIN was right."""
        sim = self.setup.facts.get("sim")
        if sim != self.phase and not (self.phase == "puk" and sim == "puk"):
            if self.phase != "ready" or sim != "ready":
                self.words_for(sim)
                if hasattr(self, "holder"):
                    self.show_pad()
        super().refresh()

    def on_primary(self):
        modem = self.setup.modem
        if self.phase == "pin":
            modem.send_pin(self.digits, self._answered)
        elif self.phase == "puk":
            if not self.puk:
                self.puk = self.digits
            elif not self.new:
                self.new = self.digits
            elif self.digits != self.new:
                self.new = ""
                self.line.set_text("The two were not the same. Choose again.")
                self.words_for("puk")
                self.clear(True)
                return
            else:
                modem.send_puk(self.puk, self.new, self._answered)
                return
            self.words_for("puk")
            self.show_pad()
            self.clear()
        else:
            self.setup.facts["sim_done"] = True
            self.setup.forward()

    def _answered(self, error):
        if error is None:
            self.setup.facts["sim_done"] = True
            self.setup.forward()
            return
        self.puk = self.new = ""
        self.words_for(self.setup.facts.get("sim"))
        self.show_pad()
        self.clear(True)
        self.line.set_text("That was not right. " + self.line.get_text())

    def on_second(self):
        self.setup.facts["sim_done"] = True
        self.setup.forward()


class Round(Gtk.DrawingArea):
    """A picture cut round, as people's pictures are everywhere."""

    def __init__(self, path, size):
        super().__init__()
        self.path, self.size, self.shown = path, size, None
        self.set_size_request(size, size)
        self.set_valign(Gtk.Align.CENTER)

    def do_draw(self, cr):
        from gi.repository import Gdk, GdkPixbuf
        if self.shown is None:
            side = self.size * self.get_scale_factor()
            try:
                self.shown = GdkPixbuf.Pixbuf.new_from_file_at_scale(self.path, side, side, True)
            except GLib.Error:
                return False
        look.rounded(cr, 0, 0, self.size, self.size, self.size / 2)
        cr.clip()
        cr.scale(self.size / self.shown.get_width(), self.size / self.shown.get_height())
        Gdk.cairo_set_source_pixbuf(cr, self.shown, 0, 0)
        cr.paint()
        return False


class Name(Step):
    title, text = "What should we call you?", "Just your first name is fine."

    def build(self, body):
        self.pictures = sorted(f for f in os.listdir(AVATARS)) if os.path.isdir(AVATARS) else []
        self.chosen = self.setup.state.get("picture") or ""
        self.face = Gtk.Box(halign=Gtk.Align.CENTER)
        self.line = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        self.field = km.Field("Name", self.setup.state.get("full_name") or "", purpose="name", on_change=self.typed_name,
                              on_done=lambda _t: self.ready() and self.on_primary())
        self.field.entry.connect("focus-in-event", lambda *_a: self.setup.type_into(self.field.entry) and False)
        note = label("This name shows in Start and in Settings.", "ms-small")
        self.buttons = {}
        scroller = Gtk.ScrolledWindow(
            vscrollbar_policy=Gtk.PolicyType.NEVER, hscrollbar_policy=Gtk.PolicyType.EXTERNAL)
        for name in [""] + self.pictures:
            button = Gtk.Button()
            button.get_style_context().add_class("ms-plain")
            button.set_size_request(56, 56)
            button.get_accessible().set_name("The first letter of your name" if not name else "Picture: %s" % name[:-4])
            button.connect("clicked", lambda _b, n=name: self.pick(n))
            self.buttons[name] = button
            self.line.pack_start(button, False, False, 0)
        scroller.add(self.line)
        body.pack_start(column(self.face, scroller, self.field, note), True, True, 0)
        self.draw()

    def picture(self, name, size):
        if not name:
            return km.Avatar(self.field.get_text() or "?", size)
        return Round(os.path.join(AVATARS, name), size)

    def draw(self):
        for child in self.face.get_children():
            child.destroy()
        self.face.pack_start(self.picture(os.path.basename(self.chosen), 96), False, False, 0)
        self.face.show_all()
        for name, button in self.buttons.items():
            if button.get_child() is None or not name:
                if button.get_child():
                    button.get_child().destroy()
                button.add(self.picture(name, 40))
                button.show_all()
            context = button.get_style_context()
            (context.add_class if name == os.path.basename(self.chosen) else context.remove_class)("on")

    def pick(self, name):
        self.chosen = os.path.join(AVATARS, name) if name else ""
        self.draw()

    def typed_name(self, _text):
        self.draw()
        self.refresh()

    def ready(self):
        return hasattr(self, "field") and not rules.full_name_problem(self.field.get_text())

    def on_primary(self):
        self.setup.save(full_name=" ".join(self.field.get_text().split()), picture=self.chosen)
        self.setup.forward()


class Pin(Digits):
    second = "Use a password instead"

    def __init__(self, setup):
        super().__init__(setup)
        self.first, self.password, self.busy = "", False, False
        self._words()

    def _words(self):
        if self.password:
            self.title, self.text = "Choose a password", "Your password unlocks the phone and approves changes."
            self.primary, self.second = "Next", "Use a PIN instead"
        elif not self.first:
            self.title, self.text = "Choose a PIN", "Your PIN unlocks the phone and approves changes."
            self.primary, self.second = None, "Use a password instead"
        else:
            self.title, self.text = "Type your PIN again", "To make sure you remember it."
            self.primary, self.second = None, "Start over"

    def build(self, body):
        super().build(body)
        self.one = km.Field("Password", purpose="password", on_change=lambda _t: self.refresh())
        self.two = km.Field("The same again", purpose="password", on_change=lambda _t: self.refresh(),
                            on_done=lambda _t: self.on_primary())
        for field in (self.one, self.two):
            field.entry.connect("focus-in-event", lambda e, _v: self.setup.type_into(e) and False)
        self.fields = column(self.one, self.two, label("At least 8 characters.", "ms-small"))
        self.fields.set_no_show_all(True)
        for child in self.fields.get_children():
            child.show_all()
        body.pack_start(self.fields, True, True, 0)
        self.line.set_text("Six digits. You’ll type it again to check.")

    def changed(self):
        super().changed()
        if len(self.digits) == 6 and not self.busy:
            GLib.timeout_add(120, lambda: self._full() and False)

    def _full(self):
        if len(self.digits) != 6:
            return
        if not self.first:
            problem = words.pin_problem(self.digits)
            if problem:
                self.line.set_text(problem)
                self.clear(True)
                return
            self.first = self.digits
            self.line.set_text("Type the same six digits.")
            self._words()
            self.clear()
        elif self.digits != self.first:
            self.first = ""
            self._words()
            self.line.set_text("The two were not the same. Choose again.")
            self.clear(True)
        else:
            self.make(self.digits)

    def ready(self):
        if self.busy:
            return False
        return not self.password or (hasattr(self, "one") and len(self.one.get_text()) >= 8 and
                                     self.one.get_text() == self.two.get_text())

    def on_primary(self):
        if self.password and self.ready():
            self.make(self.one.get_text())

    def on_second(self):
        if self.first:
            self.first = ""
            self.line.set_text("Six digits. You’ll type it again to check.")
        else:
            self.password = not self.password
            self.holder.set_visible(not self.password)
            self.fields.set_visible(self.password)
            self.setup.type_into(None)
        self._words()
        self.clear()

    def make(self, secret):
        """The account itself, now: it can only fail while somebody is here to read why."""
        from . import app
        self.busy = True
        self.setup.secret = secret
        self.pad.set_sensitive(False)
        self.line.set_text("One moment…")
        self.refresh()

        def done(error):
            self.busy = False
            self.pad.set_sensitive(True)
            if error:
                self.line.set_text(error)
                self.first = ""
                self._words()
                self.clear(True)
            else:
                self.setup.forward()
        app.make_account(self.setup, done)


class Face(Step):
    title, text = "Unlock with your face", "Look at the phone to unlock it, instead of typing your PIN."
    primary, second = "Set up", "Not now"

    def __init__(self, setup):
        super().__init__(setup)
        self.kind = "face" if setup.facts.get("face") else "fingerprint"
        if self.kind == "fingerprint":
            self.title, self.text = "Unlock with your finger", "Touch the reader to unlock the phone, instead of typing your PIN."
        self.phase = "ask"

    def build(self, body):
        image = Gtk.Image.new_from_icon_name("auth-%s-symbolic" % self.kind, Gtk.IconSize.DIALOG)
        image.set_pixel_size(96)
        image.set_margin_top(24)
        image.get_style_context().add_class("km-tick")
        self.said = label("", "ms-setup-text", xalign=0.5)
        self.said.set_justify(Gtk.Justification.CENTER)
        card = km.Card(km.Row("It never leaves this phone", icon="security-high-symbolic"),
                       km.Row("Your PIN always works too", icon="input-dialpad-symbolic"))
        body.pack_start(column(image, self.said, card, spacing=24), True, True, 0)

    def on_primary(self):
        if self.phase == "done":
            self.setup.forward()
            return
        self.phase, self.primary, self.second = "busy", None, None
        self.said.set_text("Look at the front camera." if self.kind == "face" else "Touch the reader again and again.")
        self.refresh()

        def done(rc, lines):
            if rc == 0:
                self.setup.save(signin_added=[self.kind])
                self.phase, self.primary = "done", "Next"
                self.said.set_text("That is set up. Next time, just look at the phone." if self.kind == "face" else "That is set up.")
            else:
                self.phase, self.primary, self.second = "ask", "Try again", "Not now"
                self.said.set_text(helper.words(lines))
            self.refresh()
        helper.call(["signin", "add", self.kind], done=done)


class Battery(Step):
    title, text = "Battery first", "KiteOS is built to make your battery last all day."

    def build(self, body):
        points = km.Card(km.Row("Apps you leave are paused. They use no battery and come back at once.", icon="media-playback-pause-symbolic",
                                lines=4),
                         km.Row("The phone sleeps when the screen is off. Calls, texts and alarms still wake it.",
                                icon="weather-clear-night-symbolic", lines=4),
                         km.Row("Apps that need to keep working ask you first.", icon="dialog-question-symbolic", lines=4))
        self.card = km.Card()
        self.rows = {}
        for key, title, second in (("often", "Often", "Every 15 minutes"), ("normal", "Normally", "15 minutes to 1 hour"),
                                   ("rarely", "Rarely", "Every 2 hours")):
            row = km.Row(title, second, chevron=False, control=Hello._tick(), on_activate=lambda k=key: self.pick(k))
            self.rows[key] = row
            self.card.add_row(row)
        body.pack_start(column(points, km.Section("Check for new messages"), self.card,
                               label("For mail and chat apps while they are paused. Change it any time in Settings, Battery.",
                                     "ms-small")), True, True, 0)
        self.pick(self.setup.state.get("checkins", "normal"))

    def pick(self, key):
        self.setup.save(checkins=key)
        for name, row in self.rows.items():
            row.control.set_opacity(1.0 if name == key else 0.0)
            row.get_accessible().set_name("%s%s" % (row.title.get_text(), ", chosen" if name == key else ""))


class Apps(Step):
    title, text = "Get some apps", "Pick a few to start with. App Centre has many more."
    second = "Skip"
    CHOICES = (("kite-notes", "Notes", "Notebooks for typing, touch and pen", "kite-notes"),
               ("kite-firewall", "Firewall", "Which apps go online, per network", "kite-firewall"))

    def build(self, body):
        chosen = self.setup.state.get("extras")
        self.switches = {}
        card = km.Card()
        for package, name, about, icon in self.CHOICES:
            if package not in self.setup.facts["extras"]:
                continue
            image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.DND)
            image.set_pixel_size(32)
            row = km.SwitchRow(name, about, chosen is not None and package in chosen, icon=image)
            self.switches[package] = row.switch
            row.switch.connect("notify::active", lambda *_a: self.refresh())
            card.add_row(row)
        body.pack_start(column(card, label("Phone, Messages, Camera, Music and more are already here.", "ms-small")), True, True, 0)

    def picked(self):
        return [p for p, s in getattr(self, "switches", {}).items() if s.get_active()]

    def refresh(self):
        self.primary = "Get %d" % len(self.picked()) if self.picked() else "Next"
        super().refresh()

    def on_primary(self):
        self.setup.save(extras=self.picked())
        self.setup.forward()

    def on_second(self):
        self.setup.save(extras=[])
        self.setup.forward()


class Safe(Step):
    title, text = "Stay safe", "Security updates come by themselves. Is the time zone right?"

    def build(self, body):
        updates = km.Row("Security updates", "They install while the phone charges on Wi-Fi. All others wait for you in App Centre.",
                         icon="system-software-update-symbolic", lines=4)
        zone = self.setup.state.get("zone") or words.zone_for(self.setup.state.get("language"))
        self.zone = km.Row("Time zone", self.zone_words(zone), icon="preferences-system-time-symbolic", on_activate=self.choose_zone)
        body.pack_start(column(km.Card(updates, self.zone),
                               label("Backup copies your files to a drive or a computer: set it up in Settings, Backup.", "ms-small")),
                        True, True, 0)
        if zone:
            self.setup.save(zone=zone)

    @staticmethod
    def zone_words(zone):
        return zone.rsplit("/", 1)[-1].replace("_", " ") if zone else "Choose yours"

    def choose_zone(self):
        def show(found):
            km.choose(self.setup.window, "Time zone", [(z, z.replace("_", " ").replace("/", ", ")) for z in found],
                      self.setup.state.get("zone"), picked)

        def picked(zone):
            self.setup.save(zone=zone)
            self.zone.set_subtitle(self.zone_words(zone))
        kiteui.run_async(lambda: sorted(self.setup.zones()), show, lambda e: print("kite-setup: zones: %s" % e, flush=True))


class Gestures(Step):
    title, text = "Four things to know", "KiteOS moves with a few swipes."
    primary = "Start using KiteOS"
    TIPS = (("go-up-symbolic", "Swipe up from the bottom", "Home. Once more from there: Start, all your apps and search."),
            ("kite-taskview-symbolic", "Swipe up and slow down", "Task view: the apps you have open or paused."),
            ("go-next-symbolic", "Swipe in from a side", "Back, one step at a time."),
            ("go-down-symbolic", "Pull down from the top", "On the left your notifications, on the right Quick settings."))

    def build(self, body):
        body.pack_start(column(km.Card(*[km.Row(title, about, icon=icon, lines=4) for icon, title, about in self.TIPS]),
                               label("Hold an app to see what else it can do. Hold an empty place to change Home.", "ms-small")),
                        True, True, 0)

    def on_primary(self):
        self.setup.finish()


class Finish(Step):
    title, text = "Getting things ready", "This takes a minute. Home opens by itself."
    primary, can_back, centred = None, False, True

    def build(self, body):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        box.set_valign(Gtk.Align.CENTER)
        self.spinner = Gtk.Spinner()
        self.spinner.set_size_request(48, 48)
        self.said = label("", "ms-setup-text", xalign=0.5)
        self.said.set_justify(Gtk.Justification.CENTER)
        box.pack_start(self.spinner, False, False, 0)
        box.pack_start(self.said, False, False, 0)
        for side in ("start", "end"):
            getattr(box, "set_margin_" + side)(16)
        body.pack_start(box, True, True, 0)

    def enter(self):
        self.primary = None
        self.refresh()
        self.spinner.start()
        if self.setup.demo:
            self.said.set_text("Setting the language")
            return
        from . import app

        def done(error, _logged_in):
            if error:
                self.spinner.stop()
                self.said.set_text(error)
                self.primary = "Try again"
                self.refresh()
            else:
                Gtk.main_quit()
        app.run_all(self.setup, self.said.set_text, done)

    def on_primary(self):
        self.enter()


STEPS = {"hello": Hello, "wifi": Wifi, "clock": Clock, "sim": Sim, "name": Name, "pin": Pin, "face": Face, "battery": Battery,
         "apps": Apps, "safe": Safe, "gestures": Gestures, "finish": Finish}
