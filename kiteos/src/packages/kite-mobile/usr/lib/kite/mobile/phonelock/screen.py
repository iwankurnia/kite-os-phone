"""What the lock screen and the sign-in show on a phone. The same outside as
kitelock.ui.Screen, so that kite-lock and kite-greeter drive it unchanged:

    front   the time, the date, the weather, what plays, notifications
    card    "Enter your PIN" with the pad, or a password with the keyboard

A swipe up, a tap on the line at the foot or a notification leads to the PIN.
Emergency call is one tap from there, always."""
import json
import os
import time
import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

import phoneshell  # noqa: E402, F401  (paths)
import kiteui  # noqa: E402, F401  (before the kit's own files)
import kitemobile as km  # noqa: E402
from kitelock import clock  # noqa: E402
from kitemobile import curves, metrics  # noqa: E402
from kitemobile.touch import claim, when  # noqa: E402
from phoneshell import emergency, look, notes, pinpad, radios  # noqa: E402
from phoneshell.media import MediaCard  # noqa: E402
from phoneshell.noteshade import app_image  # noqa: E402
from phoneshell.statusbar import BarRow  # noqa: E402

from . import tries  # noqa: E402

NOTE_ROWS = 4
DIM_MS = 400                    # a check that takes longer than this shows
# "Lock down" in the power menu: no face and no finger until the PIN was typed
DOWN = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid(), "kite", "lock-down")
_loaded = []

RISE = 260                      # so far up, and the front page is gone
EDGE = 16                       # a finger that comes from the left edge means Back, as everywhere


def load_css(extra=None):
    """The shell's sheets; EXTRA: a file with the login screen's accent."""
    if not _loaded:
        _loaded.append(True)
        look.load()
        if extra:
            provider = Gtk.CssProvider()
            try:
                provider.load_from_path(extra)
                Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, 900)
            except GLib.Error as e:
                phoneshell.log("lock: %s" % e.message)


def add_class(widget, *names):
    for name in names:
        widget.get_style_context().add_class(name)
    return widget


def label(text="", *classes, lines=1, xalign=0.5):
    found = km.Label(text, *classes, lines=lines, xalign=xalign)
    if xalign == 0.5:
        found.set_justify(Gtk.Justification.CENTER)
    return found


class Dots(Gtk.DrawingArea):
    """One dot for each digit; they shake when it was wrong."""

    def __init__(self, count=6):
        super().__init__()
        self.count, self.filled, self.shift = count, 0, 0.0
        self.dark_ink = False
        self.set_size_request(-1, 24)
        self._say()

    def _say(self):
        self.get_accessible().set_name("%d of %d digits entered" % (self.filled, self.count))

    def set_filled(self, filled):
        if filled != self.filled:
            self.filled = filled
            self._say()
            self.queue_draw()

    def shake(self):
        import math
        metrics.animate(self, 300, self._shaken(math))

    def _shaken(self, math):
        def step(t):
            self.shift = 8 * math.sin(t * 6 * math.pi) * (1 - t) if t < 1 else 0
            self.queue_draw()
        return step

    def do_draw(self, cr):
        gap = 32
        x = self.get_allocated_width() / 2.0 - (self.count - 1) * gap / 2.0 + self.shift
        for i in range(self.count):
            cr.arc(x + i * gap, 12, 6.25, 0, 6.2832)
            cr.set_source_rgb(*(look.INK if self.dark_ink else look.PAPER))
            cr.set_line_width(1.5)
            (cr.fill_preserve if i < self.filled else cr.stroke_preserve)()
            cr.stroke()
        return False


# what pam_kite_crypt and kitelock.auth say when a PIN was not looked at
UNCHECKED = ("The key on this phone is damaged", "Your PIN could not be checked", "The password cannot be checked", "The password could not be checked")


