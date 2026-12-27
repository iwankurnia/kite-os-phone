"""The right shade: Quick settings. Brightness and volume, the tiles, the power
mode, the battery, what is playing. The second half of the Wi-Fi and
Bluetooth tiles opens their page inside the shade; Back returns from it.

The sliders move by how far the finger goes (the kit's Slider) and set the
value at most every 40 ms; the tiles answer in the same frame."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kitemobile as km  # noqa: E402
from kitemobile.haptics import haptic  # noqa: E402
from phonesettings.words import phone_words  # noqa: E402

from . import device, look, tiles  # noqa: E402
from .media import MediaCard  # noqa: E402
from .noteshade import words  # noqa: E402
from .radios import Wifi  # noqa: E402
from .surface import Surface  # noqa: E402


class Level(Gtk.Box):
    """A symbol, a slider and what belongs to it, in a line from margin to
    margin: 24, 8, the knob's way, 8, the button's symbol. SOURCE is
    kiteshell.media's volume() or brightness()."""

    def __init__(self, name, source, icon, end=None, least=0):
        super().__init__(spacing=0)
        self.source, self.busy, self.due, self.least = source, False, 0, least
        self.image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
        self.image.set_pixel_size(24)
        self.pack_start(self.image, False, False, 0)
        self.slider = km.Slider(0, least, 100, 1, self._moved, name)
        self.slider.set_margin_start(20)        # the knob stands out 12 over the line's ends
        self.slider.set_margin_end(12)
        self.pack_start(self.slider, True, True, 0)
        if end is not None:
            self.pack_end(end, False, False, 0)
        self.handler = 0

    def follow(self, on):
        """Listen while the shade is on the screen (the volume watch is a process)."""
        if on and not self.handler:
            self.handler = self.source.connect("changed", lambda *_a: self.show_level())
            self.show_level()
        elif not on and self.handler:
            self.source.disconnect(self.handler)
            self.handler = 0

    def show_level(self):
        self.set_sensitive(bool(self.source.available))
        if self.due or self.slider.get_state_flags() & Gtk.StateFlags.ACTIVE:
            return                              # the finger knows better
        self.busy = True
        self.slider.set_value(0 if self.source.muted else self.source.percent)
        self.busy = False

    def _moved(self, _value):
        if not self.busy and not self.due:
            self.due = GLib.timeout_add(40, self._send)

    def _send(self):
        self.due = 0
        value = int(self.slider.get_value())
        if self.source.muted and value > 0:     # (brightness is never muted)
            self.source.toggle_mute()
        self.source.set_percent(value)
        return False


class Tile(Gtk.Box):
    """One tile with its name under it; the ones with a page have two halves."""

    def __init__(self, shade, name):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.shade, self.name = shade, name
        self.shown = None
        self.frame = Gtk.Box()
        self.frame.get_style_context().add_class("ms-tile")
        self.main = Gtk.Button()
        self.image = Gtk.Image()
        self.main.add(self.image)
        self.main.set_focus_on_click(False)
        self.main.connect("clicked", lambda *_a: shade.press(name))
        km.on_long_press(self.main, lambda: shade.settings_of(name))
        self.frame.pack_start(self.main, True, True, 0)
        if name in tiles.PAGES:
            more = Gtk.Button()
            more.get_style_context().add_class("ms-split")
            arrow = Gtk.Image.new_from_icon_name("pan-end-symbolic", Gtk.IconSize.MENU)
            arrow.set_pixel_size(16)
            more.add(arrow)
            more.set_size_request(48, -1)
            more.get_accessible().set_name("Choose a Wi-Fi network" if name == "wifi" else "Choose a Bluetooth device")
            more.connect("clicked", lambda *_a: shade.open_page(name))
            self.frame.pack_end(more, False, False, 0)
        self.pack_start(self.frame, False, False, 0)
        self.label = km.Label("", "ms-tile-name", xalign=0.5, lines=1)
        self.label.set_max_width_chars(1)       # a long name never makes its column wider
        self.label.set_hexpand(True)
        self.label.set_attributes(None)         # one line: its own height, not that of a line in a text
        self.pack_start(self.label, False, False, 0)
        self.refresh()

    def refresh(self):
        face = self.shade.device.face(self.name)
        if face == self.shown:
            return
        self.shown = face
        self.image.set_from_icon_name(face["icon"], Gtk.IconSize.BUTTON)
        self.image.set_pixel_size(24)
        context = self.frame.get_style_context()
        (context.add_class if face["on"] else context.remove_class)("on")
        self.frame.set_sensitive(face["here"])
        self.label.set_text(face["words"])
        state = "on" if face["on"] else ("not available" if not face["here"] else "off")
        text = tiles.NAMES[self.name]
        if face["words"] not in (text, "Aeroplane"):
            text += ", " + face["words"]
        self.main.get_accessible().set_name("%s, %s" % (text, state))


