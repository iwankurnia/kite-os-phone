"""The small things that come and go: a notification over the app, the volume,
the power menu, a screenshot, the shell's own questions. Each has its own
surface; the compositor grows and fades it."""
import json
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, GtkLayerShell  # noqa: E402

import kitemobile as km  # noqa: E402
from kitemobile import metrics, motion  # noqa: E402
from kitemobile.touch import claim  # noqa: E402

from . import device, log, look, notes  # noqa: E402
from .noteshade import NoteBody, words  # noqa: E402
from .words import in_phone_words  # noqa: E402
from .surface import Edge, Layer, Surface  # noqa: E402


def card_width():
    """From margin to margin, and no wider than is good to read when the phone lies on its side."""
    return min(look.output()[1] - 32, 440)


def _on_button(event, top):
    """Was that for a button or a field in TOP? GTK 3 tells what lies around a button of the end of a touch, too."""
    widget = Gtk.get_event_widget(event)
    while widget is not None and widget is not top:
        if isinstance(widget, (Gtk.Button, Gtk.Entry)):
            return True
        widget = widget.get_parent()
    return False


class HeadsUp(Surface):
    """A notification over the app: one at a time, the newest. A tap opens it,
    up puts it away (it stays in the list), sideways clears it. Its time
    stops while a finger is on it or an answer is being typed."""
    parks = False
    place = (16, 44)

    def __init__(self, shell):
        super().__init__(shell, "kite-heads-up", "card", layer=Layer.OVERLAY, edges="t", keys=True, frame=False)
        GtkLayerShell.set_margin(self, Edge.TOP, 44)
        self.record, self.timer, self.held = None, 0, False
        self.glass = look.Glass("panel", 24)
        self.add(self.glass)
        drag = self.drag = Gtk.GestureDrag.new(self)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", lambda *_a: self._hold(True))
        drag.connect("drag-update", self._dragged)
        drag.connect("cancel", self._taken)
        drag.connect("drag-end", self._let_go)
        self.follows = self.taken = False

    def show_note(self, record):
        self.record = record
        for child in self.glass.get_children():
            child.destroy()
        holder = Gtk.EventBox()
        holder.set_visible_window(False)
        body = NoteBody(self.shell, record, lambda _leave: self.put_away(), self._typing, lines=2)
        holder.add(body)
        # A tap by a gesture of its own. As a "button-release-event" it came after a swipe too, the box heard nothing of the
        # finger's way, and a notification that was swiped away opened its app instead (audit of 26 December 2026).
        tap = holder.kite_tap = Gtk.GestureMultiPress.new(holder)
        tap.connect("released", lambda *_a: self._tapped(holder))
        holder.get_accessible().set_name(", ".join(t for t in (record.get("app_name"), record.get("summary"),
                                                               record.get("body")) if t))
        self.glass.pack_start(holder, True, True, 0)
        # as wide as it will stand, or its height is reckoned for narrower lines
        self.glass.set_size_request(card_width(), -1)
        self.place = ((look.output()[1] - card_width()) // 2, 44)
        self.glass.show_all()
        self.resize(1, 1)
        self.held = False
        self._count()
        self.bring()
        # while it was away it kept the height of the note before
        GLib.idle_add(lambda: self.resize(1, 1) and False)

    def _count(self):
        self._stop()
        if self.record.get("urgency") != notes.CRITICAL:
            actions, reply = notes.actions_of(self.record)
            self.timer = GLib.timeout_add(notes.HEADS_LONG_MS if actions or reply else notes.HEADS_MS, self._over)

    def _stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def _over(self):
        self.timer = 0
        if not self.held:
            self.put_away()
        return False

    def _typing(self):
        self.held = True
        self._stop()
        self.resize(1, 1)

    def _hold(self, on):
        if on:
            self._stop()
            self.follows = self.taken = False

    def _dragged(self, gesture, dx, dy):
        if max(abs(dx), abs(dy)) > metrics.SLOP and not self.follows:
            claim(gesture)
            self.follows = True
            self.motion.follow_finger()         # the compositor moves the card with it, and says what became of it

    def _taken(self, *_a):
        """The compositor has the finger now: dismissed() follows, or the card is where it was."""
        self.taken = self.follows and self.motion.available
        if self.taken and not self.held:
            self._count()

    def dismissed(self, reason):
        if reason == "aside" and self.record is not None:
            self.shell.notes.dismiss([self.record["id"]])

    def _let_go(self, _gesture, dx, dy):
        if self.taken:
            return
        from kiteshell.notify import swipe_outcome
        outcome = swipe_outcome(dx, dy, True, self.get_allocated_width())
        if outcome == "dismiss":
            self.shell.notes.dismiss([self.record["id"]])
            self.put_away()
        elif outcome == "away":
            self.put_away()                             # what rings comes again (Shell.ring_card)
        elif not self.held:
            self._count()

    def _tapped(self, holder):
        event = Gtk.get_current_event()
        if event is not None and _on_button(event, holder):
            return False                                # its own buttons and field: that was no tap on the card
        record = self.record
        self.put_away()
        self.shell.show_app_of(record, self.shell.notes.invoke(record["id"]))
        return True

    def parked(self):
        self._stop()
        GLib.timeout_add(700, self.shell.ring_card)


# ---------------------------------------------------------------------- volume --
MODES = (("ring", "Ring", "notifications-symbolic", "full"), ("vibrate", "Vibrate", "kite-vibrate-symbolic", "quiet"),
         ("silent", "Silent", "notifications-disabled-symbolic", "silent"))
STREAMS = (("media", "Media", "audio-x-generic-symbolic"), ("call", "Calls", "call-start-symbolic"),
           ("ring", "Ring", "notifications-symbolic"), ("alarm", "Alarms", "alarm-symbolic"))


class Levels:
    """The loudness of calls, ringing and alarms, kept for those who make the
    sound: ~/.config/kite/sound-levels.json {"call": 70, "ring": 60, "alarm": 80}."""
    READY = {"call": 70, "ring": 60, "alarm": 80}

    def __init__(self):
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        self.file = os.path.join(base, "kite", "sound-levels.json")
        self.values = dict(self.READY)
        try:
            with open(self.file, encoding="utf-8") as f:
                data = json.load(f)
            self.values.update({k: max(0, min(100, int(data[k]))) for k in self.READY if k in data})
        except (OSError, ValueError, TypeError):
            pass

    _due = 0

    def set(self, name, value):
        self.values[name] = int(value)
        if not self._due:                       # a finger on the way changes it fifty times a second
            self._due = GLib.timeout_add(400, self._save)

    def _save(self):
        self._due = 0
        try:
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            with open(self.file + ".new", "w", encoding="utf-8") as f:
                json.dump(self.values, f)
            os.replace(self.file + ".new", self.file)
        except OSError as e:
            log("sound levels: %s" % e)
        return False


class VolumePanel(Surface):
    """Beside the volume keys: the media's level and Ring / Vibrate / Silent;
    the arrow shows the levels of calls, ringing and alarms too."""
    parks = False
    WIDTH = 300

    def __init__(self, shell):
        super().__init__(shell, "kite-volume", "card", layer=Layer.OVERLAY, edges="tr", frame=False)
        GtkLayerShell.set_margin(self, Edge.TOP, 72)
        GtkLayerShell.set_margin(self, Edge.RIGHT, 16)
        self.levels = Levels()
        self.volume = shell.device.volume()
        self.wide, self.timer, self.busy, self.handler = False, 0, False, 0
        self.glass = look.Glass("panel", 24)
        self.add(self.glass)
        self.connect("event", self._used)

    def ground(self, cr):
        width = look.output()[1]
        self.place = (width - 16 - self.get_allocated_width(), 72)

    def _build(self):
        for child in self.glass.get_children():
            child.destroy()
        # 16 all round and between the parts, by what is drawn: the button at the
        # top is 36 in a target of 64, the symbol at the foot 24 in one of 48
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        inner.set_margin_top(16 - 14)
        inner.set_margin_bottom(16 - 12)
        inner.set_margin_start(16)
        inner.set_margin_end(16)
        mode = self.shell.ring_mode()
        _key, name, icon, _profile = next(m for m in MODES if m[0] == mode)
        top = Gtk.Box(spacing=8)
        ring = Gtk.Button()
        for style in ("ms-chip", "main", "corner"):
            ring.get_style_context().add_class(style)
        box = Gtk.Box(spacing=8)
        image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
        image.set_pixel_size(20)
        box.pack_start(image, False, False, 0)
        if self.wide:
            box.pack_start(km.Label(name), False, False, 0)
        box.set_halign(Gtk.Align.CENTER)
        ring.add(box)
        ring.get_accessible().set_name("%s. Tap for %s" % (name, self._next(mode)[1]))
        ring.connect("clicked", lambda *_a: self._turn())
        top.pack_start(ring, not self.wide, True, 0)
        if self.wide:
            out = NoteBody.chip("Output", lambda: (self.put_away(), self.shell.choose_output(None)))
            out.get_style_context().add_class("corner")
            top.pack_end(out, False, False, 0)
        inner.pack_start(top, False, False, 0)
        row = Gtk.Box(spacing=12, homogeneous=True)
        row.set_margin_top(16 - 14)
        row.set_margin_bottom(16 - 12)
        self.bars = {}
        for key, label, symbol in (STREAMS if self.wide else STREAMS[:1]):
            row.pack_start(self._bar(key, label, symbol, mode), True, True, 0)
        inner.pack_start(row, False, False, 0)
        foot = Gtk.Box()
        more = km.IconButton("pan-up-symbolic" if self.wide else "view-more-horizontal-symbolic",
                             "Only media" if self.wide else "All levels", self._widen, size=24)
        if self.wide:
            settings = km.TextButton("Sound settings", lambda: (self.put_away(), self.shell.settings("sound")), "main")
            settings.get_style_context().add_class("ms-flush")
            foot.pack_start(settings, False, False, 0)
            more.get_style_context().add_class("ms-to-edge")
            foot.pack_end(more, False, False, 0)
        else:
            foot.pack_start(more, True, False, 0)
        inner.pack_start(foot, False, False, 0)
        self.glass.pack_start(inner, True, True, 0)
        self.glass.show_all()
        self.resize(1, 1)

    def _bar(self, key, label, symbol, mode):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        scale = Gtk.Scale(orientation=Gtk.Orientation.VERTICAL, inverted=True, draw_value=False,
                          adjustment=Gtk.Adjustment(value=self._level(key, mode), lower=0, upper=100, step_increment=5,
                                                    page_increment=10))
        scale.get_style_context().add_class("ms-fat")
        scale.set_size_request(56, 200)
        scale.get_accessible().set_name({"ring": "Ring and notifications"}.get(key, label))
        from kitemobile.widgets import tame_slider
        tame_slider(scale)
        scale.connect("value-changed", lambda s: self._set(key, s.get_value()))
        over = Gtk.Overlay()
        over.add(scale)
        image = Gtk.Image.new_from_icon_name(symbol, Gtk.IconSize.BUTTON)
        image.set_pixel_size(24)
        image.set_halign(Gtk.Align.CENTER)
        image.set_valign(Gtk.Align.END)
        image.set_margin_bottom(16)
        image.get_style_context().add_class("ms-on-level" if scale.get_value() > 14 else "ms-off-level")
        scale.connect("value-changed", lambda s: self._ink(image, s.get_value()))
        over.add_overlay(image)
        over.set_overlay_pass_through(image, True)
        over.set_halign(Gtk.Align.CENTER)
        box.pack_start(over, False, False, 0)
        box.pack_start(words(label, "ms-small", xalign=0.5), False, False, 0)
        self.bars[key] = scale
        return box

    @staticmethod
    def _ink(image, value):
        context = image.get_style_context()
        for name, on in (("ms-on-level", value > 14), ("ms-off-level", value <= 14)):
            (context.add_class if on else context.remove_class)(name)

    def _level(self, key, mode):
        if key == "media":
            return 0 if self.volume.muted else self.volume.percent
        return 0 if key == "ring" and mode != "ring" else self.levels.values[key]

    def _set(self, key, value):
        if self.busy:
            return
        if key == "media":
            self.wanted = int(value)
            if not self.sending:
                self.sending = GLib.timeout_add(40, self._send)
        else:
            self.levels.set(key, value)
            if key == "ring" and value > 0 and self.shell.ring_mode() != "ring":
                self.shell.set_ring_mode("ring")

    wanted, sending = 0, 0

    def _send(self):
        self.sending = 0
        if self.volume.muted and self.wanted > 0:
            self.volume.toggle_mute()
        self.volume.set_percent(self.wanted)
        return False

    @staticmethod
    def _next(mode):
        at = next(i for i, m in enumerate(MODES) if m[0] == mode)
        return MODES[(at + 1) % len(MODES)]

    def _turn(self):
        self.shell.set_ring_mode(self._next(self.shell.ring_mode())[0])
        self._build()

    def _widen(self):
        self.wide = not self.wide
        self._build()

    def _used(self, _w, event):
        if event.type in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.TOUCH_BEGIN, Gdk.EventType.TOUCH_UPDATE,
                          Gdk.EventType.MOTION_NOTIFY, Gdk.EventType.BUTTON_RELEASE, Gdk.EventType.TOUCH_END):
            self._count()
        return False

    def _count(self):
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(6000 if self.wide else 2500, self._over)

    def _over(self):
        self.timer = 0
        self.put_away()
        return False

    def key(self, by):
        """A volume key: BY steps of 5; 0 mutes."""
        if by == 0:
            self.volume.toggle_mute()
        elif self.volume.muted and by > 0:
            self.volume.toggle_mute()
        else:
            self.volume.step(5 * by)
        if not self.get_visible():
            self.wide = False
            self._build()
            self.handler = self.volume.connect("changed", lambda *_a: self._follow())
        self._follow()
        self.bring()
        self._count()

    def _follow(self):
        self.busy = True
        if "media" in self.bars and not self.bars["media"].get_state_flags() & Gtk.StateFlags.ACTIVE:
            self.bars["media"].set_value(0 if self.volume.muted else self.volume.percent)
        self.busy = False

    def parked(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.handler:
            self.volume.disconnect(self.handler)
            self.handler = 0


# ------------------------------------------------------------------ power menu --
class PowerMenu(Surface):
    """Shut down, Restart, Lock down, Screenshot, Emergency call. Over
    everything, on the frosted wallpaper."""
    parks = False

    def __init__(self, shell):
        super().__init__(shell, "kite-power-menu", "card", layer=Layer.OVERLAY, keys=True)
        self.get_style_context().add_class("ms-night")
        over = Gtk.Overlay()
        catcher = Gtk.EventBox()
        catcher.set_visible_window(False)
        catcher.connect("button-release-event", lambda *_a: self.put_away() or True)
        catcher.get_accessible().set_name("Close")
        over.add(catcher)
        self.kite_phone.base.pack_start(over, True, True, 0)
        column = self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        column.set_valign(Gtk.Align.END)
        over.add_overlay(column)
        close = km.Label("Tap outside to close", "ms-quiet", xalign=0.5)
        column.pack_start(close, False, False, 0)
        grid = self.grid = Gtk.Grid(column_homogeneous=True, row_spacing=12, column_spacing=12)
        tiles = (("system-shutdown-symbolic", "Shut down", None, lambda: self.end("shutdown")),
                 ("system-reboot-symbolic", "Restart", None, lambda: self.end("restart")),
                 ("system-lock-screen-symbolic", "Lock down", "Only your PIN", self.lock_down),
                 ("applets-screenshooter-symbolic", "Screenshot", "Of what is behind", self.screenshot))
        self.tiles, self.across = [self.tile(*tile) for tile in tiles], 0
        column.pack_start(grid, False, False, 0)
        call = Gtk.Button()
        call.get_style_context().add_class("ms-red")
        inside = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        inside.pack_start(Gtk.Image.new_from_icon_name("call-start-symbolic", Gtk.IconSize.BUTTON), False, False, 0)
        inside.pack_start(km.Label("Emergency call"), False, False, 0)
        call.add(inside)
        call.get_accessible().set_name("Emergency call")
        call.connect("clicked", lambda *_a: (self.put_away(), self.shell.emergency()))
        column.pack_start(call, False, False, 0)
        hint = km.Label("Hold Power and Volume up for 8 seconds for Safety options, even when the phone does not answer.",
                        "ms-quiet", lines=5, xalign=0.5)
        hint.set_justify(Gtk.Justification.CENTER)
        column.pack_start(hint, False, False, 0)
        self.kite_phone.on_fit.append(self._fit)
        self._fit()
        self.kite_phone.base.show_all()

    def _fit(self):
        _top, right, bottom, left = self.kite_phone.get_insets()
        self.column.set_margin_bottom(bottom + 16)
        beside = max(0, (look.output()[1] - 592) // 2)          # on its side: four in a row, in the middle
        self.column.set_margin_start(16 + left + beside)
        self.column.set_margin_end(16 + right + beside)
        across = 4 if look.turned() else 2
        if across != self.across:
            for i, tile in enumerate(self.tiles):
                if self.across:
                    self.grid.remove(tile)
                self.grid.attach(tile, i % across, i // across, 1, 1)
            self.across = across
            for i, tile in enumerate(self.tiles):       # the symbols of one row stand on one line, with a second line below or not
                row = self.tiles[i // across * across:][:across]
                mixed = any(t.kite_box.kite_lines for t in row)
                tile.kite_box.set_valign(Gtk.Align.START if mixed else Gtk.Align.CENTER)
                tile.kite_box.set_margin_top(12 if mixed else 0)
                tile.kite_box.set_margin_bottom(12 if mixed else 0)

    def ground(self, cr):
        look.backdrop().paint(cr, 0, 0)
        look.tint(cr, "night")

    @staticmethod
    def tile(icon, title, text, call):
        button = Gtk.Button()
        button.get_style_context().add_class("ms-big-tile")
        box = button.kite_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.kite_lines = bool(text)
        box.set_valign(Gtk.Align.CENTER)
        disc = Gtk.Box()
        disc.get_style_context().add_class("ms-disc")
        disc.set_halign(Gtk.Align.CENTER)
        image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
        image.set_pixel_size(24)
        disc.pack_start(image, True, True, 0)
        box.pack_start(disc, False, False, 0)
        box.set_spacing(8 if not text else 4)
        box.pack_start(km.Label(title, "ms-tile-title", xalign=0.5), False, False, 0)
        if text:
            second = km.Label(text, "ms-tile-text", xalign=0.5, lines=2)
            second.set_justify(Gtk.Justification.CENTER)
            box.pack_start(second, False, False, 0)
        button.add(box)
        button.get_accessible().set_name(title + (". " + text if text else ""))
        button.connect("clicked", lambda *_a: call())
        return button

    def end(self, how):
        self.put_away()
        self.shell.end(how)

    def lock_down(self):
        self.put_away()
        self.shell.lock(down=True)

    def screenshot(self):
        self.put_away()
        GLib.timeout_add(350, lambda: self.shell.screenshot() and False)     # after it has faded out


# ------------------------------------------------------------------ screenshot --
class ShotCard(Surface):
    """What was just photographed, small in the corner, with Share, Edit and
    Delete; gone after 5 s (the notification stays in the list)."""
    parks = False
    place = (16, 0)

    def __init__(self, shell):
        super().__init__(shell, "kite-screenshot-card", "card", layer=Layer.OVERLAY, edges="bl", frame=False)
        GtkLayerShell.set_margin(self, Edge.LEFT, 16)
        GtkLayerShell.set_margin(self, Edge.BOTTOM, 40)
        self.glass = look.Glass("panel", 24)
        self.add(self.glass)
        self.path, self.timer = None, 0

    def ground(self, cr):
        self.place = (16, look.output()[2] - 40 - self.get_allocated_height())

    def show_shot(self, path):
        self.path = path
        for child in self.glass.get_children():
            child.destroy()
        row = Gtk.Box(spacing=16)
        row.set_border_width(16)
        try:
            picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 72 * 3, 112 * 3, True)
            image = Gtk.Image.new_from_surface(Gdk.cairo_surface_create_from_pixbuf(picture, self.get_scale_factor(), None))
        except GLib.Error:
            image = Gtk.Image.new_from_icon_name("applets-screenshooter-symbolic", Gtk.IconSize.DIALOG)
        image.get_accessible().set_name("Screenshot")
        row.pack_start(image, False, False, 0)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        column.set_valign(Gtk.Align.CENTER)
        for text, call in (("Share", lambda: self.shell.share([self.path])),
                           ("Edit", lambda: device.run(["kite-preview", self.path])), ("Delete", self._delete)):
            column.pack_start(km.TextButton(text, lambda c=call: (self.put_away(), c()), "main" if text == "Share" else None),
                              False, False, 0)
        row.pack_start(column, False, False, 0)
        self.glass.pack_start(row, True, True, 0)
        self.glass.show_all()
        self.resize(1, 1)
        self.bring()
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(5000, self._over)

    def _delete(self):
        try:
            Gio.File.new_for_path(self.path).trash(None)
        except GLib.Error as e:
            log("screenshot: %s" % e.message)
            self.shell.sorry("The screenshot could not be deleted: %s" % e.message)
            return
        self.shell.notes.dismiss([r["id"] for r in self.shell.notes.history() if r.get("file") == self.path])

    def _over(self):
        self.timer = 0
        self.put_away()
        return False


# --------------------------------------------------------------------- dialogs --
def has_pin():
    """Whether the password of who is signed in is a PIN."""
    from phonelock import tries
    return bool(tries.pin_length(GLib.get_user_name(), home=os.path.expanduser("~")))


def phone_form(widget):
    """A laptop's card for a phone: no width of its own, and the buttons of a
    row under each other, the one that says yes first, a link last."""
    if widget.get_size_request()[0] > 200:
        widget.set_size_request(-1, widget.get_size_request()[1])
    if isinstance(widget, Gtk.Label) and widget.get_line_wrap():
        from gi.repository import Pango
        widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)     # a long name without a space breaks as well
    if isinstance(widget, (Gtk.Revealer, Gtk.Stack)):
        widget.foreach(phone_form)
    if not isinstance(widget, Gtk.Box):
        return
    if widget.get_orientation() == Gtk.Orientation.HORIZONTAL:
        buttons = _only_buttons(widget)
        if len(buttons) > 1:
            for button in buttons:
                button.get_parent().remove(button)
            for child in widget.get_children():
                child.destroy()

            def rank(button):
                context = button.get_style_context()
                return 0 if context.has_class("accent") else 2 if context.has_class("kite-dialog-link") else 1
            widget.set_orientation(Gtk.Orientation.VERTICAL)
            widget.set_homogeneous(False)
            widget.set_spacing(metrics.GAP)
            for button in sorted(buttons, key=rank):
                if isinstance(button.get_child(), Gtk.Label):
                    button.get_child().set_line_wrap(True)
                    button.get_child().set_justify(Gtk.Justification.CENTER)
                widget.pack_start(button, False, False, 0)
            return
    for child in widget.get_children():
        if isinstance(child, Gtk.Button) and child.get_style_context().has_class("kite-dialog-button"):
            label = child.get_child()
            if isinstance(label, Gtk.Label):
                label.set_xalign(0.5)
                label.set_line_wrap(True)
                label.set_justify(Gtk.Justification.CENTER)
        phone_form(child)


def _only_buttons(box):
    """The dialog's own buttons in BOX and in boxes in it; [] when there is anything else."""
    found = []
    for child in box.get_children():
        if isinstance(child, Gtk.Button) and child.get_style_context().has_class("kite-dialog-button"):
            found.append(child)
        elif isinstance(child, Gtk.Box) and _only_buttons(child):
            found += _only_buttons(child)
        else:
            return []
    return found


class PhoneDialog(Surface):
    """kiteshell.sysdialog.Dialog in a phone's form: the same calls, a card at
    the foot of the screen over a dimmed app. So the password question, a
    network's password, "not responding" and the others are at the thumb."""
    parks = False
    shell_now = None
    size = None

    def __init__(self, app, name="kite-dialog"):
        # A surface no larger than the card: the compositor dims what is behind, brings it up from the foot, stands it on
        # the keyboard and moves it with that. (As large as the screen it was laid out anew for the keyboard, and jumped.)
        self.stands = motion.client() is not None
        super().__init__(self.shell_now, "kite-dialog", "sheet" if self.stands else "card", layer=Layer.OVERLAY, keys=True,
                         frame=False, edges="blr" if self.stands else "tblr")
        del app
        self.on_cancel = None
        self.window = self                      # what sysdialog's users look at
        self.holder = look.Glass("panel", 24)
        self.holder.set_valign(Gtk.Align.END)
        for side in ("start", "end"):           # margins, not a width: a laptop's card may ask for more
            getattr(self.holder, "set_margin_" + side)((look.output()[1] - card_width()) // 2)
        self.holder.set_margin_bottom(24 + 12)     # where the dock ends
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.card.set_border_width(24)
        for style in ("kite-dialog-card", "ms-dialog", name):
            self.card.get_style_context().add_class(style)
        self.holder.pack_start(self.card, True, True, 0)
        if self.stands:
            self.add(self.holder)
            self.connect_after("check-resize", lambda *_a: self._fit())
        else:
            catcher = Gtk.EventBox()
            catcher.set_visible_window(False)
            catcher.connect("button-release-event", self._on_press)
            over = Gtk.Overlay()
            over.add(catcher)
            over.add_overlay(self.holder)
            self.add(over)
        if not self.motion.available:
            GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.EXCLUSIVE)

    def _fit(self):
        """As high as what is in it, also when that changes (kitemobile/sheet.py does the same)."""
        width = look.output()[1]
        size = (width, self.holder.get_preferred_height_for_width(width)[1])
        if size != self.size:
            self.size = size
            self.place = (0, look.output()[2] - size[1])
            self.set_size_request(*size)
            self.resize(*size)

    def ground(self, cr):
        if not self.stands:
            cr.set_source_rgba(.03, .04, .08, .45)
            cr.paint()

    def set_content(self, widget):
        from kiteshell import sysdialog
        sysdialog.load_style()
        for child in self.card.get_children():
            self.card.remove(child)
        phone_form(widget)
        self.card.pack_start(widget, True, True, 0)

    def insets_changed(self, _top, _right, bottom, _left):
        self.holder.set_margin_bottom(bottom + 12)      # it stands on the keyboard

    def _on_press(self, _widget, _event):
        """Beside the card; the password question takes no answer from there."""
        self.cancel()
        return True

    def present(self, focus=None):
        self.holder.show_all()
        if self.stands:
            self._fit()
        self.show_all()
        self.bring()
        if self.card.get_style_context().has_class("kite-polkit-dialog") and isinstance(focus, Gtk.Entry):
            if has_pin():
                focus.set_input_purpose(Gtk.InputPurpose.PIN)       # the number pad
        if focus is not None:
            focus.grab_focus()
        if isinstance(focus, Gtk.Entry):        # a question to type an answer to: no tap into its field first
            from kitemobile import oskclient
            oskclient.ask("Show")

    @staticmethod
    def said(text, own=False):
        """The words of a system question (kiteshell.polkitagent); OWN: it is for the password of who is signed in."""
        return in_phone_words(text, own and has_pin())

    def is_open(self):
        return self.get_visible()

    def close(self):
        if not self.closed:
            self.closed = True
            self.hide()
            GLib.idle_add(lambda: self.destroy() and False)
    closed = False

    def cancel(self):
        callback, self.on_cancel = self.on_cancel, None
        self.close()
        if callable(callback):
            callback()

    def back(self):
        self.cancel()
        return True

    def _dismissed(self, reason):
        if reason == "outside":                 # beside the card: a password question does not go for that
            self._on_press(self, None)
            return
        super()._dismissed(reason)

    def dismissed(self, reason):
        if reason != "client" and not self.closed:
            self.cancel()
