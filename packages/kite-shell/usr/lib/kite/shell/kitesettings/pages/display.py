"""Settings > Display: resolution, refresh rate, scale, rotation, and how two
screens are used: extended (the second one left, right, above or below:
screenplace.py's picture), the same picture on both, or
only one of them, as Super+P (kiteshell/project.py) and Windows' Win+P offer ("PC screen only", "Second
screen only"): the other is switched off (`mode off`) and gets its own mode
back when it is used again (randr.arrange_with_off).

The screens are read with wlr-randr (randr.py). A change is written with
`kite-shell-config set output:NAME ...` (Wayfire's [output:NAME] section,
applied at once), then "Keep these settings?" is asked: without an answer in
15 seconds everything goes back, so a mode the screen cannot show never
leaves the computer unusable.

With two screens on, each card offers "Make this my main screen": the one
with the taskbar, Start, notifications and the desktop icons (saved with
`kite-shell-config set kite-shell main_output NAME`; the shell follows at
once, kiteshell.screens). It needs no confirmation: nothing can become
unusable by it.

"Connect to a wireless display" opens Quick settings on the Cast page
(`kite-shell-action cast`, as Windows' Connect button there). A screen the
cast made (Extend, Second screen only: a headless output) is named after its
display, from the cast's state file (kiteshell.castui.cast_outputs), and is
not offered for changes here: the cast sets its size and place, and Quick
settings' projection modes change how it is used.
"""
import os
import subprocess

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import arrange, nightpanel, randr, refreshrate, screenplace, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

VIRTUAL_SIZES = ((1920, 1080), (1600, 900), (1366, 768), (1280, 720))
MAIN_SETTING = ("kite-shell", "main_output")      # the shell's (kiteshell.screens)
LID_KEY = "the closed lid"         # in the settings read_state() returns: kiteshell/lid.py's note
MAIN_KEY = "kite-shell:main_output"              # where read_state puts it in the settings
ORDER_KEY = "compositor:order"                   # and the compositor's order of the screens
LIGHT_KEY = "brightness by the room's light"     # and light_state()


def offered_modes(out):
    """The modes to offer. A virtual screen (the compositor's headless
    output, with one mode and no size in millimetres) takes any size, so a
    few common ones are added for it."""
    modes = list(out["modes"])
    if out["name"].upper().startswith("HEADLESS") and len(modes) <= 1:
        have = {(m["width"], m["height"]) for m in modes}
        for w, h in VIRTUAL_SIZES:
            if (w, h) not in have:
                modes.append({"width": w, "height": h, "refresh": 60.0, "preferred": False, "current": False})
    return modes


def suggested_scales():
    """{connector: scale} that suits each screen, from its own size
    (kite-scale --list, which reads the screens' EDID)."""
    rc, out = util.run([os.environ.get("KITE_SCALE", "/usr/bin/kite-scale"), "--list"])
    found = {}
    for line in out.splitlines() if rc == 0 else []:
        parts = line.split()
        try:
            found[parts[0]] = float(parts[1])
        except (IndexError, ValueError):
            pass
    return found


def read_state():
    """The screens, and for each the mode setting in force (to tell a
    mirrored screen), the scale that suits it, and whether the Battery
    saver switch applies here. Runs wlr-randr, kite-shell-config and
    kite-scale: call it off the main loop."""
    outputs = randr.mark_known(name_cast_screens(randr.read_outputs(), cast_names()), util.read_places())
    settings = {out["name"]: util.wf_get("output:%s" % out["name"], "mode") for out in outputs}
    settings[MAIN_KEY] = util.wf_get(*MAIN_SETTING)
    settings[LID_KEY] = arrange.lid_note()
    settings[LIGHT_KEY] = light_state()
    if len(outputs) > 1:
        settings[ORDER_KEY] = compositor_order()
    return outputs, settings, suggested_scales(), refreshrate.enabled()