class QuickShade(Surface):
    def __init__(self, shell):
        super().__init__(shell, "kite-quick-settings", "shade_right", keys=True)
        self.device = shell.device
        context = self.get_style_context()
        context.add_class("ms-shade")
        look.backdrop().follow(self)
        self.page = None
        self.tiles = []
        self.editing = False
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE, homogeneous=False)
        self.kite_phone.base.pack_start(self.stack, True, True, 0)
        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.scroller = look.scroller(self.column)
        first = self.first = Gtk.Overlay()
        first.add(self.scroller)
        self.veil = look.Veil(self.scroller, "shade")
        first.add_overlay(self.veil)
        first.set_overlay_pass_through(self.veil, True)
        self.foot_veil = look.Veil(self.scroller, "shade", foot=True)
        first.add_overlay(self.foot_veil)
        first.set_overlay_pass_through(self.foot_veil, True)
        self.stack.add_named(first, "first")
        self.card = look.Glass("card", 24)
        self.column.pack_start(self.card, False, False, 0)
        self._build_card()
        self.media = MediaCard(shell)
        self.column.pack_start(self.media, False, False, 0)
        self.kite_phone.on_fit.append(self._fit)
        self.device.listeners.append(self.refresh)
        self._fit()
        self.kite_phone.base.show_all()
        self.refresh()

    def ground(self, cr):
        look.backdrop().paint(cr, 0, 0)
        look.tint(cr, "shade")

    def _fit(self):
        top, right, bottom, left = self.get_insets()
        self.column.set_margin_top(top + 16)
        self.veil.cover(top)
        self.foot_veil.cover(bottom)
        self.column.set_margin_bottom(bottom + 16)
        self.column.set_margin_start(max(16 + left, look.output()[1] - 456))    # on its side: the right part
        self.column.set_margin_end(16 + right)
        if self.page is not None:
            self.page.fit(top, bottom)

    def _build_card(self):
        for child in self.card.get_children():
            child.destroy()
        levels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        levels.set_margin_start(16)
        levels.set_margin_end(4)                # a symbol of 24 in a button of 48 ends 16 from the edge
        levels.set_margin_top(12)
        levels.set_margin_bottom(4)
        self.auto = km.IconButton("kite-brightness-auto-symbolic", "Automatic brightness", self._auto, size=24)
        self.output = km.IconButton("pan-end-symbolic", "Where sound comes out", self.choose_output, size=20)
        for button in (self.auto, self.output):
            button.get_style_context().add_class("ms-plain")
        self.auto.get_style_context().add_class("ms-in-line")
        self.light = Level("Brightness", self.device.light(), "display-brightness-symbolic", self.auto, 1)
        self.sound = Level("Volume", self.device.volume(), "audio-volume-high-symbolic", self.output)
        levels.pack_start(self.light, False, False, 0)
        levels.pack_start(self.sound, False, False, 0)
        self.card.pack_start(levels, False, False, 0)
        self.grid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self.grid.set_margin_start(16)
        self.grid.set_margin_end(16)
        self.grid.set_margin_bottom(16)
        self.card.pack_start(self.grid, False, False, 0)
        self._fill_tiles()

        self.power_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.power_box.set_margin_start(16)
        self.power_box.set_margin_end(16)
        self.power_box.set_margin_bottom(16)
        self.power_box.pack_start(words("Power mode", "ms-small"), False, False, 0)
        self.modes = km.Segmented([("0", "Saving"), ("1", "Balanced"), ("2", "Full")],
                                  lambda mode: self.device.set_power(int(mode)), "1", "Power mode")
        for label in self.modes.labels.values():
            km.pill_text(label)
        self.power_box.pack_start(self.modes, False, False, 0)
        self.power_box.set_no_show_all(True)
        for child in self.power_box.get_children():
            child.show_all()
        self.card.pack_start(self.power_box, False, False, 0)

        foot = Gtk.Box(spacing=0)
        foot.get_style_context().add_class("ms-foot")
        self.battery_icon = Gtk.Image()
        self.battery_words = words("")
        foot.pack_start(self.battery_icon, False, False, 0)
        foot.pack_start(self.battery_words, True, True, 8)
        for icon, name, call in (("system-shutdown-symbolic", "Power", self.shell.power_menu),
                                 ("preferences-system-symbolic", "Settings", lambda: self.shell.settings("")),
                                 ("document-edit-symbolic", "Edit tiles", self.edit)):
            foot.pack_end(km.IconButton(icon, name, call, size=24), False, False, 0)
        self.card.pack_start(foot, False, False, 0)

    def _fill_tiles(self, order=None):
        from kiteshell import shellconf
        for child in self.grid.get_children():
            child.destroy()
        self.order = order or tiles.chosen(shellconf.get("phone_tiles"))
        # 328 = 16 + 88 + 16 + 88 + 16 + 88 + 16; the ones with two halves: 16 + 140 + 16 + 140 + 16
        columns = 2 if look.text_scale() > 1.45 else 3
        self.tiles = []
        for row in tiles.rows(self.order, columns):
            line = Gtk.Box(spacing=16, homogeneous=True)
            for name, _wide in row:
                tile = Tile(self, name)
                self.tiles.append(tile)
                line.pack_start(tile, True, True, 0)
            for _i in range((2 if row[0][1] or columns == 2 else columns) - len(row)):
                line.pack_start(Gtk.Box(), True, True, 0)
            self.grid.pack_start(line, False, False, 0)
        self.grid.show_all()

    # -- bring up to date
    def refresh(self):
        if getattr(self.device.status.hotspot, "asking", ""):
            GLib.idle_add(self.ask_hotspot)
        if self.where == "parked" and self.motion.available:
            return                              # arriving() does it
        for tile in self.tiles:
            tile.refresh()
        self.media.refresh()
        battery = self.device.status.battery
        self.battery_icon.set_visible(battery is not None)
        if battery:
            self.battery_icon.set_from_icon_name(battery["icon"], Gtk.IconSize.BUTTON)
            self.battery_icon.set_pixel_size(20)
        said = battery["text"].split(" · ") if battery else [""]
        self.battery_words.set_text(said[-1].replace(" left", ""))                   # how much is in the bar above: here how long
        stop = self.device.power_stop()
        self.power_box.set_visible(stop is not None)
        if stop is not None and self.modes.get_active_id() != str(stop):
            self.modes.set_active_id(str(stop))
        from kiteshell import autobright, shellconf
        there = autobright.available()                  # no light sensor: nothing to follow
        auto = there and shellconf.get_bool("auto_brightness", True)
        self.auto.set_sensitive(there)
        self._hotspot_came()
        context = self.auto.get_style_context()
        (context.add_class if auto else context.remove_class)("on")
        self.auto.get_accessible().set_name("Automatic brightness, %s" % ("on" if auto else "off" if there else "not available"))

    hotspot_asked = False           # switched on with its tile, and not yet there

    def _hotspot_came(self):
        """It has a name and a password that nobody may have seen yet: they were made up when it started first."""
        spot = self.device.status.hotspot
        if not self.hotspot_asked or spot is None:
            return
        on = spot.view()["phase"] == "on"
        self.hotspot_asked = not on and not getattr(spot, "error", "")
        if on:
            self.kite_phone.snack("“%s” is on. Others need its password." % spot.view()["ssid"], action="Show it",
                                  on_action=lambda: self.shell.settings("hotspot"))

    hotspot_question = False

    def ask_hotspot(self):
        """It has to leave the Wi-Fi network for it. The question may come later than the tap: the first time what the
        Wi-Fi chip can do is read before."""
        spot = self.device.status.hotspot
        words = getattr(spot, "asking", "")
        if not words or self.hotspot_question:
            return
        if not self.is_open():
            spot.answer(False)                      # whoever tapped has gone
            return
        self.hotspot_question = True
        try:
            yes = km.confirm(self, "Turn on the hotspot?", phone_words(words), ok="Turn on")
        finally:
            self.hotspot_question = False
        spot.answer(bool(yes))

    # -- doing
    def press(self, name):
        haptic("switch")
        if self.device.face(name).get("locked"):        # the SIM card wants its PIN: its page asks for it
            self.shell.settings("mobile")
            return
        was_on = self.device.face(name)["on"]
        self.device.press(name)
        if name == "hotspot":
            self.hotspot_asked = not was_on
        GLib.idle_add(lambda: self.refresh() and False)

    def settings_of(self, name):
        page = {"wifi": "network", "data": "mobile", "hotspot": "hotspot", "flight": "network", "bluetooth": "bluetooth",
                "dnd": "notifications", "rotate": "display", "dark": "appearance", "night": "display"}.get(name)
        if page:
            self.shell.settings(page)

    def _auto(self):
        from kiteshell import shellconf
        device.set_choice("auto_brightness", not shellconf.get_bool("auto_brightness", True))

    def choose_output(self):
        self.shell.choose_output(self)

    def edit(self):
        """The order of the tiles: a sheet, nothing to drag."""
        sheet = km.Sheet(self, "Tiles")
        card = km.Card()

        def fill():
            for row in card.get_children():
                row.destroy()
            for i, name in enumerate(self.order):
                box = Gtk.Box()
                up = km.IconButton("go-up-symbolic", "Move %s up" % tiles.NAMES[name], lambda n=name: move(n, -1), size=20)
                down = km.IconButton("go-down-symbolic", "Move %s down" % tiles.NAMES[name], lambda n=name: move(n, 1), size=20)
                up.set_sensitive(i > 0)
                down.set_sensitive(i < len(self.order) - 1)
                away = km.IconButton("list-remove-symbolic", "Take %s away" % tiles.NAMES[name], lambda n=name: drop(n), size=20)
                away.set_sensitive(len(self.order) > 3)
                box.pack_start(up, False, False, 0)
                box.pack_start(down, False, False, 0)
                box.pack_start(away, False, False, 0)
                card.add_row(km.Row(tiles.NAMES[name], icon=self.device.face(name)["icon"], control=box))
            for name in tiles.ALL:
                if name not in self.order and (name != "night" or self.device.face(name)["here"]):    # some displays cannot
                    card.add_row(km.Row(tiles.NAMES[name], "Not shown", icon=self.device.face(name)["icon"], control=km.IconButton(
                        "list-add-symbolic", "Show %s" % tiles.NAMES[name], lambda n=name: keep(self.order + [n]), size=20)))
            card.show_all()

        def keep(order):
            self.order = order
            fill()

        def move(name, by):
            keep(tiles.moved(self.order, name, by))

        def drop(name):
            keep([n for n in self.order if n != name])
        fill()
        before = list(self.order)

        def over(_reason):
            """Written once, at the end: several writers at a time would end in any order."""
            if self.order != before:
                device.set_choice("phone_tiles", ",".join(self.order))
                self._fill_tiles(self.order)
        sheet.add(card)
        sheet.on_closed = over
        sheet.open()

    # -- the pages behind tiles
    def open_page(self, name):
        if self.page is not None:
            return
        self.page = (WifiPage if name == "wifi" else BluetoothPage)(self)
        top, _r, bottom, _l = self.get_insets()
        self.page.fit(top, bottom)
        self.stack.add_named(self.page, "page")
        self.page.show_all()
        self.motion.page("push")
        self.kite_phone.back_changed()
        self.stack.set_visible_child(self.page)
        self.page.open()

    def close_page(self):
        if self.page is None:
            return False
        page, self.page = self.page, None
        page.close()
        self.motion.page("pop")
        self.kite_phone.back_changed()
        self.stack.set_visible_child(self.first)
        page.destroy()
        return True

    def back(self):
        return self.close_page()

    def deeper(self):
        return self.page is not None

    def arriving(self):
        self.light.follow(True)
        self.sound.follow(True)
        self.refresh()

    def parked(self):
        self.light.follow(False)
        self.sound.follow(False)
        self.close_page()
        self.scroller.get_vadjustment().set_value(0)
        for sheet in list(self.kite_phone.sheets):
            sheet.dismissed("back")


