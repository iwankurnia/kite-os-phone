"""What is on the screen while the phone rings or somebody talks, and when an alarm
rings: over everything, also over the lock.

    CallOverlay(shown, locked)      one widget with all of it. SHOWN(bool) tells its host when
                                    there is something to show. The program kite-call-screen
                                    has it in a window of its own; the lock screen and the
                                    shell may put it over their own picture instead, and tell
                                    the service so: CallOverlay does that by itself (Host).

No sheet and no page of the kit: a lock screen has neither. The ground is KiteOS's
frosted wallpaper under a dark tint, as deep as white words need on it."""
import math
import os
import sys
import time

from . import pad, ui
from .screen import Front, Watch
from .ui import FAR, GAP, GLib, Gdk, Gtk, HAIR, MARGIN, PICTURE, SMALL, WIDE, add_class, claim, km

QUIET_START = 500               # ms no touch counts after something new appears under a finger
GUARD_AFTER = 300               # ms no touch counts after the ear is away
TINT = (10 / 255, 12 / 255, 30 / 255)
ROUTES = {"earpiece": ("phone-symbolic", "Earpiece"), "speaker": ("audio-volume-high-symbolic", "Speaker"),
          "headset": ("audio-headphones-symbolic", "Headphones"), "bluetooth": ("bluetooth-active-symbolic", "Bluetooth")}


def _mica():
    """kiteshell.mica, or None where KiteOS's shell is not installed."""
    folder = os.environ.get("KITE_SHELL_DIR", "/usr/lib/kite/shell")
    if folder not in sys.path:
        sys.path.append(folder)
    try:
        from kiteshell import mica
        return mica
    except ImportError:
        return None


class Backdrop(Gtk.DrawingArea):
    """The frosted wallpaper, dark enough for white words (4.5:1 at 80 %)."""

    def __init__(self):
        super().__init__()
        self.kept = None
        self.connect("draw", self.paint)

    def picture(self):
        mica, area = _mica(), self.get_allocation()
        if mica is None:
            return None
        try:
            return mica.frosted("", area.width, area.height, self.queue_draw)
        except Exception:                               # noqa: BLE001 - a plain ground will do
            return None

    @staticmethod
    def tint(surface):
        """How much of the tint a picture needs: its lightest tenth decides."""
        data, light = bytes(surface.get_data()), []
        for i in range(0, len(data) - 4, 4 * 37):
            light.append(0.0722 * data[i] + 0.7152 * data[i + 1] + 0.2126 * data[i + 2])
        light = sorted(light)[int(len(light) * 0.9)] / 255.0
        # words of white at 80 % want a ground no lighter than a grey of about 0.36
        return min(0.86, max(0.35, 1 - 0.34 / max(light, 0.01)))

    def paint(self, _w, cr):
        area, found = self.get_allocation(), self.picture()
        cr.set_source_rgb(0x16 / 255, 0x12 / 255, 0x3a / 255)
        cr.paint()
        if found is None:
            return False
        import cairo
        small = found[0]
        if self.kept is None or self.kept[0] is not small:
            self.kept = (small, self.tint(small))
        cr.save()
        cr.scale(area.width / small.get_width(), area.height / small.get_height())
        cr.set_source_surface(small, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_BILINEAR)
        cr.get_source().set_extend(cairo.EXTEND_PAD)
        cr.paint()
        cr.restore()
        cr.set_source_rgba(*TINT, self.kept[1])
        cr.paint()
        return False


class Round(Gtk.Box):
    """A round button with its word under it, in a column as wide as its neighbours. The
    word belongs to the button: a finger may hit either."""

    def __init__(self, icon, words, pressed, kind="", size=64, name=None, toggle=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.button = Gtk.ToggleButton() if toggle else Gtk.Button()
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SMALL)
        circle = add_class(Gtk.Box(), "kc-round", "kc-size-%d" % size, *kind.split())
        circle.set_size_request(size, size)
        circle.set_halign(Gtk.Align.CENTER)
        circle.set_center_widget(ui.kiteui.icon_image(icon, 24))
        column.pack_start(circle, False, False, 0)
        under = km.Label(words, xalign=0.5, use="second", lines=2)       # large words take a second line, none is cut
        under.set_justify(Gtk.Justification.CENTER)
        column.pack_start(under, False, False, 0)
        self.button.add(column)
        add_class(self.button, "kc-press")
        km.set_name(self.button, name or words)
        self.busy = False
        self.button.connect("clicked", lambda *_: None if self.busy else pressed())
        self.pack_start(self.button, False, False, 0)

    def set(self, on):
        self.busy = True
        self.button.set_active(on)
        self.busy = False


