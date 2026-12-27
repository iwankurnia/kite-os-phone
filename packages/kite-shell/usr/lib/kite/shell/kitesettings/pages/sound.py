"""Settings > Sound: the output and input device, and volume and mute for
each, through pactl (PipeWire's or PulseAudio's server); the volume of each
app that plays sound (pavucontrol's Playback, Windows' Volume mixer); and a
level meter for the microphone.

While the page is on screen one `pactl subscribe` runs and tells it about
changes made elsewhere (the volume keys, an app starting or stopping its
sound); hidden() ends it. Nothing is polled.

The level meter records the microphone (parec, 16-bit mono at 8 kHz, about
16 KB a second, nothing kept) from a click on Test to the next (Stop), or
until the page is left: no page keeps a microphone on, with its sign in the
taskbar, for somebody who came to change the volume. (A Bluetooth headset
also goes to its call mode for it, which makes music sound flat.)

Also: the left/right balance of the output (each channel's share, kept when
the volume changes), every device with its own "Set as default", and each
sound card's mode (HDMI or analogue, a headset's music or call mode),
pavucontrol's Configuration tab.

On a laptop or tablet: the Speaker enhancement switch (kite-speaker: a
filter that makes the built-in speaker fuller and clearer, never used for
headphones, Bluetooth or HDMI), its Sound mode (Music, Movie, Voice) and
the Volume leveller. The rows show only where there is a built-in speaker;
mode and leveller only while the enhancement is on.

With a built-in microphone: the Noise reduction switch (kite-mic: WebRTC
noise suppression in front of the computer's own microphone, never used for
headsets or Bluetooth). The row shows only where there is one.

With headphones as the output: Headphone boost (louder than full volume,
through a limiter, kept per device) and Headphone correction (kite-headphones:
AutoEq's equaliser for that model). Bluetooth headphones are recognised by
name; "Choose" picks the model (or Off, or back to recognising by name).
"""
import json
import subprocess
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402
from kiteshell import appicon  # noqa: E402

from .. import pactl, sound, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

HANDS_OFF = 0.6             # seconds a slider is left alone after the person moved it
SPEAKER = "/usr/lib/kite/shell/kite-speaker"
MIC = "/usr/lib/kite/shell/kite-mic"
HEADPHONES = "/usr/lib/kite/shell/kite-headphones"
AUTO, OFF = "\x00auto", "\x00off"         # picker ids that are not model names


MODES = (("music", "Music"), ("movie", "Movie"), ("voice", "Voice"))


def speaker_state():
    """{"speaker": bool, "enabled", "mode", "leveller"} from kite-speaker
    state; no built-in speaker (or no kite-speaker) is speaker False."""
    try:
        out = subprocess.run([SPEAKER, "state"], capture_output=True, text=True, timeout=15).stdout
        state = json.loads(out)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"speaker": False}
    return state if isinstance(state, dict) else {"speaker": False}


def ran(*argv):
    """Whether the program ARGV did what it was asked."""
    return subprocess.run(argv, capture_output=True, timeout=30).returncode == 0


def mic_state():
    """{"mic": bool, "enabled"} from kite-mic state; no built-in microphone
    (or no kite-mic) is mic False."""
    try:
        out = subprocess.run([MIC, "state"], capture_output=True, text=True, timeout=15).stdout
        state = json.loads(out)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"mic": False}
    return state if isinstance(state, dict) else {"mic": False}



def headphones_state():
    """{"headphones": bool, "name", "model", "how"} from kite-headphones
    state: whether the current output is headphones, and its correction."""
    try:
        out = subprocess.run([HEADPHONES, "state"], capture_output=True, text=True, timeout=15).stdout
        state = json.loads(out)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"headphones": False}
    return state if isinstance(state, dict) else {"headphones": False}


def headphone_models():
    try:
        out = subprocess.run([HEADPHONES, "list"], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line for line in out.splitlines() if line.strip()]


def headphones_summary(state):
    """The row's second line: the correction in use, and why."""
    model, how = state.get("model"), state.get("how")
    if how == "off":
        return "Off for %s" % state.get("name", "these headphones")
    if model and how == "recognised":
        return "%s (recognised from the name)" % model
    if model:
        return model
    return "Not set. If %s is a pair of headphones, choose its model for a neutral sound" % (
        state.get("name") or "this")


