"""The phone says when its battery is low, in place of the laptop's two
warnings (kiteshell/battery.py, whose UPower signals and whose way to a
notification these are; there is one set of them, this one).

    20 %    "20 % left", with a button "Battery saver"
    10 %    Battery saver is switched on, with a card that says so and "Undo";
            nothing when it is on already
     5 %    "5 % left. Plug in the charger soon", which stays

Each once on the way down: what was undone stays undone until the next
charge. Plugged in, the card goes, out of the list as well, and Battery saver
ends by itself (kite-power).

Costs nothing: UPower's signals arrive for the status bar anyway, no timer."""
from kiteshell import battery

from . import log

ASK, SAVE, LAST = 20, 10, 5
SAVER = 0                       # kiteshell.quick.SAVER


class Steps:
    """What a reading of the battery asks for: "ask", "save", "last", "gone"
    (it is being charged) or None, nothing new."""
    ORDER = ("", "ask", "save", "last")

    def __init__(self):
        self.stage = 0

    def update(self, percent, discharging, level=0):
        if not discharging:
            was, self.stage = self.stage, 0
            return "gone" if was else None
        if percent is None:
            return None
        want = 3 if percent <= LAST or (level or 0) >= battery.LEVEL_CRITICAL else 2 if percent <= SAVE else 1 if percent <= ASK else 0
        if want <= self.stage:
            return None
        self.stage = want
        return self.ORDER[want]


def message(step, percent, saving, switched):
    """(title, words, [key, label] of the button) for a card, or None where
    there is nothing to say. SAVING: Battery saver was on before; SWITCHED:
    it was switched on just now."""
    title = "%d %% left" % int(round(percent))
    if step == "ask":
        return (title, "Battery saver is on.", []) if saving else (title, "Battery saver makes it last longer.", ["saver", "Battery saver"])
    if step == "save":
        return (title, "Battery saver is on now.", ["undo", "Undo"]) if switched else None
    return title, "Plug in the charger soon." + (" Battery saver is on now." if switched else ""), ["undo", "Undo"] if switched else []


class Battery(battery.Battery):
    def __init__(self, shell):
        super().__init__(shell)
        self.warner = Steps()
        self.before = None              # the power mode that Undo goes back to

    def check(self):
        percent, discharging, level, _seconds = self.reading()
        step = self.warner.update(percent, discharging, level)
        if step == "gone":
            self.withdraw()
        elif step:
            self.say(step, percent)

    def say(self, step, percent):
        mode = self.app.device.power_stop()                 # None: no kite-power here
        saving, switched = mode == SAVER, False
        if step != "ask" and mode not in (None, SAVER) and self.before is None:
            self.before, switched = mode, True
            self.app.device.set_power(SAVER)
        found = message(step, percent, saving or mode is None, switched)
        if mode is None and found:
            found = found[0], "Plug in the charger soon.", []
        log("battery: %s at %d %%%s" % (step, int(round(percent)), ", Battery saver switched on" if switched else ""))
        if found:
            self.notify(step, *found)

    def notify(self, step, title, words, actions):
        actions = ["default", ""] + actions             # a tap: Settings > Battery
        from gi.repository import Gio, GLib
        from kiteshell import feedback
        bus = self.session()
        if bus is None:
            return
        hints = {"urgency": GLib.Variant("y", 2 if step == "last" else 1), "category": GLib.Variant("s", "device"),
                 "desktop-entry": GLib.Variant("s", "kite-settings")}
        icon = "battery-level-0-symbolic" if step == "last" else "battery-level-10-symbolic" if step == "save" else \
            "battery-level-20-symbolic"
        bus.call(battery.NOTIFY, battery.NOTIFY_PATH, battery.NOTIFY, "Notify",
                 GLib.Variant("(susssasa{sv}i)", (battery.APP_NAME, self.note_id, icon, title, GLib.markup_escape_text(words), actions, hints, 0)),
                 GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None, self.on_notified)
        feedback.trigger(battery.FEEDBACK_EVENTS["critical" if step == "last" else "low"])

    def on_action(self, _bus, _sender, _path, _iface, _signal, params):
        note, action = params.unpack()
        if note != self.note_id:
            return
        if action == "default":
            self.app.settings("battery")
        elif action == "saver":
            self.battery_saver()
        elif action == "undo" and self.before is not None:
            self.app.device.set_power(self.before)
            self.take_back()

    def battery_saver(self):
        self.app.device.set_power(SAVER)
        self.take_back()

    def withdraw(self):
        """It is being charged."""
        self.before = None
        self.take_back()

    def take_back(self):
        """The card, and its line in the list: what it said is over."""
        if self.note_id:
            note, self.note_id = self.note_id, 0
            self.app.notes.dismiss([note])
            heads = getattr(self.app, "heads", None)
            if heads is not None and heads.get_visible() and heads.record["id"] == note:
                heads.put_away()


def use():
    """kiteshell.battery starts this one from here on."""
    battery.Battery = Battery