def even(*widgets, gap=WIDE, columns=3):
    """Widgets in columns of one width, the group in the middle of the screen."""
    grid = Gtk.Grid(column_homogeneous=True, column_spacing=gap, row_spacing=MARGIN)
    grid.set_halign(Gtk.Align.CENTER)
    for i, widget in enumerate(widgets):
        if widget is not None:
            grid.attach(widget, i % columns, i // columns, 1, 1)
    return grid


def words(text, *classes, lines=1, use="value"):
    label = km.Label(text, *classes, lines=lines, xalign=0.5, use=use)
    label.set_justify(Gtk.Justification.CENTER)
    return label


class CallView(Gtk.Box):
    """The calls there are."""

    def __init__(self, phone, locked):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.phone, self.locked = phone, locked
        self.shape = None                               # what is built now: built anew only when that changes
        self.lower = "main"                             # main, pad, routes, answers, remind
        self.typed = ""
        self.clock = self.second = None
        self.timer = 0
        self.connect("destroy", lambda *_: self.timer and GLib.source_remove(self.timer))
        self.connect("map", lambda *_: self.tick_on())
        self.connect("unmap", lambda *_: self.tick_off())
        self.wide = None
        self.connect("size-allocate", lambda *_: self.wide not in (None, ui.is_wide(self)) and GLib.idle_add(lambda: self.update() and False))

    # -- which call is shown
    def current(self):
        """(the call in the large part, the other one or None)"""
        calls = [c for c in self.phone.Calls if c["state"] != "ended"]
        ended = [c for c in self.phone.Calls if c["state"] == "ended"]
        ringing = next((c for c in calls if c["ringing"]), None)
        rest = [c for c in calls if c is not ringing and not c["ignored"]]
        rest.sort(key=lambda c: ("active", "dialling", "ringing out", "unknown", "held").index(c["state"])
                  if c["state"] in ("active", "dialling", "ringing out", "unknown", "held") else 9)
        if ringing is not None:
            return ringing, rest[0] if rest else None
        if rest:
            return rest[0], rest[1] if len(rest) > 1 else None
        return (ended[-1], None) if ended else (None, None)

    def update(self):
        call, other = self.current()
        if call is None:
            self.tick_off()
            return False
        audio, line = self.phone.Audio, self.phone.Line
        if call["ringing"] or call["state"] == "ended":
            if self.lower in ("pad", "routes"):
                self.lower = "main"
        elif self.lower in ("answers", "remind"):
            self.lower = "main"
        shape = (ui.is_wide(self), call["id"], call["state"], call["ringing"], call["name"], call["shown"], call["photo"], call["words"],
                 (other["id"], other["state"], other["name"]) if other else None, self.lower, audio["route"], tuple(audio["routes"]),
                 audio["bluetooth"], audio["muted"], line.get("can_hold"))
        if shape != self.shape:
            self.shape = shape
            face = (call["id"], call["state"], call["ringing"], other["id"] if other else None, self.lower)
            frame = getattr(self.get_toplevel(), "kite_phone", None)
            if frame is not None and self.get_mapped() and getattr(self, "face", face) != face:
                frame.motion.page("replace")    # another arrangement of the same call: softly, not in one jump
            self.face = face
            self.build(call, other)
        self.tick_on()
        return True

    # -- the parts
    def build(self, call, other):
        """As roomy as the screen lets it: with large words, a second call or a low
        screen the picture and the distances give way, never a button."""
        self.wide = ui.is_wide(self)
        for picture, gap in ((120 if call["ringing"] else 88, FAR), (64, WIDE), (0, MARGIN), (0, SMALL)):
            for child in self.get_children():
                child.destroy()
            self.lay(call, other, picture, gap)
            if self.get_preferred_height()[0] <= self.room():
                break
        self.tick()

    def room(self):
        parent = self.get_toplevel()
        height = parent.get_allocated_height() if isinstance(parent, Gtk.Window) and parent.get_allocated_height() > 100 else \
            Gdk.Display.get_default().get_monitor(0).get_geometry().height
        return height - km.STATUS_BAR - km.GESTURE_BAR

    def lay(self, call, other, picture, gap):
        self.clock = self.second = self.rows = None
        self.gap = gap
        up, low = (Gtk.Box(orientation=Gtk.Orientation.VERTICAL) for _ in range(2))
        ringing, over = call["ringing"], call["state"] == "ended"
        name = call["name"] or ui.numbers.apart(call["shown"]) or "Hidden number"
        up.pack_start(Gtk.Box(), False, False, SMALL)
        if other is not None:
            up.pack_start(self.other(other), False, False, 0)
        else:
            top = {"ringing": "Incoming call", "waiting": "Another call"}.get(call["state"]) if ringing else \
                "Emergency call" if call["emergency"] else "Call"
            under = call["label"] if call["name"] else ui.abroad(call["number"])
            if not ringing and call["name"]:
                top = " · ".join(w for w in (call["label"], ui.numbers.apart(ui.numbers.hidden(call["number"], self.phone.region))) if w)
                under = ""
            up.pack_start(words(" · ".join(w for w in (top, under) if w)), False, False, 0)
        up.pack_start(Gtk.Box(), True, True, 0)
        if picture and self.lower not in ("pad", "routes"):
            who = ui.Face(name, picture, call["uid"], call["photo"], known=bool(call["name"]), letters=1)
            who.set_margin_bottom(MARGIN)
            up.pack_start(who, False, False, 0)
        up.pack_start(words(name, "kc-who", lines=2, use="title"), False, False, 0)
        if over:
            self.clock = words(call["words"], "kc-clock", lines=4, use="body")
        elif ringing:
            self.clock = words(self.goes_to(), "kc-clock", lines=2)
        else:
            self.clock = words("", "kc-clock", use="body")
        self.clock.call = None if over or ringing else call
        up.pack_start(self.clock, False, False, HAIR)
        if not ringing and not over and self.lower == "main":
            pill = self.route_pill()
            pill.set_margin_top(SMALL)
            up.pack_start(pill, False, False, 0)
        up.pack_start(Gtk.Box(), True, True, gap // 2)
        lower = getattr(self, "lower_" + self.lower)(call, other) if not over else self.lower_over(call)
        low.pack_start(lower, False, False, 0)
        low.pack_start(Gtk.Box(), False, False, SMALL if gap > MARGIN else HAIR)
        self.pack_start(ui.Halves(up, low), True, True, 0)
        self.show_all()
        if self.rows is not None:
            self.rows()

    def goes_to(self):
        audio = self.phone.Audio
        if audio["route"] == "bluetooth":
            return "Answers go to %s" % (audio["bluetooth"] or "the headset")
        return "Answers go to the headphones" if audio["route"] == "headset" else ""

    def other(self, call):
        """A second call, in one line at the top."""
        box = Gtk.Box(spacing=MARGIN)
        name = call["name"] or ui.numbers.apart(call["shown"]) or "Hidden number"
        box.pack_start(ui.Face(name, PICTURE, call["uid"], call["photo"], known=bool(call["name"])), False, False, 0)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        column.set_valign(Gtk.Align.CENTER)
        column.pack_start(km.Label(name, use="tab"), False, False, 0)
        self.second = km.Label("", use="second")
        self.second.call = call
        column.pack_start(self.second, False, False, 0)
        box.pack_start(column, True, True, 0)
        if call["state"] == "held":
            change = Gtk.Button()
            change.add(km.Label("Change", use="tab"))
            add_class(change, "kc-glass", "kc-pill")
            change.set_valign(Gtk.Align.CENTER)
            change.connect("clicked", lambda *_: self.phone.do("Hold"))
            box.pack_end(change, False, False, 0)
        frame = Gtk.Box()
        add_class(frame, "kc-glass", "kc-other")
        frame.set_margin_start(MARGIN)
        frame.set_margin_end(MARGIN)
        frame.set_margin_bottom(SMALL)
        frame.pack_start(box, True, True, 0)
        return frame

    def route_pill(self):
        audio = self.phone.Audio
        icon, name = ROUTES[audio["route"]]
        if audio["route"] == "bluetooth":
            name = audio["bluetooth"] or name
        button = Gtk.Button()
        box = Gtk.Box(spacing=SMALL)
        box.pack_start(ui.kiteui.icon_image(icon, 16), False, False, 0)
        box.pack_start(km.Label(name, use="tab"), False, False, 0)
        button.add(box)
        add_class(button, "kc-glass", "kc-pill")
        button.set_halign(Gtk.Align.CENTER)
        km.set_name(button, "Sound goes to: %s. Change" % name)
        button.connect("clicked", lambda *_: self.turn("routes"))
        return button

    def turn(self, lower):
        self.lower = lower
        self.update()

    # -- the lower part, by what is asked
    def lower_main(self, call, other):
        return self.lower_ringing(call, other) if call["ringing"] else self.lower_talking(call, other)

    def lower_ringing(self, call, other):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=self.gap)
        # beside each other as long as both fit whole
        soft = Gtk.Box(spacing=GAP, homogeneous=True, orientation=Gtk.Orientation.VERTICAL if km.text_scale() > 1.31 and not self.wide else
                       Gtk.Orientation.HORIZONTAL)
        soft.set_halign(Gtk.Align.CENTER)
        if call["number"]:
            for icon, name, lower in (("chat-message-new-symbolic", "Message", "answers"), ("alarm-symbolic", "Remind me", "remind")):
                if lower != "answers" or self.phone.Settings.get("replies"):
                    soft.pack_start(self.pill(icon, name, lambda w=lower: self.turn(w)), True, True, 0)
            box.pack_start(soft, False, False, 0)
        answer = self.phone.do
        if other is None:
            box.pack_start(even(Round("call-stop-symbolic", "Decline", lambda: answer("Decline", "(us)", call["id"], ""), "kc-red", 72), Gtk.Box(),
                                Round("call-start-symbolic", "Answer", lambda: answer("Answer", "(us)", call["id"], ""), "kc-green", 72)),
                           False, False, 0)
        else:
            hold = self.phone.Line.get("can_hold", True)
            box.pack_start(even(Round("audio-volume-muted-symbolic", "Ignore", lambda: answer("Decline", "(us)", call["id"], ""), "kc-glass", 72),
                                Round("media-playback-pause-symbolic", "Hold, answer", lambda: answer("Answer", "(us)", call["id"], "hold"),
                                      "kc-green", 72, "Hold the first call and answer") if hold else Gtk.Box(),
                                Round("call-start-symbolic", "End, answer", lambda: answer("Answer", "(us)", call["id"], "end"),
                                      "kc-red", 72, "End the first call and answer"), gap=MARGIN), False, False, 0)
        return box

    def pill(self, icon, name, pressed):
        button = Gtk.Button()
        box = Gtk.Box(spacing=SMALL, halign=Gtk.Align.CENTER)
        box.pack_start(ui.kiteui.icon_image(icon, 20), False, False, 0)
        box.pack_start(km.Label(name, use="tab"), False, False, 0)
        button.add(box)
        add_class(button, "kc-glass", "kc-pill")
        km.set_name(button, name)
        button.connect("clicked", lambda *_: pressed())
        return button

    def end_button(self, call):
        return Round("call-stop-symbolic", "End call", lambda: self.phone.do("HangUp", "(u)", call["id"]), "kc-red", 72)

    def lower_talking(self, call, other):
        audio, line = self.phone.Audio, self.phone.Line
        talking = call["state"] in ("active", "held")
        mute = Round("microphone-disabled-symbolic" if audio["muted"] else "audio-input-microphone-symbolic", "Mute",
                     lambda: self.phone.do("Mute", "(b)", not audio["muted"]), "kc-glass", toggle=True)
        mute.set(audio["muted"])
        keys = Round("input-dialpad-symbolic", "Keypad", lambda: self.turn("pad"), "kc-glass")
        loud = Round("audio-volume-high-symbolic", "Speaker", self.loud, "kc-glass", toggle=True)
        loud.set(audio["route"] == "speaker")
        more = Round("contact-new-symbolic", "Add call", self.add, "kc-glass")
        hold = Round("media-playback-pause-symbolic", "Hold", lambda: self.phone.do("Hold"), "kc-glass", toggle=True)
        hold.set(call["state"] == "held")
        note = Round("document-edit-symbolic", "Note", lambda: ui.start(["kite-notes"]), "kc-glass", name="Take a note")
        keys.button.set_sensitive(call["state"] == "active")
        hold.button.set_sensitive(talking and line.get("can_hold", True) and other is None)
        more.button.set_sensitive(talking and line.get("can_hold", True) and other is None and not self.locked)
        note.button.set_sensitive(not self.locked)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=self.gap)
        if self.wide:
            return self.beside(even(mute, keys, loud, more, hold, note, gap=MARGIN), self.end_button(call))
        box.pack_start(even(mute, keys, loud, more, hold, note), False, False, 0)
        box.pack_start(self.end_button(call), False, False, 0)
        return box

    @staticmethod
    def beside(left, *rounds):
        """On its side: what there is much of, and the large buttons in a column at its right."""
        line = Gtk.Box(spacing=WIDE, halign=Gtk.Align.CENTER)
        left.set_valign(Gtk.Align.CENTER)
        line.pack_start(left, False, False, 0)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=MARGIN, valign=Gtk.Align.CENTER)
        for widget in rounds:
            column.pack_start(widget, False, False, 0)
        line.pack_start(column, False, False, 0)
        return line

    def loud(self):
        audio = self.phone.Audio
        rest = [r for r in audio["routes"] if r != "speaker"]
        self.phone.do("Route", "(s)", "speaker" if audio["route"] != "speaker" else (rest or ["earpiece"])[0])

    def add(self):
        ui.start(["kite-calls", "--keypad"])

    def lower_pad(self, call, _other):
        """Tones, for voicemail and "press 1 for ..."."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=MARGIN)
        shown = words(self.typed, "kc-number", use="title")
        shown.set_ellipsize(ui.Pango.EllipsizeMode.START)
        shown.set_size_request(-1, 34)

        def press(key):
            self.typed = (self.typed + key)[-40:]
            shown.set_text(self.typed)
            self.phone.do("Tone", "(s)", key)
        if not self.wide:
            box.pack_start(shown, False, False, 0)
        back = Round("go-down-symbolic", "Hide", lambda: self.turn("main"), "kc-glass", 72, "Hide the keypad")
        keys = pad.Pad(press, low=True)
        if self.wide:                                   # the keys take the height there is
            keys.flat(True, letters=False)              # tones for "press 1": there is no room for more
            return self.beside(keys, back, self.end_button(call))
        box.pack_start(keys, False, False, 0)
        box.pack_start(even(back, self.end_button(call), Gtk.Box()), False, False, 0)
        return box

    def choices(self, items, title):
        """Large glass rows in place of the buttons; what does not fit is scrolled to. The
        way back is always there: under them, or beside them when the phone lies on its side."""
        whole = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SMALL)
        head = words(title, "kc-clock")
        whole.pack_start(head, False, False, 0 if self.wide else SMALL)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SMALL)
        for icon, text, pressed, on in items:
            button = Gtk.Button()
            inner = Gtk.Box(spacing=MARGIN)
            if icon:
                inner.pack_start(ui.kiteui.icon_image(icon, 24), False, False, 0)
            inner.pack_start(km.Label(text, lines=2), True, True, 0)
            if on:
                inner.pack_end(ui.kiteui.icon_image("object-select-symbolic", 20), False, False, 0)
            button.add(inner)
            add_class(button, "kc-glass", "kc-choice")
            km.set_name(button, text + (", chosen" if on else ""))
            button.connect("clicked", lambda _b, p=pressed: p())
            box.pack_start(button, False, False, 0)
        back = Gtk.Button()
        back.add(km.Label("Back", xalign=0.5))
        add_class(back, "kc-choice", "kc-back")
        back.set_size_request(-1, 64)                   # it stands at the screen's edge
        back.connect("clicked", lambda *_: self.turn("main"))
        scroll = km.Scroller(box)
        self.rows = lambda: self.fit_rows(head, box, scroll)
        whole.pack_start(scroll, False, False, 0)
        if self.wide:
            whole.set_size_request(self.across() // 2 - 2 * MARGIN - WIDE - 72, -1)
            return self.beside(whole, Round("go-previous-symbolic", "Back", lambda: self.turn("main"), "kc-glass", 72))
        whole.set_margin_start(MARGIN)
        whole.set_margin_end(MARGIN)
        whole.pack_start(back, False, False, 0)
        return whole

    def across(self):
        top = self.get_toplevel()
        return top.get_allocated_width() if isinstance(top, Gtk.Window) and top.get_allocated_width() > 100 else \
            Gdk.Display.get_default().get_monitor(0).get_geometry().width

    def fit_rows(self, head, box, scroll):
        """As high as the rows are at the width they get, if there is room. Once they are in
        their place and shown: before that they have neither their style nor a height."""
        width = self.across() // 2 - 2 * MARGIN - WIDE - 72 if self.wide else self.across() - 2 * MARGIN
        # upright, the upper part keeps the name of who calls in sight
        most = self.room() - head.get_preferred_height()[1] - 4 * SMALL if self.wide else \
            int(self.room() * 0.72) - head.get_preferred_height()[1] - 64 - 5 * SMALL
        scroll.set_min_content_height(max(112, min(box.get_preferred_height_for_width(width)[1], most)))

    def lower_routes(self, _call, _other):
        audio = self.phone.Audio

        def to(route):
            self.phone.do("Route", "(s)", route)
            self.turn("main")
        return self.choices([(ROUTES[r][0], (audio["bluetooth"] if r == "bluetooth" else "") or ROUTES[r][1], lambda r=r: to(r), r == audio["route"])
                             for r in audio["routes"]], "Sound goes to")

    def lower_answers(self, call, _other):
        def say(text):
            self.lower = "main"
            self.phone.do("Decline", "(us)", call["id"], text)
        return self.choices([(None, r, lambda r=r: say(r), False) for r in self.phone.Settings.get("replies") or []],
                            "Decline and send a text")

    def lower_remind(self, call, _other):
        def later(minutes):
            self.lower = "main"
            self.phone.do("Remind", "(su)", call["number"], minutes)
            self.phone.do("Decline", "(us)", call["id"], "")
        return self.choices([("alarm-symbolic", text, lambda m=m: later(m), False) for text, m in (
            ("In 10 minutes", 10), ("In half an hour", 30), ("In an hour", 60), ("In 3 hours", 180))], "Decline and remind me to call back")

    def lower_over(self, call):
        """The call has ended; after one that failed, what else one can do."""
        failed = not call["incoming"] and not call["answered"] and call["words"] not in ("Call ended", "No answer")
        away = Round("window-close-symbolic", "Close", lambda: self.phone.do("HangUp", "(u)", call["id"]), "kc-glass", 72)
        if not failed or not call["number"]:
            return even(Gtk.Box(), away, Gtk.Box())

        def again():
            self.phone.do("HangUp", "(u)", call["id"])
            self.phone.do("Dial", "(sa{sv})", call["number"], {"confirmed": GLib.Variant("b", True)} if call["emergency"] else {})
        return even(away, None if self.locked or call["emergency"] else
                    Round("chat-message-new-symbolic", "Text", lambda: ui.start(["kite-messages", "--to", call["number"]]), "kc-glass", 72),
                    Round("call-start-symbolic", "Call again", again, "kc-green", 72))

    # -- the clock: a second's tick, only while somebody can see it
    def tick(self):
        for label in (self.clock, self.second):
            call = getattr(label, "call", None) if label is not None else None
            if call is None:
                continue
            state = {"dialling": "Calling", "ringing out": "Ringing", "held": "On hold", "waiting": "Waiting"}.get(call["state"], "")
            # a clock nobody sets: networks tell the time just when a call begins
            time_ = ui.running(GLib.get_monotonic_time() // 1000 - call["since"]) if call.get("since") else ""
            if label is self.second and state and km.text_scale() > 1.31:
                time_ = ""                              # beside "Change" there is room for one of them
            label.set_text(" · ".join(w for w in (state, time_) if w) or "Connecting")
            ctx = label.get_style_context()
            (ctx.add_class if call["state"] == "held" else ctx.remove_class)("kc-held")
        return True

    def tick_on(self):
        if not self.timer and self.get_mapped() and any(getattr(w, "call", None) and w.call["answered"] for w in (self.clock, self.second) if w):
            self.timer = GLib.timeout_add(1000, self.tick)
        self.tick()

    def tick_off(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0


# ----------------------------------------------------------------- alarms --
class Slide(Gtk.DrawingArea):
    """Slide the knob to the end. For keys and the screen reader it is a button."""
    __gtype_name__ = "KiteSlide"

    def __init__(self, text, done):
        super().__init__()
        self.text, self.done, self.part, self.from_ = text, done, 0.0, None
        self.set_size_request(-1, 72)
        self.set_can_focus(True)
        add_class(self, "kc-slide")
        km.set_name(self, text)
        from kitemobile.widgets import _role
        self.get_accessible().set_role(_role("PUSH_BUTTON"))        # Enter and space do what the slide does
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.BUTTON_MOTION_MASK |
                        Gdk.EventMask.TOUCH_MASK)
        drag = self.drag = Gtk.GestureDrag.new(self)
        # Before GTK makes a press of the finger: claim() takes back the press of what lies under a gesture, and
        # that was this slide itself, which so let go of its own finger. (It held once where nothing had called
        # claim() before: on the lock and the sign-in screen the first alarm could be stopped, the next could not.)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", self.begin)
        drag.connect("drag-update", self.move)
        drag.connect("drag-end", self.end)
        drag.connect("cancel", lambda *_: self.settle())
        self.kite_takes_drag = Gtk.Orientation.HORIZONTAL
        self.connect("draw", self.paint)
        self.connect("key-press-event", self.key)

    def way(self):
        return max(1, self.get_allocated_width() - self.get_allocated_height())

    def begin(self, gesture, x, _y):
        # only from the knob: a tap anywhere else does nothing
        if x > self.get_allocated_height() + self.part * self.way():
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        claim(gesture)
        self.from_ = self.part

    def move(self, _g, dx, _dy):
        if self.from_ is not None:
            before, self.part = self.part, min(1.0, max(0.0, self.from_ + dx / self.way()))
            if before < 1.0 <= self.part:
                km.haptic("tick")
            self.queue_draw()

    def end(self, *_):
        if self.from_ is not None:
            self.from_ = None
            if self.part > 0.92:
                self.done()
            self.settle()

    def settle(self):
        from kitemobile import metrics
        start = self.part

        def step(t):
            self.part = start * (1 - t)
            self.queue_draw()
        metrics.animate(self, 180, step)

    def key(self, _w, event):
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            self.done()
            return True
        return False

    def paint(self, _w, cr):
        import gi
        gi.require_version("PangoCairo", "1.0")
        from gi.repository import PangoCairo
        w, h = self.get_allocated_width(), self.get_allocated_height()

        def pill(x, width, inset):
            r = h / 2 - inset
            cr.new_sub_path()
            cr.arc(x + r + inset, h / 2, r, math.pi / 2, -math.pi / 2)
            cr.arc(x + width - r - inset, h / 2, r, -math.pi / 2, math.pi / 2)
            cr.close_path()
        pill(0, w, 0.5)
        cr.set_source_rgba(1, 1, 1, 0.14)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.20)
        cr.set_line_width(1)
        cr.stroke()
        layout = self.create_pango_layout(self.text)
        font = self.get_style_context().get_font(self.get_state_flags()).copy()
        font.set_absolute_size(16 * min(1.3, km.text_scale()) * ui.Pango.SCALE)
        font.set_weight(ui.Pango.Weight.SEMIBOLD)
        layout.set_font_description(font)
        tw, th = layout.get_pixel_size()
        cr.set_source_rgba(1, 1, 1, max(0.0, 1.0 - 1.6 * self.part))
        cr.move_to((w - tw) / 2, (h - th) / 2)
        PangoCairo.show_layout(cr, layout)
        x = self.part * self.way()
        cr.arc(x + h / 2, h / 2, h / 2 - 4, 0, 2 * math.pi)
        cr.set_source_rgb(1, 1, 1)
        cr.fill()
        found = Gtk.IconTheme.get_default().lookup_icon_for_scale("go-next-symbolic", 24, self.get_scale_factor(), 0)
        if found is not None:
            picture = found.load_symbolic(Gdk.RGBA(0.08, 0.09, 0.16, 1), None, None, None)[0]
            surface = Gdk.cairo_surface_create_from_pixbuf(picture, self.get_scale_factor(), None)
            cr.set_source_surface(surface, x + h / 2 - 12, h / 2 - 12)
            cr.paint()
        if self.has_focus() and self.get_toplevel().get_focus_visible():
            pill(0, w, 2)
            cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(2)
            cr.stroke()
        return False


class AlarmView(Gtk.Box):
    """An alarm or a timer rings: the time, what it is, one large button to sleep on and
    a slide to stop. A sleepy hand on the wrong place snoozes, it never stops."""

    def __init__(self, phone):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.phone, self.shape = phone, None

    def update(self):
        alarm = self.phone.Alarm
        if not alarm:
            self.shape = None
            return False
        shape = tuple(sorted(alarm.items()))
        if shape != self.shape:
            self.shape = shape
            self.build(alarm)
        return True

    def build(self, alarm):
        for child in self.get_children():
            child.destroy()

        def answer(key):
            self.phone.do("AlarmAnswer", "(us)", alarm["id"], key)
        timer = alarm.get("kind") == "timer"
        up = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        up.pack_start(Gtk.Box(), False, False, SMALL)
        up.pack_start(words("Timer" if timer else "Alarm", "kc-clock"), False, False, 0)
        up.pack_start(Gtk.Box(), True, True, 0)
        up.pack_start(km.Number(alarm.get("time", "")), False, False, 0)
        up.pack_start(words(alarm.get("title", ""), "kc-who", lines=3, use="title"), False, False, SMALL)
        if alarm.get("text"):
            up.pack_start(words(alarm["text"], "kc-clock", lines=3), False, False, 0)
        up.pack_start(Gtk.Box(), True, True, 0)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=FAR)
        box.set_margin_start(MARGIN)
        box.set_margin_end(MARGIN)
        if timer and alarm.get("restart", True):
            box.pack_start(self.large("Start again", "", lambda: answer("restart")), False, False, 0)
        elif alarm.get("snooze"):
            box.pack_start(self.large("Snooze", "%d minutes" % alarm["snooze"] if alarm["snooze"] > 0 else "",
                                      lambda: answer("snooze")), False, False, 0)
        box.pack_start(Slide("Slide to stop", lambda: answer("dismiss")), False, False, 0)
        low = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        low.pack_start(box, False, False, 0)
        low.pack_start(Gtk.Box(), False, False, GAP)
        self.pack_start(ui.Halves(up, low), True, True, 0)
        self.show_all()

    @staticmethod
    def large(title, second, pressed):
        button = Gtk.Button()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.set_valign(Gtk.Align.CENTER)
        box.pack_start(words(title, "kc-large", use="head"), False, False, 0)
        if second:
            box.pack_start(words(second, use="second"), False, False, 0)
        button.add(box)
        button.set_size_request(-1, 112)
        add_class(button, "kc-snooze")
        km.set_name(button, ", ".join(w for w in (title, second) if w))
        button.connect("clicked", lambda *_: pressed())
        return button


# -------------------------------------------------------------- all of it --
class CallOverlay(Gtk.Overlay):
    """See above. An alarm that rings during a call waits under it: the call comes first."""

    def __init__(self, shown=None, locked=False, host=True):
        super().__init__()
        self.phone, self.tell_shown, self.is_shown = ui.client.get(), shown, None
        self.kind = "lock" if locked else "app"
        add_class(self, "kc-over")
        from kitemobile import look, metrics
        look.load()
        look.app_css(ui.CSS)
        if metrics.text_scale() > metrics.CUT_SCALE + 0.01:
            add_class(self, "km-large")
        self.add(Backdrop())
        self.calls, self.alarm = CallView(self.phone, locked), AlarmView(self.phone)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
        self.stack.add_named(self.calls, "calls")
        self.stack.add_named(self.alarm, "alarm")
        self.stack.set_margin_top(km.STATUS_BAR)
        self.stack.set_margin_bottom(km.GESTURE_BAR)
        self.add_overlay(self.stack)
        self.said = km.Label("", "kc-said", lines=3, xalign=0.5, use="value")
        self.said.set_justify(Gtk.Justification.CENTER)
        for side in ("start", "end"):
            getattr(self.said, "set_margin_" + side)(MARGIN)
        self.said.set_margin_top(km.STATUS_BAR + SMALL)
        self.said.set_valign(Gtk.Align.START)
        self.said.set_no_show_all(True)
        self.add_overlay(self.said)
        # over everything: takes the touches that must not count (at the ear, and in the first moment)
        self.guard = Gtk.EventBox()
        self.guard.set_no_show_all(True)
        self.guard.set_visible_window(True)
        self.guard.set_above_child(True)
        self.guard.add_events(Gdk.EventMask.ALL_EVENTS_MASK)
        for signal in ("button-press-event", "button-release-event", "touch-event", "motion-notify-event"):
            self.guard.connect(signal, self.covered)
        self.add_overlay(self.guard)
        self.guard_timer = self.said_timer = 0
        self.last = None
        self.show_all()
        self.phone.follow(self.heard, self)
        if host:
            self.phone.on_there.append(self.host)
            self.connect("destroy", lambda *_: (self.phone.on_there.remove(self.host), self.phone.do("Unhost")))
            self.host()
        self.used = False
        touch = self.first_touch = Gtk.GestureMultiPress.new(self)
        touch.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        touch.connect("pressed", self.touched)
        self.update()

    def host(self):
        self.phone.do("Host", "(s)", self.kind)

    def touched(self, gesture, *_):
        """The first touch: the screen is the person's now, it does not go dark by itself."""
        if not self.used:
            self.used = True
            self.phone.do("Touched")
        gesture.set_state(Gtk.EventSequenceState.DENIED)

    def heard(self, what):
        if what == "Near":
            self.near()
        elif what in ("Calls", "Audio", "Line", "Alarm", "Settings"):
            self.update()
        elif what.startswith("said:"):
            self.say(what[5:])

    def say(self, text):
        self.said.set_text(text)
        self.said.show()
        if self.said_timer:
            GLib.source_remove(self.said_timer)

        def gone():
            self.said_timer = 0
            self.said.hide()
            return False
        self.said_timer = GLib.timeout_add(6000, gone)

    def update(self):
        calls, alarm = self.calls.update(), self.alarm.update()
        self.stack.set_visible_child_name("calls" if calls or not alarm else "alarm")
        what = "calls" if calls else "alarm" if alarm else None
        ringing = next((c["id"] for c in self.phone.Calls if c["ringing"]), None)
        new = (what, ringing)
        if new != self.last and what:           # it changed under a finger that wanted something else
            self.cover(QUIET_START, black=False)
        self.last = new
        shown = what is not None
        if shown != self.is_shown:
            self.is_shown = shown
            self.used = False
            if self.tell_shown:
                self.tell_shown(shown)

    # -- touches that do not count
    def covered(self, *_):
        """In a pocket nobody reads this; with a dirty sensor somebody must."""
        if self.phone.Near and any(c["ringing"] for c in self.phone.Calls) and not self.said_timer:
            self.say("Something covers the sensor over the screen. If nothing does, press the power key.")
        return True

    def near(self):
        if self.phone.Near:
            self.cover(None, black=not any(c["ringing"] for c in self.phone.Calls))
        else:
            self.cover(GUARD_AFTER, black=False)

    def cover(self, ms, black):
        if self.guard_timer:
            GLib.source_remove(self.guard_timer)
            self.guard_timer = 0
        ctx = self.guard.get_style_context()
        (ctx.add_class if black else ctx.remove_class)("kc-dark")
        self.guard.show()
        if ms is not None:
            def lift():
                self.guard_timer = 0
                if not self.phone.Near:
                    self.guard.hide()
                return False
            self.guard_timer = GLib.timeout_add(ms, lift)


