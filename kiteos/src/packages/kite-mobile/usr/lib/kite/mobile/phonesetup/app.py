"""The first start's window: the wallpaper runs out under ten dashes, a big
title, what the step is about, and one main button at the foot. Back is always
there but on the first step; nothing chosen is lost by going back, and a power
cut comes back to the same step."""
import datetime
import os
import subprocess

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import phoneshell  # noqa: E402, F401  (paths)
import kiteui  # noqa: E402
import kitemobile as km  # noqa: E402
from kitemobile import window as kitwindow  # noqa: E402
from kitesetup import hardware, helper, login, net, rules, state, world  # noqa: E402
from phoneshell import emergency, look, radios  # noqa: E402
from phoneshell.statusbar import BarRow  # noqa: E402

from . import steps, words  # noqa: E402
from kitecrypt.step import Recovery  # noqa: E402

steps.STEPS["recovery"] = Recovery


def label(text="", *classes, lines=6, xalign=0.0):
    return km.Label(text, *classes, lines=lines, xalign=xalign)


class Setup:
    """The steps in order, and what is known about the phone."""

    def __init__(self, window, demo=False):
        self.window, self.demo = window, demo
        self.state = state.load()
        self.secret = ""                        # the PIN or password: in memory only
        self.facts = {"crypt": demo or os.path.exists("/usr/sbin/kite-crypt"), "online": False, "clock_ok": words.clock_ok(datetime.date.today().year), "sim": None,
                      "extras": list(words.EXTRAS) if demo else words.missing_extras()}
        self.frame = kitwindow.Frame(window)
        self.frame.inline_sheets = True         # one window in cage: a second would lie over the keyboard
        window.get_style_context().add_class("ms-setup")
        self.stage = Gtk.Overlay()
        self.frame.base.pack_start(self.stage, True, True, 0)
        self.holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.holder.connect("draw", self._ground)
        look.backdrop().follow(self.holder)
        self.stage.add(self.holder)
        self.top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.dashes = Gtk.DrawingArea()
        self.dashes.set_size_request(-1, 4)
        self.dashes.connect("draw", self._draw_dashes)
        for side in ("start", "end"):
            getattr(self.dashes, "set_margin_" + side)(16)
        self.dashes.set_margin_top(12)
        self.bar = BarRow()
        self.bar.set_ink(not look.dark())
        if self.state.get("large_text"):        # chosen before a restart
            self.large_text(True)
        if self.state.get("calm"):
            self.calm(True)
        self.top.pack_start(self.bar, False, False, 0)
        self.top.pack_start(self.dashes, False, False, 0)
        self.back_button = km.IconButton("go-previous-symbolic", "Back", self.back, side="start")
        self.back_button.set_halign(Gtk.Align.START)
        line = Gtk.Overlay()
        line.add(self.back_button)
        self.logo = Gtk.Image.new_from_icon_name("kiteos", Gtk.IconSize.DIALOG)
        self.logo.set_pixel_size(56)
        self.logo.set_halign(Gtk.Align.CENTER)
        self.logo.set_no_show_all(True)
        line.add_overlay(self.logo)
        self.top.pack_start(line, False, False, 4)
        self.holder.pack_start(self.top, False, False, 0)
        self.title = label("", "ms-setup-title", lines=3)
        self.text = label("", "ms-setup-text")
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for widget in (self.title, self.text):
            head.pack_start(widget, False, False, 0)
        for side in ("start", "end"):
            getattr(head, "set_margin_" + side)(16)
        head.set_margin_bottom(16)
        self.head = head
        self.holder.pack_start(head, False, False, 0)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.holder.pack_start(self.body, True, True, 0)
        foot = self.foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for side in ("start", "end"):
            getattr(foot, "set_margin_" + side)(16)
        self.second = km.TextButton("", lambda: self.step.on_second(), "main")
        self.second.set_halign(Gtk.Align.CENTER)
        self.second.set_no_show_all(True)
        self.second.get_child().show()
        self.primary = km.BigButton("Next", lambda: self.step.on_primary())
        foot.pack_start(self.second, False, False, 0)
        foot.pack_start(self.primary, False, False, 0)
        self.holder.pack_end(foot, False, False, 0)
        self.frame.on_fit.append(self._fit)
        self._fit()
        self.step, self.name = None, None
        window.connect("key-press-event", self._key)
        self.frame.back = self._frame_back
        self.keyboard = None
        self.modem = radios.Modem(self.modem_changed)
        kiteui.run_async(self._survey, self._surveyed)
        self.frame.base.show_all()
        self._watch()

    def _watch(self):
        """The time, the battery and the network for the line at the top."""
        from kitelock import clock, system

        def tick():
            self.bar.time.set_text(clock.time_text(None, False))
            GLib.timeout_add_seconds(clock.seconds_to_next_minute(), lambda: tick() and False)
        tick()
        self.battery = system.Battery(self.bar.set_battery)
        self.battery.start()
        self.network = system.Network(self.bar.set_network)
        self.network.start()

    # -- looks
    def _ground(self, box, cr):
        import cairo
        width = box.get_allocated_width()
        colour = box.get_style_context().lookup_color("kite_page")[1]
        Gdk.cairo_set_source_rgba(cr, colour)
        cr.paint()
        height = 240 if self.name == "hello" else 128
        cr.save()
        cr.rectangle(0, 0, width, height)
        cr.clip()
        look.backdrop().paint(cr, 0, 0)
        fade = cairo.LinearGradient(0, 0, 0, height)
        fade.add_color_stop_rgba(0, colour.red, colour.green, colour.blue, .25)
        fade.add_color_stop_rgba(1, colour.red, colour.green, colour.blue, 1)
        cr.set_source(fade)
        cr.paint()
        cr.restore()
        return False

    def _draw_dashes(self, area, cr):
        from phoneshell.cells import accent
        width = area.get_allocated_width()
        gap = 4
        each = (width - gap * (words.SHOWN - 1)) / words.SHOWN
        now = words.number(self.name) if self.name else 1
        for i in range(words.SHOWN):
            look.rounded(cr, i * (each + gap), 0, each, 4, 2)
            if i < now:
                Gdk.cairo_set_source_rgba(cr, accent(area))
            else:
                cr.set_source_rgba(*(look.PAPER if look.dark() else look.INK), .16)
            cr.fill()
        return False

    def _fit(self):
        bottom = self.frame.get_insets()[2]
        self.foot.set_margin_bottom((bottom or 0) + 16)

    # -- what the phone has
    @staticmethod
    def _survey():
        return hardware.survey(), net.look()

    def _surveyed(self, found):
        self.hardware, (self.devices, self.networks) = found
        self.facts["face"], self.facts["finger"] = self.hardware["face"], self.hardware["fingerprint"]
        self.net_changed()

    hardware, devices, networks = {}, {}, []

    def net_changed(self):
        self.facts["online"] = bool(self.devices.get("wired") or self.devices.get("wifi_connected") or
                                    self.state.get("mobile_data"))
        if self.facts["online"] and not self.demo:
            kiteui.run_async(self._time_is_set, lambda ok: ok and self.facts.update(clock_ok=True))

    @staticmethod
    def _time_is_set():
        try:
            r = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return False
        return r.stdout.strip() == "yes"

    def modem_changed(self):
        modem = self.modem.state
        self.facts["sim"] = modem["sim"] if modem else None
        if self.step is not None and self.name == "sim":
            self.step.refresh()

    # -- going
    def save(self, **values):
        self.state.update(values)
        if not self.demo:
            state.save(self.state)

    def start(self):
        first = self.state.get("page")
        if first not in words.STEPS or (first in words.STEPS[words.STEPS.index("pin") + 1:] and not self.state.get("account_made")):
            first = "hello"
        self.go(first)

    def go(self, name, back=False):
        if self.step is not None:
            self.step.leave()
        for child in self.body.get_children():
            child.destroy()
        if name != "finish":
            self.save(page=name)
        self.name = name
        made = steps.STEPS[name](self)
        self.step = made
        self.frame.motion.page("pop" if back else "push")
        made.build(self.body)
        self.refresh()
        self.logo.set_visible(name == "hello")
        self.back_button.set_opacity(0.0 if name == "hello" else 1.0)
        self.back_button.set_sensitive(name != "hello" and made.can_back)
        self.holder.queue_draw()
        self.body.show_all()
        self.window.set_focus(None)
        made.enter()

    def refresh(self):
        step = self.step
        self.title.set_text(step.title)
        self.text.set_text(step.text)
        low = (look.output()[2] < 700 or look.text_scale() > 1.3) and getattr(step, "wordy", None) is False      # then the keys come first
        self.text.set_visible(bool(step.text) and not low)
        self.second.set_visible(bool(step.second))
        if step.second:
            self.second.get_child().set_text(step.second)
            self.second.get_accessible().set_name(step.second)
        self.primary.set_visible(bool(step.primary))
        if step.primary:
            self.primary.set_text(step.primary)
        self.primary.set_sensitive(step.ready())
        centre = 0.5 if step.centred else 0.0
        for widget in (self.title, self.text):
            widget.set_xalign(centre)
            widget.set_justify(Gtk.Justification.CENTER if step.centred else Gtk.Justification.LEFT)

    def forward(self):
        order = words.STEPS[words.STEPS.index(self.name) + 1:]
        for name in order:
            if words.wanted(name, self.facts):
                self.go(name)
                return
        self.finish()

    def back(self):
        if self.step is not None and self.step.on_back():
            return
        if self.name not in words.STEPS:
            return
        order = words.STEPS[:words.STEPS.index(self.name)]
        for name in reversed(order):
            if words.wanted(name, self.facts):
                self.go(name, back=True)
                return

    def _frame_back(self):
        if self.frame.sheets:
            self.frame.sheets[-1].dismissed("back")
        elif self.name != "hello" and self.step.can_back:
            self.back()
        return True

    def _key(self, _window, event):
        if self.step is not None and not isinstance(self.window.get_focus(), Gtk.Entry):
            char = Gdk.keyval_to_unicode(event.keyval)
            if 48 <= char <= 57 or event.keyval == Gdk.KEY_BackSpace:
                return self.step.typed(chr(char) if char >= 48 else "")
        return False

    # -- the keyboard (cage has no input method: the board types into the field)
    def type_into(self, entry):
        """Show the keyboard for ENTRY, None: put it away."""
        if entry is None or self.demo:
            if self.keyboard is not None:
                self.keyboard.hide()
            self.frame.insets = None
            self.frame.fit()
            return
        board = self.keyboard
        if board is None:
            board = self.keyboard = km.EntryKeyboard(entry, False, on_away=lambda: self.type_into(None))
        else:
            board.type_into(entry)
            self.frame.layers.remove(board)
        self.frame.layers.add_overlay(board)        # over a sheet as well: the Wi-Fi password is typed in one
        if not getattr(entry, "kite_opens", False):
            entry.kite_opens = True                 # a tap brings it back after it was put away
            entry.connect("button-release-event", lambda e, _v: self.type_into(e) and False)
        board.show()
        board.set_reveal_child(True)
        self.frame._set_insets(36, 0, board.keys_height(), 0)       # page and sheet stand on it
        # once there is less room: the field in sight, with its name over it
        GLib.timeout_add(120, lambda: entry.get_mapped() and kitwindow.reveal(entry, 40) and False)

    # -- helpers the steps share
    def emergency(self):
        shown = Gtk.Overlay()
        ground = Gtk.DrawingArea()

        def draw(_w, cr):
            look.backdrop().paint(cr, 0, 0)
            look.tint(cr, "night")
        ground.connect("draw", draw)
        shown.add(ground)
        pad = emergency.Pad(shown.destroy)
        pad.set_margin_top(40)
        pad.set_margin_bottom(40)
        shown.get_style_context().add_class("ms-night")
        shown.add_overlay(pad)
        self.stage.add_overlay(shown)
        shown.show_all()

    def large_text(self, on):
        settings = Gtk.Settings.get_default()
        if not hasattr(self, "dpi"):
            self.dpi = settings.get_property("gtk-xft-dpi")
            self.dpi = self.dpi if self.dpi > 0 else 96 * 1024
        settings.set_property("gtk-xft-dpi", round(self.dpi * 1.3) if on else self.dpi)
        self.save(large_text=on)

    def calm(self, on):
        Gtk.Settings.get_default().set_property("gtk-enable-animations", not on)
        self.save(calm=on)

    # -- the end
    def finish(self):
        """Everything that needs the whole phone, then Home (greetd logs the
        new account in with the PIN that was just chosen)."""
        self.go("finish")

    @staticmethod
    def zones():
        return world.all_zones()


