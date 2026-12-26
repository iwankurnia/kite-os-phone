"""The look the lock screen and the login screen share (GTK 3).

  Screen    one monitor's worth: the picture, a large clock ("clock" stage,
            over the sharp picture) or the sign-in ("card" stage, over the
            frosted one, with a small clock at the top), and the corners
            (network, battery, buttons with their words; on the login
            screen the people at the bottom left)
  Card      the sign-in, straight on the frosted picture as on Windows 11:
            the person's picture (large, round, a soft shadow), the name,
            one text box with the arrow inside its right end, one line for a
            message or the Caps Lock hint, one line for a finger or a face
  Backdrop  the sharp and the frosted picture (kitelock/wallpaper.py), one
            fading into the other with the stage
  Avatar    a picture in a circle, or a drawn figure when there is none
  MediaCard what is playing (lock screen only): the cover, the title and
            the artist, previous / play-pause / next, at the bottom middle on
            both stages, as on a phone's or Windows 11's lock screen

The sign-in is a glass card on the frosted picture, which keeps its own light
(owner, 2026-12-24: "lighter", "can we design new looks"); the corners are glass
too. The glass is light with dark words on a light picture and dark with white
ones on a dark picture (.glass-light, .glass-dark: wallpaper.is_light). The large
clock is white on a dark picture and dark on a light one (.on-dark,
.on-light), measured where the clock is.

Nothing here moves by itself: the stage change is one short cross-fade
(FADE), and the clock's text is set by whoever owns the Screen (once a
minute).
"""
import math
import os
import sys

import cairo
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from . import clock, wallpaper  # noqa: E402

CSS = os.environ.get("KITE_LOCK_CSS", "/usr/share/kite/shell/lock.css")
FADE = 150                      # ms, the one animation
PLAIN = (0.106, 0.165, 0.227)   # the compositor's background colour, when there is no picture
PORTRAIT = 96                   # px, the person's picture on the sign-in
COVER = 56                      # px, the now-playing cover (corners 56 / 8)
MEDIA_WIDTH = 400               # px, the now-playing card
MEDIA_LIFT = 84                 # px, from the bottom (above the corners' row)
MEDIA_ROOM = 64                 # px: the media card's height before it is first laid out
CLOCK_ROOM = 64                 # px from the top to under the small clock, and a little
MEDIA_GAP = 8                   # px between the media card and the sign-in moved up above it
FIELD_WIDTH = 300               # px, the text box (and the button that can take its place)
CLOCK_AREA = (0.2, 0.05, 0.6, 0.45)     # where the large clock is, as parts of the screen
KEYBOARD_LIFT = 76              # px: the corners' row, between the sign-in and the on-screen keyboard
SHADE = 100                     # px round the card that its shadow reaches: 18 + 48 in lock.css, which GTK blurs over half as much again
CARD_LIFT = 28                  # px: .kl-middle's margin in lock.css, the sign-in a little above the middle


def load_css(*extra):
    """Load lock.css, then any further style sheets (the login screen's
    accent colour) over it."""
    try:                            # KiteOS's own windows: not the theme's controls for other apps
        import kitetheme
        kitetheme.mark_own()
    except Exception as e:          # never stop a lock screen over its looks
        print("kitelock: kitetheme: %s" % e)
    screen = Gdk.Screen.get_default()
    for step, path in enumerate((CSS,) + extra):
        if not path:
            continue
        provider = Gtk.CssProvider()
        try:
            provider.load_from_path(path)
        except Exception as e:      # a broken style sheet must not stop a lock screen
            print("kitelock: %s: %s" % (path, e))
            continue
        Gtk.StyleContext.add_provider_for_screen(screen, provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + step)


def add_class(widget, *names):
    for name in names:
        widget.get_style_context().add_class(name)
    return widget


def corner_button(icon, label, callback):
    """A corner button: one symbolic icon and its word ("Sleep"). The word is
    on the button, not in a tooltip: a lock surface cannot show tooltips at
    all (it has no parent window for a pop-up), and a word is clearer than a
    picture alone. It takes the keyboard (Tab) and shows the focus ring."""
    button = Gtk.Button()
    box = Gtk.Box(spacing=8)
    box.pack_start(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON), False, False, 0)
    box.pack_start(Gtk.Label(label=label), False, False, 0)
    button.add(box)
    button.get_accessible().set_name(label)
    button.set_focus_on_click(False)
    button.connect("clicked", lambda _b: callback())
    return add_class(button, "kl-pill")