class ListPage(Gtk.Box):
    """A page behind a tile: its title with a way back, a switch, a list."""
    title = ""

    def __init__(self, shade):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.shade = shade
        head = self.head = Gtk.Box(spacing=0)
        back = km.IconButton("go-previous-symbolic", "Back", shade.close_page, side="start")
        head.pack_start(back, False, False, 0)
        head.pack_start(words(self.title, "ms-page-title", "ms-on-ground"), True, True, 0)
        self.search = km.IconButton("view-refresh-symbolic", "Search again", self.look_again, side="end")
        head.pack_end(self.search, False, False, 0)
        head.get_style_context().add_class("ms-on-ground")
        self.pack_start(head, False, False, 0)
        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.column.set_margin_start(16)
        self.column.set_margin_end(16)
        self.scroller = look.scroller(self.column)
        self.pack_start(self.scroller, True, True, 0)
        self.switch = km.SwitchRow(self.title, on_change=self._switched)
        glass = look.Glass("card", 24)
        top = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        top.get_style_context().add_class("ms-notes")
        top.connect("row-activated", lambda _l, row: row.on_activate and row.on_activate())
        top.add(self.switch)
        glass.pack_start(top, False, False, 0)
        self.column.pack_start(glass, False, False, 0)
        self.glass = look.Glass("card", 24)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list.get_style_context().add_class("ms-notes")
        self.list.connect("row-activated", lambda _l, row: row.on_activate and row.on_activate())
        self.glass.pack_start(self.list, False, False, 0)
        self.column.pack_start(self.glass, False, False, 0)
        self.note = words("", "ms-on-ground", lines=3)
        self.note.set_margin_start(16)
        self.column.pack_start(self.note, False, False, 0)
        self.telling = False

    def fit(self, top, bottom):
        self.head.set_margin_top(top)
        self.column.set_margin_bottom(bottom + 16)

    def show_rows(self, on, rows, note):
        self.telling = True
        self.switch.switch.set_active(on)
        self.telling = False
        for row in self.list.get_children():
            row.destroy()
        for row in rows:
            self.list.add(row)
        self.list.show_all()
        self.glass.set_visible(bool(rows))
        self.note.set_text(note)

    def _switched(self, on):
        if not self.telling:
            self.switched(on)