class _Meter(Gtk.LevelBar):
    """The input level meter: 220 px, down to 120 in a narrow window."""

    def do_get_preferred_width(self):
        return 120, 220


class Side:
    """One half of the page: output (sinks) or input (sources)."""

    def __init__(self, page, inputs):
        self.page = page
        self.inputs = inputs
        self.device = None          # name of the device the controls act on
        self.touched = 0.0
        self.icon = kiteui.icon_image(sound.volume_icon(0, False, inputs), 20)
        self.devices = widgets.dropdown([], None, self.on_device, width=260)
        self.slider = widgets.slider(0, 100, 1, 0, self.on_volume, settle_ms=30)
        self.percent = kiteui.label("0 %", "kite-muted", xalign=1.0)
        self.percent.set_width_chars(5)
        self.mute = widgets.switch(False, self.on_mute)
        self.channels = []
        self.balance = 0.0
        volume = Gtk.Box(spacing=10)
        volume.pack_start(self.slider, False, False, 0)
        volume.pack_start(self.percent, False, False, 0)
        prefix = "input" if inputs else "output"
        self.card = kiteui.Card()
        self.device_row = self.card.add_row(page.row(prefix + "-device", control=self.devices))
        self.volume_row = self.card.add_row(page.row(prefix + "-volume", control=volume, icon=self.icon))
        self.mute_row = self.card.add_row(page.row(prefix + "-mute", control=self.mute))
        if not inputs:
            self.balance_slider = widgets.slider(-100, 100, 1, 0, self.on_balance, settle_ms=60,
                                                 width=160, marks=(0,))
            self.balance_text = kiteui.label("Centre", "kite-muted", xalign=1.0)
            self.balance_text.set_width_chars(9)
            knob = Gtk.Box(spacing=8)
            knob.pack_start(kiteui.label("Left", "kite-muted", "kite-small"), False, False, 0)
            knob.pack_start(self.balance_slider, False, False, 0)
            knob.pack_start(kiteui.label("Right", "kite-muted", "kite-small"), False, False, 0)
            balance = kiteui.Wrap()                 # the words go under the slider in a narrow window
            balance.pack_start(knob)
            balance.pack_start(self.balance_text)
            self.balance_row = self.card.add_row(page.row("output-balance", control=balance))
            self.careful = False
            self.enhance = widgets.switch(True, self.on_enhance)
            self.enhance_row = self.card.add_row(page.row(
                "output-enhance", "Fuller, clearer sound from the built-in speakers", control=self.enhance))
            self.sound_mode = widgets.dropdown(list(MODES), "music", self.on_sound_mode)
            self.mode_row = self.card.add_row(page.row(
                "output-mode", "Voice: clear speech for calls and talks. Movie: wider, with more range",
                control=self.sound_mode))
            self.leveller = widgets.switch(False, self.on_leveller)
            self.leveller_row = self.card.add_row(page.row(
                "output-leveller", "Keeps loud and quiet videos at about the same volume",
                control=self.leveller))
            choose = kiteui.pill_button("Choose", compact=True)
            choose.connect("clicked", lambda *_: self.on_choose_headphones())
            self.phones_row = self.card.add_row(page.row("output-headphones", control=choose))
            self.phones_state = {}
            widgets.show(self.phones_row, False)
            self.boost = widgets.dropdown([("0", "Off")], "0", self.on_boost)
            self.boost_row = self.card.add_row(page.row(
                "output-boost", "Louder headphones when full volume is not enough, without distortion",
                control=self.boost))
            widgets.show(self.boost_row, False)
            for row in (self.enhance_row, self.mode_row, self.leveller_row):
                widgets.show(row, False)
        if inputs:
            self.meter = _Meter(min_value=0.0, max_value=1.0)
            kiteui.add_class(self.meter, "kite-meter")
            self.meter.set_valign(Gtk.Align.CENTER)
            for name in ("low", "high", "full"):
                self.meter.remove_offset_value(name)
            self.test = kiteui.pill_button("Test", compact=True)
            self.test.connect("clicked", lambda *_: page.toggle_meter())
            meter_box = Gtk.Box(spacing=10)
            meter_box.pack_start(self.test, False, False, 0)
            meter_box.pack_start(self.meter, False, False, 0)
            self.meter_row = self.card.add_row(page.row("input-level", control=meter_box,
                                                        icon="microphone-sensitivity-high-symbolic"))
            self.denoise = widgets.switch(True, self.on_denoise)
            self.denoise_row = self.card.add_row(page.row(
                "input-denoise", "Takes fan, hum and room noise out of your voice on the built-in microphone",
                control=self.denoise))
            widgets.show(self.denoise_row, False)
        self.none = kiteui.Card()
        self.none.add_row(kiteui.Row("No microphone was found" if inputs else "No speakers or headphones were found",
                                     "Plug one in, or connect one with Bluetooth."))
        self.section = widgets.section("Input" if inputs else "Output", self.card, self.none)

    def fill(self, devices, default_name):
        devices = [d for d in devices if d["name"] != "auto_null"]
        chosen = sound.chosen(devices, default_name)
        widgets.show(self.card, chosen is not None)
        widgets.show(self.none, chosen is None)
        if chosen is None:
            self.device = None
            return
        self.device = chosen["name"]
        self.devices.set_items([(d["name"], d["description"]) for d in devices], chosen["name"])
        self.devices.set_sensitive(len(devices) > 1)
        self.channels = chosen.get("channels") or []
        hands_off = time.monotonic() - self.touched > HANDS_OFF
        if hands_off and not self.slider.is_settling():
            self.slider.set_quietly(min(100, chosen["percent"]))
            self.last_percent = chosen["percent"]
            self.show_level(chosen["percent"], chosen["muted"])
        self.mute.set_quietly(chosen["muted"])
        if not self.inputs:
            can = pactl.has_balance(self.channels)
            widgets.show(self.balance_row, can)
            if can and hands_off and not self.balance_slider.is_settling():
                self.balance = chosen.get("balance", 0.0)
                self.balance_slider.set_quietly(round(self.balance * 100))
                self.show_balance(self.balance)

    def show_level(self, percent, muted):
        self.percent.set_text("%d %%" % percent)
        self.icon.set_from_icon_name(sound.volume_icon(percent, muted, self.inputs), Gtk.IconSize.BUTTON)
        self.icon.set_pixel_size(20)

    def on_device(self, name):
        self.page.save(lambda: sound.set_default(name, self.inputs), "The device could not be changed")
        self.page.queue_refresh()

    def on_volume(self, value):
        if self.device is None:
            return
        self.touched = time.monotonic()
        percent, device = int(round(value)), self.device
        channels, balance = list(self.channels), self.balance
        if self.mute.get_active() and percent > getattr(self, "last_percent", 100):     # louder: to be heard
            self.mute.set_active(False)
        self.last_percent = percent
        self.show_level(percent, self.mute.get_active())
        kiteui.run_async(lambda: sound.set_volume(device, percent, self.inputs, channels, balance), self.checked)

    def checked(self, ok):
        """After a change: one that did not happen is shown as it is."""
        if not ok:
            self.touched = 0.0
            self.page.queue_refresh()

    def show_balance(self, value):
        pc = int(round(abs(value) * 100))
        if pc == 0:
            self.balance_text.set_text("Centre")
        else:
            self.balance_text.set_text(("%d %% right" if value > 0 else "%d %% left") % pc)

    def on_balance(self, value):
        if self.device is None:
            return
        self.touched = time.monotonic()
        # a little either side of the mark is the centre
        self.balance = 0.0 if abs(value) < 3 else value / 100.0
        self.show_balance(self.balance)
        device, channels = self.device, list(self.channels)
        balance = self.balance                     # the centre sets every channel to the same level
        percent = int(round(self.slider.get_value()))
        kiteui.run_async(lambda: sound.set_volume(device, percent, False, channels, balance), self.checked)

    def show_enhance(self, state):
        here = bool(state.get("speaker"))
        on = state.get("enabled") == "on"
        self.enhance.set_quietly(on)
        self.sound_mode.set_quietly(state.get("mode", "music"))
        self.leveller.set_quietly(state.get("leveller") == "on")
        self.careful = bool(state.get("careful"))
        self.enhance_row.set_subtitle(
            "Kept gentle: the amplifier of these speakers has not found its firmware (see Drivers)" if self.careful
            else "Fuller, clearer sound from the built-in speakers")
        on = on and not self.careful            # there is no mode and no leveller then
        widgets.show(self.enhance_row, here)
        widgets.show(self.mode_row, here and on)
        widgets.show(self.leveller_row, here and on)

    def on_enhance(self, on):
        widgets.show(self.mode_row, on and not self.careful)
        widgets.show(self.leveller_row, on and not self.careful)
        self.page.save(lambda: ran(SPEAKER, "set", "on" if on else "off"))

    def on_sound_mode(self, mode):
        self.page.save(lambda: ran(SPEAKER, "mode", mode))

    def on_leveller(self, on):
        self.page.save(lambda: ran(SPEAKER, "leveller", "on" if on else "off"))

    def show_headphones(self, state):
        self.phones_state = state
        widgets.show(self.phones_row, bool(state.get("headphones")))
        if state.get("headphones"):
            self.phones_row.set_subtitle(headphones_summary(state))
        levels = state.get("boosts") or []
        widgets.show(self.boost_row, bool(state.get("headphones") and levels))
        if levels:
            self.boost.set_items([(str(db), "+%d dB" % db if db else "Off") for db in levels],
                                 str(state.get("boost", 0)))

    def on_boost(self, db):
        self.page.save(lambda: ran(HEADPHONES, "boost", db))

    def on_choose_headphones(self):
        if self.phones_state.get("headphones"):
            self.page.later(headphone_models, self.choose_headphones, extra=True)

    def choose_headphones(self, models):
        state = self.phones_state
        items = [(AUTO, "Recognise by name"), (OFF, "Off")] + [(m, m) for m in models]
        current = state.get("model") if state.get("how") == "chosen" else (OFF if state.get("how") == "off" else AUTO)
        picked = widgets.choose_from_list(self.page.window, "Headphone model", items, current,
                                          placeholder="Search headphones")
        if picked is None:
            return
        value = "auto" if picked == AUTO else "off" if picked == OFF else picked

        def work():
            done = ran(HEADPHONES, "set", value)
            GLib.idle_add(self.page.read_headphones)
            return done
        self.page.save(work)

    def show_denoise(self, state):
        self.denoise.set_quietly(state.get("enabled") != "off")
        widgets.show(self.denoise_row, bool(state.get("mic")))

    def on_denoise(self, on):
        self.page.save(lambda: ran(MIC, "set", "on" if on else "off"))

    def on_mute(self, muted):
        if self.device is None:
            return
        device = self.device
        self.show_level(int(self.slider.get_value()), muted)
        kiteui.run_async(lambda: sound.set_mute(device, muted, self.inputs), self.checked)


