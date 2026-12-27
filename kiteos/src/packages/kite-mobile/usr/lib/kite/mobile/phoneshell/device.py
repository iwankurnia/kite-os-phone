"""What the phone is doing, in one place for both bars and shades: networks,
battery, sound, light, torch, power mode, media. Everything arrives as a
signal; nothing here has a timer that runs by itself."""
import os

from gi.repository import Gio, GLib

from kiteshell import flight, media, mpris, quick, shellconf, tablet
from phonesettings import celldata
from phonesettings.words import phone_words

from . import log, radios, tiles

VPN = ("vpn", "wireguard")
CONFIG = "/usr/bin/kite-shell-config"


def run(argv):
    from kiteshell import appscope
    try:
        appscope.spawned(GLib.spawn_async(argv, flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL |
                                          GLib.SpawnFlags.STDERR_TO_DEV_NULL), os.path.basename(argv[0]))
        return True
    except GLib.Error as e:
        log("%s: %s" % (argv[0], e.message))
        return False


def set_choice(key, value):
    """Keep one of the shell's own choices (shell.ini, [kite-shell])."""
    if isinstance(value, bool):
        value = "true" if value else "false"
    run([CONFIG, "set", "kite-shell", key, str(value)])


def percent_wanted():
    """Settings > Battery > Show battery percentage: the laptop's key. A phone shows it until it is switched off."""
    return shellconf.get_bool("battery_percentage", True)