class Card(Gtk.Box):
    """The way in: a PIN, a password, a face. Every name kite-lock and
    kite-greeter use on kitelock.ui.Card is here."""

    def __init__(self, screen, on_submit):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.screen, self.on_submit = screen, on_submit
        self.on_retry = None
        self.tries = tries.Tries()
        self.digits, self.length, self.busy = "", 0, False
        self.secret, self.asked = True, "Password"
        self._wait = 0
        said = self.said = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.pack_start(said, False, False, 0)
        self.why = label("", "ms-quiet")
        said.pack_start(self.why, False, False, 0)
        self.title = label("Enter your PIN", "ms-lock-title", lines=2)
        said.pack_start(self.title, False, False, 8)
        self.message = label("", "ms-lock-error", lines=3)
        self.message.set_size_request(-1, 24)
        said.pack_start(self.message, False, False, 0)
        self.stack = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.pack_start(self.stack, True, True, 0)
        # a PIN
        self.pin = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        self.pin.set_valign(Gtk.Align.CENTER)
        self.dots = Dots()
        self.pin.pack_start(self.dots, False, False, 0)
        self.pad = None
        self._pad(72, 16)
        self.stack.pack_start(self.pin, True, True, 0)
        # a password (the row is what kitelock shows and hides)
        self.row = Gtk.Box(spacing=12)
        self.row.set_valign(Gtk.Align.START)
        self.row.set_margin_top(16)
        self.entry = add_class(Gtk.Entry(visibility=False, placeholder_text="Password"), "km-field", "ms-lock-entry")
        self.entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.entry.connect("activate", lambda *_a: self.submit())
        self.go = km.IconButton("go-next-symbolic", "Unlock", self.submit, size=24)
        add_class(self.go, "ms-round")
        self.go.set_size_request(56, 56)
        self.row.pack_start(self.entry, True, True, 0)
        self.row.pack_end(self.go, False, False, 0)
        self.stack.pack_start(self.row, False, False, 0)
        self.plain = add_class(km.BigButton("Sign in", lambda: self.on_submit(None)), "ms-lock-plain")
        self.plain.set_valign(Gtk.Align.CENTER)
        self.stack.pack_start(self.plain, False, False, 0)
        for widget in (self.row, self.plain, self.pin):
            widget.set_no_show_all(True)
            for child in widget.get_children():
                child.show_all()
        self.forgot = km.TextButton("Forgot your PIN?", lambda: self.screen.show_recover())
        self.forgot.set_halign(Gtk.Align.CENTER)
        self.forgot.set_no_show_all(True)
        self.forgot.get_child().show()
        said.pack_start(self.forgot, False, False, 0)
        self.face = km.TextButton("Use your face again", lambda: self.on_retry and self.on_retry())
        self.face.set_no_show_all(True)
        self.use(0)

    def _pad(self, size, gap):
        if self.pad is not None:
            self.pad.destroy()
        self.pad = pinpad.Digits(self.press, self.delete, size, gap)
        self.pad.set_halign(Gtk.Align.CENTER)
        self.pad.show_all()
        self.pin.pack_start(self.pad, False, False, 0)

    def lay(self, turned):
        """On its side: what is asked and the dots at the left, the keys at the right."""
        self.set_orientation(Gtk.Orientation.HORIZONTAL if turned else Gtk.Orientation.VERTICAL)
        self.set_homogeneous(turned)
        self.set_child_packing(self.said, turned, True, 0, Gtk.PackType.START)
        self.said.set_valign(Gtk.Align.CENTER if turned else Gtk.Align.START)
        home = self.said if turned else self.pin
        if self.dots.get_parent() is not home:
            self.dots.get_parent().remove(self.dots)
            home.pack_start(self.dots, False, False, 0)
            self.pin.reorder_child(self.dots, 0) if home is self.pin else None
        self._pad(*((56, 8) if turned else (72, 16)))
        self.show_wait()

    # -- which kind
    def use(self, length):
        """LENGTH digits of a PIN; 0: a password."""
        self.length = length
        self.digits = ""
        self.pin.set_visible(length > 0)
        self.dots.set_visible(length > 0)
        self.row.set_visible(length == 0)
        self.plain.hide()
        if length:
            self.dots.count = length
            self.dots.set_filled(0)
            self.dots.queue_draw()
        self.title.set_text("Enter your PIN" if length else ("Enter your password" if self.secret else self.asked))
        self.show_wait()

    def set_person(self, name, picture):
        self.person = name
        del picture

    person = ""
    known = 0                               # digits of this person's PIN, 0: a password

    def other_way(self):
        """A PIN that was a password meanwhile (changed in a terminal) must not lock anybody out."""
        self.clear()
        self.use(0 if self.length else (self.known or 6))
        self.screen.keys_wanted()

    # -- typing
    def press(self, digit):
        if self.busy or self.tries.left() or len(self.digits) >= self.length:
            return
        if not self.digits:
            self.message.set_text("")
        self.digits += digit
        self.dots.set_filled(len(self.digits))
        if len(self.digits) == self.length:
            # the last dot is seen before the check begins
            GLib.timeout_add(60, lambda: self.submit() and False)

    def delete(self):
        self.digits = self.digits[:-1]
        self.dots.set_filled(len(self.digits))

    def submit(self):
        if self.busy or self.tries.left():
            return
        text = self.digits if self.length else self.entry.get_text()
        if text or not self.secret:
            self.sent = True
            self.on_submit(text)

    sent = False

    def take_typing(self, _window, event):
        """A physical keyboard: digits go to the PIN, anything else to the box."""
        if self.length:
            char = Gdk.keyval_to_unicode(event.keyval)
            if 48 <= char <= 57:
                self.press(chr(char))
            elif event.keyval == Gdk.KEY_BackSpace:
                self.delete()
        elif not self.entry.has_focus():
            self.entry.grab_focus_without_selecting()

    # -- what happened
    def say(self, text="", error=False):
        if error and self.sent and text.startswith(UNCHECKED):
            # nobody's mistake: no shaking, no count, and said as it is
            self.sent = False
            self.clear()
            self.message.set_text(text.splitlines()[0].replace("The password", "Your PIN" if self.length else "Your password"))
            self.show_forgot(self.screen.can_recover())
            return
        if error and self.sent:
            self.sent = False
            self.tries.failed()
            km.haptic("error")
            self.dots.shake()
            self.clear()
            text = "" if text.lower().startswith(("wrong", "that", "incorrect")) or self.length else text
            self.show_wait(text)
            return
        if text == "Checking…":
            text = ""
        if text or not self.tries.wrong:
            self.message.set_text(text)

    def show_wait(self, before=""):
        """"2 wrong tries", or how long until the next one."""
        left = self.tries.left()
        text = pinpad.wrong_words(self.tries.wrong, left)
        if before and not left:
            text = before
        self.message.set_text(text)
        self.show_forgot(bool(self.tries.wrong) and self.screen.can_recover())
        self.pad.set_sensitive(left == 0)
        self.row.set_sensitive(left == 0)
        if left and not self._wait:
            self._wait = GLib.timeout_add_seconds(1, self._tick_wait)
        return left

    def show_forgot(self, yes):
        self.forgot.set_visible(yes)
        self.title.set_visible(not yes or look.text_scale() < 1.3)      # large words: there is room for one of them over the keys

    def _tick_wait(self):
        """Once a second, only while a wait can be seen."""
        self._wait = 0
        if self.get_mapped() and not self.screen.is_dark():
            self.show_wait()
        return False

    _dim = 0

    def set_busy(self, busy):
        """The keys go pale when the answer takes its time: a right PIN has it at once, and the screen is
        not to flicker before it goes."""
        if self.busy and not busy and self.screen.dark is not None:
            self.screen.dark.light(person=True)     # the answer is there: a whole minute to read it, however long it took
        self.busy = busy
        self.go.set_sensitive(not busy)
        if busy and not self._dim:
            self._dim = GLib.timeout_add(DIM_MS, self._pale)
        elif not busy:
            if self._dim:
                GLib.source_remove(self._dim)
                self._dim = 0
            self.pad.set_opacity(1.0)
            self.dots.set_filled(len(self.digits))

    def _pale(self):
        self._dim = 0
        self.pad.set_opacity(.5)
        return False

    def clear(self):
        """The digits are forgotten; the dots of a PIN that is being checked stay until the answer is there,
        or it would look as if it had been wrong."""
        self.digits = ""
        if not (self.sent and self.length):
            self.dots.set_filled(0)
        self.entry.set_text("")

    def ask(self, hint="Password", secret=True):
        """What PAM asks (the login screen)."""
        self.secret, self.asked = secret, hint
        self.entry.set_visibility(not secret)
        self.entry.set_placeholder_text(hint)
        name = self.screen.person_name
        self.tries = tries.Tries(name=name)
        home = None if self.screen.login else os.path.expanduser("~")
        self.known = tries.pin_length(name, home=home) if secret and hint.lower().startswith("password") and name else 0
        self.use(self.known)
        self.set_busy(False)
        self.screen.keys_wanted()

    def offer(self, words):
        self.pin.hide()
        self.row.hide()
        self.plain.set_text(words)
        self.plain.show()

    def expect_signin(self, methods):
        self.methods = set(methods or ())
        self.screen.set_hint(self.methods)

    methods = ()

    def set_signin(self, icon=None, state=None, text="", hint=""):
        """A face or a finger: "waiting" or "failed"."""
        del icon, hint
        self.why.set_text(text or "")
        self.face.set_visible(state == "failed")
        self.screen.front_words(text if state == "waiting" else None)

    def set_caps(self, on):
        if not self.length:
            self.why.set_text("Caps Lock is on" if on else "")

    def focus(self):
        if self.row.get_visible():
            self.entry.grab_focus_without_selecting()


