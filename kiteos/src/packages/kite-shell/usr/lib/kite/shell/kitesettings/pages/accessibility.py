"""Settings > Accessibility: text and pointer size, high contrast, reduce
motion, the magnifier; what the keyboard cannot do yet.

  text size, pointer size   GSettings org.gnome.desktop.interface (as Appearance)
  high contrast             GTK's own HighContrast theme (built into GTK 3: no
                            package), org.gnome.desktop.a11y.interface
                            high-contrast; off: Fluent-Light again, and
                            kite-accent puts the accent colour back
  reduce motion             kite-shell reduce_motion + GSettings enable-animations
  magnifier                 Wayfire's zoom plug-in (kite-shell-config plugin
                            on|off zoom): Super + scroll zooms in and out
  sticky keys, slow keys    the compositor's kite-a11y-keys plug-in, loaded
                            only while one of them or the Shift-five-times
                            shortcut is on (a11ykeys.py); the switches show
                            only where it is installed. Under sticky keys,
                            while they are on: turn off when two keys are
                            pressed together, and play a sound (the shell
                            plays it, kiteshell/stickykeys.py)
  screen reader             Orca (2026-12-19): GSettings
                            org.gnome.desktop.a11y.applications
                            screen-reader-enabled, which the shell follows
                            (kiteshell/screenreader.py); Orca is not on the
                            ISO, so without it the card offers to install it
                            (pkexec kite-storage install, as App Centre)
Bounce keys need the compositor too and are not offered yet.
"""
import glob
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, Gtk  # noqa: E402

import kiteui  # noqa: E402

from kiteshell import screenreader  # noqa: E402

from .. import a11ykeys, looks, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

INTERFACE = "org.gnome.desktop.interface"
A11Y = "org.gnome.desktop.a11y.interface"
HIGH_CONTRAST = "HighContrast"          # GTK 3's built-in light high-contrast theme
NORMAL_THEME = "Fluent-Light"
ACCENT_TOOL = "/usr/lib/kite/desktop/kite-accent"


def settings_for(schema):
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(schema, True) is None:
        return None
    return Gio.Settings.new(schema)


def plugin_installed(name):
    pattern = os.environ.get("KITE_WAYFIRE_PLUGINS", "/usr/lib/*/wayfire")
    return any(os.path.isfile(os.path.join(d, "lib%s.so" % name)) for d in glob.glob(pattern))


def magnifier_on():
    rc, out = util.run([util.shell_config(), "plugin", "list"])
    return rc == 0 and "zoom" in out.split()


def set_magnifier(on):
    return util.run([util.shell_config(), "plugin", "on" if on else "off", "zoom"])[0] == 0