class Device:
    def __init__(self, on_change, notes=None):
        self.listeners = [on_change]
        self.notes = notes
        self.status = quick.status()
        if self.status.level is not None and self.status.level_handler:
            # the taskbar shows the volume, a phone's bar does not: no process that listens for it all day
            self.status.level.disconnect(self.status.level_handler)
            self.status.level_handler = 0
        self.status.listen(self.tell)
        self.bluetooth = quick.Bluetooth(self.tell)
        self.bluetooth.start()
        self.sim = ""
        self.modem = radios.Modem(self._modem_changed)
        self.players = mpris.Players(self.tell)
        self.players.start()
        self.power = quick.PowerChoice()
        self.led = tiles.torch_led()
        self.torch_on = bool(self.led and tiles.read_number(self.led + "/brightness"))
        self._due = 0
        self.spot = None                        # the hotspot, once it is listened to
        self.on_client = None                   # ON_CLIENT(NetworkManager's client), once it answers
        self.told = ""                          # why it did not start, as it was said last
        self.sorry = lambda words: log(words)   # SORRY(a sentence): what a tile could not do
        shellconf.watch(lambda _keys: self.tell())
        self._watch_power()

    def tell(self):
        """Several things often change together: one round for all of them."""
        if not self._due:
            self._due = GLib.timeout_add(40, self._tell)

    def _tell(self):
        self._due = 0
        self._hear_hotspot()
        if self.status.client is not None and self.on_client is not None:
            there, self.on_client = self.on_client, None
            there(self.status.client)
            self.status.client.connect("notify::active-connections", lambda *_: self._hear_vpns())
            self._hear_vpns()
        for callback in list(self.listeners):
            try:
                callback()
            except Exception as e:
                log("%s: %s" % (type(e).__name__, e))
        return False

    def _modem_changed(self):
        before, self.sim = self.sim, (self.modem.state or {}).get("sim", self.sim)
        if before in ("pin", "puk") and self.sim == "ready":
            GLib.timeout_add_seconds(8, self._opened)
        self.tell()

    def _opened(self):
        if not flight.is_on():
            celldata.after_the_pin(self.status.client)
        return False

    def _hear_vpns(self):
        for active in self.status.client.get_active_connections():
            if active.get_connection_type() in VPN and not hasattr(active, "kite_heard"):
                active.kite_heard = active.connect("notify::state", lambda *_: self.tell())
        self.tell()

    def vpns(self):
        """The names of the VPNs that are up."""
        client = self.status.client
        return [a.get_id() or "" for a in client.get_active_connections() if a.get_connection_type() in VPN and
                int(a.get_state()) == 2] if client is not None else []

    def _hear_hotspot(self):
        """It comes with NetworkManager, starts in its own time, and may not start: then it says why."""
        spot = self.status.hotspot
        if spot is not None and spot is not self.spot and hasattr(spot, "listen"):
            self.spot = spot
            spot.listen(self.tell)
        why = getattr(spot, "error", "") or ""
        if why != self.told:
            self.told = why
            if why:
                self.sorry(phone_words(why))

    # -- the power mode (kite-power writes /run/kite/power)
    def _watch_power(self):
        try:
            self.power_file = Gio.File.new_for_path(quick.POWER_STATE).monitor_file(Gio.FileMonitorFlags.NONE, None)
            self.power_file.connect("changed", lambda *_a: self.tell())
        except GLib.Error as e:
            log("power mode: %s" % e.message)

    def power_stop(self):
        """0 saving, 1 balanced, 2 full, or None when this phone has no kite-power."""
        mode = quick.power_mode()
        return None if mode is None else self.power.shown(quick.mode_stop(mode))

    def set_power(self, stop):
        self._run_power(self.power.choose(stop, quick.mode_stop(quick.power_mode())))
        self.tell()

    def _run_power(self, stop):
        if stop is None:
            return
        try:
            process = Gio.Subprocess.new(["pkexec", quick.KITE_POWER, quick.WANT[stop]],
                                         Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
            process.wait_async(None, self._power_done)
        except GLib.Error as e:
            log("power mode: %s" % e.message)
            self.power.finished(quick.mode_stop(quick.power_mode()))

    def _power_done(self, process, result):
        try:
            process.wait_finish(result)
        except GLib.Error:
            pass
        now, asked = quick.mode_stop(quick.power_mode()), self.power.running
        following = self.power.finished(now)
        if following is None and now != asked:
            self.sorry("The power mode could not be changed.")
        self._run_power(following)
        self.tell()

    # -- the bars
    def signs(self):
        """(symbols for the status bar, battery percent or None, words)."""
        from .statusbar import cell_icon
        names, said = [], []
        if self.notes is not None and self.notes.dnd():
            names.append("notifications-disabled-symbolic")
            said.append("Do not disturb")
        if self.status.hotspot is not None and self.status.hotspot.phase == "on":
            names.append("network-wireless-hotspot-symbolic")
            said.append("Hotspot on")
        vpns = self.vpns()
        if vpns:
            names.append("network-vpn-symbolic")
            said.append("VPN: %s" % ", ".join(vpns))
        if self.bluetooth.state["connected"]:
            names.append("bluetooth-connected-symbolic")
            said.append("Bluetooth: %s" % ", ".join(self.bluetooth.state["connected"]))
        net, plane = self.status.network, flight.is_on()
        if plane:
            names.append("airplane-mode-symbolic")
            said.append("Aeroplane mode")
        else:
            cell = cell_icon(self.modem.state)
            if cell:
                names.append(cell)
                said.append(radios.data_words(self.modem.state, True))
        if net and net["wifi_on"] and net["icon"].startswith("network-wireless-signal"):
            names.append(net["icon"])
            said.append(net["tooltip"])
        elif net and net["icon"].startswith("network-wired") and "acquiring" not in net["icon"]:
            names.append("network-wired-symbolic")
            said.append("Wired network")
        battery = self.status.battery
        if battery:
            names.append(battery["icon"])
            said.append("Battery %s" % battery["text"])
        return names, battery["percent"] if battery and percent_wanted() else None, ", ".join(said)

    # -- the tiles
    def face(self, name):
        return getattr(self, "_face_" + name)()

    def press(self, name):
        """Do what the tile does; a sentence when it must be asked about first."""
        question = getattr(self, "_press_" + name)()
        self.tell()
        return question if isinstance(question, str) and question else None

    def _face_wifi(self):
        net = self.status.network
        if not net or not net["wifi"]:
            return {"on": False, "words": "No Wi-Fi", "icon": "network-wireless-offline-symbolic", "here": False}
        on = net["wifi_on"]
        wireless = net["icon"].startswith("network-wireless-signal")
        return {"on": on, "words": net["detail"] if on and wireless else "Wi-Fi", "here": True,
                "icon": net["icon"] if on and wireless else "network-wireless-symbolic"}

    def _press_wifi(self):
        self.status.set_wifi(not self._face_wifi()["on"])

    def _face_bluetooth(self):
        state = self.bluetooth.state
        words = quick.bluetooth_detail(state) if state["powered"] and state["connected"] else "Bluetooth"
        return {"on": state["powered"], "words": words, "here": bool(state["adapters"]),
                "icon": "bluetooth-connected-symbolic" if state["connected"] else "bluetooth-symbolic"}

    def _press_bluetooth(self):
        self.bluetooth.set_powered(not self.bluetooth.state["powered"])

    def _data_on(self):
        return celldata.wanted(self.status.client)

    def _face_data(self):
        state, on, plane = self.modem.state, self._data_on(), flight.is_on()
        ready = state is not None and state["sim"] == "ready"
        locked = state is not None and state["sim"] in ("pin", "puk")
        words = "Mobile data" if ready and (plane or not on) else radios.data_words(state, on)
        return {"on": on and ready and not plane, "words": words, "icon": "network-transmit-receive-symbolic",
                "here": (ready or locked) and not plane, "locked": locked}

    def _press_data(self):
        """As the switch in Settings: the modem stays on, or nobody could call this phone."""
        state = self.modem.state
        if self.status.client is not None and state is not None:
            def done(words):
                if words:
                    self.sorry(words)
                self.tell()
            celldata.switch(self.status.client, not self._data_on(), state["code"], done)

    def _face_dnd(self):
        on = self.notes is not None and self.notes.dnd()
        return {"on": on, "words": "Do not disturb", "here": self.notes is not None,
                "icon": "notifications-disabled-symbolic" if on else "notifications-symbolic"}

    def _press_dnd(self):
        self.notes.set_dnd(not self.notes.dnd())

    def _face_torch(self):
        return {"on": self.torch_on, "words": "Torch", "icon": "kite-torch-symbolic", "here": self.led is not None}

    def _press_torch(self):
        self.set_torch(not self.torch_on)

    def set_torch(self, on):
        """logind lets the person at the phone set its lights (SetBrightness)."""
        if self.led is None:
            return
        top = tiles.read_number(self.led + "/max_brightness") or 1

        def done(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error as e:
                log("torch: %s" % e.message)
                self.torch_on = bool(tiles.read_number(self.led + "/brightness"))
                if on:
                    self.sorry("The torch does not come on.")
                self.tell()
        try:
            Gio.bus_get_sync(Gio.BusType.SYSTEM, None).call(
                "org.freedesktop.login1", "/org/freedesktop/login1/session/auto", "org.freedesktop.login1.Session",
                "SetBrightness", GLib.Variant("(ssu)", ("leds", os.path.basename(self.led), top if on else 0)), None,
                Gio.DBusCallFlags.NONE, 2000, None, done)
            self.torch_on = on
        except GLib.Error as e:
            log("torch: %s" % e.message)

    def _face_rotate(self):
        on = shellconf.get_bool("rotation_unlocked")
        return {"on": on, "words": "Auto-rotate", "here": tablet.available(),
                "icon": "rotation-allowed-symbolic" if on else "rotation-locked-symbolic"}

    def _press_rotate(self):
        set_choice("rotation_unlocked", not shellconf.get_bool("rotation_unlocked"))

    def _face_hotspot(self):
        spot = self.status.hotspot
        view = spot.view() if spot is not None else None
        phase = view["phase"] if view else "off"
        words = {"on": view["ssid"] if view else "", "starting": "Starting", "stopping": "Stopping"}.get(phase, "Hotspot")
        return {"on": phase in ("on", "starting"), "words": words, "icon": "network-wireless-hotspot-symbolic",
                "here": bool(view and view["available"])}

    def _press_hotspot(self):
        self.told = ""                          # the same reason again is said again
        return self.status.hotspot.toggle()

    def _face_flight(self):
        return {"on": flight.is_on(), "words": "Aeroplane", "icon": "airplane-mode-symbolic", "here": True}

    def _press_flight(self):
        flight.switch("toggle", lambda _on: self.tell())

    def _face_dark(self):
        from . import look
        return {"on": look.dark(), "words": "Dark mode", "icon": "kite-theme-dark-symbolic", "here": True}

    def _press_dark(self):
        from kiteshell import thememode
        thememode.switch("toggle", lambda _mode: self.tell())

    warmer = None                               # whether the display can show warmer colours: asked once

    def _face_night(self):
        from kitesettings import nightlight
        from phonesettings import gamma, night
        if self.warmer is None:
            self.warmer = nightlight.available() and gamma.there()
        choices = nightlight.read()
        on = self.warmer and choices["ENABLED"] == "1"
        return {"on": on, "words": night.words(choices, night.place() if on else None) if on else "Night light",
                "icon": "night-light-symbolic", "here": self.warmer}

    def _press_night(self):
        from phonesettings import night
        night.switch(run)

    # -- sound and light
    @staticmethod
    def volume():
        return media.volume()

    @staticmethod
    def light():
        return media.brightness()
