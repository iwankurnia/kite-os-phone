"""The setup app: the frame, the pages in order, what is remembered, and
the corners (accessibility, the on-screen keyboard, the network, the
battery, the power button).

Waits for events only: NetworkManager's and UPower's D-Bus signals, the
tablet-mode switch, clicks and keys. The slow reads (the language lists,
what hardware is there, nmcli) run in threads. Nothing is left running
after setup: greetd ends the app when it opens the desktop.
"""
import os
import pwd
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import kiteui as ui  # noqa: E402

from . import hardware, helper, net, pages, state, view, world  # noqa: E402

RESTARTS = 3                # layout changes (restarts of setup) at most ...
RESTART_WINDOW = 30         # ... in this many seconds (greetd's start limit is 5 in 30 s)
EXTRA_PACKAGES = [p for p, _n, _w, _i in pages.EXTRAS]


class Setup:
    def __init__(self, window, quit=None, events=True):
        """WINDOW: a Gtk.Window (cage, full screen) or an off-screen one
        (tests); QUIT(): end the app (greetd starts it again); EVENTS: listen
        to the system (D-Bus, the tablet switch): off in tests."""
        self.window = window
        self.quit = quit or Gtk.main_quit
        self.events = events
        self.root = os.environ.get("KITE_SETUP_WORLD", "/")
        self.state = state.load()
        self.countries = world.countries(self.root)
        self.zones = world.zone_table(self.root)
        self.chassis = world.chassis(self.root)
        self.locales = None             # {LANG: (language, territory)} once read
        self.layouts = None
        self.zone_labels = {}
        self.hardware = None
        self.installed_extras = set()
        self.waiting = {"locales": [], "hardware": []}
        self.net_props = {}
        self.online = False
        self.current = None
        self.restarting = False
        self.password = None            # the new account's, in memory only (never in state.json)
        background = None
        try:
            from kitelock import loginconf
            background = loginconf.background()
        except Exception:                       # noqa: BLE001 - a plain colour then
            pass
        self.frame = view.Frame(os.environ.get("KITE_SETUP_BACKGROUND", background),
                                self.on_back, self.on_skip, self.on_primary)
        window.add(self.frame)
        self.pages = [cls(self) for cls in pages.PAGES]
        self.by_id = {p.id: p for p in self.pages}
        self.widgets = {}
        self.build_corners()
        window.connect("key-press-event", self.on_key)

    # ---------------------------------------------------------- start --
    def start(self):
        ui.run_async(self.read_lists, lambda r: self.ready("locales", r))
        ui.run_async(self.read_hardware, lambda r: self.ready("hardware", r))
        if self.events:
            self.watch_system()
        page = self.state.get("page") or "region"
        if page not in self.by_id or page == "ready" and not self.state.get("account_made"):
            page = "region"
        self.go(page, animate=False, resume=True)

    def read_lists(self):
        zones = {z: world.zone_label(z) for z in world.all_zones(self.root)}
        return world.locale_labels(self.root), world.layouts(self.root), zones

    def read_hardware(self):
        found = hardware.survey()
        dpkg = os.environ.get("KITE_SETUP_DPKG", "dpkg-query")
        return found, hardware.installed(EXTRA_PACKAGES, dpkg)

    def ready(self, what, result):
        if what == "locales":
            self.locales, self.layouts, self.zone_labels = result
        else:
            self.hardware, self.installed_extras = result
        callbacks, self.waiting[what] = self.waiting[what], []
        for callback in callbacks:
            callback()

    def when_ready(self, what, callback):
        if (self.locales if what == "locales" else self.hardware) is not None:
            callback()
        else:
            self.waiting[what].append(callback)

    def save(self, **changes):
        for key, value in changes.items():
            if value is None:
                self.state.pop(key, None)
            else:
                self.state[key] = value
        state.save(self.state)

    def guess_country(self):
        zone = world.current_zone(self.root)
        code = world.country_of_zone(zone, self.root) if zone else None
        if code in self.countries:
            return code
        layout = (world.keyboard_file(self.root).get("XKBLAYOUT") or "").split(",")[0].upper()
        if layout in self.countries and layout != "US":
            return layout
        return "GB"

    def user_names(self):
        try:
            return {p.pw_name for p in pwd.getpwall()}
        except Exception:                       # noqa: BLE001
            return set()

    def look_network(self):
        return net.look()

    # ---------------------------------------------------------- pages --
    def wanted(self, page):
        if page.id == "language":
            return True
        return page.wanted()

    def go(self, page_id, animate=True, resume=False):
        page = self.by_id[page_id]
        if resume and not self.wanted(page):
            # a page that no longer applies (offline now): the next one that does
            index = self.pages.index(page)
            page = next((p for p in self.pages[index:] if self.wanted(p)), self.by_id["ready"])
        if self.current is not None and self.current is not page:
            self.current.leave()
        self.current = page
        if page.id not in self.widgets:
            self.widgets[page.id] = page.build()
        self.frame.say(None)
        self.frame.set_busy(None)
        self.frame.show_page(page, self.widgets[page.id], animate)
        self.frame.set_buttons(**page.buttons())
        if page.id != "ready" or self.state.get("page") != "ready":
            self.save(page=page.id)
        page.enter()
        self.frame.set_buttons(**page.buttons())
        target = page.focus()
        if target is not None:
            GLib.idle_add(lambda: (target.get_mapped() and target.grab_focus(), False)[1])

    def forward(self):
        index = self.pages.index(self.current)
        for page in self.pages[index + 1:]:
            if self.wanted(page):
                if page.id in ("signin", "extras") and self.hardware is None:
                    # the hardware survey is not back yet: ask again when it is
                    self.frame.set_busy("One moment…")
                    self.when_ready("hardware", self.forward)
                    return
                self.go(page.id)
                return

    def backward(self):
        index = self.pages.index(self.current)
        for page in reversed(self.pages[:index]):
            if self.wanted(page) and page.id != "ready":
                self.go(page.id)
                return

    def on_primary(self):
        if self.current is not None and self.frame.primary.get_visible() and self.frame.primary.get_sensitive():
            self.current.on_primary()

    def on_skip(self):
        if self.current is not None:
            self.current.on_skip()

    def on_back(self):
        if self.current is not None:
            self.current.on_back()

    def on_key(self, _window, event):
        if self.keyboard_panel is not None and self.keyboard_on and not event.is_modifier:
            self.show_keyboard(False)
        if event.keyval == Gdk.KEY_Escape and getattr(self.current, "choosing", None):
            focus = self.window.get_focus()
            if not (isinstance(focus, Gtk.Entry) and focus.get_text()):     # Escape empties the search box first
                self.current.on_back()
                return True
        return False

    # ------------------------------------------------- keyboard layout --
    def change_keyboard(self, layouts):
        self.frame.set_busy("Changing the layout…")

        def done(rc, lines):
            if rc != 0:
                self.frame.set_busy(None)
                self.frame.say(helper.words(lines))
                return
            self.save(layouts=layouts, page="keyboard")
            self.restart_soon()
        helper.call(["keyboard", ",".join(layouts)], done=done)

    def restart_soon(self):
        """Quit so that greetd starts setup again with the new layout, but
        never more than RESTARTS times in RESTART_WINDOW seconds."""
        now = time.time()
        recent = [t for t in self.state.get("restarts", []) if now - t < RESTART_WINDOW]
        wait = 0
        if len(recent) >= RESTARTS:
            wait = int(RESTART_WINDOW - (now - recent[0])) + 1
        self.save(restarts=(recent + [now + wait])[-RESTARTS:])
        self.restarting = True
        if wait:
            GLib.timeout_add_seconds(wait, lambda: (self.quit(), False)[1])
        else:
            GLib.idle_add(lambda: (self.quit(), False)[1])

    # ------------------------------------------------------- the end --
    def finished(self):
        self.save(page="ready", finished=True)

    # ------------------------------------------------------ corners --
    def build_corners(self):
        frame = self.frame
        # bottom left: Accessibility (larger text, high contrast), Keyboard
        menu = Gtk.Popover()
        box = view.vbox(spacing=4)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        box.set_margin_start(12)
        box.set_margin_end(12)
        self.large = Gtk.Switch()
        self.contrast = Gtk.Switch()
        for switch, words in ((self.large, "Larger text"), (self.contrast, "High contrast")):
            row = Gtk.Box(spacing=24)
            row.pack_start(view.label(words), True, True, 0)
            row.pack_end(switch, False, False, 0)
            box.pack_start(row, False, False, 4)
        self.large.connect("notify::active", lambda s, _p: self.set_large(s.get_active()))
        self.contrast.connect("notify::active", lambda s, _p: self.set_contrast(s.get_active()))
        box.show_all()
        menu.add(box)
        frame.left.pack_start(frame.corner_button(["preferences-desktop-accessibility-symbolic"], "Accessibility",
                                                  menu=menu), False, False, 0)
        self.keyboard_button = frame.corner_button(["input-keyboard-symbolic"], "Keyboard", toggle=True)
        self.keyboard_button.connect("toggled", lambda b: self.show_keyboard(b.get_active()))
        frame.left.pack_start(self.keyboard_button, False, False, 0)
        self.keyboard_panel = None
        self.keyboard_on = False
        # bottom right: network, battery, power
        self.network_chip = frame.status_chip()
        self.battery_chip = frame.status_chip()
        frame.right.pack_start(self.network_chip, False, False, 0)
        frame.right.pack_start(self.battery_chip, False, False, 0)
        power = Gtk.Popover()
        self.power_box = view.vbox(spacing=2)
        for m in ("top", "bottom", "start", "end"):
            getattr(self.power_box, "set_margin_" + m)(6)
        power.add(self.power_box)
        self.power_button = frame.corner_button(["system-shutdown-symbolic"], None, menu=power)
        self.power_button.get_accessible().set_name("Power")
        self.power_button.set_tooltip_text("Sleep, restart or shut down")
        frame.right.pack_start(self.power_button, False, False, 0)

    def set_large(self, on):
        settings = Gtk.Settings.get_default()
        if settings is not None:
            if not hasattr(self, "dpi"):
                self.dpi = settings.get_property("gtk-xft-dpi")
                self.dpi = self.dpi if self.dpi > 0 else 96 * 1024
            settings.set_property("gtk-xft-dpi", round(self.dpi * 1.25) if on else self.dpi)    # as the login page

    def set_contrast(self, on):
        settings = Gtk.Settings.get_default()
        if settings is None:
            return
        if not hasattr(self, "theme_before"):
            self.theme_before = settings.get_property("gtk-theme-name")
        settings.set_property("gtk-theme-name", "HighContrast" if on else self.theme_before)

    def show_keyboard(self, on):
        if on and self.keyboard_panel is None:
            try:
                from kitelock import keyboard
                panel = keyboard.Panel(Gtk.Entry(), person=False)
                panel.board.send = FocusSend(self.window)
                self.frame.add_keyboard(panel)
                width, height = self.frame.size
                if width:
                    panel.fit(width, height)
                self.keyboard_panel = panel
            except Exception as e:              # noqa: BLE001 - no keyboard, setup still works
                print("kite-setup: on-screen keyboard: %s" % e)
                return
        self.keyboard_on = bool(on)
        if self.keyboard_panel is not None:
            self.frame.place_keyboard(self.keyboard_on)
        if self.keyboard_button.get_active() != self.keyboard_on:
            self.keyboard_button.set_active(self.keyboard_on)

    def watch_system(self):
        try:
            from kitelock import keyboard, system
        except Exception as e:                  # noqa: BLE001
            print("kite-setup: %s" % e)
            return

        class NetWatch(system.Network):
            def _tell(inner):                   # noqa: N805 - the raw state, not just words
                props = {}
                if inner.proxy.get_name_owner():
                    for name in ("State", "PrimaryConnectionType", "Connectivity"):
                        value = inner.proxy.get_cached_property(name)
                        if value is not None:
                            props[name] = value.unpack()
                inner.changed(props)
        self.netwatch = NetWatch(self.on_net)
        self.netwatch.start()
        self.battery = system.Battery(self.on_battery)
        self.battery.start()
        for action, icon, words in (("sleep", "weather-clear-night-symbolic", "Sleep"),
                                    ("restart", "view-refresh-symbolic", "Restart"),
                                    ("shutdown", "system-shutdown-symbolic", "Shut down")):
            system.can(action, lambda ok, a=action, i=icon, w=words: ok and self.add_power(a, i, w))
        try:
            self.keyboard_mode = keyboard.Mode()
            if self.keyboard_mode.start(self.show_keyboard):
                self.show_keyboard(True)
        except Exception as e:                  # noqa: BLE001 - the button still works
            print("kite-setup: keyboard mode: %s" % e)

    def add_power(self, action, icon, words):
        button = ui.pill_button(words, icon=icon, flat=True)
        button.get_child().set_halign(Gtk.Align.START)
        button.connect("clicked", lambda _b: self.power(action))
        self.power_box.pack_start(button, False, False, 0)
        button.show_all()

    def power(self, action):
        from kitelock import system
        system.do(action, lambda error: error and self.frame.say("That did not work: %s" % error))

    def on_net(self, props):
        before = (self.net_props.get("State"), self.net_props.get("PrimaryConnectionType"))
        self.net_props = props or {}
        changed = before != (self.net_props.get("State"), self.net_props.get("PrimaryConnectionType"))
        state_ = int(self.net_props.get("State", 0) or 0)
        self.online = state_ >= 60
        try:
            from kitelock import system
            shown = system.network_text(self.net_props)
        except Exception:                       # noqa: BLE001
            shown = None
        chip = self.network_chip
        if shown is None:
            chip.hide()
        else:
            chip.image.set_from_icon_name(shown[0], Gtk.IconSize.BUTTON)
            chip.image.show()
            chip.get_accessible().set_name(shown[1])
            chip.show()
        page = self.current
        if changed and page is not None and hasattr(page, "net_changed"):
            page.net_changed()
        if page is not None:
            self.frame.set_buttons(**page.buttons())

    def on_battery(self, info):
        chip = self.battery_chip
        if info is None:
            chip.hide()
            return
        percent, _charging, icon = info
        chip.image.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
        chip.image.show()
        chip.words.set_text("%d %%" % percent)
        chip.words.show()
        chip.show()


class FocusSend:
    """The on-screen keyboard's keys go to the text box that has the focus."""

    def __init__(self, window):
        self.window = window

    def target(self):
        from kitelock import keyboard
        focus = self.window.get_focus()
        return keyboard.EntrySend(focus) if isinstance(focus, Gtk.Entry) else None

    def commit_text(self, text):
        send = self.target()
        return send.commit_text(text) if send else False

    def tap(self, name):
        send = self.target()
        return send.tap(name) if send else False

    def press(self, name):
        return True

    def release(self, name):
        return self.tap(name)