def light_state():
    """(what this computer can measure light with, the source in use, whether
    automatic brightness is on)."""
    found = Page.light_sources()
    if not found:
        return found, None, False
    return found, Page.light_source(found), util.wf_bool("kite-shell", "auto_brightness", "sensor" in dict(found))


def cast_names():
    """{output: display name} of the screens a cast made (kiteshell.castui)."""
    try:
        from kiteshell import castui
    except ImportError:
        return {}
    return castui.cast_outputs(castui.read_state())


def name_cast_screens(outputs, names):
    """OUTPUTS with each cast screen marked (`cast`) and named after its
    display, so randr.title calls it that everywhere on the page."""
    for out in outputs:
        name = names.get(out["name"])
        if name:
            out.update(cast=name, make=name, model="", description=name)
    return outputs


def arranged(outputs):
    """The screens "Several screens" arranges, the built-in one first: not
    the ones a cast made."""
    return randr.in_order([o for o in outputs if not o.get("cast")])


def compositor_order():
    """The output names in the compositor's own order (its first is the
    shell's main screen when none is chosen); [] when it does not answer."""
    import json
    rc, out = util.run([os.environ.get("KITE_WF", "kite-wf"), "call", "window-rules/list-outputs"], timeout=5)
    try:
        found = json.loads(out) if rc == 0 else []
    except ValueError:
        return []
    return [o["name"] for o in found if isinstance(o, dict) and isinstance(o.get("name"), str)]         if isinstance(found, list) else []


def main_output(outputs, chosen, order=None):
    """The name of the main screen, as the shell works it out
    (kiteshell.screens): CHOSEN when that screen is on, else the first one
    on in the compositor's ORDER (else in OUTPUTS' order). None with none on."""
    on = [o["name"] for o in outputs if o.get("enabled")]
    if chosen in on:
        return chosen
    for name in order or []:
        if name in on:
            return name
    return on[0] if on else None


def scale_items(scales, suggested=None):
    """The scale list's (value, label) pairs; the one that suits the screen
    says so, as Windows marks its recommended scale."""
    return [("%.2f" % s, randr.scale_label(s) + (" (suggested)" if suggested and abs(s - suggested) < 0.01 else ""))
            for s in scales]