class CallScreen(km.PhoneWindow):
    """The program's window: comes when there is something to show, goes with it, and may
    be left during a call (the notification and the shell lead back)."""
    LINGER = 90                 # s the program waits for the next call before it ends

    def __init__(self, app):
        super().__init__(application=app, title="Call")
        self.leaving = 0
        self.left, self.watch = False, None             # before `over`: it calls come() at once when it rings already
        self.front = Front()
        self.over = CallOverlay(self.come)
        self.over.quiet_back = True
        # what rings is answered, not swept away; a call that goes on may be left
        self.over.on_back = lambda: bool(ui.client.get().Alarm) or any(c["ringing"] for c in ui.client.get().Calls)
        self.push(self.over)
        ui.client.get().follow(self.heard, self)
        self.connect("destroy", lambda *_: self.watch_out(False))

    def heard(self, what):
        if what == "show" and self.over.is_shown:       # a present() alone stays behind the app in front
            self.show()
            self.present()
            self.front.ask()

    def watch_out(self, on):
        """Somebody goes Home or to another app while it rings, or comes back: whoever rings has to know, a card leads back."""
        if on and self.watch is None:
            self.watch = Watch("kite-mobile/watch", self.moved)
        elif not on and self.watch is not None:
            self.watch.close()
            self.watch = None

    def moved(self, state):
        if state.get("what") != "state" or not self.get_visible() or not self.front.arrived(state):
            return
        away = self.front.away(state)
        if away != self.left:
            self.left = away
            ui.client.get().do("Away", "(b)", away)

    def come(self, yes):
        if yes:
            if self.leaving:
                GLib.source_remove(self.leaving)
                self.leaving = 0
            self.left = False
            self.front.comes()
            self.watch_out(True)
            self.show()
            self.present()
        else:
            self.watch_out(False)
            if self.get_visible():
                self.front.goes()
            self.hide()
            if not self.leaving:
                self.leaving = GLib.timeout_add_seconds(self.LINGER, lambda: self.destroy() and False)


class Program(km.Application):
    def do_activate(self):
        if self.window is None:
            ui.kiteui.init()
            self.window = CallScreen(self)
            self.window.connect("destroy", lambda *_: setattr(self, "window", None))
            if not self.window.over.is_shown:
                self.window.come(False)


def main(argv):
    return Program("org.kiteos.CallScreen", CallScreen, name="kite-call-screen").run(argv[:1])