class WifiPage(ListPage):
    title = "Wi-Fi"

    def __init__(self, shade):
        super().__init__(shade)
        self.wifi = Wifi(shade.device.status, self.fill)

    def open(self):
        self.wifi.open()

    def close(self):
        self.wifi.close()

    def look_again(self):
        self.wifi.search()
        self.fill()

    def switched(self, on):
        self.wifi.status.set_wifi(on)

    def fill(self):
        from kiteshell.quick import network_subtitle
        from phonesettings import internet
        beyond = internet.level(self.wifi.device) if self.wifi.device is not None else internet.UNKNOWN
        rows = []
        for net in self.wifi.networks[:20]:
            text = self.wifi.errors.get(net["ssid"]) or \
                (internet.words(beyond) if net["active"] and beyond != internet.FULL else network_subtitle(net, self.wifi.busy == net["ssid"]))
            if net["known"] and not net["active"] and self.wifi.busy != net["ssid"] and net["ssid"] not in self.wifi.errors:
                text = "Saved"
            row = km.Row(net["ssid"], text, icon=net["icon"], lines=1, chevron=False, on_activate=lambda n=net: self.pick(n),
                         control=Gtk.Image.new_from_icon_name("system-lock-screen-symbolic", Gtk.IconSize.MENU)
                         if net["secured"] else None)
            if net["active"]:
                row.get_style_context().add_class("km-chosen")
            rows.append(row)
        on = self.wifi.is_on()
        note = ""
        if self.wifi.device is None and on:
            note = "This phone's Wi-Fi does not answer."
        elif not on:
            note = "Turn Wi-Fi on to see the networks here."
        elif not rows:
            note = "Looking for networks…" if self.wifi.searching else "No networks here. Search again closer to the router."
        self.show_rows(on, rows, note)

    def pick(self, net):
        if net["active"]:
            from phonesettings import internet
            wants = [("web-browser-symbolic", "Sign in", lambda: internet.sign_in(self.wifi.status.client))] \
                if internet.level(self.wifi.device) == internet.PORTAL else []
            km.ActionSheet(self.shade, net["ssid"], [
                *wants, ("network-wireless-disabled-symbolic", "Disconnect", self.wifi.disconnect),
                ("preferences-system-network-symbolic", "Network settings", lambda: self.shade.shell.settings("network")),
                ("edit-delete-symbolic", "Forget this network", lambda: self.wifi.forget(net["ssid"]), "danger")]).open()
        elif net["secured"] and (not net["known"] or net["ssid"] in self.wifi.errors):
            password = km.ask_text(self.shade, net["ssid"], self.wifi.errors.get(net["ssid"]), ok="Connect",
                                   placeholder="Password", password=True)
            if password:
                self.wifi.connect(net, password)
        else:
            self.wifi.connect(net)


