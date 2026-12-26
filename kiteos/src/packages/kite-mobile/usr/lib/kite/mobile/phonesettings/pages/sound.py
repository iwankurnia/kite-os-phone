"""Settings > Sound and vibration on a phone: how it rings, how loud what plays
is, where it plays, the microphone. The sound server's side is the laptop's page;
how the phone rings is asked of the calls service.

On the laptop the microphone's meter runs as long as the page is open. Here it
runs when asked for: recording keeps the sound chip awake and shows the sign for
the microphone."""
import kitemobile as km
from gi.repository import GLib

from kitecalls import tones

from .. import bus, desktop, host

desk = desktop.module("pages.sound")
widgets = desktop.module("widgets")

# The calls service (docs/MOBILE-CALLS.md): its settings as one property, Set(name, value), Try(sound).
CALLS = (("org.kiteos.Calls1", "/org/kiteos/Calls1"),)
RING_MODES = (("ring", "Ring"), ("vibrate", "Vibrate"), ("silent", "Silent"))


class Ringing:
    """How the phone rings: rows that appear once the calls service has answered."""

    def __init__(self, page):
        self.page, self.service, self.quiet, self.values = page, None, False, {}
        self.mode = km.Segmented(RING_MODES, lambda mode: self.set("ring_mode", mode), "ring", name="Ringing")
        self.tone = km.Row("Ringtone", value="", on_activate=self.pick_tone, icon="audio-x-generic-symbolic")
        self.volume = km.SliderRow("Ring volume", 60, 0, 100, 5, lambda v: self.set("ring_volume", int(v)),
                                   icon="notifications-symbolic")
        self.switches = {
            "vibrate": km.SwitchRow("Vibrate while ringing", on_change=lambda on: self.set("vibrate", on)),
            "rising": km.SwitchRow("Start softly", "Gets louder over twelve seconds",
                                   on_change=lambda on: self.set("rising", on)),
            "flip_silences": km.SwitchRow("Turn over to silence", "Lay the phone on its face",
                                          on_change=lambda on: self.set("flip_silences", on)),
            "text_sound": km.SwitchRow("Sound for texts", on_change=lambda on: self.set("text_sound", on))}
        self.text_tone = km.Row("Text sound", value="", on_activate=self.pick_text_tone, icon="audio-x-generic-symbolic")
        for key, row in (("ring", self.mode), ("ringtone", self.tone), ("ring-volume", self.volume),
                         ("vibrate", self.switches["vibrate"]), ("text-tone", self.text_tone)):
            page.anchor(key, row)
        self.widget = host.section("Calls and texts", self.mode, km.Card(self.tone, self.volume, *self.switches.values(), self.text_tone))
        host.show(self.widget, False)

    def ask(self):
        for name, path in CALLS:
            service = bus.Service(name, path, system=False)
            service.get(name, "Settings", lambda found, s=service: self.fill(s, found))

    def fill(self, service, found):
        if not isinstance(found, dict) or "ring_mode" not in found:
            return
        self.service, self.values, self.quiet = service, found, True
        self.mode.set_active_id(found["ring_mode"])
        self.tone.set_value(tones.title(found.get("ringtone"), tones.RINGTONES))
        self.text_tone.set_value(tones.title(found.get("text_tone"), tones.TEXTS))
        self.volume.slider.set_value(found.get("ring_volume", 60))
        for key, row in self.switches.items():
            row.switch.set_active(bool(found.get(key)))
        self.quiet = False
        host.show(self.widget)

    def set(self, name, value):
        if not self.quiet and self.service is not None:
            self.values[name] = value
            kind = "b" if isinstance(value, bool) else "x" if isinstance(value, int) else "s"
            self.service.call("Set", GLib.Variant("(sv)", (name, GLib.Variant(kind, value))))

    def pick_tone(self):
        self.pick("Ringtone", "ring", "ringtone", self.tone, tones.RINGTONES, self.values.get("ring_volume", 60) / 100.0)

    def pick_text_tone(self):
        self.pick("Text sound", "text", "text_tone", self.text_tone, tones.TEXTS, 0.8)

    def pick(self, title, kind, setting, row, ours, volume):
        from kitecalls import sound, tonesui

        def chosen(value):
            row.set_value(tones.title(value, ours))
            self.set(setting, value)
        tonesui.choose(self.page.window, title, kind, ours, sound.tone if kind == "ring" else sound.text_tone, self.values.get(setting), chosen,
                       volume=volume)


def one_speaker(name, devices):
    """Does it play on the phone's own speaker or earpiece? There is one of each: no left and no right."""
    words = (devices.get_active_text() or "").lower()
    return (name or "").startswith("alsa_output.") and ("speaker" in words or "earpiece" in words)


class Page(desk.Page):
    rows = (("ring", "Ring, vibrate or silent", "ringer mute quiet mode"),
            ("ringtone", "Ringtone", "ring tone melody call own song"),
            ("text-tone", "Text sound", "message sms tone own song"),
            ("ring-volume", "Ring volume", "loud call"),
            ("vibrate", "Vibrate while ringing", "buzz haptic")) + tuple(
                r for r in desk.Page.rows if r[0] not in ("output-mute", "input-mute", "profiles", "devices"))

    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it
        for side in (self.output, self.input):
            side.card.remove(side.mute_row)
            self.larger(side)
        self.output.section.get_children()[0].set_text("What plays")
        self.input.section.get_children()[0].set_text("Microphone")
        self.testing = False
        self.meter_card = km.Row("Test the microphone", "Speak: the bar should move", icon="audio-input-microphone-symbolic",
                                 on_activate=self.toggle_test, chevron=False)
        self.ringing = Ringing(self)
        self.parts.kite_section = True              # it begins with a section's name
        return host.body(self.empty, self.ringing.widget, self.parts)

    def shown(self):
        self.ringing.ask()
        super().shown()

    @staticmethod
    def larger(side):
        """The symbol of a volume as large as those of other rows."""
        own = side.show_level

        def show_level(percent, muted):
            own(percent, muted)
            side.icon.set_pixel_size(km.ICON)
        side.show_level = show_level

    # -- the microphone's meter, only when asked for
    def start_meter(self, force=False):
        if self.testing:
            super().start_meter(force=True)
        widgets.show(self.input.test, False)
        widgets.show(self.input.meter_row, self.testing)

    def toggle_test(self):
        self.testing = not self.testing
        self.meter_card.set_subtitle("Listening. Tap to stop" if self.testing else "Speak: the bar should move")
        if self.testing:
            self.start_meter()
        else:
            self.stop_meter()
            widgets.show(self.input.meter_row, False)

    def hidden(self):
        if self.testing:
            self.toggle_test()
        super().hidden()

    def fill(self, state):
        if self.meter_card.get_parent() is None:
            self.input.card.add_row(self.meter_card)
        super().fill(state)
        for side in (self.output, self.input):
            widgets.show(side.device_row, len(side.devices.get_model()) > 1)
        if one_speaker(self.output.device, self.output.devices):
            widgets.show(self.output.balance_row, False)
        widgets.show(self.devices.section, False)           # the choice is in each side's first row
        widgets.show(self.devices.cards_box, False)