class Backdrop(Gtk.DrawingArea):
    """The picture, filling the widget: the sharp one (`sharp=True`, for
    the clock stage) and the frosted one, mixed by set_mix(0 to 1). Both are
    made once per size; the frosted one comes from the cache, or is made in
    a thread while the sharp one under a dark tint stands in.
    `on_light(bool)` is told whether the sharp picture is light where the
    large clock is, `on_glass(bool)` whether the frosted one is light, or the
    sharp one while that is made."""

    def __init__(self, path, on_light=None, sharp=True, on_glass=None):
        super().__init__()
        self.path = path
        self.on_light = on_light
        self.on_glass = on_glass or (lambda _light: None)
        self.want_sharp = sharp
        self.sharp = None
        self.frosted = None
        self.size = None
        self.mix = 1.0 if not sharp else 0.0
        self.fade = None            # (start time in µs, from, to) while fading
        self.connect("draw", self.draw)

    def prepare(self, width, height, done=None):
        """Read the pictures for this size. DONE(), when given, is called once the frosted one is there, or it is
        known that there will be none: the login page is shown then, so that it does not change its background
        before people's eyes."""
        if self.size == (width, height) or width < 2 or height < 2:
            if done:
                done()
            return
        self.size = (width, height)
        self.sharp = self.frosted = None
        if not self.path:
            if done:
                done()
            return
        self.frosted = wallpaper.load_cached(self.path, width, height)
        if self.frosted is not None:
            self.on_glass(wallpaper.is_light(self.frosted))
            if done:
                done()
        if self.want_sharp or self.frosted is None:
            pixbuf = wallpaper.sharp(self.path, width, height)
            if pixbuf is not None:
                self.sharp = Gdk.cairo_surface_create_from_pixbuf(pixbuf, 1, None)
                if self.on_light:
                    self.on_light(wallpaper.lightness(pixbuf, CLOCK_AREA) > 0.62)
        if self.frosted is None:
            if self.sharp is not None:
                self.on_glass(wallpaper.is_light(self.sharp))
            size = (width, height)

            def made(surface):
                self.got_frosted(size, surface)
                if done:
                    done()
            wallpaper.make_async(self.path, width, height, made)

    def prepare_for_screen(self, done):
        """prepare() for the screen this will fill, before its window is there. One window over several screens has a
        size that is only known then: DONE() at once."""
        display = Gdk.Display.get_default()
        if display.get_n_monitors() != 1:
            done()
            return
        monitor = display.get_monitor(0)
        size, scale = monitor.get_geometry(), max(1, monitor.get_scale_factor())
        self.prepare(size.width * scale, size.height * scale, done)

    def got_frosted(self, size, surface):
        if surface is None or size != self.size:
            return
        self.frosted = surface
        self.on_glass(wallpaper.is_light(surface))
        if not self.want_sharp:
            self.sharp = None
        self.queue_draw()

    def set_mix(self, mix, animate=True):
        """0: the sharp picture, 1: the frosted one."""
        if not animate or not self.get_mapped():
            self.fade = None
            self.mix = mix
            self.queue_draw()
            return
        clock_ = self.get_frame_clock()
        if clock_ is None:
            self.mix = mix
            self.queue_draw()
            return
        start = self.fade is None
        self.fade = (clock_.get_frame_time(), self.mix, mix)
        if start:
            self.add_tick_callback(self.tick)

    def tick(self, _widget, frame_clock):
        if self.fade is None:
            return False
        begun, a, b = self.fade
        t = min(1.0, (frame_clock.get_frame_time() - begun) / (FADE * 1000.0))
        self.mix = a + (b - a) * t
        self.queue_draw()
        if t >= 1.0:
            self.fade = None
            return False
        return True

    def draw(self, _widget, cr):
        scale = max(1, self.get_scale_factor())
        width, height = self.get_allocated_width(), self.get_allocated_height()
        self.prepare(width * scale, height * scale)
        if self.sharp is None and self.frosted is None:
            cr.set_source_rgb(*PLAIN)
            cr.paint()
            return False
        cr.save()
        cr.scale(1.0 / scale, 1.0 / scale)
        mix = self.mix
        if self.sharp is not None and (mix < 1 or self.frosted is None):
            cr.set_source_surface(self.sharp, 0, 0)
            cr.paint()
            if self.frosted is None and mix > 0:
                r, g, b, a = wallpaper.SCRIM
                cr.set_source_rgba(r, g, b, a * mix)
                cr.paint()
        if self.frosted is not None and (mix > 0 or self.sharp is None):
            cr.set_source_surface(self.frosted, 0, 0)
            if mix >= 1 or self.sharp is None:
                cr.paint()
            else:
                cr.paint_with_alpha(mix)
        cr.restore()
        return False


class _OwnAvatar(Gtk.DrawingArea):
    """A picture in a circle; a drawn figure on a tinted circle without one.
    Only used when the shared one (kiteui.Avatar) cannot be loaded: a lock
    screen must come up whatever else is missing."""

    def __init__(self, size):
        super().__init__()
        self.size = size
        self.pixbuf = None
        self.set_size_request(size, size)
        self.set_halign(Gtk.Align.CENTER)
        self.connect("draw", self.draw)

    def set_file(self, path):
        self.pixbuf = None
        if path:
            try:
                px = self.size * max(1, self.get_scale_factor())
                image = GdkPixbuf.Pixbuf.new_from_file(path)
                w, h, x, y = wallpaper.cover(image.get_width(), image.get_height(), px, px)
                image = image.scale_simple(w, h, GdkPixbuf.InterpType.BILINEAR)
                self.pixbuf = image.new_subpixbuf(x, y, px, px)
            except Exception:       # not a picture: the drawn figure
                self.pixbuf = None
        self.queue_draw()

    def draw(self, _widget, cr):
        size, r = self.size, self.size / 2.0
        cr.arc(r, r, r, 0, 2 * math.pi)
        cr.clip()
        if self.pixbuf is not None:
            scale = size / float(self.pixbuf.get_width())
            cr.scale(scale, scale)
            Gdk.cairo_set_source_pixbuf(cr, self.pixbuf, 0, 0)
            cr.paint()
            return False
        found, accent = self.get_style_context().lookup_color("theme_selected_bg_color")
        red, green, blue = (accent.red, accent.green, accent.blue) if found else (0.1, 0.45, 0.91)
        cr.set_source_rgb(0.86 + 0.14 * red, 0.86 + 0.14 * green, 0.86 + 0.14 * blue)
        cr.paint()
        cr.set_source_rgb(red, green, blue)
        cr.arc(r, size * 0.40, size * 0.17, 0, 2 * math.pi)      # head
        cr.fill()
        cr.arc(r, size * 1.02, size * 0.36, 0, 2 * math.pi)      # shoulders
        cr.fill()
        return False


