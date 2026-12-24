"""Settings > Sound and vibration on a phone: how it rings, how loud what plays
is, where it plays, the microphone. The sound server's side is the laptop's page;
how the phone rings is the calls service's file (kitecalls.conf).

On the laptop the microphone's meter runs as long as the page is open. Here it
runs when asked for: recording keeps the sound chip awake and shows the sign for
the microphone."""
import kitemobile as km
import kiteui

from .. import desktop, host

desk = desktop.module("pages.sound")
widgets = desktop.module("widgets")

try:
    from kitecalls import conf as ring
except ImportError:                     # the package with the calls is not there yet
    ring = None
RING_MODES = (("ring", "Ring"), ("vibrate", "Vibrate"), ("silent", "Silent"))


class Page(desk.Page):
    rows = (("ring", "Ring, vibrate or silent", "ringer mute quiet mode"),
            ("ringtone", "Ringtone", "ring tone melody call"),
            ("ring-volume", "Ring volume", "loud call"),
            ("vibrate", "Vibrate while ringing", "buzz haptic"),
            ("touch", "Vibrate on touch", "haptic feedback keys gestures")) + tuple(
                r for r in desk.Page.rows if r[0] not in ("output-mute", "input-mute", "profiles")) if ring else tuple(
                r for r in desk.Page.rows if r[0] not in ("output-mute", "input-mute", "profiles"))

    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it
        for side in (self.output, self.input):
            side.card.remove(side.mute_row)
            side.section.get_children()[0].hide()
            side.section.get_children()[0].set_no_show_all(True)
        self.testing = False
        self.meter_card = km.Row("Test the microphone", "Speak: the bar should move", icon="audio-input-microphone-symbolic",
                                 on_activate=self.toggle_test, chevron=False)
        self.output.card.set_name("km-output")
        parts = [self.empty]
        if ring is not None:
            parts += self.build_ring()
        parts.append(self.parts)
        return host.body(*parts)

    # -- ringing
    def build_ring(self):
        self.values = ring.load()
        self.mode = km.Segmented(RING_MODES, lambda m: self.keep_ring(ring_mode=m), self.values["ring_mode"], name="Ringing")
        tones = self.tones()
        self.tone = km.Row("Ringtone", value=dict(tones).get(self.values["ringtone"], self.values["ringtone"]),
                           on_activate=self.on_tone, icon="audio-x-generic-symbolic")
        volume = km.SliderRow("Ring volume", self.values["ring_volume"], 0, 100, 5,
                              lambda v: self.keep_ring(ring_volume=int(v)), icon="notifications-symbolic")
        vibrate = km.SwitchRow("Vibrate while ringing", active=self.values["vibrate"],
                               on_change=lambda on: self.keep_ring(vibrate=on))
        rising = km.SwitchRow("Start softly", "Gets louder in the first seconds", self.values["rising"],
                              lambda on: self.keep_ring(rising=on))
        flip = km.SwitchRow("Turn over to silence", "Lay a ringing phone on its face", self.values["flip_silences"],
                            lambda on: self.keep_ring(flip_silences=on))
        for key, row in (("ring", self.mode), ("ringtone", self.tone), ("ring-volume", volume), ("vibrate", vibrate)):
            self.anchor(key, row)
        return [km.Section("Calls"), self.mode, km.Card(self.tone, volume, vibrate, rising, flip)]

    @staticmethod
    def tones():
        try:
            from kitecalls.sound import RINGTONES
            return RINGTONES
        except ImportError:
            return ()

    def on_tone(self):
        def pick(name):
            self.tone.set_value(dict(self.tones()).get(name, name))
            self.keep_ring(ringtone=name)
            self.play(name)
        km.choose(self.window, "Ringtone", self.tones(), self.values["ringtone"], pick)

    def play(self, name):
        """Once, at the volume it rings with."""
        from kitecalls import sound as calls
        path = "%s/%s.ogg" % (calls.SOUNDS, name)
        volume = int(self.values["ring_volume"] * 655.36)
        kiteui.run_async(lambda: desktop.module("util").run(["timeout", "6", "paplay", "--volume=%d" % volume, path], 8))

    def keep_ring(self, **changes):
        self.values = dict(ring.load(), **changes)
        kiteui.run_async(lambda values=dict(self.values): ring.save(values))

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
        widgets.show(self.devices.section, False)           # the choice is in each side's first row
        widgets.show(self.devices.cards_box, False)
