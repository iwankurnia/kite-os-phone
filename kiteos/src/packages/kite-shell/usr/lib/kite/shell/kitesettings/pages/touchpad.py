"""Settings > Mouse and touchpad: tap to click, scrolling and its speed, pointer speed,
how the touchpad scrolls and clicks, the touchpad off while a mouse is
plugged in, pointer precision, and (with the compositor's follow-focus
plug-in) focus that follows the mouse.

What is shown follows what the computer has (a laptop's touchpad, a mouse);
a desktop without either gets a short note. Choices go through
`kite-shell-config set input ...`; Wayfire applies them at once. The option
names are those of /usr/share/wayfire/metadata/input.xml.
"""
import glob
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import sysinfo, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

BOOLS = {"tap_to_click": True, "natural_scroll": True, "disable_touchpad_while_typing": True,
         "mouse_natural_scroll": False, "left_handed_mode": False, "disable_touchpad_while_mouse": False}
SPEEDS = ("touchpad_cursor_speed", "mouse_cursor_speed")
# How far two fingers scroll a page, times libinput's own (Wayfire's
# touchpad_scroll_speed, 1 by default); added for the owner, who found
# 0.6 right once phone windows scrolled at his fingers' pace (2026-12-11).
SCROLL_SPEED = "touchpad_scroll_speed"
SCROLL_RANGE = (0.2, 2.0, 0.1, 1.0)     # low, high, step, default
# libinput's choices as Wayfire names them; "default" (libinput's own) is
# shown as what most touchpads do by default.
SCROLL_METHODS = (("two-finger", "Two fingers"), ("edge", "Along the right edge"))
CLICK_METHODS = (("button-areas", "Bottom corners"), ("clickfinger", "Two or three fingers"))
METHOD_DEFAULTS = {"scroll_method": "two-finger", "click_method": "button-areas"}
FOLLOW_FOCUS = "follow-focus"           # a Wayfire plug-in (not in Debian's wayfire 0.9)


def plugin_installed(name):
    pattern = os.environ.get("KITE_WAYFIRE_PLUGINS", "/usr/lib/*/wayfire")
    return any(os.path.isfile(os.path.join(d, "lib%s.so" % name)) for d in glob.glob(pattern))


def method_shown(option, value):
    """The choice the list shows for a method setting ("default" and unknown
    values as the usual default)."""
    choices = dict(SCROLL_METHODS if option == "scroll_method" else CLICK_METHODS)
    return value if value in choices else METHOD_DEFAULTS[option]


def number(text, default):
    try:
        return float(text or default)
    except ValueError:
        return default


def gather():
    names = (*BOOLS, *SPEEDS, SCROLL_SPEED, *METHOD_DEFAULTS, "mouse_accel_profile")
    have = {name: value for (_section, name), value in util.wf_read(*[("input", name) for name in names]).items()}
    values = {name: util.truthy(have[name], default) for name, default in BOOLS.items()}
    for name in SPEEDS:
        values[name] = number(have[name], 0.0)
    values[SCROLL_SPEED] = number(have[SCROLL_SPEED], SCROLL_RANGE[3])
    for name in METHOD_DEFAULTS:
        values[name] = method_shown(name, have[name])
    values["precision"] = (have["mouse_accel_profile"] or "default") != "flat"
    values["follow_focus"] = None
    if plugin_installed(FOLLOW_FOCUS):
        rc, out = util.run([util.shell_config(), "plugin", "list"])
        values["follow_focus"] = rc == 0 and FOLLOW_FOCUS in out.split()
    values["devices"] = sysinfo.pointing_devices()
    return values


def speed_words(value):
    """-1 .. 1 as the 0 to 100 % scale people see."""
    return "%d %%" % round((value + 1) * 50)


def scroll_words(value):
    """The scrolling speed as a share of the usual: 0.6 -> "60 %"."""
    return "%d %%" % round(value * 100)


