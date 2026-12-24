# editor.py: the key editor of KiteOS Phone's own window (Edit keys... from
# the title bar's keyboard button), a port of kite-phone-mac's
# KeyEditorView.swift. A see-through layer over the live picture (a GTK
# pop-up window: the picture's own surface lies over the main window, a
# pop-up over both) draws the mapped keys where they touch, as labelled round
# markers: swipes as arrows, a joystick as its circle with its four keys, a
# hold with a second ring, a macro with a play badge. A strip at the top
# chooses the kind (Tap, Swipe, Hold, Joystick, Macro) and has Record/Stop,
# Reset to preset, Clear all and Done.
#
#   Tap, Hold   press the key, then click where it touches (Tap: double-click
#               for a double tap)
#   Swipe       press the key, then drag the swipe on the picture
#   Joystick    drag from its centre outwards (its size), then press its keys
#               for up, left, down and right
#   Macro       press the key, Record, tap and swipe on the picture (kept with
#               their timing; nothing reaches the phone), Stop
#
# Drag a marker to move it (a swipe's end handle moves its end only); right
# click it to change its key, make a tap double, set a swipe's speed or
# delete it. A key already used is taken from what had it (the strip says
# so). Escape or Done leaves the editor, and the window saves the keys.
# Keys reach the editor through the window (PhoneWindow.on_key -> key()):
# a pop-up does not take the keyboard.
import math

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from kitephone.client import geometry, keymap as km  # noqa: E402

MODES = ("tap", "swipe", "hold", "joystick", "macro")
TITLES = {"tap": "Tap", "swipe": "Swipe", "hold": "Hold", "joystick": "Joystick", "macro": "Macro"}
MARKER_R = 15
RECORD_MOVE_EVERY_MS = 12
NOT_MAPPED = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK | Gdk.ModifierType.SUPER_MASK
CSS = b"""
.kite-key-strip { background-color: rgba(28, 28, 30, 0.88); border-radius: 10px; padding: 8px; }
.kite-key-status { color: #ffffff; }
"""


def describe(b):
    return {"tap": "double-taps" if b.tap_count == 2 else "taps", "swipe": "swipes", "hold": "holds",
            "joystick": "moves a joystick", "macro": "plays a macro"}[b.kind]


def describe_past(b):
    return {"tap": "double-tapped" if b.tap_count == 2 else "tapped", "swipe": "swiped", "hold": "held",
            "joystick": "was a joystick", "macro": "played a macro"}[b.kind]


def names(keys):
    return " ".join(km.label(k) for k in keys if k is not None)