def app_image(stream, size=24):
    """The app's own icon (its launcher's, found by its name or program),
    as Windows' Volume mixer shows; a note when there is none."""
    if stream.get("icon"):
        return kiteui.icon_image(stream["icon"], size)
    for query in (stream.get("app"), stream.get("binary")):
        if not query:
            continue
        try:
            groups = Gio.DesktopAppInfo.search(query)
        except (GLib.Error, TypeError):
            groups = []
        for group in groups[:1]:
            for desktop_id in group:
                info = Gio.DesktopAppInfo.new(desktop_id)
                icon = appicon.of(info)
                if icon is not None:
                    image = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.LARGE_TOOLBAR)
                    image.set_pixel_size(size)
                    return image
    return kiteui.icon_image(sound.app_icon(stream), size)


class Apps:
    """The volume of each app that plays sound now (Windows' Volume mixer).
    Rows are kept and updated in place, so a slider being dragged is never
    rebuilt under the pointer."""

    def __init__(self, page):
        self.page = page
        self.rows = {}              # sink input index -> (row, slider, percent, mute, touched)
        self.card = kiteui.Card()
        self.empty = kiteui.Row("No app is playing sound now",
                                "Apps appear here while they play, each with its own volume.",
                                icon="audio-x-generic-symbolic")
        self.card.add_row(self.empty)
        self.section = page.anchor("apps", widgets.section("Apps", self.card))

    def fill(self, streams):
        seen = set()
        for stream in streams:
            index = stream["index"]
            seen.add(index)
            if index not in self.rows:
                self.add(stream)
            row, slider, percent, mute, _icon = self.rows[index]
            row.set_subtitle(stream["title"] + (" (paused)" if stream["corked"] else ""))
            if time.monotonic() - getattr(slider, "kite_touched", 0) > HANDS_OFF and not slider.is_settling():
                slider.set_quietly(min(100, stream["percent"]))
                percent.set_text("%d %%" % stream["percent"])
            self.show_mute(index, stream["mute"])
        for index in list(self.rows):
            if index not in seen:
                row = self.rows.pop(index)[0]
                self.card.remove(row)
        widgets.show(self.empty, not self.rows)

    def add(self, stream):
        index = stream["index"]
        slider = widgets.slider(0, 100, 1, min(100, stream["percent"]),
                                lambda v, i=index: self.on_volume(i, v), settle_ms=30, width=180)
        widgets.speak(slider, "%s volume" % stream["app"])
        percent = kiteui.label("%d %%" % stream["percent"], "kite-muted", xalign=1.0)
        percent.set_width_chars(5)
        mute = kiteui.round_button("audio-volume-high-symbolic", "Mute", compact=True)
        mute.connect("clicked", lambda *_: self.on_mute(index))
        controls = Gtk.Box(spacing=8)
        controls.pack_start(mute, False, False, 0)
        controls.pack_start(slider, False, False, 0)
        controls.pack_start(percent, False, False, 0)
        icon = app_image(stream)
        row = kiteui.Row(stream["app"], stream["title"] or None, icon=icon, control=controls)
        self.rows[index] = (row, slider, percent, mute, icon)
        mute.kite_muted = stream["mute"]
        self.card.add_row(row)
        row.show_all()

    def show_mute(self, index, muted):
        row, slider, _percent, mute, _icon = self.rows[index]
        mute.kite_muted = muted
        image = mute.get_child()
        image.set_from_icon_name("audio-volume-muted-symbolic" if muted else "audio-volume-high-symbolic",
                                 Gtk.IconSize.BUTTON)
        mute.set_tooltip_text("Unmute" if muted else "Mute")
        slider.set_sensitive(not muted)

    def on_volume(self, index, value):
        entry = self.rows.get(index)
        if entry is None:
            return
        entry[1].kite_touched = time.monotonic()
        entry[2].set_text("%d %%" % int(round(value)))
        kiteui.run_async(lambda: sound.set_app_volume(index, int(round(value))))

    def on_mute(self, index):
        entry = self.rows.get(index)
        if entry is None:
            return
        muted = not getattr(entry[3], "kite_muted", False)
        self.show_mute(index, muted)
        kiteui.run_async(lambda: sound.set_app_mute(index, muted))