class BluetoothPage(ListPage):
    title = "Bluetooth"

    def __init__(self, shade):
        super().__init__(shade)
        self.blue = shade.device.bluetooth
        self.busy, self.errors, self.timer = {}, {}, 0

    def open(self):
        self.shade.device.listeners.append(self.fill)
        self.blue.on_prompt = self.ask
        self.blue.register_agent()
        self.fill()

    def close(self):
        self.shade.device.listeners.remove(self.fill)
        self._quiet()
        self.blue.answer(False)
        self.blue.on_prompt = None
        self.blue.unregister_agent()

    def _quiet(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self.blue.discover(False)
        return False

    def look_again(self):
        """New devices for 20 seconds, as on the laptop: only when asked."""
        if not self.timer and self.blue.discover(True):
            def over():
                self.timer = 0
                self._quiet()
                self.fill()
                return False
            self.timer = GLib.timeout_add_seconds(20, over)
        self.fill()

    def switched(self, on):
        self.blue.set_powered(on)

    def fill(self):
        from kiteshell.quick import bluetooth_groups, device_state_text
        on = self.blue.state["powered"]
        mine, near = bluetooth_groups(self.blue.devices if on else [])
        rows = []
        for dev in (mine + (near if self.timer or near else []))[:24]:
            text = self.errors.get(dev["path"]) or device_state_text(dev, self.busy.get(dev["path"]))
            row = km.Row(dev["name"], text, icon=dev["icon"], lines=1, chevron=False, on_activate=lambda d=dev: self.pick(d))
            if dev["connected"]:
                row.get_style_context().add_class("km-chosen")
            rows.append(row)
        if not on:
            note = "Turn Bluetooth on to see your devices."
        elif self.timer:
            note = "Looking for devices…"
        else:
            note = "Search again looks for new devices. Switch them to pairing first."
        self.show_rows(on, rows, note)

    def pick(self, dev):
        path = dev["path"]
        if path in self.busy:
            return
        method, word = ("Disconnect", "Disconnecting…") if dev["connected"] else \
            (("Connect", "Connecting…") if dev["paired"] else ("Pair", "Pairing…"))
        self.busy[path] = word
        self.errors.pop(path, None)

        def done(error):
            self.busy.pop(path, None)
            if error:
                self.errors[path] = "That did not work. Is it on and near?"
            if self.shade.page is self:
                self.fill()
        self.blue.device_call(path, method, done)
        self.fill()

    def ask(self, wanted):
        """BlueZ asks about a code."""
        if wanted["kind"] == "display":
            km.message(self.shade, wanted["title"], wanted["detail"])
        elif wanted["kind"] == "confirm":
            self.blue.answer(km.confirm(self.shade, wanted["title"], wanted["detail"] or None, ok=wanted["ok"]))
        else:
            detail = wanted["detail"]
            while True:
                text = km.ask_text(self.shade, wanted["title"], detail, ok=wanted["ok"], purpose="number")
                if self.blue.answer(text is not None, text or ""):
                    break                           # else no code at all: the device still waits for one
                detail = "That is not a number. Type the digits the device shows."