def run_all(setup, say, done):
    """The last step's work, one after the other; a failure is noted, not
    fatal: SAY(words) while it goes, DONE(error or None, logged in?)."""
    chosen, notes = setup.state, []
    todo = []
    if chosen.get("language"):
        todo.append(("Setting the language", ["locale", chosen["language"], chosen.get("formats") or chosen["language"]]))
        todo.append((None, ["keyboard", words.keyboard_for(chosen["language"], world.layouts())]))
    if chosen.get("zone"):
        todo.append(("Setting the time zone", ["timezone", chosen["zone"]]))
    if chosen.get("host"):
        todo.append(("Naming the phone", ["hostname", chosen["host"]]))
    if chosen.get("extras") and setup.facts["online"]:
        todo.append(("Getting your apps", ["extras"] + chosen["extras"]))
    todo.append((None, ["choices", "checkins=%s" % chosen.get("checkins", "normal"),
                        "large-text=%s" % ("on" if chosen.get("large_text") else "off"),
                        "calm=%s" % ("on" if chosen.get("calm") else "off")]))
    for kind in chosen.get("signin_added") or []:
        for place in ("login", "lock"):
            todo.append((None, ["signin", "use", kind, place, "on"]))

    def next_one(rc=0, lines=(), began=False):
        if began and rc != 0:
            notes.append(helper.words(lines))
        if not todo:
            sign_in()
            return
        text, args = todo.pop(0)
        if text:
            say(text)
        helper.call(args, done=lambda rc, lines: next_one(rc, lines, True))

    def sign_in():
        name = chosen.get("account_made")
        if not (name and setup.secret and os.environ.get("GREETD_SOCK")):
            close(None)                         # restarted since the PIN: the sign-in screen asks for it
            return
        say("Opening KiteOS")
        kiteui.run_async(lambda: login.authenticate(name, setup.secret), close,
                         lambda e: (print("kite-setup: %s" % e, flush=True), close(None)))

    def close(attempt):
        def closed(rc, lines):
            if rc != 0:
                if attempt is not None:
                    kiteui.run_async(lambda: login.cancel(attempt))
                done("\n".join([helper.words(lines)] + notes), False)
                return
            setup.save(finished=True)
            if attempt is None:
                done(None, False)
                return
            kiteui.run_async(lambda: login.start(attempt), lambda _r: done(None, True), lambda _e: done(None, False))
        helper.call(["finish", chosen.get("account_made") or ""], done=closed)
    next_one()


def make_account(setup, done):
    """The account for the name and PIN just chosen: DONE(error or "")."""
    full = setup.state.get("full_name") or "Me"
    name = rules.suggest_user(full) or "me"
    host = rules.suggest_host(name, "phone")

    def made(rc, lines):
        if rc == 0:
            setup.save(account_made=name, user=name, host=host)
        done("" if rc == 0 else helper.words(lines))
    helper.call(["user", name, full] + ([setup.state["picture"]] if setup.state.get("picture") else []), done=made,
                secret=setup.secret)


def open_window(window, demo=False):
    look.load()
    return Setup(window, demo)