class Devices:
    """Every output and input, each with Set as default, and each sound
    card's mode. Rebuilt only when what is there changes, so an open
    drop-down is not pulled away by a volume change."""

    def __init__(self, page):
        self.page = page
        self.signature = None
        self.devices = kiteui.Card()
        self.cards = kiteui.Card()
        self.cards_box = widgets.section("Device modes", self.cards,
                                         widgets.note("What each sound card is used for: HDMI or the built-in "
                                                      "speakers, a headset's music or call mode."))
        self.section = page.anchor("devices", widgets.section("All sound devices", self.devices))
        page.anchor("profiles", self.cards_box)

    def fill(self, state):
        outputs = [d for d in state["sinks"] if d["name"] != "auto_null"]
        inputs = [d for d in state["sources"] if d["name"] != "auto_null"]
        cards = [c for c in state.get("cards", []) if len(pactl.profile_choices(c)) > 2]
        signature = (tuple((d["name"], d["description"]) for d in outputs + inputs),
                     state["default_sink"], state["default_source"],
                     tuple((c["name"], c["active"], tuple(pactl.profile_choices(c))) for c in cards))
        if signature == self.signature:
            return
        self.signature = signature
        self.devices.clear()
        for device, is_input in [(d, False) for d in outputs] + [(d, True) for d in inputs]:
            default = device["name"] == (state["default_source"] if is_input else state["default_sink"])
            if default:
                control = kiteui.label("Default", "kite-tag", "accent")
            else:
                control = kiteui.pill_button("Set as default", compact=True)
                control.connect("clicked", lambda _b, n=device["name"], i=is_input: self.make_default(n, i))
            icon = "audio-input-microphone-symbolic" if is_input else "audio-speakers-symbolic"
            self.devices.add_row(kiteui.Row(device["description"], "Input" if is_input else "Output",
                                            icon=icon, control=control))
        widgets.show(self.section, len(outputs) + len(inputs) > 1)
        self.cards.clear()
        for card in cards:
            drop = widgets.dropdown(pactl.profile_choices(card), card["active"],
                                    lambda profile, c=card["name"]: self.set_profile(c, profile))
            icon = "bluetooth-symbolic" if card.get("bus") == "bluetooth" else "audio-card-symbolic"
            self.cards.add_row(kiteui.Row(card["description"], None, icon=icon, control=drop))
        widgets.show(self.cards_box, bool(cards))
        self.devices.show_all()
        self.cards.show_all()

    def make_default(self, name, inputs):
        kiteui.run_async(lambda: sound.set_default(name, inputs), lambda _ok: self.page.queue_refresh())

    def set_profile(self, card, profile):
        def done(ok):
            if not ok:
                self.signature = None               # show what the card really has
            self.page.queue_refresh()
        kiteui.run_async(lambda: sound.set_card_profile(card, profile), done)