class Page(BasePage):
    id = "touchpad"
    title = "Mouse and touchpad"
    icon = "input-touchpad-symbolic"
    keywords = ("touchpad", "trackpad", "mouse", "tap", "click", "scroll", "natural", "pointer", "speed",
                "left-handed", "left handed", "cursor", "precision", "acceleration", "focus follows mouse")
    rows = (("tap", "Tap to click", "touchpad tap"),
            ("touch-scroll", "Natural scrolling", "touchpad reverse scroll direction"),
            ("typing", "Pause while typing", "touchpad palm disable"),
            ("touch-speed", "Touchpad pointer speed", "touchpad cursor"),
            ("touch-scroll-speed", "Scrolling speed", "touchpad scroll fast slow two finger"),
            ("scroll-method", "Scroll with", "touchpad two finger edge scrolling method"),
            ("click-method", "Right-click with", "touchpad click method corner areas clickfinger two fingers"),
            ("touch-off", "Turn off the touchpad when a mouse is connected", "touchpad disable mouse plugged"),
            ("mouse-scroll", "Natural scrolling (mouse)", "mouse wheel reverse"),
            ("mouse-speed", "Mouse pointer speed", "mouse cursor"),
            ("precision", "Enhance pointer precision", "mouse acceleration accel profile flat adaptive"),
            ("follow-focus", "Activate a window by hovering over it", "focus follows mouse hover sloppy"),
            ("left-handed", "Left-handed", "buttons swap"))

    def build(self):
        self.switches = {}
        self.sliders = {}
        self.value_labels = {}

        touch = kiteui.Card()
        touch.add_row(self.switch_row("tap", "tap_to_click", "A light tap counts as a click"))
        touch.add_row(self.switch_row("touch-scroll", "natural_scroll", "Content follows your fingers, as on a phone",
                                      "Natural scrolling"))
        touch.add_row(self.switch_row("typing", "disable_touchpad_while_typing",
                                      "Stops the pointer jumping while you type", "Pause while typing"))
        touch.add_row(self.slider_row("touch-speed", "touchpad_cursor_speed", "How far the pointer moves",
                                      "Pointer speed"))
        low, high, step, usual = SCROLL_RANGE
        self.scroll_slider = widgets.slider(low, high, step, usual, self.set_scroll_speed, settle_ms=250, width=200,
                                            on_move=lambda v: self.scroll_label.set_text(scroll_words(v)))
        self.scroll_label = widgets.value_label(scroll_words(usual))
        self.scroll_label.set_size_request(48, -1)
        touch.add_row(self.row("touch-scroll-speed", "How far two fingers move a page",
                               widgets.buttons(self.scroll_slider, self.scroll_label), title="Scrolling speed"))
        self.drops = {}
        touch.add_row(self.drop_row("scroll-method", "scroll_method", SCROLL_METHODS, "How you scroll a page"))
        touch.add_row(self.drop_row("click-method", "click_method", CLICK_METHODS,
                                    "Press the bottom right corner, or click with two fingers"))
        touch.add_row(self.switch_row("touch-off", "disable_touchpad_while_mouse",
                                      "It comes back on when the mouse is unplugged"))
        self.touch_section = widgets.section("Touchpad", touch)

        mouse = kiteui.Card()
        mouse.add_row(self.switch_row("mouse-scroll", "mouse_natural_scroll", "The wheel moves the content, not the view",
                                      "Natural scrolling"))
        mouse.add_row(self.slider_row("mouse-speed", "mouse_cursor_speed", "How far the pointer moves", "Pointer speed"))
        self.precision = widgets.switch(True, self.on_precision)
        mouse.add_row(self.row("precision", "A quick movement takes the pointer further than a slow one",
                               self.precision))
        self.mouse_section = widgets.section("Mouse", mouse)

        both = kiteui.Card()
        both.add_row(self.switch_row("left-handed", "left_handed_mode", "The left and right buttons swap places"))
        self.follow = widgets.switch(False, self.on_follow_focus)
        self.follow_row = both.add_row(self.row("follow-focus", "The window under the pointer takes the "
                                                "keyboard, without a click", self.follow))
        self.both_section = widgets.section("Buttons", both)

        self.empty = Gtk.Box()
        self.empty.pack_start(kiteui.empty_state("input-mouse-symbolic", "No mouse or touchpad found",
                                                 "Plug in a mouse and its settings appear here."),
                              True, True, 0)
        for part in (self.touch_section, self.mouse_section, self.both_section, self.empty):
            widgets.show(part, False)
        return widgets.column(self.empty, self.touch_section, self.mouse_section, self.both_section)

    def switch_row(self, key, option, subtitle, title=None):
        switch = widgets.switch(BOOLS[option], lambda on: self.set_option(option, "true" if on else "false"))
        self.switches[option] = switch
        return self.row(key, subtitle, switch, title=title)

    def slider_row(self, key, option, subtitle, title=None):
        label = widgets.value_label(speed_words(0.0))
        slider = widgets.slider(-1.0, 1.0, 0.1, 0.0, lambda v: self.set_speed(option, v), settle_ms=250,
                                width=200, on_move=lambda v: label.set_text(speed_words(v)))
        label.set_size_request(48, -1)
        self.sliders[option] = slider
        self.value_labels[option] = label
        return self.row(key, subtitle, widgets.buttons(slider, label), title=title)

    def drop_row(self, key, option, items, subtitle):
        drop = widgets.dropdown(items, METHOD_DEFAULTS[option],
                                lambda value: self.set_option(option, value))
        self.drops[option] = drop
        return self.row(key, subtitle, drop)

    def shown(self):
        self.reread()

    def reread(self):
        self.later(gather, self.fill)

    def fill(self, values):
        for option, switch in self.switches.items():
            switch.set_quietly(values[option])
        for option, slider in self.sliders.items():
            widgets.set_quietly(slider, lambda s=slider, o=option: s.set_value(values[o]))
            self.value_labels[option].set_text(speed_words(values[option]))
        widgets.set_quietly(self.scroll_slider, lambda: self.scroll_slider.set_value(values[SCROLL_SPEED]))
        self.scroll_label.set_text(scroll_words(values[SCROLL_SPEED]))
        for option, drop in self.drops.items():
            drop.set_quietly(values[option])
        self.precision.set_quietly(values["precision"])
        if values["follow_focus"] is not None:
            self.follow.set_quietly(values["follow_focus"])
        have = values["devices"]
        touchpad, mouse = have["touchpad"], have["mouse"]
        widgets.show(self.touch_section, touchpad)
        widgets.show(self.mouse_section, mouse)
        widgets.show(self.both_section, touchpad or mouse)
        widgets.show(self.empty, not (touchpad or mouse))
        widgets.show(self.follow_row, values["follow_focus"] is not None)

    def set_option(self, option, value):
        self.save(lambda: util.wf_set("input", option, value))

    def on_precision(self, on):
        self.save(lambda: util.wf_set("input", "mouse_accel_profile", "adaptive" if on else "flat"))

    def on_follow_focus(self, on):
        self.save(lambda: util.run([util.shell_config(), "plugin", "on" if on else "off", FOLLOW_FOCUS])[0] == 0)

    def set_scroll_speed(self, value):
        self.save(lambda: util.wf_set("input", SCROLL_SPEED, round(value, 2)))

    def set_speed(self, option, value):
        self.save(lambda: util.wf_set("input", option, round(value, 2)))