def _shared_avatar():
    """KiteOS's one account picture (kiteui.Avatar, A1-12): the same default
    picture on the login screen, the lock screen, Start and Settings."""
    lib = os.environ.get("KITE_UI_LIB", "/usr/lib/kite/ui")
    try:
        if os.path.isdir(lib) and lib not in sys.path:
            sys.path.append(lib)
        import kiteui
        return kiteui.Avatar
    except Exception as e:                  # never stop a lock screen over a picture
        print("kitelock: the shared avatar is missing (%s); using its own" % e)
        return None


Avatar = _shared_avatar() or _OwnAvatar


class Portrait(Gtk.Overlay):
    """The person's picture, large and round, on a soft shadow."""
    PAD = 16                    # room round the picture for the shadow

    def __init__(self, size):
        super().__init__()
        self.size = size
        shadow = Gtk.DrawingArea()
        shadow.set_size_request(size + 2 * self.PAD, size + 2 * self.PAD)
        shadow.connect("draw", self.draw_shadow)
        self.add(shadow)
        self.avatar = Avatar(size)
        self.avatar.set_halign(Gtk.Align.CENTER)
        self.avatar.set_valign(Gtk.Align.CENTER)
        self.add_overlay(self.avatar)
        self.set_halign(Gtk.Align.CENTER)

    def set_file(self, path):
        self.avatar.set_file(path)

    def draw_shadow(self, widget, cr):
        c = widget.get_allocated_width() / 2.0
        cy = widget.get_allocated_height() / 2.0 + 3
        r = self.size / 2.0
        shade = cairo.RadialGradient(c, cy, r - 8, c, cy, r + self.PAD)
        shade.add_color_stop_rgba(0, 0, 0, 0, 0.16)
        shade.add_color_stop_rgba(0.45, 0, 0, 0, 0.06)
        shade.add_color_stop_rgba(1, 0, 0, 0, 0)
        cr.set_source(shade)
        cr.arc(c, cy, r + self.PAD, 0, 2 * math.pi)
        cr.fill()
        return False