class Page(BasePage):
    id = "sound"
    title = "Sound"
    icon = "audio-volume-high-symbolic"
    keywords = ("volume", "audio", "speakers", "headphones", "microphone", "mic", "mute", "output", "input",
                "loud", "quiet")
    rows = (("output-device", "Output device", "speakers headphones hdmi"),
            ("output-volume", "Volume", "loud quiet"),
            ("output-mute", "Mute", "silent"),
            ("input-device", "Input device", "microphone mic"),
            ("input-volume", "Microphone volume", "mic level"),
            ("input-mute", "Mute the microphone", "mic silent"),
            ("input-level", "Input level", "microphone test meter loud"),
            ("input-denoise", "Noise reduction", "microphone noise suppression fan hum background call voice clarity"),
            ("output-balance", "Balance", "left right channel stereo"),
            ("output-enhance", "Speaker enhancement", "speaker equaliser equalizer eq bass loud tinny"),
            ("output-mode", "Sound mode", "music movie voice dolby film speech call"),
            ("output-leveller", "Volume leveller", "loudness normalise normalize loud quiet adverts"),
            ("output-headphones", "Headphone correction", "headphones earbuds autoeq equaliser eq neutral harman"),
            ("output-boost", "Headphone boost", "headphones earbuds louder quiet too low volume boost gain"),
            ("devices", "All sound devices", "default output input set as default"),
            ("profiles", "Device modes", "profile hdmi analogue analog headset a2dp hfp call mode card"),
            ("apps", "App volume", "mixer per app volume each app brave video"))

    def build(self):
        self.watcher = None
        self.stream = None
        self.phones_of = None       # the output kite-headphones was asked about
        self.refresh_queued = 0
        self.apps_queued = 0
        self.recorder = None        # the level meter's parec, only while the page is on screen
        self.meter_source = None
        self.meter_value = 0.0
        self.output = Side(self, inputs=False)
        self.apps = Apps(self)
        self.input = Side(self, inputs=True)
        self.devices = Devices(self)
        self.empty = Gtk.Box()
        self.empty.pack_start(kiteui.empty_state(
            "audio-volume-muted-symbolic", "No sound devices",
            "The sound service is not running, so there is nothing to set here."), True, True, 0)
        widgets.show(self.empty, False)
        self.parts = widgets.column(self.output.section, self.apps.section, self.input.section,
                                    self.devices.section, self.devices.cards_box)
        return widgets.column(self.empty, self.parts)

    # ------------------------------------------------------------ life cycle --
    def shown(self):
        self.phones_of = None
        self.refresh()
        self.watch()
        self.later(speaker_state, self.output.show_enhance, extra=True)
        self.later(mic_state, self.input.show_denoise, extra=True)

    def reread(self):
        self.phones_of = None
        self.queue_refresh()
        self.later(speaker_state, self.output.show_enhance, extra=True)
        self.later(mic_state, self.input.show_denoise, extra=True)

    def hidden(self):
        self.stop_meter()
        if self.refresh_queued:
            GLib.source_remove(self.refresh_queued)
            self.refresh_queued = 0
        if self.apps_queued:
            GLib.source_remove(self.apps_queued)
            self.apps_queued = 0
        if self.watcher is not None:
            self.watcher.force_exit()
            self.watcher = None
            self.stream = None

    def watch(self):
        """Hear about changes made elsewhere: one `pactl subscribe`."""
        if self.watcher is not None:
            return
        try:
            launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE
                                                  | Gio.SubprocessFlags.STDERR_SILENCE)
            launcher.setenv("LC_ALL", "C", True)            # its words are read, in English
            self.watcher = launcher.spawnv(["pactl", "subscribe"])
        except GLib.Error:
            self.watcher = None
            return
        self.stream = Gio.DataInputStream.new(self.watcher.get_stdout_pipe())
        self.stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_event, self.watcher)

    def on_event(self, stream, result, watcher):
        try:
            line, _length = stream.read_line_finish_utf8(result)
        except GLib.Error:
            line = None
        if watcher is not self.watcher:
            return                                  # the page was hidden meanwhile
        if line is None:                            # the sound server went away
            self.watcher = None
            self.stream = None
            self.queue_refresh()
            return
        if "sink-input" in line:
            self.queue_apps()
        elif any(word in line for word in ("sink", "source", "server", "card")) and "-output" not in line:
            self.queue_refresh()
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_event, watcher)

    # ----------------------------------------------------------------- showing --
    def queue_refresh(self, *_):
        if not self.refresh_queued and self.on_screen:
            self.refresh_queued = GLib.timeout_add(120, self.refresh)

    def refresh(self):
        self.refresh_queued = 0
        self.later(sound.read_state, self.fill)
        return False

    def queue_apps(self):
        if not self.apps_queued and self.on_screen:
            self.apps_queued = GLib.timeout_add(150, self.refresh_apps)

    def refresh_apps(self):
        self.apps_queued = 0
        self.later(sound.read_apps, self.apps.fill, extra=True)
        return False

    def read_headphones(self):
        self.later(headphones_state, self.output.show_headphones, extra=True)

    # ------------------------------------------------------------ level meter --
    def toggle_meter(self):
        """The Test button: record the input in use and show how loud it is,
        until Stop, another input or another page."""
        source = self.input.device
        if self.recorder is not None:
            self.stop_meter()
            return
        if source is None:
            return
        try:
            self.recorder = Gio.Subprocess.new(sound.meter_command(source),
                                               Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            self.recorder = None
            return
        self.meter_source = source
        self.input.test.set_label("Stop")
        stream = self.recorder.get_stdout_pipe()
        stream.read_bytes_async(sound.METER_CHUNK, GLib.PRIORITY_DEFAULT, None, self.on_samples,
                                self.recorder)

    def on_samples(self, stream, result, recorder):
        try:
            data = stream.read_bytes_finish(result)
        except GLib.Error:
            data = None
        if recorder is not self.recorder:
            return                                  # stopped meanwhile
        if data is None or data.get_size() == 0:
            self.stop_meter()                       # the microphone went away, or cannot be recorded
            return
        level = sound.peak_level(data.get_data())
        # up at once, down gently, as a meter needle does
        self.meter_value = level if level > self.meter_value else max(level, self.meter_value - 0.08)
        self.input.meter.set_value(0 if self.input.mute.get_active() else self.meter_value)
        stream.read_bytes_async(sound.METER_CHUNK, GLib.PRIORITY_DEFAULT, None, self.on_samples, recorder)

    def stop_meter(self):
        recorder, self.recorder = self.recorder, None
        self.meter_source = None
        self.meter_value = 0.0
        if recorder is not None:
            recorder.force_exit()
        self.input.meter.set_value(0)
        self.input.test.set_label("Test")

    def fill(self, state):
        widgets.show(self.empty, not state["available"])
        if not state["available"]:
            widgets.show(self.parts, False)
            return
        widgets.show(self.parts)
        self.output.fill(state["sinks"], state["default_sink"])
        # asked once for each output, not at every step of the volume (a program each time)
        phones_of = next(((d["name"], d["description"], d.get("port")) for d in state["sinks"]
                          if d["name"] == state["default_sink"]), ())
        if phones_of != self.phones_of:
            self.phones_of = phones_of
            self.read_headphones()
        self.apps.fill(state.get("apps", []))
        self.input.fill(state["sources"], state["default_source"])
        self.devices.fill(state)
        if self.watcher is None:
            self.watch()
        if self.recorder is not None and self.meter_source != self.input.device:
            self.stop_meter()