class KeyEditor:
    """FRAME() -> the picture's (w, h) in pixels; ON_DONE(keymap) when it
    ends (Done or Escape)."""

    def __init__(self, parent, area, keymap, preset, frame, on_done):
        self.parent, self.area = parent, area
        self.keymap = keymap
        self.preset = preset
        self.frame = frame
        self.on_done = on_done
        self.mode = "tap"
        self.step = ("pick",)            # ("pick",) ("place", key) ("stick", centre, r, keys, replacing)
        #                                  ("recording", key) ("change", index)
        self.drag_start = self.drag_now = None
        self.moving = None               # (index, part, last point)
        self.before = None               # (binding, at, to, steps): the moving key as it was
        self.last_placed = None
        self.recorded, self.record_start, self.record_path = [], None, []
        self.held = set()                # hardware keycodes down (no repeats)

        self.win = Gtk.Window(type=Gtk.WindowType.POPUP)
        self.win.set_transient_for(parent)
        self.win.set_attached_to(area)
        visual = self.win.get_screen().get_rgba_visual()
        if visual:
            self.win.set_visual(visual)
        self.win.set_app_paintable(True)
        css = Gtk.CssProvider()
        css.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(self.win.get_screen(), css,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        overlay = Gtk.Overlay()
        self.canvas = Gtk.DrawingArea()
        self.canvas.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                               Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.TOUCH_MASK)
        self.canvas.connect("draw", self.on_draw)
        self.canvas.connect("touch-event", self.on_touch)
        self.canvas.connect("button-press-event", self.on_press)
        self.canvas.connect("motion-notify-event", self.on_motion)
        self.canvas.connect("button-release-event", self.on_release)
        overlay.add(self.canvas)
        overlay.add_overlay(self.build_strip())
        self.win.add(overlay)
        self.win.connect("draw", self.clear_background)
        self.place()
        self.win.show_all()
        self.show_status()

    # ----------------------------------------------------------- the strip
    def build_strip(self):
        strip = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        strip.get_style_context().add_class("kite-key-strip")
        strip.set_halign(Gtk.Align.CENTER)
        strip.set_valign(Gtk.Align.START)
        strip.set_margin_top(8)
        modes = Gtk.Box(spacing=0)
        modes.get_style_context().add_class("linked")
        modes.set_halign(Gtk.Align.CENTER)
        first = None
        self.mode_buttons = {}
        for m in MODES:
            b = Gtk.RadioButton.new_with_label_from_widget(first, TITLES[m])
            b.set_mode(False)            # a button, not a dot
            b.set_can_focus(False)
            b.connect("toggled", self.on_mode, m)
            modes.pack_start(b, False, False, 0)
            self.mode_buttons[m] = b
            first = first or b
        self.status = Gtk.Label()
        self.status.get_style_context().add_class("kite-key-status")
        self.status.set_line_wrap(True)
        self.status.set_max_width_chars(46)
        self.status.set_justify(Gtk.Justification.CENTER)
        buttons = Gtk.Box(spacing=6)
        buttons.set_halign(Gtk.Align.CENTER)
        self.record = Gtk.Button(label="Record")
        self.reset = Gtk.Button(label="Reset to preset")
        self.clear = Gtk.Button(label="Clear all")
        done = Gtk.Button(label="Done")
        for b, act in ((self.record, self.on_record), (self.reset, self.on_reset),
                       (self.clear, self.on_clear), (done, lambda *_: self.finish())):
            b.set_can_focus(False)
            b.connect("clicked", act)
            buttons.pack_start(b, False, False, 0)
        strip.pack_start(modes, False, False, 0)
        strip.pack_start(self.status, False, False, 0)
        strip.pack_start(buttons, False, False, 0)
        self.strip = strip
        return strip

    def say(self, text):
        self.status.set_text(text)

    def show_status(self, prefix=""):
        lead = prefix + " " if prefix else ""
        self.record.set_label("Record")
        self.record.set_visible(self.mode == "macro")
        self.record.set_sensitive(False)
        self.reset.set_visible(self.preset is not None)
        kind = self.step[0]
        if kind == "pick":
            text = {"tap": "Tap: press a key, then click where it taps (double-click for a double tap).",
                    "swipe": "Swipe: press a key, then drag the swipe on the picture.",
                    "hold": "Hold: press a key, then click where the finger holds while the key is down.",
                    "joystick": "Joystick: drag from its centre outwards, then press its keys for up, left, "
                                "down and right.",
                    "macro": "Macro: press a key, then Record, tap and swipe on the picture, and Stop."}[self.mode]
            if self.keymap.bindings:
                text += " Drag a key to move it; right-click it for more."
            self.say(lead + text)
        elif kind == "place":
            k = self.step[1]
            name = km.label(k)
            i = self.keymap.index_of(k)
            note = " (%s %s now: it will be replaced)" % (name, describe(self.keymap.bindings[i])) if i is not None else ""
            if self.mode == "tap":
                self.say(lead + "Click where %s taps%s." % (name, note))
            elif self.mode == "hold":
                self.say(lead + "Click where %s holds%s." % (name, note))
            elif self.mode == "swipe":
                self.say(lead + "Drag the swipe for %s%s." % (name, note))
            elif self.mode == "macro":
                self.record.set_sensitive(True)
                self.say(lead + "Press Record, then tap and swipe for %s%s." % (name, note))
        elif kind == "stick":
            keys = self.step[3]
            way = ("up", "left", "down", "right")[min(len(keys), 3)]
            so_far = " (%s)" % names(keys) if keys else ""
            self.say(lead + "Press the key for %s%s." % (way, so_far))
        elif kind == "recording":
            self.record.set_label("Stop")
            self.record.set_sensitive(True)
            self.say(lead + "Recording %s: tap and swipe on the picture, then Stop. Nothing reaches the phone."
                     % km.label(self.step[1]))
        elif kind == "change":
            b = self.keymap.bindings[self.step[1]]
            self.say(lead + "Press the new key for what %s does." % km.label(b.keys[0]))
        self.canvas.queue_draw()

    def on_mode(self, button, mode):
        if not button.get_active():
            return
        self.mode = mode
        self.cancel_step()
        self.show_status()

    def on_record(self, *_):
        if self.step[0] == "place" and self.mode == "macro":
            self.step = ("recording", self.step[1])
            self.recorded, self.record_start, self.record_path = [], None, []
            self.show_status()
        elif self.step[0] == "recording":
            self.stop_recording(self.step[1])

    def stop_recording(self, k):
        if self.recorded and self.recorded[-1].phase != "up":
            last = self.recorded[-1]
            self.recorded.append(km.MacroStep(last.t, "up", last.x, last.y))
        steps = self.recorded
        self.recorded, self.record_start, self.record_path = [], None, []
        b = km.Binding.macro(k, steps).sanitised() if steps else None
        if b is None:
            self.step = ("place", k)
            self.show_status("Nothing was recorded.")
            return
        self.commit(b)

    def on_reset(self, *_):
        if self.preset is None:
            return
        self.cancel_step()
        self.keymap.bindings = [km.Binding.from_dict(b.to_dict()) for b in self.preset.bindings]
        self.keymap.preset = self.preset.preset
        self.show_status("Back to the %s keys." % (self.preset.preset or "preset"))

    def on_clear(self, *_):
        self.cancel_step()
        self.keymap.clear()
        self.show_status("All keys cleared.")

    def finish(self):
        self.cancel_step()
        self.win.destroy()
        self.on_done(self.keymap)

    def cancel_step(self):
        self.step = ("pick",)
        self.drag_start = self.drag_now = self.moving = None
        self.recorded, self.record_start, self.record_path = [], None, []

    def commit(self, binding, replacing=None):
        removed = self.keymap.put(binding, replacing=replacing)
        self.last_placed = next((i for i, b in enumerate(self.keymap.bindings) if b is binding), None)
        text = "%s %s." % (names(binding.keys), describe(binding))
        if removed:
            text += " Replaced: " + ", ".join("%s %s" % (names(b.keys), describe_past(b)) for b in removed) + "."
        self.step = ("pick",)
        self.show_status(text)

    # ------------------------------------------------------------- place
    def place(self):
        """Over the window's picture area, the same size."""
        a = self.area.get_allocation()
        self.win.resize(max(a.width, 1), max(a.height, 1))
        top = self.parent.get_window()
        if top is None:
            return
        x, y = self.area.translate_coordinates(self.parent, 0, 0)
        ox, oy = top.get_origin()[1:]
        self.win.move(ox + x, oy + y)
        self.canvas.queue_draw()

    def picture_rect(self):
        a = self.canvas.get_allocation()
        fw, fh = self.frame()
        return geometry.fit_rect(fw, fh, a.width, a.height)

    def fraction(self, x, y):
        x0, y0, w, h = self.picture_rect()
        if w <= 0 or h <= 0:
            return km.KeyPoint(0.5, 0.5)
        return km.KeyPoint((x - x0) / w, (y - y0) / h).clamped()

    def point(self, f):
        x0, y0, w, h = self.picture_rect()
        return x0 + f.x * w, y0 + f.y * h

    def short_side(self):
        _, _, w, h = self.picture_rect()
        return min(w, h)

    # -------------------------------------------------------------- keys
    def key(self, ev):
        """A key from the window while editing: always taken."""
        down = ev.type == Gdk.EventType.KEY_PRESS
        if not down:
            self.held.discard(ev.hardware_keycode)
            return True
        if ev.keyval == Gdk.KEY_Escape:
            self.finish()
            return True
        if ev.hardware_keycode in self.held:
            return True                 # a held key's repeats
        self.held.add(ev.hardware_keycode)
        if ev.state & NOT_MAPPED:
            self.say("Keys with Ctrl, Alt or Super are not mapped; press the key on its own.")
            return True
        code = km.evdev_from_gtk_hardware_keycode(ev.hardware_keycode)
        if code is None or not km.is_mappable(code):
            self.say("That key cannot be mapped: use letters, digits, Space, the arrows or F1–F12.")
            return True
        kind = self.step[0]
        if kind in ("pick", "place"):
            if self.mode == "joystick":
                self.say("Drag from the joystick's centre outwards first, then press its four keys.")
                return True
            self.step = ("place", code)
            self.show_status()
        elif kind == "stick":
            _, centre, radius, keys, replacing = self.step
            if code in keys:
                self.say("%s is already one of this joystick's keys; press another." % km.label(code))
                return True
            keys = keys + [code]
            if len(keys) == 4:
                self.commit(km.Binding.joystick(keys, centre, radius), replacing=replacing)
            else:
                self.step = ("stick", centre, radius, keys, replacing)
                self.show_status()
        elif kind == "recording":
            self.say("Recording: tap and swipe on the picture, then Stop.")
        elif kind == "change":
            i = self.step[1]
            if i >= len(self.keymap.bindings):
                self.cancel_step()
                self.show_status()
                return True
            b = km.Binding.from_dict(self.keymap.bindings[i].to_dict())
            b.keys = [code]
            self.commit(b, replacing=i)
        return True

    # ------------------------------------------------------------- mouse
    def hit(self, x, y):
        r = MARKER_R + 2

        def near(p):
            return math.hypot(p[0] - x, p[1] - y) <= r

        for i in range(len(self.keymap.bindings) - 1, -1, -1):
            b = self.keymap.bindings[i]
            if b.kind == "swipe" and b.to is not None and near(self.point(b.to)):
                return i, "end"
            if near(self.point(b.at)):
                return i, "body"
            if b.kind == "joystick" and any(near(q) for q in self.stick_points(b)):
                return i, "body"
        return None

    def record_step(self, phase, ev):
        t = ev.time
        if self.record_start is None:
            self.record_start = t
        t = int(t - self.record_start)
        last = self.recorded[-1] if self.recorded else None
        if phase == "move" and last and t - last.t < RECORD_MOVE_EVERY_MS:
            return
        if phase == "down" and last and last.phase != "up":
            return
        if phase != "down" and (last is None or last.phase == "up"):
            return
        if len(self.recorded) >= km.MAX_MACRO_STEPS:
            return
        f = self.fraction(ev.x, ev.y)
        self.recorded.append(km.MacroStep(t, phase, f.x, f.y))
        self.record_path.append((ev.x, ev.y))
        self.canvas.queue_draw()

    def on_press(self, widget, ev):
        if ev.button == 3:
            self.context_menu(ev)
            return True
        if ev.button != 1:
            return True
        p = (ev.x, ev.y)
        kind = self.step[0]
        if ev.type == Gdk.EventType._2BUTTON_PRESS:
            i = self.last_placed
            if (kind == "pick" and self.mode == "tap" and i is not None and i < len(self.keymap.bindings)
                    and self.keymap.bindings[i].kind == "tap"):
                q = self.point(self.keymap.bindings[i].at)
                if math.hypot(q[0] - p[0], q[1] - p[1]) <= MARKER_R * 2:
                    self.keymap.bindings[i].taps = 2
                    self.show_status("%s double-taps." % km.label(self.keymap.bindings[i].keys[0]))
            return True
        if ev.type != Gdk.EventType.BUTTON_PRESS:
            return True
        if kind == "recording":
            self.record_step("down", ev)
            return True
        if kind == "place" and self.mode in ("tap", "hold", "swipe"):
            self.drag_start = self.drag_now = p
            return True
        hit = self.hit(*p)
        if hit:
            b = self.keymap.bindings[hit[0]]
            self.moving, self.before = (hit[0], hit[1], p), (b, b.at, b.to, b.steps)
            return True
        if kind == "pick" and self.mode == "joystick":
            self.drag_start = self.drag_now = p
        return True

    def on_touch(self, widget, ev):
        """The compositor took a finger's touch back (its edge swipe, a hold
        that becomes the right click): no lift comes, so what it began ends
        here. A key goes back to its place, a half recorded touch goes.
        (GDK hands the cancel over only with TOUCH_MASK.)"""
        if ev.type == Gdk.EventType.TOUCH_CANCEL:
            if self.moving:
                b, b.at, b.to, b.steps = self.before
            while self.recorded and self.recorded[-1].phase != "up":
                self.recorded.pop()
                self.record_path.pop()
            if not self.recorded:
                self.record_start = None
            self.moving = self.drag_start = self.drag_now = None
            self.canvas.queue_draw()
        return False

    def on_motion(self, widget, ev):
        p = (ev.x, ev.y)
        if self.step[0] == "recording":
            if ev.state & Gdk.ModifierType.BUTTON1_MASK:
                self.record_step("move", ev)
            return True
        if self.moving:
            i, part, last = self.moving
            _, _, w, h = self.picture_rect()
            if w > 0 and h > 0:
                self.move(i, part, (p[0] - last[0]) / w, (p[1] - last[1]) / h)
                self.moving = (i, part, p)
                self.canvas.queue_draw()
            return True
        if self.drag_start is not None:
            self.drag_now = p
            self.canvas.queue_draw()
        return True

    def on_release(self, widget, ev):
        if ev.button != 1:
            return True
        p = (ev.x, ev.y)
        if self.step[0] == "recording":
            self.record_step("up", ev)
            return True
        if self.moving:
            self.moving = None
            self.canvas.queue_draw()
            return True
        start = self.drag_start
        if start is None:
            return True
        self.drag_start = self.drag_now = None
        distance = math.hypot(p[0] - start[0], p[1] - start[1])
        kind = self.step[0]
        if kind == "place":
            k = self.step[1]
            if self.mode == "tap":
                self.commit(km.Binding.tap(k, self.fraction(*p)))
            elif self.mode == "hold":
                self.commit(km.Binding.hold(k, self.fraction(*p)))
            elif self.mode == "swipe":
                if distance < 10:
                    self.say("Drag a little further for a swipe.")
                else:
                    self.commit(km.Binding.swipe(k, self.fraction(*start), self.fraction(*p)))
        elif kind == "pick" and self.mode == "joystick":
            if distance < 12 or self.short_side() <= 0:
                self.say("Drag outwards from the joystick's centre to set its size.")
            else:
                self.step = ("stick", self.fraction(*start), distance / self.short_side(), [], None)
                self.show_status()
        self.canvas.queue_draw()
        return True

    def move(self, i, part, dx, dy):
        if i >= len(self.keymap.bindings):
            return
        b = self.keymap.bindings[i]

        def shift(k):
            return km.KeyPoint(k.x + dx, k.y + dy).clamped()

        if part == "end" and b.to is not None:
            b.to = shift(b.to)
        else:
            b.at = shift(b.at)
            if b.to is not None:
                b.to = shift(b.to)
            if b.steps:
                b.steps = [km.MacroStep(s.t, s.phase, *shift(km.KeyPoint(s.x, s.y))) for s in b.steps]

    def context_menu(self, ev):
        hit = self.hit(ev.x, ev.y)
        if not hit:
            return
        i = hit[0]
        b = self.keymap.bindings[i]
        menu = Gtk.Menu()

        def item(title, act, check=None):
            it = Gtk.CheckMenuItem(label=title) if check is not None else Gtk.MenuItem(label=title)
            if check is not None:
                it.set_active(check)
                it.set_draw_as_radio(b.kind == "swipe")
            it.connect("activate", lambda *_: act())
            menu.append(it)

        if b.kind == "tap":
            item("Double tap", lambda: self.toggle_double(i), check=b.tap_count == 2)
        if b.kind == "swipe":
            for ms, name in ((120, "Quick"), (180, "Normal"), (400, "Slow")):
                item("%s (%d ms)" % (name, ms), lambda ms=ms: self.swipe_speed(i, ms), check=b.swipe_ms == ms)
        if menu.get_children():
            menu.append(Gtk.SeparatorMenuItem())
        item("Change keys…" if b.kind == "joystick" else "Change key…", lambda: self.change_key(i))
        item("Delete", lambda: self.delete(i))
        menu.show_all()
        menu.attach_to_widget(self.canvas, None)
        menu.popup_at_pointer(ev)

    def toggle_double(self, i):
        b = self.keymap.bindings[i]
        b.taps = 1 if b.tap_count == 2 else 2
        self.show_status("%s %s." % (km.label(b.keys[0]), describe(b)))

    def swipe_speed(self, i, ms):
        b = self.keymap.bindings[i]
        b.duration_ms = ms
        self.show_status("%s swipes in %d ms." % (km.label(b.keys[0]), ms))

    def change_key(self, i):
        self.cancel_step()
        b = self.keymap.bindings[i]
        if b.kind == "joystick":
            self.step = ("stick", b.at, b.radius or 0.1, [], i)
        else:
            self.step = ("change", i)
        self.show_status()

    def delete(self, i):
        self.cancel_step()
        b = self.keymap.bindings.pop(i)
        self.last_placed = None
        self.show_status("%s deleted." % names(b.keys))

    # ------------------------------------------------------------ drawing
    def accent(self):
        ok, c = self.canvas.get_style_context().lookup_color("theme_selected_bg_color")
        return (c.red, c.green, c.blue) if ok else (0.18, 0.49, 0.96)

    def clear_background(self, widget, cr):
        cr.set_operator(0)              # CLEAR: the window itself is see-through
        cr.paint()
        cr.set_operator(2)              # OVER
        return False

    def stick_points(self, b):
        cx, cy = self.point(b.at)
        r = (b.radius or 0.1) * self.short_side()
        return [(cx, cy - r), (cx - r, cy), (cx, cy + r), (cx + r, cy)]

    def on_draw(self, widget, cr):
        a = widget.get_allocation()
        cr.set_source_rgba(0, 0, 0, 0.28)
        cr.rectangle(0, 0, a.width, a.height)
        cr.fill()
        accent = self.accent()
        light = tuple(min(1.0, c + 0.25) for c in accent)
        # arrows first, markers on top (the video presets' up and down swipes share a line)
        for arrows in (True, False):
            for i, b in enumerate(self.keymap.bindings):
                moved = self.moving is not None and self.moving[0] == i
                self.draw_binding(cr, b, light if moved else accent, arrows)
        if self.drag_start and self.drag_now:
            s, n = self.drag_start, self.drag_now
            cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(2)
            cr.set_dash([5, 4])
            cr.new_path()
            if self.mode == "joystick":
                cr.arc(s[0], s[1], math.hypot(n[0] - s[0], n[1] - s[1]), 0, 2 * math.pi)
            elif self.mode == "swipe":
                cr.move_to(*s)
                cr.line_to(*n)
            cr.stroke()
            cr.set_dash([])
        if self.step[0] == "stick":
            _, centre, radius, keys, _ = self.step
            b = km.Binding.joystick(list(keys) + [None] * (4 - len(keys)), centre, radius)
            self.draw_binding(cr, b, (1.0, 0.58, 0.0), False)
        if len(self.record_path) > 1:
            cr.set_source_rgb(1.0, 0.23, 0.19)
            cr.set_line_width(2)
            cr.move_to(*self.record_path[0])
            for k, q in enumerate(self.record_path[1:], 1):
                if k < len(self.recorded) and self.recorded[k].phase == "down":
                    cr.move_to(*q)
                else:
                    cr.line_to(*q)
            cr.stroke()
        return False

    def draw_binding(self, cr, b, colour, arrows):
        c = self.point(b.at)
        if arrows:
            if b.kind == "swipe":
                self.arrow(cr, c, self.point(b.to or b.at), colour)
            return
        first = b.keys[0] if b.keys else None
        label = km.label(first) if first is not None else ""
        if b.kind == "tap":
            self.marker(cr, c, label, colour)
            if b.tap_count == 2:
                self.badge(cr, (c[0] + 13, c[1] + 12), "×2", colour)
        elif b.kind == "hold":
            cr.new_path()
            cr.set_source_rgb(*colour)
            cr.set_line_width(2)
            cr.arc(c[0], c[1], 20, 0, 2 * math.pi)
            cr.stroke()
            self.marker(cr, c, label, colour)
        elif b.kind == "swipe":
            self.marker(cr, c, label, colour)
        elif b.kind == "joystick":
            r = (b.radius or 0.1) * self.short_side()
            cr.new_path()
            cr.arc(c[0], c[1], r, 0, 2 * math.pi)
            cr.set_source_rgba(*colour, 0.25)
            cr.fill_preserve()
            cr.set_source_rgb(*colour)
            cr.set_line_width(2)
            cr.stroke()
            cr.arc(c[0], c[1], 4, 0, 2 * math.pi)
            cr.fill()
            for k, q in enumerate(self.stick_points(b)):
                key = b.keys[k] if k < len(b.keys) else None
                self.marker(cr, q, km.label(key) if key is not None else "", colour, radius=12)
        elif b.kind == "macro":
            self.marker(cr, c, label, colour)
            self.badge(cr, (c[0] + 13, c[1] - 12), "▶", colour)

    def marker(self, cr, c, label, colour, radius=MARKER_R):
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(9 if len(label) > 2 else 12)
        ext = cr.text_extents(label)
        r = max(radius, ext.width / 2 + 4)
        cr.new_path()               # (a circle after text would be joined to where the text ended)
        cr.arc(c[0], c[1], r, 0, 2 * math.pi)
        cr.set_source_rgba(*colour, 0.9)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.9)
        cr.set_line_width(1.5)
        cr.stroke()
        cr.set_source_rgb(1, 1, 1)
        cr.move_to(c[0] - ext.width / 2 - ext.x_bearing, c[1] - ext.height / 2 - ext.y_bearing)
        cr.show_text(label)
        cr.new_path()

    def badge(self, cr, c, text, colour):
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(8)
        ext = cr.text_extents(text)
        r = max(7, ext.width / 2 + 3)
        cr.new_path()
        cr.save()
        cr.translate(c[0], c[1])
        cr.scale(r / 7.0, 1.0)
        cr.arc(0, 0, 7, 0, 2 * math.pi)
        cr.restore()
        cr.set_source_rgb(1, 1, 1)
        cr.fill()
        cr.set_source_rgb(*colour)
        cr.move_to(c[0] - ext.width / 2 - ext.x_bearing, c[1] - ext.height / 2 - ext.y_bearing)
        cr.show_text(text)
        cr.new_path()

    def arrow(self, cr, start, end, colour):
        """A swipe's arrow, in a lane just to the right of its line (two
        swipes the opposite ways along one line keep apart); the end handle
        stays on the line's end."""
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        lane = 7
        ox = -(end[1] - start[1]) / length * lane if length else 0
        oy = (end[0] - start[0]) / length * lane if length else 0
        short = min(MARKER_R + 6, length / 2) / length if length else 0
        a = (start[0] + ox, start[1] + oy)
        b = (end[0] + ox - (end[0] - start[0]) * short, end[1] + oy - (end[1] - start[1]) * short)
        cr.set_source_rgb(*colour)
        cr.new_path()
        cr.arc(end[0], end[1], 5, 0, 2 * math.pi)
        cr.fill()
        cr.set_line_width(3)
        cr.set_line_cap(1)          # ROUND
        cr.move_to(*a)
        cr.line_to(*b)
        angle = math.atan2(b[1] - a[1], b[0] - a[0])
        for side in (math.pi * 0.82, -math.pi * 0.82):
            cr.move_to(*b)
            cr.line_to(b[0] + 12 * math.cos(angle + side), b[1] + 12 * math.sin(angle + side))
        cr.stroke()