class Card(Gtk.Box):
    """The sign-in: who, a box to type in, and what there is to say, on a
    card of glass (lock.css).

    on_submit(text) is called for Enter or the arrow with what was typed
    (never for an empty box), and with None for the plain button that
    replaces the box when nothing has to be typed (offer())."""

    def __init__(self, on_submit, prompts=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.CENTER)
        add_class(self, "kl-card")
        self.on_submit = on_submit
        self.glass, self.looks = None, 0
        self.connect("style-updated", self.restyled)
        self.busy = False
        self.prompts = prompts
        if prompts:                 # its line is always there, empty mostly
            add_class(self, "kl-prompts")
        self.text = ""              # the message line's message
        self.error = False
        self.caps_on = False

        self.avatar = Portrait(PORTRAIT)
        self.pack_start(self.avatar, False, False, 0)
        self.name = add_class(Gtk.Label(), "kl-name")
        self.name.set_ellipsize(Pango.EllipsizeMode.END)
        self.name.set_max_width_chars(22)
        self.pack_start(self.name, False, False, 0)

        # The box, with what it asks for above it when that is not the
        # password (the login screen: "User name", a code). GTK 3 hides a
        # box's placeholder while the box has the keyboard, which it always
        # has here. The line is kept (empty) on the login screen so nothing
        # moves when a second step comes; the lock screen only ever asks for
        # a password.
        field = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.CENTER)
        self.prompt = add_class(Gtk.Label(xalign=0), "kl-prompt")
        self.prompt.set_no_show_all(not prompts)
        field.pack_start(self.prompt, False, False, 0)

        # The arrow sits inside the right end of the box, as on Windows 11.
        self.row = add_class(Gtk.Overlay(halign=Gtk.Align.CENTER), "kl-row")
        self.entry = add_class(Gtk.Entry(), "kl-entry")
        self.entry.set_size_request(FIELD_WIDTH, -1)
        self.entry.set_width_chars(1)
        self.entry.set_visibility(False)
        self.entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.entry.set_property("caps-lock-warning", False)     # the line under it says so
        self.entry.get_accessible().set_name("Password")
        self.entry.connect("activate", lambda _e: self.submit())
        self.entry.connect("changed", lambda _e: self.show_placeholder())
        self.go = add_class(Gtk.Button(), "kl-go")
        self.go.add(Gtk.Image.new_from_icon_name("go-next-symbolic", Gtk.IconSize.BUTTON))
        self.go.get_accessible().set_name("Unlock")
        self.go.set_can_focus(False)
        self.go.set_halign(Gtk.Align.END)
        self.go.set_valign(Gtk.Align.CENTER)
        self.go.connect("clicked", lambda _b: self.submit())
        # GTK 3 hides a box's own placeholder while it has the keyboard,
        # which it always has here: this one stays until something is typed,
        # as on Windows ("Password", "Code").
        self.placeholder = add_class(Gtk.Label(label="Password", xalign=0), "kl-placeholder")
        self.placeholder.set_halign(Gtk.Align.START)
        self.row.add(self.entry)
        self.row.add_overlay(self.placeholder)
        self.row.set_overlay_pass_through(self.placeholder, True)
        self.row.add_overlay(self.go)
        field.pack_start(self.row, False, False, 0)

        # The plain button that takes the box's place (offer()): as wide
        # and as tall as the box (lock.css), so nothing moves when one
        # replaces the other.
        self.plain = add_class(Gtk.Button(label="Sign in"), "kl-pill", "accent")
        self.plain.set_size_request(FIELD_WIDTH, -1)
        self.plain.set_halign(Gtk.Align.CENTER)
        self.plain.set_no_show_all(True)
        self.plain.connect("clicked", lambda _b: (not self.busy) and self.on_submit(None))
        field.pack_start(self.plain, False, False, 0)
        self.pack_start(field, False, False, 0)

        # Under the box, two lines whose room is always kept, so that
        # nothing moves when something appears in them:
        #   a message ("Checking…", a wrong password) or the Caps Lock hint;
        #   a finger or a face (kitelock/signin.py): its picture in a small
        #   button, what is happening ("Touch the fingerprint reader") and a
        #   hint ("or type your password"; after a miss "Try again", a link
        #   that starts another attempt, as clicking the picture does).
        #   While the reader or the camera looks, the picture breathes.
        # No tooltips: a lock surface cannot show them.
        status = add_class(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4), "kl-status")
        self.message = add_class(Gtk.Label(), "kl-message")
        self.message.set_line_wrap(True)            # in five lines at most, within a word too: the card keeps its width
        self.message.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.message.set_ellipsize(Pango.EllipsizeMode.END)
        self.message.set_lines(5)
        self.message.set_max_width_chars(1)
        self.message.set_justify(Gtk.Justification.CENTER)
        status.pack_start(self.message, False, False, 0)
        self.line = add_class(Gtk.Box(spacing=8, halign=Gtk.Align.CENTER), "kl-signin-line")
        self.signin = add_class(Gtk.Button(), "kl-signin")
        self.signin_icon = Gtk.Image()
        self.signin.add(self.signin_icon)
        self.signin.set_can_focus(False)
        self.signin.set_no_show_all(True)
        self.signin.connect("clicked", lambda _b: self.retry())
        self.signin_icon.show()
        self.signin_state = None
        self.on_retry = None
        self.signin_text = add_class(Gtk.Label(), "kl-signin-text")
        self.hint = add_class(Gtk.Label(xalign=0), "kl-signin-hint")
        self.hint.set_no_show_all(True)
        self.hint.connect("activate-link", lambda _l, _uri: self.retry() or True)
        # what is happening and, under it, the hint: beside each other they
        # made the card wider when they came (it keeps its width)
        says = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.signin_text.set_xalign(0)
        for widget in (self.signin_text, self.hint):
            widget.set_ellipsize(Pango.EllipsizeMode.END)
            widget.set_max_width_chars(38)
            says.pack_start(widget, False, False, 0)
        self.signin.set_valign(Gtk.Align.CENTER)
        self.line.pack_start(self.signin, False, False, 0)
        self.line.pack_start(says, False, False, 0)
        self.line.get_accessible().set_name("Sign-in options")
        self.line.set_no_show_all(True)
        says.show_all()
        self.hint.hide()
        status.pack_start(self.line, False, False, 0)
        self.pack_start(status, False, False, 0)
        self.message.connect("style-updated", lambda _w: self.keep_room())
        self.keep_room()

    def do_draw(self, cr):
        """The glass with its wide soft shadow is drawn once and kept: drawing the shadow took 20 of the 26 ms of each
        frame while the card fades in."""
        width, height, scale = self.get_allocated_width(), self.get_allocated_height(), self.get_scale_factor()
        look = (width, height, scale, self.looks)
        if self.glass is None or self.glass[0] != look:
            kept = cairo.ImageSurface(cairo.FORMAT_ARGB32, (width + 2 * SHADE) * scale, (height + 2 * SHADE) * scale)
            kept.set_device_scale(scale, scale)
            on = cairo.Context(kept)
            on.translate(SHADE, SHADE)
            self.draw_glass(on)
            self.glass = (look, kept)
        cr.set_source_surface(self.glass[1], -SHADE, -SHADE)
        cr.paint()
        for child in self.get_children():
            self.propagate_draw(child, cr)
        return False

    def restyled(self, *_args):
        self.looks += 1             # light or dark glass, high contrast, another accent

    def draw_glass(self, cr):
        """The card without what is on it, for the pictures of the login page (cover.compose)."""
        context, width, height = self.get_style_context(), self.get_allocated_width(), self.get_allocated_height()
        Gtk.render_background(context, cr, 0, 0, width, height)
        Gtk.render_frame(context, cr, 0, 0, width, height)

    def expect_signin(self, on):
        """Keep room for a finger or a face, so that nothing moves when it is asked for. Without a reader or a camera
        the card ends under the message."""
        self.line.set_visible(bool(on))

    def show_placeholder(self):
        self.placeholder.set_visible(not self.entry.get_text())

    def keep_room(self):
        """Each line's height: one line of its text (the size follows the
        text size setting); the finger's two at least its picture's 28 px."""
        height = self.message.create_pango_layout("Ag").get_pixel_size()[1]
        self.message.set_size_request(-1, height)
        self.line.set_size_request(-1, max(28, 2 * height))

    def take_typing(self, window, event):
        """A letter typed while Tab has put the keyboard on a person, a
        button or the link goes into the box, as on Windows' sign-in
        screen: the box takes the keyboard and GTK hands it the key."""
        char = Gdk.keyval_to_unicode(event.keyval)
        if char <= 32 or char == 127 or event.state & (Gdk.ModifierType.CONTROL_MASK |
                                                        Gdk.ModifierType.MOD1_MASK):
            return
        if self.busy or not self.row.get_visible() or window.get_focus() is self.entry:
            return
        self.focus()

    def retry(self):
        if self.on_retry and self.signin_state == "failed" and not self.busy:
            self.on_retry()
            self.focus()            # the box keeps the keyboard (also after Tab, Enter on the link)

    def submit(self):
        text = self.entry.get_text()
        if self.busy or not text:
            return
        self.on_submit(text)

    def set_person(self, name, picture):
        self.name.set_text(name)
        self.avatar.set_file(picture)

    def ask(self, hint="Password", secret=True):
        """Show the box, empty, for typing `hint`."""
        self.plain.hide()
        self.row.show()
        self.entry.set_text("")
        self.entry.set_visibility(not secret)
        self.placeholder.set_text(hint)
        self.show_placeholder()
        self.entry.get_accessible().set_name(hint)
        self.prompt.set_text("" if hint == "Password" else hint)
        self.set_busy(False)

    def offer(self, label):
        """Nothing to type: one button in place of the box."""
        self.prompt.set_text("")
        self.row.hide()
        self.plain.set_label(label)
        self.plain.show()
        self.set_busy(False)
        self.plain.grab_focus()

    def say(self, text="", error=False):
        self.text = text or ""
        self.error = bool(error and self.text)
        self.show_line()

    def show_line(self):
        """The message, else the Caps Lock hint; one under the other when there are both."""
        caps = "Caps Lock is on" if self.caps_on else ""
        self.message.set_text("\n".join(t for t in (self.text, caps) if t))
        context = self.message.get_style_context()
        if self.error:
            context.add_class("error")
        else:
            context.remove_class("error")

    def set_signin(self, icon=None, state=None, text="", hint=""):
        """The finger-or-face line: state "waiting" (the picture breathes),
        "failed" (the picture is a button that tries again, and the hint's
        "Try again" a link that does the same) or None (gone; `text`, when
        not None, goes to the message line). `hint` is Pango markup
        (signin.retry_hint)."""
        context = self.signin.get_style_context()
        for name in ("waiting", "failed"):
            context.remove_class(name)
        self.signin_state = state
        if state is None or not icon:
            self.signin.hide()
            self.signin_text.set_text("")
            self.hint.set_text("")
            self.hint.hide()
            if text is not None:
                self.say(text)
            return
        self.line.show()
        self.signin_icon.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
        context.add_class(state)
        self.signin.get_accessible().set_name(text)
        self.signin.show()
        self.signin_text.set_text(text or "")
        self.hint.set_markup(hint or "")
        self.hint.set_visible(bool(hint))
        self.say("")

    def set_caps(self, on):
        self.caps_on = bool(on)
        self.show_line()

    def set_busy(self, busy):
        """While a password is being checked nothing can be typed or sent."""
        self.busy = busy
        for widget in (self.entry, self.go, self.plain):
            widget.set_sensitive(not busy)
        if not busy:
            self.focus()

    def clear(self):
        self.entry.set_text("")

    def focus(self):
        if self.row.get_visible():
            self.entry.grab_focus_without_selecting()