class Page(BasePage):
    id = "display"
    title = "Display"
    icon = "video-display-symbolic"
    keywords = ("screen", "monitor", "resolution", "refresh rate", "hz", "scale", "zoom", "rotation",
                "rotate", "orientation", "external", "projector", "mirror", "hdmi", "arrangement")
    rows = (("resolution", "Resolution", "size pixels"),
            ("refresh", "Refresh rate", "hz hertz"),
            ("scale", "Scale", "zoom bigger smaller text size"),
            ("rotation", "Rotation", "orientation portrait landscape turn"),
            ("arrangement", "Several screens", "arrangement left right mirror duplicate extend external "
                                                "projector second screen only this screen only win+p"),
            ("place", "Where the second screen is", "arrangement left right above below top bottom position side "
                                                    "extend arrange order"),
            ("main", "Main screen", "primary main display taskbar start notifications desktop icons"),
            ("wireless", "Connect to a wireless display",
             "cast miracast wireless display tv projector screen mirroring wi-fi direct super k"),
            ("saver_rate", "Lower refresh rate in Battery saver", "60 hz battery saver power 120 hz"),
            ("auto_brightness", "Adjust brightness automatically",
             "auto brightness light sensor ambient adaptive dim bright camera webcam"),
            ("brightness_source", "Light from",
             "auto brightness light sensor camera webcam source ambient"),
            ("brightness_calibrate", "Calibrate automatic brightness",
             "calibrate auto brightness reset learning measure camera light")) + \
        nightpanel.ROWS

    def build(self):
        self.outputs = []
        self.settings = {}
        self.applying = False
        self.monitor_handlers = []
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.body.pack_start(widgets.spinner_label("Reading the screens…"), False, False, 0)
        # Night light: its own card under the screens (nightpanel.py), kept
        # across the page's rebuilds.
        self.night = nightpanel.NightPanel(self)
        self.night_anchors = {k: self.anchors[k] for k, _t, _w in nightpanel.ROWS}
        return self.body

    def shown(self):
        display = Gdk.Display.get_default()
        if display is not None:
            for signal in ("monitor-added", "monitor-removed"):
                self.monitor_handlers.append((display, display.connect(signal, self.on_monitors)))
        self.reload()
        self.night.refresh()

    def reread(self):
        self.reload()
        self.night.refresh()

    def hidden(self):
        for display, handler in self.monitor_handlers:
            display.disconnect(handler)
        self.monitor_handlers = []

    def remeasure(self):
        """The page's column keeps the height it had before the screens were
        filled in, so its last card (Night light) could not be scrolled to:
        have it measured again once this round of changes is done."""
        def again():
            parent = self.body.get_parent()
            if parent is not None:
                parent.queue_resize()
            return False
        GLib.idle_add(again)

    def on_monitors(self, *_):
        # a screen was plugged in or taken out: give the compositor a moment
        GLib.timeout_add(600, lambda: (self.reload() if self.on_screen and not self.applying else None, False)[1])

    def reload(self):
        self.later(read_state, self.fill)

    # ----------------------------------------------------------------- showing --
    def fill(self, state):
        widgets.keep_focus(self.body, lambda: self.fill_body(state))

    def fill_body(self, state):
        self.outputs, self.settings, self.suggested, saver_on = state
        for child in self.body.get_children():
            self.body.remove(child)
        self.anchors.clear()
        self.anchors.update(self.night_anchors)
        enabled = [o for o in arranged(self.outputs) if o["enabled"]]      # a cast's screen is not a main screen
        if not self.outputs:
            text = ("wlr-randr is not installed." if not util.which("wlr-randr")
                    else "The compositor did not answer. Display settings work in the KiteOS session.")
            self.body.pack_start(kiteui.empty_state("video-display-symbolic",
                                                    "The screens could not be read", text), False, False, 0)
            self.body.pack_start(self.night.widget, False, False, 0)
            self.body.show_all()
            self.night.show_rows()
            self.remeasure()
            return
        if len(arranged(self.outputs)) >= 2:
            self.body.pack_start(self.arrangement_section(), False, False, 0)
        # the computer's own screens first, a cast's after them
        for out in sorted(self.outputs, key=lambda o: bool(o.get("cast"))):
            title = randr.title(out)
            heading = title if title == out["name"] else "%s (%s)" % (title, out["name"])
            if out.get("cast"):
                heading = "%s (wireless display)" % out["cast"]
                self.body.pack_start(widgets.section(heading, self.cast_card(out)), False, False, 0)
                continue
            if len(self.outputs) == 1:
                heading = "This screen" if title == out["name"] or title.startswith("Headless") else title
            self.body.pack_start(widgets.section(heading, self.output_card(out, len(enabled))), False, False, 0)
        card = kiteui.Card()
        connect = kiteui.pill_button("Connect", compact=True)
        connect.connect("clicked", lambda _b: self.open_cast())
        card.add_row(self.row("wireless", "Show this screen on a TV or a display that can receive it (Super+K)",
                              connect, icon="kite-cast-symbolic"))
        self.body.pack_start(widgets.section("Wireless display", card), False, False, 0)
        if refreshrate.has_fast_screen(self.outputs):
            # Only where a built-in screen is faster than 60 Hz: elsewhere
            # the switch would do nothing.
            card = kiteui.Card()
            card.add_row(self.row("saver_rate", "A fast screen runs at 60 Hz while Battery saver is on, "
                                                "and at its own rate again afterwards",
                                  widgets.switch(saver_on, self.on_saver_rate)))
            self.body.pack_start(widgets.section("Battery", card), False, False, 0)
        found, source, light_on = self.settings.get(LIGHT_KEY) or ([], None, False)
        if found:
            camera = source != "sensor"
            card = kiteui.Card()
            if camera and "sensor" not in dict(found):
                text = ("No light sensor here: the front camera looks at the room's light for a moment at "
                        "sign-in, unlock and wake (its light blinks), and the brightness learns from you")
            elif camera:
                text = ("The front camera looks at the room's light for a moment at sign-in, unlock and "
                        "wake (its light blinks), and the brightness learns from you")
            else:
                text = ("Follows the room's light and learns from the brightness you choose; the sensor is "
                        "only read while the screen is in use")
            card.add_row(self.row("auto_brightness", text,
                                  widgets.switch(light_on, self.on_auto_brightness)))
            if len(found) > 1:
                drop = widgets.dropdown(found, source, self.on_light_source)
                card.add_row(self.row("brightness_source",
                                      "The light sensor follows the room all the time; a camera looks only "
                                      "at sign-in, unlock and wake" if "sensor" in dict(found) else
                                      "The camera looks at the room's light only at sign-in, unlock and wake",
                                      drop))
            buttons = kiteui.Wrap()
            for label, what in ((("Measure now", "measure"),) if camera else ()) + \
                    (("Calibrate", "calibrate"), ("Reset", "reset")):
                button = kiteui.pill_button(label, compact=True)
                button.connect("clicked", lambda _b, what=what: self.brightness_action(what))
                buttons.pack_start(button)
            buttons.set_sensitive(light_on)         # the shell does nothing with them while it is off
            self.light_buttons = buttons
            card.add_row(self.row("brightness_calibrate",
                                  ("Set the brightness you like with the slider, then Calibrate: the whole "
                                   "curve moves to match it%s. Reset forgets what was learnt"
                                   % (", for every light sensor and camera" if len(found) > 1 else "")),
                                  buttons))
            self.body.pack_start(widgets.section("Brightness", card), False, False, 0)
        self.body.pack_start(widgets.note(
            "A change is tried first: if you do not confirm it within 15 seconds, it is undone."),
            False, False, 0)
        self.body.pack_start(self.night.widget, False, False, 0)
        self.body.show_all()
        self.night.show_rows()
        self.remeasure()

    def output_card(self, out, enabled_count):
        card = kiteui.Card()
        name = out["name"]
        section = "output:%s" % name
        first = out is self.outputs[0]

        def row(key, subtitle, control):
            # the first screen's rows are the ones the search jumps to
            return self.row(key, subtitle, control) if first else kiteui.Row(self.row_title(key), subtitle,
                                                                             control=control)

        if not out["enabled"]:
            mirrored = (self.settings.get(name) or "").startswith("mirror")
            card.add_row(kiteui.Row("Switched off" if not mirrored else "Shows the same picture",
                                    "Choose how the screens are used under “Several screens” to use it."))
            return card
        modes = offered_modes(out)
        shown = dict(out, modes=modes)
        mode = randr.current_mode(out)
        if mode is None:
            card.add_row(kiteui.Row("This screen reports no modes", "Its resolution cannot be changed here."))
        else:
            size = (mode["width"], mode["height"])
            sizes = randr.resolutions(shown)
            items = [("%dx%d" % s, "%d × %d" % s) for s in sizes]

            def on_size(value, out=out, shown=shown):
                w, h = (int(n) for n in value.split("x"))
                rates = randr.refresh_rates(shown, w, h)
                self.apply({section: {"mode": randr.mode_value(w, h, rates[0] if rates else None)}})

            drop = widgets.dropdown(items, "%dx%d" % size, on_size, width=220)
            drop.set_sensitive(len(items) > 1)
            card.add_row(row("resolution", "How many pixels the screen shows", drop))

            rates = randr.refresh_rates(shown, *size)
            rate_items = [("%.3f" % r, randr.rate_label(r)) for r in rates]
            current_rate = min(rates, key=lambda r: abs(r - mode["refresh"])) if rates else None

            def on_rate(value, size=size):
                self.apply({section: {"mode": randr.mode_value(size[0], size[1], float(value))}})

            drop = widgets.dropdown(rate_items, "%.3f" % current_rate if current_rate is not None else None,
                                    on_rate, width=220)
            drop.set_sensitive(len(rate_items) > 1)
            card.add_row(row("refresh", "Higher is smoother; lower saves a little battery", drop))

            scales = randr.scale_choices(*size)
            if not any(abs(s - out["scale"]) < 0.01 for s in scales):
                scales = sorted(scales + [out["scale"]])
            drop = widgets.dropdown(scale_items(scales, self.suggested.get(name)), "%.2f" % out["scale"],
                                    lambda value: self.apply({section: {"scale": value.rstrip("0").rstrip(".")}}),
                                    width=220)
            drop.set_sensitive(len(scales) > 1)
            card.add_row(row("scale", "Makes everything on the screen larger", drop))

        if enabled_count >= 2:
            card.add_row(row("main", "Where the taskbar, Start, notifications and the desktop icons are",
                             self.main_control(name)))

        transforms = list(randr.TRANSFORMS)
        if out["transform"] not in dict(transforms):
            transforms.append((out["transform"], out["transform"].capitalize()))
        drop = widgets.dropdown(transforms, out["transform"],
                                lambda value: self.apply({section: {"transform": value}}), width=220)
        card.add_row(row("rotation", "Turn the picture for a screen that stands upright", drop))
        return card

    def cast_card(self, out):
        """A screen the cast made: what it is, nothing to change here."""
        card = kiteui.Card()
        mode = randr.current_mode(out)
        size = "%d × %d over Wi-Fi" % (mode["width"], mode["height"]) if mode else "Over Wi-Fi"
        change = kiteui.pill_button("Open Cast", compact=True)
        change.connect("clicked", lambda _b: self.open_cast())
        card.add_row(kiteui.Row(size, "The cast sets its size. Change how it is used or stop casting in Cast",
                                control=change))
        return card

    @staticmethod
    def open_cast():
        kiteui.run_async(lambda: subprocess.run(["kite-shell-action", "cast"], stdout=subprocess.DEVNULL,
                                                stderr=subprocess.DEVNULL, timeout=5, check=False))

    def arrangement_section(self):
        first, second = arranged(self.outputs)[:2]
        note = self.settings.get(LID_KEY)                    # with the lid closed: what counts when it opens
        where = randr.arrangement_choice(*arrange.behind_the_lid((first, second), self.settings, note))
        extended = where in randr.SIDES
        drop = widgets.dropdown([item for item in randr.arrangement_items(first, second)
                                 if not (note and item[0] == "first-only")], "extend" if extended else where,
                                self.on_arrangement)
        card = kiteui.Card()
        card.add_row(self.row("arrangement",
                              "How %s is used beside %s" % (randr.title(second), randr.title(first)),
                              drop, icon="video-display-symbolic"))
        if extended:
            card.add_row(self.row("place", "1 is %s, 2 is %s. Choose where 2 is." % (
                "the built-in screen" if randr.is_internal(first["name"]) else randr.title(first),
                randr.title(second))))
            shown = Gtk.ListBoxRow(activatable=False, selectable=False, can_focus=False)
            shown.add(screenplace.picture(first, second, where, self.on_arrangement))
            shown.get_child().set_margin_top(14)
            shown.get_child().set_margin_bottom(16)
            card.add_row(shown)
        note = "Super+P changes this from anywhere."
        if len(arranged(self.outputs)) > 2:
            note = "Only the first two screens are arranged here. " + note
        return widgets.section("More than one screen", card, widgets.note(note))

    def main_control(self, name):
        if name == main_output(self.outputs, self.settings.get(MAIN_KEY), self.settings.get(ORDER_KEY)):
            return kiteui.label("Main screen", "kite-tag", "accent")
        make = kiteui.pill_button("Make this my main screen", compact=True)
        make.connect("clicked", lambda _b: self.make_main(name))
        return make

    # ----------------------------------------------------------------- changes --
    def make_main(self, name):
        """Saved at once, no keep-or-go-back question: the shell simply moves."""
        self.save(lambda: util.wf_set(MAIN_SETTING[0], MAIN_SETTING[1], name),
                  then=lambda: self.applying or self.reload())

    @staticmethod
    def light_sources():
        """What this computer can measure light with, as [(value, label)]:
        the light sensor first, then every camera by name; [] = no automatic
        brightness. Sysfs only."""
        try:
            from kiteshell import autobright, camlight
        except ImportError:
            return []
        found = [("sensor", "Light sensor")] if autobright.has_sensor() else []
        return found + [("%s:%s" % (autobright.CAMERA, name), name) for name, _dev in camlight.named_cameras()]

    @staticmethod
    def light_source(found):
        """The source in use, as the shell chooses it."""
        from kiteshell import autobright, camlight
        values = {autobright.SOURCE_KEY: util.wf_get("kite-shell", autobright.SOURCE_KEY)}
        names = [label for value, label in found if value != "sensor"]

        def facing():
            dev = camlight.find_camera()
            return next((name for name, d in camlight.named_cameras() if d == dev), None)
        return autobright.source_for(values, "sensor" in dict(found), names, facing)

    def on_light_source(self, value):
        """Saved for this account; the shell switches at once, and the page
        is built again for the other source's words and buttons."""
        self.save(lambda: util.wf_set("kite-shell", "auto_brightness_source", value),
                  then=lambda: self.applying or self.reload())

    @staticmethod
    def brightness_action(what):
        """The shell does it (it holds the light reading)."""
        kiteui.run_async(lambda: subprocess.run(["kite-shell-action", "auto-brightness", what],
                                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                timeout=5, check=False))

    def on_auto_brightness(self, on):
        self.light_buttons.set_sensitive(on)
        self.save(lambda: util.wf_set("kite-shell", "auto_brightness", "true" if on else "false"))

    def on_saver_rate(self, on):
        """Saved for this account; the screen follows at once if Battery
        saver is on now (kite-refresh does the change and ends)."""
        def work():
            refreshrate.set_enabled(on)
            helper = os.environ.get("KITE_REFRESH", "/usr/lib/kite/desktop/kite-refresh")
            if os.access(helper, os.X_OK):
                subprocess.run([helper, "auto"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        self.save(work, then=lambda: self.applying or self.reload())

    def on_arrangement(self, where):
        """WHERE: a line of the list, or a place in the picture."""
        first, second = arranged(self.outputs)[:2]
        if self.applying:
            return
        kiteui.run_async(lambda: arrange.plan(first, second, arrange.side(second) if where == "extend" else where,
                                              self.settings),
                         lambda found: self.apply(*found), self.failed)

    def apply(self, changes, follow=None):
        if self.applying:
            return
        self.applying = True
        found = arranged(self.outputs)[:2]
        if follow is None and arrange.CHOSEN not in changes and len(found) == 2:
            follow = arrange.together(found[0], found[1], self.settings)    # another size: they touch again
        kiteui.run_async(lambda: arrange.apply(changes, follow), self.applied, self.failed)

    def failed(self, error):
        """The screens stay as they are: show that, and say why."""
        self.applying = False
        if self.on_screen:
            self.reload()
            kiteui.message(self.window, "The display settings could not be changed", str(error), error=True)

    def applied(self, before):
        """The change is on screen: ask whether it stays."""
        changed = any(section.startswith("output:") for section in before or ())     # a note alone moves no screen
        keep = not changed or widgets.keep_or_revert(
            self.window, "Keep these display settings?",
            "The display goes back to how it was in %d seconds.", seconds=15,
            keep="Keep", revert="Go back")
        if keep:
            self.applying = False
            if self.on_screen:
                self.reload()
            return
        kiteui.run_async(lambda: arrange.apply(before), self.reverted, lambda e: self.reverted(None))

    def reverted(self, _before):
        self.applying = False
        if self.on_screen:
            self.reload()
