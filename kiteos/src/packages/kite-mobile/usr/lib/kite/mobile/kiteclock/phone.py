"""Clock on a phone: alarms, world clock, timers, a stopwatch, bedtime.

    kite-clock [--tab alarm|world|timer|stopwatch] | --ring alarm|timer ID [--due S] | --restore"""
import datetime
import os
import sys
import time

from kiteapps import clockdata as cd


def main(argv):
    if argv[1:2] == ["--ring"]:
        from . import ring
        return ring.main(argv[2:])
    if argv[1:2] == ["--restore"]:
        from . import ring
        return ring.restore()
    if "--help" in argv or "-h" in argv:
        print(__doc__.split("\n\n")[1].strip())
        return 0
    return screens().run(argv)


def screens():
    """The app, made here so that a ring loads no GTK."""
    from kitecalls import ui
    from kitecalls.ui import FAR, GAP, GLib, Gdk, Gio, Gtk, HAIR, MARGIN, SMALL, add_class, claim, km
    from kiteapps import clockring
    from kiteapps.ticker import Ticker
    from kitemobile import curves, metrics
    from kitemobile.touch import when

    TZ = cd.local_zone()

    def days_text(days):
        """As cd.repeat_text, and "Sun to Thu" for days in a row, over the weekend too."""
        for first in range(7):
            run = [(first + n) % 7 for n in range(len(days))]
            if len(days) in (3, 4, 5, 6) and sorted(run) == sorted(days) and tuple(sorted(days)) != cd.WEEKDAYS:
                return "%s to %s" % (cd.DAY_NAMES[run[0]], cd.DAY_NAMES[run[-1]])
        return cd.repeat_text(days)

    class Store:
        """The file, saved with every change and read again when a ring has changed it;
        systemd's timers are brought up to date in one thread, in order."""

        def __init__(self):
            self.path, self.listeners, self.ok, self.full = cd.settings_path(), [], True, False
            self.not_started = lambda: None                 # says that a timer did not
            self.data = cd.load(self.path)
            self.worker = cd.SerialWorker(lambda fn, result: GLib.idle_add(lambda: (fn(result), False)[1]))
            self.monitor = Gio.File.new_for_path(self.path).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.monitor.connect("changed", lambda *_: self.timer or setattr(self, "timer", GLib.timeout_add(150, self.reread)))
            self.timer = 0
            self.twelve = clockring.twelve_hours()

        def reread(self):
            self.timer = 0
            fresh = cd.load(self.path)
            if fresh != self.data:
                self.data = fresh
                self.tell()
            return False

        def tell(self):
            for callback in list(self.listeners):
                callback()

        def save(self):
            try:
                cd.save(self.data, self.path)
                self.full = False
            except OSError:
                self.full = True
            self.tell()

        def alarms_changed(self):
            self.save()
            alarms = [dict(a) for a in self.data["alarms"]]

            def done(result):
                ok = bool(result and result[2])
                if ok != self.ok:
                    self.ok = ok
                    self.tell()
            self.worker.run(lambda: cd.sync_units(alarms), done)

        def start_timer(self, timer):
            deadline = cd.timer_start(timer, time.time())
            unit, name = timer["unit"], timer["name"]
            self.save()

            def done(ok):
                if not ok:
                    found = cd.find(self.data["timers"], timer["id"])
                    if found is not None and cd.schedule_failed(found, unit, time.time()):
                        self.save()
                        self.not_started()
            self.worker.run(lambda: cd.schedule(unit, deadline, "timer", timer["id"], "KiteOS Clock: timer %s" % name), done)

        def stop_timer(self, timer, reset=False):
            unit = cd.timer_reset(timer) if reset else cd.timer_pause(timer, time.time())
            self.save()
            self.worker.run(lambda: cd.cancel(unit))

        def clock(self, hour, minute):
            return cd.clock_text(hour, minute, self.twelve)

    # ---------------------------------------------------------- a wheel --
    class Wheel(Gtk.DrawingArea):
        """Numbers under a finger: the chosen one in the middle, those beside it fading.
        It follows the finger, glides on and stops on a number. Arrow keys and the
        screen reader have it as a number field."""
        HIGH = 56

        def __init__(self, name, count, value=0, form="%02d", changed=None, start=0, part=1.0):
            """FORM: a format, or a function of the number. PART: how large its words are."""
            super().__init__()
            self.name, self.count, self.changed, self.start, self.part = name, count, changed, start, part
            self.form = form if callable(form) else lambda value: form % value
            self.at = float(value - start)                  # may lie between two while it moves
            self.set_size_request(88, 3 * self.HIGH)
            self.set_can_focus(True)
            self.stop = self.origin = None
            self.speed = curves.Speed()
            self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.BUTTON_MOTION_MASK |
                            Gdk.EventMask.TOUCH_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
            drag = self.drag = Gtk.GestureDrag.new(self)
            drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            drag.connect("drag-begin", self.begin)
            drag.connect("drag-update", self.move)
            drag.connect("drag-end", self.end)
            self.kite_takes_drag = Gtk.Orientation.VERTICAL
            self.connect("draw", self.paint)
            self.connect("key-press-event", self.key)
            self.connect("scroll-event", self.scroll)
            from kitemobile.widgets import _role
            self.get_accessible().set_role(_role("SPIN_BUTTON"))    # the arrow keys change it
            self.said()

        def value(self):
            return int(round(self.at)) % self.count + self.start

        def said(self):
            km.set_name(self, "%s, %s" % (self.name, self.form(self.value())))

        def begin(self, gesture, _x, _y):
            claim(gesture)
            self.grab_focus()
            if self.stop:
                self.stop()
            self.origin, self.speed = self.at, curves.Speed()
            self.speed.add(when(gesture), 0.0)

        def move(self, gesture, _dx, dy):
            self.speed.add(when(gesture), dy)
            self.go(self.origin - dy / self.HIGH)

        def go(self, at):
            before = self.value()
            self.at = at
            if self.value() != before:
                km.haptic("tick")
                self.said()
            self.queue_draw()

        def end(self, gesture, _dx, dy):
            if abs(dy) < metrics.SLOP:                      # a tap above or below: one step there
                y = gesture.get_start_point()[2] + dy
                target = round(self.at) + (-1 if y < self.HIGH else 1 if y > 2 * self.HIGH else 0)
            else:
                speed = self.speed.value(when(gesture))
                target = round(self.at - speed * 0.25 / self.HIGH)
            self.settle(target)

        def settle(self, target):
            start = self.at

            def done():
                self.at = float(target % self.count)
                self.queue_draw()
                if self.changed:
                    self.changed()
            self.stop = metrics.animate(self, min(500, 150 + 40 * abs(target - start)), lambda t: self.go(start + (target - start) * t), done)

        def key(self, _w, event):
            step = {Gdk.KEY_Up: -1, Gdk.KEY_Down: 1, Gdk.KEY_Page_Up: -10, Gdk.KEY_Page_Down: 10}.get(event.keyval)
            if step is None:
                return False
            self.settle(round(self.at) + step)
            return True

        def scroll(self, _w, event):
            ok, _dx, dy = event.get_scroll_deltas()
            if ok and dy:
                self.settle(round(self.at) + (1 if dy > 0 else -1))
            return True

        def paint(self, _w, cr):
            from gi.repository import PangoCairo
            context = self.get_style_context()
            ink = context.get_color(context.get_state())
            width, middle = self.get_allocated_width(), self.get_allocated_height() / 2
            font = context.get_font(context.get_state()).copy()
            for step in range(-2, 3):
                index = int(round(self.at)) + step
                away = index - self.at
                part = max(0.0, 1.0 - abs(away) * 0.62)
                if part <= 0:
                    continue
                layout = self.create_pango_layout(self.form(index % self.count + self.start))
                font.set_absolute_size((28 + 28 * max(0.0, 1 - abs(away))) * self.part * ui.Pango.SCALE)
                font.set_weight(ui.Pango.Weight.NORMAL)
                layout.set_font_description(font)
                w, h = layout.get_pixel_size()
                cr.set_source_rgba(ink.red, ink.green, ink.blue, ink.alpha * part)
                cr.move_to((width - w) / 2, middle + away * self.HIGH - h / 2)
                PangoCairo.show_layout(cr, layout)
            if self.has_focus() and self.get_toplevel().get_focus_visible():
                cr.set_source_rgba(ink.red, ink.green, ink.blue, 0.6)
                cr.set_line_width(2)
                cr.rectangle(4, middle - self.HIGH / 2, width - 8, self.HIGH)
                cr.stroke()
            return False

    def wheels(*parts):
        """Wheels side by side with ":" or their unit between, the group in the middle, the
        chosen line on one soft band."""
        over = Gtk.Overlay()
        band = add_class(Gtk.Box(), "kc-band")
        band.set_size_request(-1, Wheel.HIGH)
        band.set_valign(Gtk.Align.CENTER)
        over.add(band)
        line = Gtk.Box()
        line.set_halign(Gtk.Align.CENTER)
        for part in parts:
            line.pack_start(part if isinstance(part, Gtk.Widget) else km.Label(part, use="head"), False, False, 0)
        over.add_overlay(line)
        over.set_size_request(-1, 3 * Wheel.HIGH)
        return over

    # ----------------------------------------------------------- alarms --
    class AlarmsPage(km.Page):
        def __init__(self, window):
            super().__init__("Clock", actions=[km.IconButton("view-more-symbolic", "More", self.more)])
            self.of, self.store = window, window.store
            self.ticker = Ticker(self, self.tick, period=60.0)
            self.connect("map", lambda *_: self.ticker.set_running(True))
            self.connect("unmap", lambda *_: self.ticker.set_running(False))
            window.watch(self, self.build)
            self.build()

        def next(self):
            now = datetime.datetime.now(TZ)
            found = []
            for alarm in self.store.data["alarms"]:
                if alarm["on"] and alarm.get("kind") != "bedtime":
                    when = cd.next_ring(alarm, now, TZ)
                    found += [when] if when else []
            found += [datetime.datetime.fromtimestamp(s["until"], TZ) for s in self.store.data["snoozed"].values() if s["until"] > time.time()]
            return min(found, default=None), now

        def tick(self):
            when, now = self.next()
            if when is None:
                self.coming.set_text("No alarm is on")
                return
            day = "" if when.date() == now.date() else "tomorrow " if when.date() == now.date() + datetime.timedelta(days=1) else \
                when.strftime("%a ")
            self.coming.set_text("Next alarm %s%s, %s" % (day, self.store.clock(when.hour, when.minute),
                                                          cd.until_text((when - now).total_seconds())))

        def build(self):
            self.clear()
            self.set_state("ready")
            self.coming = km.Section("")
            alarms = sorted(self.store.data["alarms"], key=lambda a: (a.get("kind") == "bedtime", a["hour"], a["minute"]))
            if not self.store.ok or self.store.full:
                self.add(add_class(km.Card(km.Row(
                    "Alarms cannot ring" if not self.store.ok else "The phone's storage is full",
                    "The phone's storage is full. Free some space, then set them again." if not self.store.ok and self.store.full else
                    "KiteOS could not set the clock. Restart the phone, then look here again." if not self.store.ok else
                    "What you change here is kept only until the phone restarts. Free some space.",
                    icon="dialog-warning-symbolic", lines=4)), "kc-warning"))
            if not alarms:
                self.coming = km.Label()
                self.set_state("empty", "No alarms yet", "They ring even when the phone sleeps.", icon="kite-clock-alarm-symbolic",
                               button=("Add an alarm", self.of.add_alarm))
                return
            self.add(self.coming)
            for alarm in alarms:
                self.add(self.row(alarm))
            self.add(km.Label("Alarms ring even when the phone is asleep, on silent or Clock is closed. A phone that is switched off "
                              "cannot ring.", use="second", lines=4))
            self.tick()

        def row(self, alarm):
            snoozed = self.store.data["snoozed"].get(alarm["id"])
            night = alarm.get("kind") == "bedtime"
            second = days_text(alarm["days"]) + (" · Bedtime" if night else " · " + alarm["name"] if alarm["name"] not in ("", "Alarm") else "")
            if snoozed and snoozed["until"] > time.time():
                until = datetime.datetime.fromtimestamp(snoozed["until"], TZ)
                second = "Snoozed until %s" % self.store.clock(until.hour, until.minute)
            clock = self.store.clock(alarm["hour"], alarm["minute"])
            switch = km.Switch(alarm["on"], ("Bedtime %s" if night else "Alarm %s") % clock)

            def turned(*_):
                now = cd.find(self.store.data["alarms"], alarm["id"])
                if now is not None and now["on"] != switch.get_active():
                    now["on"] = switch.get_active()
                    if not now["on"]:
                        self.forget_snooze(alarm["id"])
                    km.haptic("switch")
                    self.store.alarms_changed()
                    if now["on"] and not night:
                        self.of.when(now)
            switch.connect("notify::active", turned)
            row = km.Row(clock, second, control=switch, on_activate=lambda: self.of.edit(alarm["id"]))
            card = km.Card(row)
            if snoozed and snoozed["until"] > time.time():      # the switch is for the next days; one that rings once is off already
                card.add_row(km.Row("Do not ring again", icon="alarm-snooze-symbolic", chevron=False,
                                    on_activate=lambda: (self.forget_snooze(alarm["id"]), self.store.save())))
            add_class(card, "kc-alarm", None if alarm["on"] else "kc-off")
            return card

        def forget_snooze(self, ident):
            snoozed = self.store.data["snoozed"].pop(ident, None)
            if snoozed:
                self.store.worker.run(lambda: cd.cancel(snoozed.get("unit")))

        def more(self):
            night = next((a for a in self.store.data["alarms"] if a.get("kind") == "bedtime"), None)
            km.ActionSheet(self.of, "Clock", [
                ("weather-clear-night-symbolic", "Bedtime", lambda: self.of.push(EditPage(self.of, night, bedtime=True))),
                ("audio-volume-high-symbolic", "Loudness of alarms", lambda: self.loudness())]).open()

        def loudness(self):
            from kitecalls import conf, sound
            sheet = km.Sheet(self.of, "Loudness of alarms")
            slider = km.SliderRow("Loudness", conf.levels()["alarm"], 20, 100, 5, icon="audio-volume-high-symbolic")
            state = {"timer": 0, "player": None}

            def hear():
                state["timer"] = 0
                conf.set_level("alarm", int(slider.slider.get_value()))
                if state["player"]:
                    state["player"].stop()
                state["player"] = sound.Player(cd.sound_file(cd.DEFAULT_SOUND), "alarm", slider.slider.get_value() / 100.0, loop=False)
                return False

            def moved(*_):
                if state["timer"]:
                    GLib.source_remove(state["timer"])
                state["timer"] = GLib.timeout_add(300, hear)
            slider.slider.connect("value-changed", moved)
            sheet.add(km.Card(slider), km.Label("It is never silent: this is the loudness while an alarm rings, whatever music is at.", use="second",
                                                lines=3))
            sheet.on_closed = lambda _r: state["player"] and state["player"].stop()
            sheet.open()

    class EditPage(km.Page):
        """An alarm, new or changed; with BEDTIME the time to go to sleep."""

        def __init__(self, window, alarm=None, bedtime=False):
            self.of, self.store, self.night = window, window.store, bedtime
            self.new = alarm is None
            if alarm is None:
                now = datetime.datetime.now(TZ)
                alarm = cd.new_alarm(22 if bedtime else (now.hour + 1) % 24 if 5 <= now.hour < 20 else 7, 0, "Bedtime" if bedtime else "Alarm",
                                     days=[6, 0, 1, 2, 3] if bedtime else (), snooze=0 if bedtime else cd.DEFAULT_SNOOZE)
                alarm.update(silent=True, vibrate=True)
                if bedtime:
                    alarm.update(kind="bedtime", quiet=True)
            self.alarm = dict(alarm)
            super().__init__("Bedtime" if bedtime else "New alarm" if self.new else "Alarm", foot=km.BigButton("Save", self.save),
                             actions=[] if self.new else [km.IconButton("edit-delete-symbolic", "Delete", self.delete)])
            self.half = None
            if self.store.twelve:
                self.hour = Wheel("Hour", 12, alarm["hour"] % 12, lambda value: str(value or 12), self.look)
                self.half = Wheel("Before or after noon", 2, alarm["hour"] // 12, ("AM", "PM").__getitem__, self.look, part=0.6)
            else:
                self.hour = Wheel("Hour", 24, alarm["hour"], changed=self.look)
            self.minute = Wheel("Minute", 60, alarm["minute"], changed=self.look)
            self.said = km.Label("", use="second", xalign=0.5)
            self.add(wheels(self.hour, ":", self.minute, *([self.half] if self.half else [])), self.said)
            self.playing = []
            self.on_left = self.hush
            self.rest = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
            self.add(self.rest)
            self.build()
            self.look()

        def hush(self):
            while self.playing:
                self.playing.pop().stop()

        def at(self):
            """The hour, 0 to 23."""
            return self.hour.value() + (12 * self.half.value() if self.half else 0)

        def look(self):
            """How long until it rings, as the wheels stand."""
            now = datetime.datetime.now(TZ)
            when = cd.next_ring(dict(self.alarm, hour=self.at(), minute=self.minute.value()), now, TZ)
            words = cd.until_text((when - now).total_seconds())
            self.said.set_text(("Reminds you " if self.night else "Rings ") + words)

        def build(self):
            for child in self.rest.get_children():
                child.destroy()
            a = self.alarm
            repeat = km.Row("Repeat", value=days_text(a["days"]), icon="media-playlist-repeat-symbolic", on_activate=self.repeat)
            if self.night:
                self.rest.pack_start(km.Card(repeat, km.SwitchRow("Do not disturb until the alarm", "Calls and texts stay quiet; favourites get through",
                                                                  a.get("quiet", True), lambda on: a.update(quiet=on),
                                                                  icon="night-light-symbolic")), False, False, 0)
            else:
                name = km.Field("Name", "" if a["name"] == "Alarm" else a["name"], placeholder="Alarm",
                                on_change=lambda t: a.update(name=t.strip() or "Alarm"))
                self.rest.pack_start(km.Card(
                    repeat,
                    km.Row("Sound", value=dict(cd.SOUNDS)[a["sound"]], icon="audio-volume-high-symbolic", on_activate=self.sound),
                    km.Row("Snooze", value=dict(cd.SNOOZES)[a["snooze"]], icon="alarm-snooze-symbolic", on_activate=self.snooze)), False, False, 0)
                self.rest.pack_start(km.Card(
                    km.SwitchRow("Vibrate", active=a.get("vibrate", True), on_change=lambda on: a.update(vibrate=on)),
                    km.SwitchRow("Ring on silent, too", "Off: it only vibrates then", a.get("silent", True), lambda on: a.update(silent=on))),
                    False, False, 0)
                self.rest.pack_start(name, False, False, HAIR)
            self.rest.show_all()

        def repeat(self):
            sheet = km.Sheet(self.of, "Repeat")
            card = km.Card()
            boxes = []
            for day in range(7):
                row = km.SwitchRow(cd.DAY_LONG[day], active=day in self.alarm["days"])
                boxes.append(row.switch)
                card.add_row(row)
            sheet.add(card)

            def closed(_reason):
                self.alarm["days"] = [d for d, s in enumerate(boxes) if s.get_active()]
                self.build()
                self.look()
            sheet.on_closed = closed
            sheet.set_foot(km.BigButton("Done", sheet.close))
            sheet.open()

        def sound(self):
            from kitecalls import sound

            def chosen(name):
                self.alarm["sound"] = name
                self.build()
                self.hush()
                self.playing.append(sound.Player(cd.sound_file(name), "alarm", 0.6, loop=False))
            km.choose(self.of, "Sound", list(cd.SOUNDS), self.alarm["sound"], chosen)

        def snooze(self):
            km.choose(self.of, "Snooze", list(cd.SNOOZES), self.alarm["snooze"], lambda v: (self.alarm.update(snooze=v), self.build()))

        def save(self):
            self.alarm.update(hour=self.at(), minute=self.minute.value(), on=True)
            alarms = self.store.data["alarms"]
            old = cd.find(alarms, self.alarm["id"])
            if old is None:
                alarms.append(self.alarm)
            else:
                old.clear()
                old.update(self.alarm)
                snoozed = self.store.data["snoozed"].pop(self.alarm["id"], None)
                if snoozed:
                    self.store.worker.run(lambda: cd.cancel(snoozed.get("unit")))
            self.store.alarms_changed()
            self.of.pop()
            if not self.night:
                self.of.when(self.alarm)

        def delete(self):
            alarms = self.store.data["alarms"]
            old = cd.find(alarms, self.alarm["id"])
            if old is None:
                return
            at = alarms.index(old)
            alarms.remove(old)
            self.store.data["snoozed"].pop(old["id"], None)
            self.store.alarms_changed()
            self.of.pop()
            self.of.snack("Alarm deleted", undo=lambda: (self.store.data["alarms"].insert(at, old), self.store.alarms_changed()))

    # ------------------------------------------------------ world clock --
    class WorldPage(km.Page):
        def __init__(self, window):
            super().__init__("World clock")
            self.of, self.store = window, window.store
            self.ticker = Ticker(self, self.tick, period=60.0)
            self.connect("map", lambda *_: self.ticker.set_running(True))
            self.connect("unmap", lambda *_: self.ticker.set_running(False))
            window.watch(self, self.build)
            self.build()

        def build(self):
            self.clear()
            self.set_state("ready")
            self.here = km.Number("")
            self.place = km.Label("", use="second", xalign=0.5)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            box.pack_start(self.here, False, False, 0)
            box.pack_start(self.place, False, False, 0)
            box.set_margin_top(MARGIN)
            box.set_margin_bottom(GAP)
            self.add(box)
            self.clocks = []
            cities = self.store.data["cities"]
            if cities:
                card = km.Card()
                for city in cities:
                    row = km.Row(city["name"], " ", value="00:00", chevron=False, on_activate=lambda c=city: self.menu(c))
                    add_class(row, "kc-city")
                    self.clocks.append((city, row))
                    card.add_row(row)
                self.add(card)
            else:
                self.add(km.Label("Add a city to see its time and how far it is from yours.", use="body", lines=3, xalign=0.5))
            self.tick()

        def tick(self):
            now = time.time()
            local = datetime.datetime.fromtimestamp(now, TZ)
            self.here.set_text(self.store.clock(local.hour, local.minute))
            zone = getattr(TZ, "key", "") or ""
            self.place.set_text(", ".join(w for w in (cd.city_of_zone(zone), "%s %d %s" % (cd.DAY_LONG[local.weekday()], local.day,
                                                                                          local.strftime("%B"))) if w))
            for city, row in self.clocks:
                row.set_value(self.store.clock(*cd.zone_clock(city["zone"], now)))
                row.set_subtitle(cd.offset_text(city["zone"], now, TZ))

        def menu(self, city):
            cities = self.store.data["cities"]

            def gone():
                at = cities.index(city)
                cities.remove(city)
                self.store.save()
                self.of.snack("%s deleted" % city["name"], undo=lambda: (self.store.data["cities"].insert(at, city), self.store.save()))

            def first():
                cities.remove(city)
                cities.insert(0, city)
                self.store.save()
            km.ActionSheet(self.of, city["name"], [("go-top-symbolic", "To the top", first), None,
                                                   ("edit-delete-symbolic", "Delete", gone, "danger")]).open()

    # ----------------------------------------------------------- timers --
    class TimersPage(km.Page):
        def __init__(self, window):
            super().__init__("Timer")
            self.of, self.store = window, window.store
            self.ticker = Ticker(self, self.tick, period=1.0)
            self.connect("map", lambda *_: self.look())
            self.connect("unmap", lambda *_: self.ticker.set_running(False))
            window.watch(self, self.build)
            self.build()

        def look(self):
            self.ticker.set_running(self.get_mapped() and any(t.get("deadline") for t in self.store.data["timers"]))

        def build(self):
            self.clear()
            self.set_state("ready")
            timers, now = self.store.data["timers"], time.time()
            self.faces = []
            if not timers:
                self.set_state("empty", "No timers", "Tea, laundry, a nap: set as many as you like.", icon="kite-clock-timer-symbolic",
                               button=("New timer", self.of.add_timer))
                return
            for timer in sorted(timers, key=lambda t: (cd.timer_state(t, now) == "idle", t.get("deadline") or 0)):
                self.add(self.card(timer, now))
            self.look()

        def card(self, timer, now):
            state = cd.timer_state(timer, now)
            left = km.Label("", "kc-left", use="title")
            running = state == "running"
            go = km.IconButton("media-playback-pause-symbolic" if running else "media-playback-start-symbolic",
                               ("Pause %s" if running else "Start %s") % timer["name"],
                               lambda: self.store.stop_timer(timer) if running else self.store.start_timer(timer))
            add_class(go, "kc-go", "kc-running" if running else None)
            name = km.Label(timer["name"], use="second")
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            words.pack_start(left, False, False, 0)
            words.pack_start(name, False, False, 0)
            line = Gtk.Box(spacing=SMALL)
            line.pack_start(words, True, True, 0)
            line.pack_end(go, False, False, 0)
            if state == "idle":
                line.pack_end(km.IconButton("view-more-symbolic", "More for %s" % timer["name"], lambda: self.menu(timer)), False, False, 0)
            else:
                line.pack_end(km.IconButton("view-refresh-symbolic", "Back to the start", lambda: self.store.stop_timer(timer, reset=True)),
                              False, False, 0)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
            box.pack_start(line, False, False, 0)
            bar = None
            if state != "idle":
                bar = km.Meter(0, "Time left")
                box.pack_start(bar, False, False, 0)
            self.faces.append((timer, left, bar))
            self.show_left(timer, left, bar, now)
            return km.Panel(box)

        @staticmethod
        def show_left(timer, left, bar, now):
            seconds = cd.timer_left(timer, now)
            left.set_text(cd.hms(seconds, always_hours=False))
            if bar is not None:
                bar.set_fraction(max(0.0, min(1.0, seconds / timer["total"])))

        def tick(self):
            now = time.time()
            for timer, left, bar in self.faces:
                if timer.get("deadline"):
                    self.show_left(timer, left, bar, now)

        def menu(self, timer):
            timers = self.store.data["timers"]

            def gone():
                at = timers.index(timer)
                unit = cd.timer_reset(timer)
                timers.remove(timer)
                self.store.save()
                self.store.worker.run(lambda: cd.cancel(unit))
                self.of.snack("Timer deleted", undo=lambda: (self.store.data["timers"].insert(at, timer), self.store.save()))
            km.ActionSheet(self.of, timer["name"], [("document-edit-symbolic", "Change", lambda: self.of.push(NewTimer(self.of, timer))), None,
                                                    ("edit-delete-symbolic", "Delete", gone, "danger")]).open()

    class NewTimer(km.Page):
        def __init__(self, window, timer=None):
            self.of, self.store, self.timer = window, window.store, timer
            super().__init__("Timer" if timer else "New timer", foot=km.BigButton("Start", self.start))
            total = timer["total"] if timer else 300
            self.parts = [Wheel("Hours", 24, total // 3600, "%02d", self.look), Wheel("Minutes", 60, total // 60 % 60, "%02d", self.look),
                          Wheel("Seconds", 60, total % 60, "%02d", self.look)]
            self.add(wheels(self.parts[0], ":", self.parts[1], ":", self.parts[2]),
                     km.Label("Hours, minutes, seconds", use="second", xalign=0.5))
            own = timer and timer["name"] != cd.timer_title(timer["total"])
            self.name = km.Field("Name", timer["name"] if own else "", placeholder="Tea")
            self.add(self.name)

        def seconds(self):
            return sum(w.value() * n for w, n in zip(self.parts, (3600, 60, 1)))

        def look(self):
            self.foot.set_sensitive(self.seconds() > 0)

        def start(self):
            seconds = self.seconds()
            if not seconds:
                return
            timers = self.store.data["timers"]
            name = self.name.get_text().strip()
            if self.timer is not None:
                self.timer.update(total=seconds, left=float(seconds), name=name or cd.timer_title(seconds))
                timer = self.timer
            else:
                timer = cd.new_timer(seconds, name)
                timers.insert(0, timer)
            self.store.start_timer(timer)
            self.of.pop()

    # -------------------------------------------------------- stopwatch --
    class StopwatchPage(km.Page):
        def __init__(self, window):
            super().__init__("Stopwatch")
            self.of, self.store = window, window.store
            self.time = km.Number("")
            self.laps = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.second = km.BigButton("Lap", self.lap, kind="plain")
            self.main = km.BigButton("Start", self.toggle)
            line = Gtk.Box(spacing=GAP, homogeneous=True)
            line.pack_start(self.second, True, True, 0)
            line.pack_start(self.main, True, True, 0)
            self.time.set_margin_top(FAR)
            self.time.set_margin_bottom(FAR)
            self.add(self.time, line, self.laps)
            self.ticker = Ticker(self, self.tick, period=0.1, align=False)
            self.connect("map", lambda *_: self.look())
            self.connect("unmap", lambda *_: self.ticker.set_running(False))
            window.watch(self, self.look)
            self.look()

        def look(self):
            sw = self.store.data["stopwatch"]
            running = bool(sw.get("started"))
            some = running or sw["elapsed"] > 0
            self.main.set_text("Stop" if running else "Resume" if some else "Start")
            self.second.set_text("Lap" if running or not some else "Reset")
            self.second.set_sensitive(some)
            for child in self.laps.get_children():
                child.destroy()
            laps = cd.sw_laps(sw)
            if laps:
                card = km.Card()
                for number, lap, total, mark in laps[:99]:
                    card.add_row(km.Row("Lap %d" % number, {"best": "The fastest", "worst": "The slowest"}.get(mark), value="%s  %s" % (
                        self.text(lap), self.text(total))))
                self.laps.pack_start(card, False, False, 0)
                self.laps.show_all()
            self.ticker.set_running(running and self.get_mapped())
            self.tick()

        @staticmethod
        def text(seconds):
            tenths = int(seconds * 10)
            hours, rest = divmod(tenths, 36000)
            words = "%02d:%02d.%d" % (rest // 600, rest % 600 // 10, rest % 10)
            return "%d:%s" % (hours, words) if hours else words

        def tick(self):
            self.time.set_text(self.text(cd.sw_elapsed(self.store.data["stopwatch"], time.time())))

        def toggle(self):
            sw = self.store.data["stopwatch"]
            (cd.sw_pause if sw.get("started") else cd.sw_start)(sw, time.time())
            self.store.save()

        def lap(self):
            sw = self.store.data["stopwatch"]
            if sw.get("started"):
                cd.sw_lap(sw, time.time())
            else:
                before = dict(sw, laps=list(sw["laps"]))
                cd.sw_reset(sw)
                self.of.snack("Back to zero", undo=lambda: (self.store.data["stopwatch"].update(before), self.store.save()))
            self.store.save()

    # ------------------------------------------------------- the window --
    class ClockApp(km.PhoneWindow):
        def __init__(self, app):
            super().__init__(application=app, title="Clock")
            self.store = Store()
            self.store.not_started = lambda: self.snack("The timer did not start. Try again.")
            self.connect("notify::is-active", self.again)
            if cd.readable():                               # or the alarms systemd knows would go
                self.store.worker.run(lambda: cd.sync_units([dict(a) for a in self.store.data["alarms"]]), lambda r: None)
            self.set_tabs([("alarm", "Alarms"), ("world", "World clock"), ("timer", "Timer"), ("stopwatch", "Stopwatch")],
                          {"alarm": lambda: AlarmsPage(self), "world": lambda: WorldPage(self), "timer": lambda: TimersPage(self),
                           "stopwatch": lambda: StopwatchPage(self)}, on_change=self.tab)
            self.tab("alarm")

        def again(self, *_):
            """Another time zone, or 12 hours instead of 24, since somebody last looked."""
            nonlocal TZ
            found = cd.local_zone(), clockring.twelve_hours()
            if self.is_active() and found != (TZ, self.store.twelve):
                TZ, self.store.twelve = found
                self.store.alarms_changed()                 # the hours that summer time leaves out are other ones

        def watch(self, page, callback):
            self.store.listeners.append(callback)
            page.connect("destroy", lambda *_: callback in self.store.listeners and self.store.listeners.remove(callback))

        def tab(self, name):
            add = {"alarm": ("Add an alarm", self.add_alarm), "world": ("Add a city", self.add_city), "timer": ("New timer", self.add_timer)}.get(name)
            self.set_fab("list-add-symbolic" if add else None, *(add or ("", None)))

        def arrive(self, arguments):
            tab = ui.option(arguments, "--tab")
            if tab in ("alarm", "world", "timer", "stopwatch"):
                self.show_tab(tab)

        def add_alarm(self):
            self.push(EditPage(self))

        def edit(self, ident):
            alarm = cd.find(self.store.data["alarms"], ident)
            if alarm is not None:
                self.push(EditPage(self, alarm, alarm.get("kind") == "bedtime"))

        def add_timer(self):
            self.push(NewTimer(self))

        def when(self, alarm):
            now = datetime.datetime.now(TZ)
            when = cd.next_ring(alarm, now, TZ)
            self.snack("Rings %s" % cd.until_text((when - now).total_seconds()))

        def add_city(self):
            cities = cd.city_list()

            def show(page, words):
                page.clear()
                page.set_state("ready")
                if not words:
                    page.set_state("empty", "Which city?", "Type its name, or a country's.", icon="globe-symbolic")
                    return
                found = cd.search_cities(cities, words)
                if not found:
                    page.set_state("empty", "No such city here", "Try a larger one in the same country.", icon="globe-symbolic")
                    return
                now = time.time()

                def chosen(city):
                    self.store.data["cities"].append({"zone": city["zone"], "name": city["name"]})
                    self.store.save()
                    self.pop()
                page.add(km.Card(*[km.Row(c["name"], c["country"], value=self.store.clock(*cd.zone_clock(c["zone"], now)), chevron=False,
                                          on_activate=lambda c=c: chosen(c)) for c in found]))
            ui.search_page(self, "Add a city", "City or country", show)

    return ui.App("org.kiteos.Clock", ClockApp, "kite-clock")