class MediaCard(Gtk.EventBox):
    """What is playing, at the bottom middle of the lock screen (both
    stages): the cover, the player's name, the title and the artist, and
    previous / play-pause / next. `update(player)` takes a kiteshell.mpris
    player (a dict) or None (hidden); `on_command(method)` is called with
    "Previous", "PlayPause" or "Next".

    It is an event box that keeps its presses: a press on the card (between
    the buttons, too) does not bring the sign-in up. No tooltips (a lock
    surface cannot show them): the buttons carry accessible names."""

    def __init__(self, on_command):
        super().__init__(halign=Gtk.Align.CENTER, valign=Gtk.Align.END)
        add_class(self, "kl-media")
        self.on_command = on_command
        self.art_uri = None
        self.art = None                     # the cover, cut square at the device scale
        self.loading = None                 # Gio.Cancellable of the cover being read
        self.set_no_show_all(True)
        self.set_size_request(MEDIA_WIDTH, -1)
        self.set_margin_bottom(MEDIA_LIFT)  # in code: GTK 3 ignores a CSS margin on an event box here
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.TOUCH_MASK)
        self.connect("button-press-event", lambda *_: True)
        self.connect("touch-event", lambda *_: True)

        row = Gtk.Box(spacing=12)
        add_class(row, "kl-media-row")
        self.cover = Gtk.DrawingArea()
        self.cover.set_size_request(COVER, COVER)
        self.cover.set_valign(Gtk.Align.CENTER)
        self.cover.connect("draw", self.on_draw)
        row.pack_start(self.cover, False, False, 0)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.app = add_class(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=1),
                             "kl-media-app")
        self.title = add_class(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=1),
                               "kl-media-title")
        self.artist = add_class(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=1),
                                "kl-media-artist")
        for part in (self.app, self.title, self.artist):
            column.pack_start(part, False, False, 0)
        row.pack_start(column, True, True, 0)
        buttons = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
        self.previous = self.button("media-skip-backward-symbolic", "Previous", "Previous")
        self.play = self.button("media-playback-start-symbolic", "Play", "PlayPause")
        self.next = self.button("media-skip-forward-symbolic", "Next", "Next")
        for button in (self.previous, self.play, self.next):
            buttons.pack_start(button, False, False, 0)
        row.pack_start(buttons, False, False, 0)
        self.add(row)
        row.show_all()

    def button(self, icon, name, method):
        button = add_class(Gtk.Button(), "kl-round", "kl-media-button")
        button.add(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
        button.get_accessible().set_name(name)
        button.set_focus_on_click(False)
        button.connect("clicked", lambda _b: self.on_command(method))
        return button

    def update(self, player):
        if not player:
            self.set_cover(None)
            self.hide()
            return
        self.app.set_text(player.get("identity") or "")
        self.app.set_visible(bool(player.get("identity")))
        self.title.set_text(player.get("title") or "")
        self.artist.set_text(player.get("artist") or "")
        self.artist.set_visible(bool(player.get("artist")))
        playing = player.get("status") == "Playing"
        image = self.play.get_child()
        image.set_from_icon_name("media-playback-pause-symbolic" if playing else "media-playback-start-symbolic",
                                 Gtk.IconSize.BUTTON)
        self.play.get_accessible().set_name("Pause" if playing else "Play")
        self.play.set_sensitive(bool(player.get("can_pause") if playing else player.get("can_play")))
        self.previous.set_sensitive(bool(player.get("can_previous")))
        self.next.set_sensitive(bool(player.get("can_next")))
        self.set_cover(player.get("art") or None)
        self.show()

    # ---- the cover ----
    def set_cover(self, uri):
        """Read the cover once per new picture. Only a file on this computer
        (players put the cover in a file, Brave and Chromium too): the lock
        screen fetches nothing from the internet."""
        if uri == self.art_uri:
            return
        self.art_uri = uri
        self.art = None
        if self.loading is not None:
            self.loading.cancel()
            self.loading = None
        self.cover.queue_draw()
        if not uri or not uri.startswith("file://"):
            return
        self.loading = Gio.Cancellable()
        Gio.File.new_for_uri(uri).load_contents_async(self.loading, self.on_cover, uri)

    def on_cover(self, gfile, result, uri):
        try:
            _ok, data, _etag = gfile.load_contents_finish(result)
        except GLib.Error:
            return                          # cancelled, or no such picture: the placeholder stays
        if uri != self.art_uri:
            return
        self.loading = None
        self.art = square_cover(data, COVER * self.get_scale_factor())
        self.cover.queue_draw()

    def on_draw(self, widget, cr):
        size = COVER
        radius = COVER / 8.0
        cr.new_sub_path()
        for x, y, start in ((size - radius, radius, -0.5), (size - radius, size - radius, 0.0),
                            (radius, size - radius, 0.5), (radius, radius, 1.0)):
            cr.arc(x, y, radius, start * math.pi, (start + 0.5) * math.pi)
        cr.close_path()
        cr.clip()
        if self.art is not None:
            scale = widget.get_scale_factor()
            cr.scale(1.0 / scale, 1.0 / scale)
            Gdk.cairo_set_source_pixbuf(cr, self.art, 0, 0)
            cr.paint()
            return False
        ink = widget.get_style_context().get_color(widget.get_state_flags())     # the card's words' (lock.css)
        cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.10)
        cr.paint()
        scale = widget.get_scale_factor()
        info = Gtk.IconTheme.get_default().lookup_icon_for_scale("audio-x-generic-symbolic", 24, scale, 0)
        if info is not None:
            try:
                pixbuf, _was = info.load_symbolic(ink, None, None, None)
                cr.scale(1.0 / scale, 1.0 / scale)
                Gdk.cairo_set_source_pixbuf(cr, pixbuf, (size * scale - pixbuf.get_width()) / 2.0,
                                            (size * scale - pixbuf.get_height()) / 2.0)
                cr.paint_with_alpha(0.7)
            except GLib.Error:
                pass
        return False