class Screen(Gtk.Overlay):
    def __init__(self, picture, on_submit, start="clock", hint="", twelve_hour=False, prompts=False):
        super().__init__()
        del hint
        self.login = prompts
        self.bright = None
        self.twelve_hour = twelve_hour
        self.stage = "front" if start == "clock" else "card"
        self.wants = None                       # kite-lock: start looking for a face
        self.person_name = ""
        self.after = None                       # what opens once unlocked
        self.power_actions = []
        if picture and prompts:
            _fixed_picture(picture)
        add_class(self, "ms-surface", "ms-night", "ms-lock", "km-window")
        if metrics.text_scale() > metrics.CUT_SCALE + .01:
            add_class(self, "km-large")
        self.ground = Gtk.DrawingArea()
        self.ground.connect("draw", self._draw_ground)
        look.backdrop().follow(self.ground)
        self.add(self.ground)
        self.front = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.sign = Gtk.Overlay()
        self.other = None                       # the emergency pad, the power menu
        self.card = Card(self, on_submit)
        self.keyboard, self.keyboard_on = None, False
        self._build_front()
        self._build_sign()
        for part in (self.front, self.sign):
            part.set_no_show_all(True)
            part.connect("draw", self._is_flat)
            self.add_overlay(part)
            for child in part.get_children():
                child.show_all()
        self.bar = BarRow()
        self.small = self.bar.time
        self.add_overlay(self.bar)
        self.modem = radios.Modem(lambda: self.bar.set_modem(self.modem.state))
        self.backdrop = _Backdrop()
        self.left, self.right = Gtk.Box(), Gtk.Box()        # the laptop's corners: not shown here
        self.battery = Gtk.Box()
        self.right.pack_start(self.battery, False, False, 0)
        self.player = None
        self.on_media_command = None
        # From the start: put in with the first swipe it did not know what that swipe had pressed, and a pull that began on a
        # notification and was taken back opened it (kitemobile/touch.py)
        kiteui.kitetouch.watch_cancels()
        self.drag = Gtk.GestureDrag.new(self)
        self.drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.drag.connect("drag-begin", self._touched)
        self.drag.connect("drag-update", self._dragged)
        self.drag.connect("drag-end", self._let_go)
        self.drag.connect("cancel", lambda *_a: self.flat is not None and self.halt is None and self._fall_back())
        look.backdrop().listeners.append(self.ink)
        self.ink()
        self.watch_shell()
        self._calls()
        if self.login:
            from . import dark
            self.dark = dark.Dark(self, self._must_be_seen, lambda: self.stage == "other" or self.card.busy, self._lit,
                                  self._half_a_pin)
        self.tick()
        self.show_stage(self.stage, animate=False)

    speed = None

    def _is_flat(self, part, _cr):
        return self.flat is not None and part is (self.front if (self.stage == "front") == (self.passed is None) else self.sign)

    def ink(self):
        """Dark words on a bright picture, light ones on a dark: the glass and
        the words follow the wallpaper, as KiteOS's lock card does."""
        if self.themed:
            return                              # it comes back in ink with the lock's own pages
        bright = look.backdrop().light(0, 0, *look.output()[1:]) > .30
        if bright != self.bright:
            self.bright = bright
            context = self.get_style_context()
            (context.add_class if bright else context.remove_class)("bright")
            self.bar.set_ink(bright)
            self.card.dots.dark_ink = bright
            self.media.kind = "lock-bright" if bright else "lock"
            self.queue_draw()

    themed = False

    def _theme(self, on):
        """A page of Phone's has the theme's colours; the lock's own pages follow the wallpaper."""
        if on == self.themed:
            return
        self.themed = on
        context = self.get_style_context()
        for name in ("ms-night", "ms-lock"):
            (context.remove_class if on else context.add_class)(name)
        self.bright = None
        if on:
            context.remove_class("bright")
            self.bar.set_ink(not look.dark())
        else:
            self.ink()
        self.ground.queue_draw()

    # -- the ground
    def _draw_ground(self, _area, cr):
        import cairo

        def sharp(alpha=1.0):
            cr.set_source_surface(look.backdrop().sharp(self.get_scale_factor()), 0, 0)
            cr.get_source().set_filter(cairo.FILTER_NEAREST)
            cr.paint() if alpha >= 1 else cr.paint_with_alpha(alpha)
        if self.passed is not None and not self.themed:
            # from the one page to the other: the blurred ground, and as much of the sharp one as is left of it
            self._blurred(cr)
            sharp(1 - self.passed if self.stage == "card" else self.passed)
        elif self.stage == "front":
            sharp()
        elif self.themed:
            look.backdrop().paint(cr, 0, 0)
            look.tint(cr, "start")
        else:
            self._blurred(cr)
        if self.flat is not None:
            left = max(0.0, 1 - self.risen / RISE) * (1 - (self.passed or 0.0))
            if left > 0.01:
                scale = self.get_scale_factor()
                cr.set_source_surface(self.flat, 0, -round(self.risen * scale) / scale)
                cr.get_source().set_filter(cairo.FILTER_NEAREST)
                cr.paint_with_alpha(left)
        return False

    def _blurred(self, cr):
        import cairo
        if self.soft is not None and self.soft[1:] == (self.bright, look.output()[1:]):
            cr.set_source_surface(self.soft[0], 0, 0)
            cr.get_source().set_filter(cairo.FILTER_NEAREST)
            cr.set_operator(cairo.OPERATOR_SOURCE)
            cr.paint()
            cr.set_operator(cairo.OPERATOR_OVER)
            return
        look.backdrop().paint(cr, 0, 0)
        cr.set_source_rgba(*((1, 1, 1, .30) if self.bright else (.04, .05, .12, .42)))
        cr.paint()

    # The blurred ground at the screen's own size: made of a small picture it is the dearest part of each frame between the two
    # pages. It is made while a finger lies there and has not moved yet, and goes a moment after the last movement (10 MB).
    soft, soft_due = None, 0

    def _soften(self):
        import cairo
        if self.themed or self.soft is not None or not self.get_mapped():
            return False
        scale, (width, height) = self.get_scale_factor(), look.output()[1:]
        soft = cairo.ImageSurface(cairo.FORMAT_RGB24, width * scale, height * scale)
        soft.set_device_scale(scale, scale)
        self._blurred(cairo.Context(soft))
        soft.flush()
        self.soft = (soft, self.bright, (width, height))
        self._harden_later()
        return False

    def _harden_later(self):
        if self.soft_due:
            GLib.source_remove(self.soft_due)
        self.soft_due = GLib.timeout_add_seconds(4, self._harden)

    def _harden(self):
        if self.flat is not None:
            return True
        self.soft, self.soft_due = None, 0
        return False

    # -- a page in the hand. No compositor moves what is on a lock screen, so its words are kept as one picture, which is
    # painted higher and paler: nothing is laid out or drawn again, and only where there are words.
    flat = None                 # that picture
    spots = ()                  # where something is on it: (x, y, width, height)
    risen = 0.0                 # how far it has gone up
    passed = None               # 0 to 1, from one page to the other
    halt = None

    def _flatten(self, part):
        """What PART (the front, the pad) shows now, as a picture that the ground paints; itself it is not drawn meanwhile."""
        import cairo
        if self.flat is not None or not part.get_mapped() or not part.get_parent():
            return
        scale, all_, at = self.get_scale_factor(), self.get_allocation(), part.translate_coordinates(self, 0, 0)
        flat = cairo.ImageSurface(cairo.FORMAT_ARGB32, all_.width * scale, all_.height * scale)
        flat.set_device_scale(scale, scale)
        cr = cairo.Context(flat)
        cr.translate(*at)                       # (its allocation counts from a window of the overlay's)
        part.draw(cr)
        flat.flush()
        self.flat, self.risen, self.spots = flat, 0.0, self._spots(part)
        self.queue_draw()

    GLOW = 12                   # px that shadows reach beyond what they are of
    APART = 96                  # ... that two bands have between them at least: many small ones cost more than the wallpaper there

    def _spots(self, part):
        """Where PART has something on it, as bands one under the other: the wallpaper between them stays as it is."""
        found = []

        def look_at(widget, top, foot):
            if not widget.get_mapped() or widget.get_opacity() <= 0:
                return
            at, size = widget.translate_coordinates(self, 0, 0), widget.get_allocation()
            if isinstance(widget, Gtk.ScrolledWindow):          # what is scrolled out of it is not to be seen
                top, foot = max(top, at[1]), min(foot, at[1] + size.height)
            if isinstance(widget, Gtk.Box) and not isinstance(widget, MediaCard) or \
                    isinstance(widget, (Gtk.Overlay, Gtk.Viewport, Gtk.ScrolledWindow, look.Fading)):
                widget.forall(look_at, top, foot)
                return
            y, end = max(top, at[1] - self.GLOW), min(foot, at[1] + size.height + self.GLOW)
            if end > y:
                found.append((at[0] - self.GLOW, y, at[0] + size.width + self.GLOW, end))
        look_at(part, 0, self.get_allocated_height())
        bands = []
        for x, y, right, end in sorted(found, key=lambda v: v[1]):
            if bands and y <= bands[-1][3] + self.APART:
                was = bands[-1]
                bands[-1] = (min(was[0], x), was[1], max(was[2], right), max(was[3], end))
            else:
                bands.append((x, y, right, end))
        return bands

    def _rise(self, far):
        before, self.risen = self.risen, max(0.0, far)
        if self.passed is not None or not self.spots:
            self.ground.queue_draw()
            return
        up, down = max(before, self.risen), min(before, self.risen)
        for x, y, right, end in self.spots:
            y, end = int(y - up) - 1, int(end - down) + 1
            if end > 0:
                self.ground.queue_draw_area(int(x), max(0, y), int(right - x) + 1, end - max(0, y))

    def _unflatten(self):
        if self.halt is not None:
            self.halt()
        self.flat, self.risen, self.passed, self.halt = None, 0.0, None, None
        self.queue_draw()
        if self.soft is not None:
            self._harden_later()

    def _fall_back(self):
        """Let go too early: down again."""
        far = self.risen
        stop = metrics.animate(self, 220, lambda t: self._rise(far * (1 - t)), self._unflatten)
        self.halt = stop if self.flat is not None else None

    def compose_cover(self, width, height, scale, ring):
        """kitelock.cover.compose() for this page: its ground, and where the spinner turns, in the middle. It stays
        on the screen from the right PIN until Home has drawn."""
        import cairo
        still = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
        cr = cairo.Context(still)
        cr.scale(scale, scale)
        look.backdrop().paint(cr, 0, 0)
        cr.set_source_rgba(*((1, 1, 1, .30) if self.bright else (.04, .05, .12, .42)))
        cr.paint()
        still.flush()
        size = 2 * round(ring * scale / 2.0)
        return still, (round((width - size) / 2.0), round((height - size) / 2.0), size, size)

    # -- the parts
    def _build_front(self):
        front = self.front
        words_on = add_class(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "ms-on-picture")
        locked = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        image = Gtk.Image.new_from_icon_name("system-lock-screen-symbolic", Gtk.IconSize.MENU)
        image.set_pixel_size(20)
        locked.pack_start(image, False, False, 0)
        self.state = label("Locked", "ms-quiet")
        locked.pack_start(self.state, False, False, 0)
        words_on.pack_start(locked, False, False, 0)
        self.time = add_class(Gtk.Label(), "ms-lock-time")
        words_on.pack_start(self.time, False, False, 4)
        self.date = label("", "ms-lock-date", lines=2)
        words_on.pack_start(self.date, False, False, 0)
        self.weather = label("", "ms-lock-line")
        self.weather.set_no_show_all(True)
        words_on.pack_start(self.weather, False, False, 4)
        self.power_line = label("", "ms-lock-line", lines=2)
        self.power_line.set_no_show_all(True)
        words_on.pack_start(self.power_line, False, False, 4)
        self.words_on = words_on
        self.middle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)      # side by side when the phone lies on its side
        self.middle.pack_start(words_on, False, False, 0)
        front.pack_start(self.middle, True, True, 0)
        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.column.set_margin_start(16)
        self.column.set_margin_end(16)
        self.column.set_valign(Gtk.Align.END)
        self.media = MediaCard(self, "lock")
        self.column.pack_start(self.media, False, False, 0)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.column.pack_start(self.list, False, False, 0)
        scroller = look.scroller(self.column)
        self.fading = look.Fading(scroller)
        self.fading.connect("size-allocate", self._sized)
        self.middle.pack_start(self.fading, True, True, 16)
        foot = Gtk.Box()
        foot.set_margin_bottom(32)
        foot.set_margin_start(12)               # the rounds are 56 in a target of 64: they stand on the margin
        foot.set_margin_end(12)
        from phoneshell import tiles
        self.led = tiles.torch_led()
        self.torch = self._round("kite-torch-symbolic", "Torch", self._torch)
        self.torch.set_no_show_all(self.led is None)
        self.torch.foreach(lambda w: w.show())
        self.torch.set_visible(self.led is not None)
        foot.pack_start(self.torch, False, False, 0)
        # without a torch the camera would stand alone, and the row lean to its side
        self.phone = self._round("call-start-symbolic", "Phone", lambda: self.open_card("kite-calls"))
        self.phone.set_no_show_all(self.led is not None)
        self.phone.foreach(lambda w: w.show())
        self.phone.set_visible(self.led is None)
        foot.pack_start(self.phone, False, False, 0)
        way = Gtk.Button()
        add_class(way, "ms-cell", "ms-lock-way")
        both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        up = Gtk.Image.new_from_icon_name("go-up-symbolic", Gtk.IconSize.BUTTON)
        up.set_pixel_size(20)
        both.pack_start(up, False, False, 0)
        self.way = label("Swipe up to unlock", lines=2)
        both.pack_start(self.way, False, False, 0)
        both.set_valign(Gtk.Align.CENTER)
        add_class(both, "ms-on-picture")
        way.add(both)
        way.set_size_request(-1, 64)
        way.connect("clicked", lambda *_a: self.open_card())
        way.get_accessible().set_name("Unlock with your PIN")
        foot.set_center_widget(way)             # in the middle of the screen, with or without a torch
        self.camera = self._round("camera-photo-symbolic", "Camera", lambda: self.open_card("kite-camera"))
        foot.pack_end(self.camera, False, False, 0)
        front.pack_end(foot, False, False, 0)

    @staticmethod
    def _round(icon, name, call):
        button = add_class(km.IconButton(icon, name, call, size=24), "ms-lock-round")
        button.set_size_request(64, 64)
        return button

    def _build_sign(self):
        self.sign.add(self.card)
        self.back_button = km.IconButton("go-previous-symbolic", "Back to the lock screen", lambda: self.show_stage("front"),
                                         side="start")
        self.back_button.set_no_show_all(self.login)
        self.back_button.set_visible(not self.login)
        self.back_button.foreach(lambda w: w.show())
        self.power_button = km.IconButton("system-shutdown-symbolic", "Power", self.show_power, side="end")
        for button, side in ((self.back_button, Gtk.Align.START), (self.power_button, Gtk.Align.END)):
            button.set_halign(side)
            button.set_valign(Gtk.Align.START)
            button.set_margin_top(40)
            self.sign.add_overlay(button)
        for side in ("start", "end"):
            getattr(self.card, "set_margin_" + side)(16)
        foot = self.foot = Gtk.Box()
        call = Gtk.Button()
        add_class(call, "km-text")
        inside = Gtk.Box(spacing=8)
        inside.pack_start(Gtk.Image.new_from_icon_name("call-start-symbolic", Gtk.IconSize.BUTTON), False, False, 0)
        inside.pack_start(km.Label("Emergency call" if look.text_scale() < 1.3 else "Emergency"), False, False, 0)
        call.add(inside)
        call.get_accessible().set_name("Emergency call")
        call.connect("clicked", lambda *_a: self.show_emergency())
        call.set_size_request(-1, 64)           # they stand in the corners
        foot.pack_start(call, False, False, 0)
        foot.pack_end(self.card.face, False, False, 0)
        self.keys = km.TextButton("Use a password", self.card.other_way)
        self.keys.set_no_show_all(True)
        self.keys.get_child().show()
        foot.pack_end(self.keys, False, False, 0)
        self.keys.set_size_request(-1, 64)
        self.card.face.set_size_request(-1, 64)
        foot.set_valign(Gtk.Align.END)          # words in a button of 16 start and end on the margin
        self.sign.add_overlay(foot)
        self._lay()
        self.connect("size-allocate", lambda *_a: look.turned() != self.turned and GLib.idle_add(self._lay))

    turned = None

    def _lay(self):
        """Upright, or on its side."""
        turned = look.turned()
        if turned != self.turned:
            self.turned = turned
            self.middle.set_orientation(Gtk.Orientation.HORIZONTAL if turned else Gtk.Orientation.VERTICAL)
            self.middle.set_homogeneous(turned)
            self.middle.set_child_packing(self.words_on, turned, True, 0, Gtk.PackType.START)
            self.words_on.set_valign(Gtk.Align.CENTER if turned else Gtk.Align.START)
            self.front.set_margin_top(40 if turned else 52)
            self.card.lay(turned)
            self.foot.set_halign(Gtk.Align.START if turned else Gtk.Align.FILL)      # the keys need the other side
        self._room()
        return False

    def _room(self):
        foot = self.keyboard.keys_height() + 4 if self.keyboard_on else 24
        self.foot.set_margin_bottom(foot)
        self.card.set_margin_top(40 if self.turned else 104 if look.output()[2] >= 700 else 80)      # a low screen: the keys come first
        self.card.set_margin_bottom((foot if self.keyboard_on else 32) if self.turned else foot + 64)

    _room_was = 0

    def _sized(self, _widget, area):
        if area.height != self._room_was:
            self._room_was = area.height
            GLib.idle_add(self._whole_cards)

    # -- stages
    def show_stage(self, stage, animate=True):
        """Another page. The movement to it is not worth a phone that stays shut."""
        try:
            self._show_stage(stage, animate)
        except Exception as e:                              # noqa: BLE001
            if not animate:
                raise
            print("phonelock: %s: %s" % (type(e).__name__, e), file=sys.stderr, flush=True)
            self.halt = self.flat = self.passed = None
            self._show_stage(stage, False)

    def _show_stage(self, stage, animate):
        stage = "front" if stage == "clock" else stage
        if self.login and stage == "front":
            stage = "card"
        changed = stage != self.stage
        moves = animate and changed and stage != "other" and self.stage != "other" and self.get_mapped()
        if moves:
            if self.halt is not None:           # it was on its way elsewhere
                self._unflatten()
            self._flatten(self.front if stage == "card" else self.sign)
        else:
            self._unflatten()
        self.stage = stage
        self.front.set_visible(stage == "front")
        self.sign.set_visible(stage == "card")
        if self.other is not None and stage != "other":
            self.other.destroy()
            self.other = None
            self._theme(False)
        self.bar.big_clock(stage == "front")
        self.ground.queue_draw()
        if stage == "card":
            self.card.use(self.card.length)
            self.keys_wanted()
        elif self.keyboard is not None:
            self.show_keyboard(False)
            self.card.clear()
        shown = self.front if stage == "front" else self.sign
        if moves:
            from_, self.passed = self.risen, 0.0
            shown.set_opacity(0.0)

            def step(t):
                self.passed = t
                shown.set_opacity(max(0.0, (t - .25) / .75))        # the old words are going first
                self._rise(from_ + 48 * t if stage == "card" else 0.0)
            stop = metrics.animate(self, 200, step, self._unflatten)
            self.halt = stop if self.passed is not None else None       # with reduced motion it is there already
        else:
            shown.set_opacity(1.0)

    def open_card(self, after=None):
        self.after = after
        self.show_stage("card")
        if self.wants is not None and not os.path.exists(DOWN):
            self.wants()

    def _touched(self, gesture, *_a):
        self.speed = curves.Speed()
        self.speed.add(when(gesture), 0.0)
        if self.stage != "other" and self.flat is None:
            GLib.idle_add(self._soften)

    def _dragged(self, gesture, dx, dy):
        if self.stage == "card" and self._from_the_edge() and dx > metrics.SLOP and dx > abs(dy):
            claim(gesture)                      # Back
        if self.stage != "front":
            return
        if self.flat is None and (abs(dy) < metrics.SLOP or abs(dx) > abs(dy)):
            return
        self.speed.add(when(gesture), dy)
        if self.flat is None and dy < 0 and not self._list_scrolls() and self.halt is None:
            claim(gesture)
            self._flatten(self.front)
        if self.flat is not None and self.halt is None:
            self._rise(-dy)

    def _from_the_edge(self):
        ok, x, _y = self.drag.get_start_point()
        return ok and x < EDGE and not self.login

    def _list_scrolls(self):
        """More notifications than fit: a drag on them scrolls first."""
        parent = self.column.get_parent()
        while parent is not None and not isinstance(parent, Gtk.ScrolledWindow):
            parent = parent.get_parent()
        if parent is None:
            return False
        adj = parent.get_vadjustment()
        _ok, _x, y = self.drag.get_start_point()
        at = parent.translate_coordinates(self, 0, 0)
        return adj.get_upper() > adj.get_page_size() + 2 and at is not None and \
            at[1] <= y < at[1] + parent.get_allocated_height()

    def _let_go(self, gesture, dx, dy):
        claimed = gesture.get_sequence_state(gesture.get_last_updated_sequence()) == Gtk.EventSequenceState.CLAIMED
        if self.stage == "front" and self.speed is not None and dy < 0:
            aim = curves.projected(dy, self.speed.value(when(gesture)))
            if aim < -90 and claimed:
                self.open_card()
                return
        if self.stage == "card" and claimed and self._from_the_edge() and dx > 48:
            self.show_stage("front")
        elif self.flat is not None and self.halt is None:
            self._fall_back()

    # -- the clock and what the shell knows
    def _when(self, hour, minute):
        return clock.time_text(time.mktime(time.localtime()[:3] + (hour, minute, 0, 0, 0, -1)), self.twelve_hour)

    def tick(self, now=None):
        if self.is_dark():
            return
        text = clock.time_text(now, self.twelve_hour)
        self.time.set_text(text)
        self.small.set_text(text)
        from phoneshell import glance
        import datetime
        self.date.set_text(glance.date_text(now or datetime.datetime.now()))
        if getattr(self, "bus", None) is not None:              # a lock may last a night: yesterday's rain is none
            self._ask("Glance", self.show_glance)

    def watch_shell(self):
        """Notifications and the weather come from the shell, already without
        what must not be read here (phoneshell.lockfeed)."""
        self.bus = None
        if self.login:
            return
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            return
        self.bus.signal_subscribe("org.kiteos.Shell", "org.kiteos.PhoneShell1", "NotesChanged", "/org/kiteos/PhoneShell1", None,
                                  Gio.DBusSignalFlags.NONE, lambda *_a: self._ask("Notes", self.show_notes))
        self._ask("Notes", self.show_notes)
        self._ask("Glance", self.show_glance)

    def _ask(self, method, take):
        def came(bus, result):
            try:
                take(json.loads(bus.call_finish(result).unpack()[0]))
            except (GLib.Error, ValueError, KeyError, TypeError):
                pass                                    # the shell is being started again: it tells later
        self.bus.call("org.kiteos.Shell", "/org/kiteos/PhoneShell1", "org.kiteos.PhoneShell1", method, None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 2000, None, came)

    def show_glance(self, lines):
        said = next((line["text"] for kind, line in lines if kind == "weather"), "")
        if said != self.weather.get_text():
            self.weather.set_text(said)
        self.weather.set_visible(bool(said))

    def show_notes(self, found):
        for child in self.list.get_children():
            child.destroy()
        for note in found[:NOTE_ROWS]:
            self.list.pack_start(self._note(note), False, False, 0)
        self.list.show_all()
        self.more = None
        GLib.idle_add(self._whole_cards)

    more = None

    def _whole_cards(self):
        """As many cards as fit whole; the others are counted in a line. One
        always shows, if need be under the soft edge."""
        cards = [c for c in self.list.get_children() if c is not self.more]
        room, width = self.fading.get_allocated_height(), self.fading.get_allocated_width() - 32
        if not cards or width < 100 or not self.front.get_visible():
            return False
        used = self.media.get_preferred_height_for_width(width)[1] + 12 if self.media.get_visible() else 0
        fits = 0
        for i, card in enumerate(cards):
            card.show()
            used += card.get_preferred_height_for_width(width)[1] + (12 if i else 0)
            if used + (34 if i < len(cards) - 1 else 0) > room and i:
                break
            fits = i + 1
        for card in cards[fits:]:
            card.hide()
        if self.more is None:
            self.more = add_class(Gtk.Box(), "ms-on-picture")
            self.more.words = label("", "ms-lock-line")
            self.more.words.show()
            self.more.pack_start(self.more.words, True, True, 0)
            self.more.set_no_show_all(True)
            self.list.pack_end(self.more, False, False, 0)
        self.more.words.set_text("%d more" % (len(cards) - fits))
        self.more.set_visible(fits < len(cards))
        return False

    def _note(self, note):
        button = add_class(Gtk.Button(), "ms-cell", "ms-lock-note")
        glass = look.Glass("lock-bright" if self.bright else "lock", 24)
        row = Gtk.Box(spacing=16)
        row.set_border_width(16)
        icon = app_image({"app_name": note["app"], "desktop_entry": note["entry"], "app_icon": note["icon"]}, 24)
        icon.set_valign(Gtk.Align.START)
        row.pack_start(icon, False, False, 0)
        both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        head = Gtk.Box(spacing=8)
        head.pack_start(label(note["app"], "ms-lock-small", xalign=0), True, True, 0)
        when = label(notes.ago(note["time"]), "ms-lock-small", xalign=1)
        when.set_ellipsize(Pango.EllipsizeMode.NONE)
        head.pack_end(when, False, False, 0)
        both.pack_start(head, False, False, 0)
        both.pack_start(label(note["title"], "ms-lock-strong", xalign=0), False, False, 0)
        if note["text"]:
            both.pack_start(label(note["text"], "ms-lock-text", lines=2, xalign=0), False, False, 0)
        row.pack_start(both, True, True, 0)
        glass.pack_start(row, True, True, 0)
        button.add(glass)
        button.get_accessible().set_name("%s, %s. Unlock to open" % (note["app"], note["title"]))
        button.connect("clicked", lambda *_a: self.open_card(note["id"]))
        return button

    def leaving(self):
        """Unlocked: the way to what was tapped."""
        self.card.tries.right()
        try:
            os.unlink(DOWN)
        except OSError:
            pass
        if isinstance(self.after, int) and self.bus is not None:
            self.bus.call("org.kiteos.Shell", "/org/kiteos/PhoneShell1", "org.kiteos.PhoneShell1", "Unlocked",
                          GLib.Variant("(u)", (self.after,)), None, Gio.DBusCallFlags.NO_AUTO_START, 2000, None, None)
        elif self.after:
            try:
                # in a scope of its own, as from Home: what stays in the desktop's is never paused
                GLib.spawn_async(["/usr/lib/kite/shell/kite-run-app", "--id", self.after, "--", self.after], flags=GLib.SpawnFlags.SEARCH_PATH)
            except GLib.Error as e:
                phoneshell.log("%s: %s" % (self.after, e.message))

    # -- a face, a finger
    def set_hint(self, methods):
        self.front_words(None)
        del methods

    def front_words(self, text):
        self.way.set_text(text if text else ("Look at the camera, or swipe up" if "face" in (self.card.methods or ()) else
                                             "Swipe up to unlock") if hasattr(self, "card") and hasattr(self, "way") else "")

    # -- states
    def set_battery(self, state):
        self.bar.set_battery(state)
        percent, charging, _icon = state if state else (None, False, None)
        low = state is not None and not charging and percent <= 15
        text = ""
        if state and charging:
            text = "Charging · %d %%" % percent if percent < 100 else "Charged"
        elif low:
            text = "Battery low · %d %%" % percent
        self.power_line.set_text(text)
        self.power_line.set_visible(bool(text))
        context = self.power_line.get_style_context()
        (context.add_class if low else context.remove_class)("ms-low")

    def set_network(self, state):
        self.bar.set_network(state)

    def set_media(self, player, on_command=None):
        if on_command is not None:
            self.on_media_command = on_command
        was = self.media.get_visible()
        self.media.show_player(player)
        if was != self.media.get_visible():
            GLib.idle_add(self._whole_cards)

    @property
    def device(self):                                   # what MediaCard's buttons press
        return self

    @property
    def players(self):
        return self

    def command(self, method):
        if self.on_media_command:
            self.on_media_command(method)

    def _torch(self):
        from phoneshell import tiles
        on = not tiles.read_number(self.led + "/brightness")
        top = tiles.read_number(self.led + "/max_brightness") or 1
        try:
            Gio.bus_get_sync(Gio.BusType.SYSTEM, None).call(
                "org.freedesktop.login1", "/org/freedesktop/login1/session/auto", "org.freedesktop.login1.Session",
                "SetBrightness", GLib.Variant("(ssu)", ("leds", os.path.basename(self.led), top if on else 0)), None,
                Gio.DBusCallFlags.NONE, 2000, None, None)
        except GLib.Error as e:
            phoneshell.log("torch: %s" % e.message)
        (self.torch.get_style_context().add_class if on else self.torch.get_style_context().remove_class)("on")
        self.torch.get_accessible().set_name("Torch, %s" % ("on" if on else "off"))

    # -- a call that comes in, an alarm that rings (kitecalls; it rings without us too)
    def _calls(self):
        self.calls = None
        try:
            if self.login:                      # nobody's session: the call as ModemManager has it
                from . import ringing
                self.calls = ringing.SignInCall(self._call_shown, self._when)
                self.calls.is_shown = False
            else:
                from kitecalls.callscreens import CallOverlay
                self.calls = CallOverlay(shown=self._call_shown, locked=True)
        except Exception as e:                  # not installed, or its service is away
            phoneshell.log("no calls on the lock screen: %s" % e)
            return
        self.calls.set_no_show_all(True)        # the window's show_all() would lay its empty ground over the lock for good
        self.add_overlay(self.calls)
        self._call_shown(bool(self.calls.is_shown))

    typing = False
    dark = None                                 # the sign-in's own (dark.py)

    def is_dark(self):
        return self.dark is not None and self.dark.dark

    def _must_be_seen(self):
        """A call, an alarm (also when somebody has gone from its page to the PIN), an emergency call."""
        if self.calls is not None and (self.calls.get_visible() or self.calls.Alarm):
            return True
        return bool(self.stage == "other" and getattr(self.other, "busy", False))

    def _half_a_pin(self):
        """Nobody goes on with it: whoever comes later types a whole one, and the first digits would make it a wrong one."""
        if not self.card.busy:
            self.card.clear()
            self.card.dots.set_filled(0)

    def _lit(self):
        """The sign-in can be seen again, or a minute has begun: what stood still in the dark, and while the phone slept."""
        self.tick()
        if not self.card.pad.get_sensitive():
            self.card.show_wait()

    def _call_shown(self, yes):
        """Over everything while there is one; then the lock is as it was."""
        if self.calls is None:                  # told while it is being made
            return
        was = self.calls.get_visible()
        if yes and not was:
            self.typing = self.keyboard_on
        self.calls.set_visible(yes)
        for part in (self.front, self.sign):    # nothing of the page is under it for a finger or a screen reader
            part.set_child_visible(not yes)
        if (yes or was) and self.dark is not None:      # at its end for a moment more
            self.dark.light()
        if self.keyboard is not None:           # it comes back if it was there when the call came
            self.show_keyboard(not yes and self.typing)

    # -- emergency call, power
    def _cover(self, widget):
        if self.other is not None:              # the power menu, whose Emergency call this is
            self.other.destroy()
        self.other = widget
        self._theme(getattr(widget, "themed", False))
        self.add_overlay(widget)
        widget.show_all()
        self.stage = "other"
        self.front.hide()
        self.sign.hide()
        if self.keyboard is not None:
            self.show_keyboard(False)
        self.ground.queue_draw()

    def show_emergency(self):
        self._cover(emergency.view(lambda: self.show_stage("card", animate=False), own=self.login, person=self.person_name,
                                   cover=self._cover if self.login else None))

    # -- the recovery key, after a restart (kitecrypt)
    shut = None

    def can_recover(self):
        """Is this the sign-in, and the home still shut? Asked once, after a wrong PIN, beside
        the drawing: the dots are shaking just then. The button comes with the answer."""
        if not self.login or not self.person_name:
            return False
        if self.shut is None:
            self.shut = False

            def told(state):
                self.shut = state["encrypted"] and not state["open"]
                self.card.show_forgot(self.shut and (bool(self.card.tries.wrong) or bool(self.card.message.get_text())))
            try:
                import kiteui
                from kitecrypt import client
                name = self.person_name
                kiteui.run_async(lambda: client.state(name), told, lambda e: phoneshell.log("no recovery key here: %s" % e))
            except ImportError as e:            # not installed whole
                phoneshell.log("no recovery key here: %s" % e)
        return self.shut

    def show_recover(self):
        from kitecrypt.recover import Recover

        def done(digits, full):
            self.show_stage("card", animate=False)
            if digits is not None:
                self.shut = False
                self.card.known = digits
                self.card.tries.wrong, self.card.tries.until = 0, 0.0
                self.card.use(digits)
                self.card.message.set_text(
                    "Open, but the phone is full: this holds until you restart. Make room, then use the recovery key once more." if full else
                    "Open again. Enter your new PIN." if digits else "Open again. Enter your new password.")
                self.keys_wanted()
        self._cover(Recover(self.person_name, done))

    def show_power(self):
        from phoneshell.cards import PowerMenu
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_valign(Gtk.Align.END)
        box.set_margin_bottom(40)
        for side in ("start", "end"):
            getattr(box, "set_margin_" + side)(16)
        from phoneshell import ending
        refused = label("", "ms-lock-error", lines=4)
        box.pack_start(refused, False, False, 0)
        pair = Gtk.Box(spacing=12, homogeneous=True)
        for icon, words, action in (("system-shutdown-symbolic", "Shut down", "shutdown"),
                                    ("system-reboot-symbolic", "Restart", "restart")):
            pair.pack_start(PowerMenu.tile(icon, words, None, lambda a=action: ending.end(a, refused.set_text)), True, True, 0)
        box.pack_start(pair, False, False, 0)
        call = km.BigButton("Emergency call", self.show_emergency, "call-start-symbolic", "danger")
        box.pack_start(call, False, False, 0)
        box.pack_start(km.BigButton("Cancel", lambda: self.show_stage("clock"), kind="plain"), False, False, 0)
        self._cover(box)

    # -- the keyboard, for a password
    def keys_wanted(self):
        password = self.stage == "card" and not self.card.length
        words = "Use a PIN" if password else "Use a password"
        self.keys.get_child().set_text(words if look.text_scale() < 1.3 else "PIN" if password else "Password")
        self.keys.get_accessible().set_name(words)
        self.keys.set_visible(self.stage == "card" and self.card.secret and self.card.entry.get_text() == "")
        if self.keyboard is not None:
            self.show_keyboard(password)

    def add_keyboard(self, person=True):
        self.keyboard = km.EntryKeyboard(self.card.entry, person, on_away=lambda: self.show_keyboard(False))
        self.add_overlay(self.keyboard)
        self.keyboard.set_no_show_all(True)
        self.card.entry.connect("button-release-event", lambda *_a: self.show_keyboard(True) and False)
        return self.keyboard

    def show_keyboard(self, on):
        if self.keyboard is None:
            return
        self.keyboard_on = bool(on) and self.stage == "card" and not self.card.length
        self.keyboard.set_visible(self.keyboard_on)     # hidden it would still throw its shadow
        self.keyboard.set_reveal_child(self.keyboard_on)
        self._room()
        self.card.focus()

    def hide_on_typing(self, event):
        if not self.keyboard_on or event.is_modifier:
            return False
        self.show_keyboard(False)
        return True

    # -- what the laptop's screen has beside
    def add_corner_button(self, _icon, _words, _callback, left=False):
        del left
        return Gtk.Button()                             # Sleep is the power key here

    def mark_corners(self):
        pass

    def set_light(self, _light):
        pass

    def set_glass(self, _light):
        pass


class _Backdrop:
    """kitelock's Backdrop as far as kite-greeter uses it."""

    @staticmethod
    def prepare_for_screen(done):
        from kiteshell import mica
        name, width, height = look.output()
        if mica.frosted(name, width, height, ready=done) is not None:
            GLib.idle_add(lambda: done() and False)


def _fixed_picture(path):
    """The login screen's background is not the person's wallpaper."""
    from kiteshell import mica
    if os.path.isfile(path):
        mica.picture_for = lambda _output: (path, "fill")



class Avatar(km.Avatar):
    """kitelock.ui.Avatar's outside, for the people of a login screen with several."""

    def __init__(self, size):
        super().__init__("?", size)

    def set_file(self, _path):
        pass