class Page(BasePage):
    id = "accessibility"
    title = "Accessibility"
    icon = "preferences-desktop-accessibility-symbolic"
    keywords = ("accessibility", "a11y", "vision", "contrast", "magnifier", "zoom", "larger", "bigger",
                "text size", "pointer", "cursor", "motion", "animation", "sticky keys", "slow keys", "ease of access",
                "screen reader", "orca", "narrator", "speech", "blind")
    rows = (("screen-reader", "Screen reader (Orca)", "narrator orca speech read aloud blind voice talk"),
            ("a11y-text", "Text size", "font bigger larger"),
            ("a11y-pointer", "Pointer size", "cursor mouse arrow bigger"),
            ("contrast", "High contrast", "contrast colours colors black white theme"),
            ("a11y-motion", "Reduce motion", "animation effects animations"),
            ("magnifier", "Magnifier", "zoom magnify bigger screen"),
            ("sticky", "Sticky keys", "keyboard modifier shift ctrl alt one at a time accessx"),
            ("sticky-shortcut", "Shift five times for sticky keys", "keyboard shortcut shift sticky"),
            ("sticky-two-keys", "Turn off when two keys are pressed together",
             "sticky keys hold together at the same time"),
            ("sticky-sound", "Play a sound", "sticky keys tick beep audio modifier"),
            ("slow", "Slow keys", "keyboard hold delay accidental taps accessx"),
            ("slow-delay", "How long to hold a key", "slow keys delay milliseconds"),
            ("keys-missing", "Sticky keys and slow keys", "keyboard sticky slow bounce accessx"))

    def build(self):
        self.interface = settings_for(INTERFACE)
        self.a11y = settings_for(A11Y)
        self.text_size = widgets.dropdown([("%.2f" % v, label) for v, label in looks.TEXT_SIZES], None,
                                          lambda v: self.interface.set_double("text-scaling-factor", float(v)))
        self.cursor_size = widgets.dropdown([(str(v), label) for v, label in looks.CURSOR_SIZES], None,
                                            self.on_cursor_size)
        self.contrast = widgets.switch(False, self.on_contrast)
        self.motion = widgets.switch(False, self.on_motion)
        vision = kiteui.Card()
        vision.add_row(self.row("a11y-text", "Larger text in every app that follows the system's setting",
                                self.text_size, icon="kite-text-size-symbolic"))
        vision.add_row(self.row("a11y-pointer", "A larger mouse pointer is easier to find", self.cursor_size,
                                icon="input-mouse-symbolic"))
        vision.add_row(self.row("contrast", "Black text on white with strong outlines; the accent colour "
                                            "returns when it is off", self.contrast,
                                icon="preferences-desktop-display-symbolic"))
        vision.add_row(self.row("a11y-motion", "Windows and menus appear without zooming or sliding",
                                self.motion, icon="media-playback-pause-symbolic"))

        # The screen reader (2026-12-19): a switch once Orca is installed,
        # an Install button before (kiteshell/screenreader.py says why).
        self.reader_settings = screenreader.settings()
        self.reader_handler = 0
        self.reader_working = False
        self.reader_switch = widgets.switch(False, self.on_reader)
        self.reader_install = kiteui.pill_button(screenreader.INSTALL_WORDS)
        self.reader_install.connect("clicked", self.on_reader_install)
        self.reader_spin = Gtk.Spinner()
        reader_controls = widgets.buttons(self.reader_spin, self.reader_install, self.reader_switch)
        reader = kiteui.Card()
        self.reader_row = reader.add_row(self.row("screen-reader", screenreader.card_words(screenreader.OFF)[0],
                                                  reader_controls, icon="audio-volume-high-symbolic"))
        for part in (self.reader_spin, self.reader_install, self.reader_switch):
            widgets.show(part, False)

        self.magnifier = widgets.switch(False, self.on_magnifier)
        zoom = kiteui.Card()
        zoom.add_row(self.row("magnifier", "Hold the Windows key and scroll (mouse wheel or two fingers on the "
                                           "touchpad) to zoom in and out where the pointer is",
                              self.magnifier, icon="zoom-in-symbolic"))
        self.zoom_section = widgets.section("Magnifier", zoom)

        # Sticky keys and slow keys: the compositor's kite-a11y-keys plug-in.
        self.keys_state = dict(a11ykeys.DEFAULTS, installed=False, on=False)
        self.sticky = widgets.switch(False, lambda on: self.on_keys("sticky", on))
        self.shortcut = widgets.switch(True, lambda on: self.on_keys("shortcut_sticky", on))
        self.two_keys = widgets.switch(True, lambda on: self.on_keys("off_on_two_keys", on))
        self.sound = widgets.switch(True, lambda on: self.on_keys("sound", on))
        self.slow = widgets.switch(False, lambda on: self.on_keys("slow", on))
        self.delay = widgets.slider(a11ykeys.DELAY_MIN, a11ykeys.DELAY_MAX, 50, a11ykeys.DELAY_DEFAULT,
                                    self.on_delay, settle_ms=400, width=200,
                                    on_move=lambda v: self.delay_label.set_text(self.delay_words(v)))
        self.delay_label = widgets.value_label(self.delay_words(a11ykeys.DELAY_DEFAULT))
        self.delay_label.set_size_request(64, -1)

        keys = kiteui.Card()
        keys.add_row(self.row("sticky", "Press Shift, Ctrl, Alt or the Windows key, let go, then press the "
                                        "next key: no need to hold them together. Press one twice to keep "
                                        "it down until you press it again.", self.sticky,
                              icon="input-keyboard-symbolic"))
        self.shortcut_row = keys.add_row(self.row("sticky-shortcut", "Asks whether to turn sticky keys on; "
                                                                     "turns them off when they are on",
                                                  self.shortcut))
        self.two_keys_row = keys.add_row(self.row("sticky-two-keys", "Holding Shift, Ctrl, Alt or the Windows "
                                                                     "key while pressing another key turns "
                                                                     "sticky keys off", self.two_keys))
        self.sound_row = keys.add_row(self.row("sticky-sound", "A tick when one of those keys is pressed and "
                                                               "stays on, a lower one when it is let go",
                                               self.sound))
        keys.add_row(self.row("slow", "A key counts only after it has been held for a moment, so brief "
                                      "or accidental taps are ignored", self.slow, icon="input-keyboard-symbolic"))
        self.delay_row = keys.add_row(self.row("slow-delay", "Shorter taps than this are ignored",
                                               widgets.buttons(self.delay, self.delay_label)))
        self.keys_section = widgets.section("Keyboard", keys)
        missing = kiteui.Card()
        missing.add_row(self.row("keys-missing", "Sticky keys and slow keys need the compositor's "
                                                 "kite-a11y-keys plug-in, which is not installed on this "
                                                 "computer.", icon="input-keyboard-symbolic"))
        self.keys_missing = widgets.section("Keyboard", missing)
        for part in (self.keys_section, self.keys_missing, self.two_keys_row, self.sound_row, self.delay_row):
            widgets.show(part, False)
        parts = [widgets.section("Vision", vision), widgets.section("Screen reader", reader), self.zoom_section,
                 self.keys_section, self.keys_missing]
        if self.interface is None:
            for control in (self.text_size, self.cursor_size, self.contrast, self.motion):
                control.set_sensitive(False)
            parts.append(widgets.note("The desktop's settings store (gsettings-desktop-schemas) is not "
                                      "installed, so these cannot be changed here."))
        return widgets.column(*parts)

    def shown(self):
        widgets.show(self.zoom_section, plugin_installed("zoom"))
        if self.interface is not None:
            scale = self.interface.get_double("text-scaling-factor")
            self.text_size.set_quietly("%.2f" % looks.nearest(looks.TEXT_SIZES, scale))
            self.cursor_size.set_quietly(str(looks.nearest(looks.CURSOR_SIZES,
                                                           self.interface.get_int("cursor-size"))))
            self.contrast.set_quietly(self.interface.get_string("gtk-theme") == HIGH_CONTRAST)
            self.motion.set_quietly(not self.interface.get_boolean("enable-animations"))
        self.later(magnifier_on, self.magnifier.set_quietly, extra=True)
        self.later(a11ykeys.read_state, self.fill_keys)
        if self.reader_settings is not None and not self.reader_handler:
            # Ctrl+Windows key+Enter while the page is open: the switch follows
            self.reader_handler = self.reader_settings.connect("changed::" + screenreader.KEY,
                                                               lambda *_a: self.read_reader())
        self.read_reader()

    def reread(self):
        if self.interface is not None:
            self.motion.set_quietly(not self.interface.get_boolean("enable-animations"))
        self.later(magnifier_on, self.magnifier.set_quietly, extra=True)
        self.later(a11ykeys.read_state, self.fill_keys)

    def hidden(self):
        if self.reader_handler:
            self.reader_settings.disconnect(self.reader_handler)
            self.reader_handler = 0

    # ----------------------------------------------------------------- changes --
    def on_cursor_size(self, value):
        self.interface.set_int("cursor-size", int(value))
        self.save(lambda: util.wf_set("input", "cursor_size", int(value)))

    def on_contrast(self, on):
        if self.a11y is not None:
            self.a11y.set_boolean("high-contrast", on)
        if on:
            self.interface.set_string("gtk-theme", HIGH_CONTRAST)
            return
        self.interface.set_string("gtk-theme", NORMAL_THEME)
        tool = os.environ.get("KITE_ACCENT", ACCENT_TOOL)
        if os.access(tool, os.X_OK):
            # the accent colour's copy of Fluent-Light comes back
            kiteui.run_async(lambda: util.run(["setsid", "-f", tool], timeout=10))

    def on_motion(self, reduce):
        self.interface.set_boolean("enable-animations", not reduce)
        self.save(lambda: util.wf_set("kite-shell", "reduce_motion", "true" if reduce else "false"))

    def on_magnifier(self, on):
        self.save(lambda: set_magnifier(on))

    # ----------------------------------------------------------- screen reader --
    def read_reader(self):
        if not self.reader_working:
            self.later(screenreader.installed, self.fill_reader, extra=True)

    def fill_reader(self, installed, note=None):
        state = screenreader.state(installed, screenreader.enabled(self.reader_settings))
        words, button = screenreader.card_words(state)
        can_install = os.access(screenreader.STORAGE, os.X_OK)
        if state == screenreader.MISSING and not can_install:
            words = ("Orca is not installed, and neither is App Centre's installer (kite-storage) "
                     "that would add it.")
        if state != screenreader.MISSING and self.reader_settings is None:
            words = ("Orca is installed, but the desktop's settings store (gsettings-desktop-schemas) "
                     "is not, so it cannot be switched here.")
        self.reader_row.set_subtitle(note or words)
        self.reader_spin.stop()
        widgets.show(self.reader_spin, False)
        widgets.show(self.reader_install, button is not None)
        self.reader_install.set_sensitive(can_install)
        widgets.show(self.reader_switch, state != screenreader.MISSING)
        self.reader_switch.set_sensitive(self.reader_settings is not None)
        self.reader_switch.set_quietly(state == screenreader.ON)

    def on_reader(self, on):
        if self.reader_settings is not None:
            self.reader_settings.set_boolean(screenreader.KEY, on)     # the shell starts or ends Orca
        self.reader_row.set_subtitle(screenreader.card_words(screenreader.ON if on else screenreader.OFF)[0])

    def on_reader_install(self, _button):
        if self.reader_working:
            return
        self.reader_working = True
        self.reader_install.set_sensitive(False)
        widgets.show(self.reader_spin, True)
        self.reader_spin.start()
        self.reader_row.set_subtitle("Installing Orca and its voice. This takes a few minutes; your password "
                                     "is asked for first.")

        def work():
            rc, log = util.run(screenreader.install_argv(), timeout=1800)
            return rc, log, screenreader.installed()

        def done(result):
            self.reader_working = False
            rc, log, installed = result
            note = None
            if installed:
                note = "Installed. Turn it on here, or with Ctrl + Windows key + Enter."
            elif rc != 0:
                tail = [ln for ln in log.strip().splitlines() if ln.strip()][-2:]
                note = "Installing did not finish. %s" % " ".join(tail)
            self.fill_reader(installed, note)

        def failed(error):
            self.reader_working = False
            self.fill_reader(False, "Installing did not start: %s" % error)

        kiteui.run_async(work, done, failed)

    # ------------------------------------------------- sticky and slow keys --
    @staticmethod
    def delay_words(ms):
        return "%d ms" % a11ykeys.clamp_delay(ms)

    def fill_keys(self, state):
        self.keys_state = state
        widgets.show(self.keys_section, state["installed"])
        widgets.show(self.keys_missing, not state["installed"])
        self.sticky.set_quietly(state["sticky"])
        self.shortcut.set_quietly(state["shortcut_sticky"])
        self.two_keys.set_quietly(state["off_on_two_keys"])
        self.sound.set_quietly(state["sound"])
        self.slow.set_quietly(state["slow"])
        self.delay.set_quietly(state["slow_delay"])
        self.delay_label.set_text(self.delay_words(state["slow_delay"]))
        self.show_key_options()

    def show_key_options(self):
        """Two keys and the sound only while sticky keys are on, the delay
        only while slow keys are: an option of something that is off is
        noise. The shortcut always shows: it is what turns sticky keys on
        (and the shell's question links here to turn it off)."""
        widgets.show(self.two_keys_row, self.sticky.get_active())
        widgets.show(self.sound_row, self.sticky.get_active())
        widgets.show(self.delay_row, self.slow.get_active())

    def on_keys(self, option, on):
        state = self.keys_state
        self.keys_state = dict(state, **{option: on})
        loading = option in a11ykeys.LOADERS and not state.get("on")
        if option in a11ykeys.LOADERS:
            self.keys_state["on"] = on or any(state.get(k) for k in a11ykeys.LOADERS if k != option)
        self.show_key_options()
        if loading and on:
            # the plug-in comes on with its other choices as shell.ini keeps
            # them (the shortcut is on unless it was turned off): show those
            self.save(lambda: a11ykeys.apply(state, option, on)["ok"],
                      then=lambda: self.later(a11ykeys.read_state, self.fill_keys))
        else:
            self.save(lambda: a11ykeys.apply(state, option, on)["ok"])

    def on_delay(self, value):
        state = self.keys_state
        self.keys_state = dict(state, slow_delay=a11ykeys.clamp_delay(value))
        self.save(lambda: a11ykeys.apply(state, "slow_delay", value)["ok"])