def square_cover(data, side):
    """Picture bytes -> a SIDE x SIDE pixbuf, filled and cut in the middle
    (or None when the bytes are not a picture)."""
    try:
        loader = GdkPixbuf.PixbufLoader()
        loader.write(data)
        loader.close()
        pixbuf = loader.get_pixbuf()
    except GLib.Error:
        return None
    if pixbuf is None or pixbuf.get_width() < 1 or pixbuf.get_height() < 1:
        return None
    ratio = max(side / pixbuf.get_width(), side / pixbuf.get_height())
    width = max(side, int(round(pixbuf.get_width() * ratio)))
    height = max(side, int(round(pixbuf.get_height() * ratio)))
    scaled = pixbuf.scale_simple(width, height, GdkPixbuf.InterpType.BILINEAR)
    return scaled.new_subpixbuf((width - side) // 2, (height - side) // 2, side, side)


class Screen(Gtk.Overlay):
    """What one monitor shows. `stage` is "clock" or "card"."""

    def __init__(self, picture, on_submit, start="clock", hint="", twelve_hour=False, prompts=False):
        super().__init__()
        add_class(self, "kl-screen", "on-dark", "glass-dark")
        self.twelve_hour = twelve_hour
        self.stage = start
        # The sharp picture is only needed where there is a clock stage.
        self.backdrop = Backdrop(picture, self.set_light, sharp=(start == "clock"), on_glass=self.set_glass)
        self.add(self.backdrop)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(FADE)

        # The clock stage: time and date, large, in the upper middle.
        big = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.CENTER,
                      valign=Gtk.Align.START)
        add_class(big, "kl-clock")
        self.time = add_class(Gtk.Label(), "kl-time")
        self.date = add_class(Gtk.Label(), "kl-date")
        big.pack_start(self.time, False, False, 0)
        big.pack_start(self.date, False, False, 0)
        if hint:
            big.pack_start(add_class(Gtk.Label(label=hint), "kl-hint"), False, False, 0)
        self.stack.add_named(big, "clock")

        # The sign-in stage: a small clock at the top, the sign-in a little
        # above the middle.
        page = Gtk.Overlay()
        middle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.CENTER,
                         valign=Gtk.Align.CENTER)
        add_class(middle, "kl-middle")
        self.middle = middle
        self.card = Card(on_submit, prompts)
        middle.pack_start(self.card, False, False, 0)
        page.add(middle)
        self.small = add_class(Gtk.Label(halign=Gtk.Align.CENTER, valign=Gtk.Align.START),
                               "kl-small-clock")
        page.add_overlay(self.small)
        self.stack.add_named(page, "card")
        self.add_overlay(self.stack)

        # The corners, shown with the sign-in: bottom right (network,
        # battery, buttons with their words), bottom left (the login
        # screen's people).
        self.right = Gtk.Box(spacing=6, halign=Gtk.Align.END, valign=Gtk.Align.END)
        self.left = Gtk.Box(spacing=6, halign=Gtk.Align.START, valign=Gtk.Align.END)
        self.network = add_class(Gtk.Box(), "kl-status-icon")
        self.network_icon = Gtk.Image()
        self.network.pack_start(self.network_icon, True, False, 0)
        self.network.set_no_show_all(True)
        self.right.pack_start(self.network, False, False, 0)
        self.battery = add_class(Gtk.Box(spacing=6), "kl-chip")
        self.battery_icon = Gtk.Image()
        self.battery_label = Gtk.Label()
        self.battery.pack_start(self.battery_icon, False, False, 0)
        self.battery.pack_start(self.battery_label, False, False, 0)
        self.battery.set_no_show_all(True)
        self.right.pack_start(self.battery, False, False, 0)
        self.corners = []
        for box in (self.left, self.right):
            add_class(box, "kl-corner")
            revealer = Gtk.Revealer(halign=box.get_halign(), valign=Gtk.Align.END)
            revealer.set_transition_type(Gtk.RevealerTransitionType.CROSSFADE)
            revealer.set_transition_duration(FADE)
            revealer.add(box)
            self.add_overlay(revealer)
            self.corners.append(revealer)

        # What is playing, at the bottom middle on both stages (lock
        # screen only: the owner calls set_media()).
        self.media = None
        self.playing = False
        self.media_high = MEDIA_ROOM
        self.on_media_command = None

        # The on-screen keyboard (kitelock/keyboard.py), made by add_keyboard().
        self.keyboard = None
        self.keyboard_on = False

        self.connect("size-allocate", lambda *_a: GLib.idle_add(self.place_card))
        self.tick()
        self.connect("map", lambda _w: self.show_stage(self.stage, animate=False))

    def set_light(self, light):
        """Dark text on a light picture, white text on a dark one (the
        large clock; the sign-in has its glass: set_glass)."""
        context = self.get_style_context()
        context.remove_class("on-dark" if light else "on-light")
        context.add_class("on-light" if light else "on-dark")

    def set_glass(self, light):
        """The card and the corners: light glass with dark words, or dark
        glass with white ones."""
        context = self.get_style_context()
        context.remove_class("glass-dark" if light else "glass-light")
        context.add_class("glass-light" if light else "glass-dark")

    def mark_corners(self):
        """A corner has its tray only while something is in it."""
        for box in (self.left, self.right):
            context = box.get_style_context()
            shown = any(child.get_visible() for child in box.get_children())
            (context.add_class if shown else context.remove_class)("has-items")

    def tick(self, now=None):
        """Set the clock's text (the owner calls this once a minute)."""
        time_text = clock.time_text(now, self.twelve_hour)
        date_text = clock.date_text(now)
        self.time.set_text(time_text)
        self.date.set_text(date_text)
        self.small.set_text("%s  ·  %s" % (time_text, date_text))

    def show_stage(self, stage, animate=True):
        self.stage = stage
        kind = Gtk.StackTransitionType.CROSSFADE if animate else Gtk.StackTransitionType.NONE
        self.stack.set_visible_child_full(stage, kind)
        self.mark_corners()
        self.backdrop.set_mix(1.0 if stage == "card" else 0.0, animate)
        for revealer in self.corners:
            revealer.set_reveal_child(stage == "card")
        self.place_keyboard()
        if stage == "card":
            self.card.focus()

    def set_battery(self, state):
        """state: (percent, charging, icon name), or None for no battery."""
        if state is None:
            self.battery.hide()
            self.mark_corners()
            return
        percent, charging, icon = state
        self.battery_icon.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
        self.battery_icon.show()
        self.battery_label.set_text("%d %%" % percent)
        self.battery_label.show()
        self.battery.get_accessible().set_name("Battery %d %%%s" % (percent, ", charging" if charging else ""))
        self.battery.show()
        self.mark_corners()

    def set_network(self, state):
        """state: (icon name, words), or None when there is nothing to say
        (no NetworkManager). A status, not a button: no tooltips here."""
        if state is None:
            self.network.hide()
            self.mark_corners()
            return
        icon, words = state
        self.network_icon.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
        self.network_icon.show()
        self.network.get_accessible().set_name(words)
        self.network.show()
        self.mark_corners()

    def add_corner_button(self, icon, label, callback, left=False):
        button = corner_button(icon, label, callback)
        (self.left if left else self.right).pack_start(button, False, False, 0)
        button.show_all()
        self.mark_corners()
        return button

    # ---- the on-screen keyboard (kitelock/keyboard.py) ----
    def add_keyboard(self, person=True):
        """The Keyboard button in the bottom-right corner and the board above the
        bottom row, typing into the sign-in box; hidden until shown."""
        from . import keyboard
        self.keyboard = keyboard.Panel(self.card.entry, person)
        self.add_overlay(self.keyboard)          # at the very bottom; the corners move up above it
        self.keyboard.show()
        self.keyboard_button = self.add_corner_button(keyboard.KEYBOARD_ICON, "Keyboard",
                                                      lambda: self.show_keyboard(not self.keyboard_on))
        self.connect("size-allocate", self.fit_keyboard)
        return self.keyboard

    def fit_keyboard(self, _widget, rect):
        """The keys for the screen's size; what sits above them moves when their
        height changes while they show (the scale is set after the page opened)."""
        before = self.keyboard.keys_height()
        self.keyboard.fit(rect.width, rect.height)
        if self.keyboard_on and self.keyboard.keys_height() != before:
            GLib.idle_add(lambda: (self.place_keyboard(), False)[1])

    def show_keyboard(self, on):
        """Show or hide the board (the button, or the device's mode changing)."""
        self.keyboard_on = bool(on)
        self.place_keyboard()
        if self.stage == "card":
            self.card.focus()

    def place_keyboard(self):
        """The board shows only with the sign-in, at the very bottom; the corner
        buttons and what is playing (the lock screen's media card) sit just above
        it, as they sit above the bottom edge without it, and the sign-in moves up
        out of their way (owner, 2026-12-10: the media card was under the keys)."""
        if self.keyboard is None:
            return
        up = self.keyboard_on and self.stage == "card"
        self.keyboard.set_reveal_child(up)
        if up:
            self.keyboard.board.click.prepare()   # wake the sound path for the key sound (oskclick)
        else:
            self.keyboard.board.click.close()     # the sound path may sleep again
        keys = self.keyboard.keys_height() if up else 0
        for revealer in self.corners:
            revealer.set_margin_bottom(keys)
        if self.media is not None:
            self.media.set_margin_bottom(MEDIA_LIFT + keys)
        self.place_card()
        context = self.keyboard_button.get_style_context()
        (context.add_class if up else context.remove_class)("kl-on")

    def place_card(self):
        """The sign-in between the clock and what is below it: the corners' row or what is playing, and the on-screen
        keyboard under them. Where a low screen has no room for all of it the person's picture goes first, then (with
        the keys up) what is playing, then the small clock; the box and its message never do."""
        high = self.get_allocated_height()
        if high < 2:
            return GLib.SOURCE_REMOVE
        up = self.keyboard is not None and self.keyboard_on and self.stage == "card"
        below = self.keyboard.keys_height() + KEYBOARD_LIFT if up else KEYBOARD_LIFT
        portrait = PORTRAIT + 2 * Portrait.PAD
        bare = self.card.get_preferred_size()[1].height - (portrait if self.card.avatar.get_visible() else 0)
        if self.playing:
            if self.media.get_visible():        # a hidden one has no height to ask for
                self.media_high = self.media.get_preferred_height()[1] - self.media.get_margin_bottom()
            media = self.media_high + MEDIA_GAP
            shown = not up or bare <= high - below - media
            self.media.set_visible(shown)
            if shown:
                below += media + (0 if up else MEDIA_LIFT - KEYBOARD_LIFT)
        room = high - below
        whole = bare + portrait <= room - (0 if up else CLOCK_ROOM)
        self.card.avatar.set_visible(whole)
        tall = bare + (portrait if whole else 0)
        if up:                                  # in the middle of a tight room, not above it
            margin = below - (CARD_LIFT if room - tall < 2 * CARD_LIFT else 0)
        else:
            margin = max(0, high - CARD_LIFT + tall - 2 * room)
        self.middle.set_margin_bottom(margin)
        self.small.set_opacity(1.0 if (high - margin - CARD_LIFT - tall) / 2 >= CLOCK_ROOM - 8 else 0.0)
        return GLib.SOURCE_REMOVE

    def hide_on_typing(self, event):
        """A key typed on a physical keyboard hides the on-screen one (the owner
        calls this from its key handler). True when it was up."""
        if not self.keyboard_on or event.is_modifier:
            return False
        self.show_keyboard(False)
        return True

    def set_media(self, player, on_command=None):
        """Show what is playing (a kiteshell.mpris player) or nothing (None).
        The card is made the first time something plays."""
        if self.media is None:
            if not player:
                return
            self.media = MediaCard(lambda method: self.on_media_command and self.on_media_command(method))
            self.add_overlay(self.media)
        self.playing = bool(player)
        if on_command is not None:
            self.on_media_command = on_command
        self.media.update(player)
        self.place_keyboard()                       # it moves up with the on-screen keyboard
        self.place_card()
