"""The phone shell's application: org.kiteos.Shell, as on a laptop, so that
kite-shell-action, the notifications' senders and kite-shell-guard need not
know the difference. It starts kite-shell's services one by one after Home is
on the screen, and ties the surfaces to them.

Idle cost: the clock's wake once a minute while something with a clock can be
seen; everything else waits for signals."""
import os
import signal
import sys
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from kiteshell import app as laptop, secrets  # noqa: E402

from . import log, look, notes, words  # noqa: E402

APP_ID = laptop.APP_ID
# kite-shell's services that need no view of their own here (the ones that ask
# something do it through cards.PhoneDialog)
SERVICES = ("flight", "thememode", "power", "battery", "polkitagent", "secrets", "hang", "tablet", "autobright",
            "updates", "btconnect", "portal", "crashnotice", "screenreader", "stickykeys", "indexer", "backup")


class Shell(Gtk.Application):
    def __init__(self, services=SERVICES):
        secrets.pin_elsewhere = True            # the SIM card's PIN is asked for by Phone's notification and by Settings
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.services = list(services)
        self.parts = {}
        self.exit_status = 0
        self.restart_wanted = False
        self.began = time.monotonic()
        self.life = None
        self.running, self.chips, self.closed_apps = [], {}, []
        self.free = 0
        self.locked = False

    # -- coming up
    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.hold()
        look.load()
        from . import apps, device, home, mover, statusbar
        self.apps = apps.Apps()
        self.mover = mover.Mover(self.on_mover, self.on_said)
        self.paper = home.Paper(self)
        self.home = home.Home(self)
        self.paper.show()
        self.home.show()
        self.bar = statusbar.StatusBar(self)
        self.line = statusbar.GestureBar(self)
        self.bar.show_all()
        self.line.show_all()
        self.device = device.Device(self.on_device)
        self.device.on_client = self.on_network
        self.device.sorry = self.sorry
        look.backdrop().listeners.append(self.inks)
        import kitetheme
        kitetheme.connect(lambda *_a: GLib.idle_add(self.new_theme))
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self.on_signal, int(sig))
        self.actions()
        self.inks()
        self.follow_clock()
        log("Home after %d ms" % ((time.monotonic() - self.began) * 1000))
        self.steps = [self.start_notes, self.start_shades, self.start_cards, self.start_keys, self.start_life, self.start_missed, self.start_lock_watch,
                      self.phone_times, self.start_looks, self.start_cardslot] + \
                     [lambda n=name: self.start_service(n) for name in self.services]
        GLib.idle_add(self.lift_cover)

    def lift_cover(self):
        """After a sign-in its picture lies over the screen (kiteshell.cover): it fades into Home once that has
        drawn, and only then comes the rest, so that nothing holds it up."""
        def rest():
            log("Home can be seen after %d ms" % ((time.monotonic() - self.began) * 1000))
            GLib.idle_add(self.next_step, priority=GLib.PRIORITY_LOW)
        try:
            from kiteshell import cover
            self.settling = cover.ready(rest)
        except Exception as e:
            log("cover: %s: %s" % (type(e).__name__, e))
            self.settling = None
        if self.settling is None:
            rest()
        return False

    def next_step(self):
        """One part for each turn of the main loop: a finger is answered in between."""
        if self.steps:
            step = self.steps.pop(0)
            try:
                step()
            except Exception as e:                      # one part must not end the shell
                log("a part was left out: %s: %s" % (type(e).__name__, e))
                if laptop.DEBUG:
                    import traceback
                    traceback.print_exc()
        if not self.steps:
            give_back_memory()
            log("all ready after %d ms" % ((time.monotonic() - self.began) * 1000))
        return bool(self.steps)

    def start_notes(self):
        from . import noteserver
        self.notes = noteserver.NoteServer(self, self.on_note, self.on_notes)
        self.device.notes = self.notes
        self.on_notes()

    def start_shades(self):
        from . import drawer, noteshade, quickshade, taskview
        self.start = drawer.Start(self)
        self.shade = noteshade.NoteShade(self)
        self.quick = quickshade.QuickShade(self)
        self.tasks = taskview.TaskView(self)
        for surface in (self.start, self.shade, self.quick, self.tasks):
            surface.ready()
        self.on_notes()

    def start_cards(self):
        from kiteshell import sysdialog
        from . import cards, taskview
        cards.PhoneDialog.shell_now = self
        sysdialog.Dialog = cards.PhoneDialog
        self.heads = cards.HeadsUp(self)
        self.volume = cards.VolumePanel(self)
        self.shot = cards.ShotCard(self)
        self.zoom = taskview.TooWide(self)
        self.power_card = None
        from . import ask
        self.access = ask.Access(self, self.get_dbus_connection())

    def start_keys(self):
        from . import keys
        self.keys = keys.Keys(self.get_dbus_connection(), self.keyboard_button)
        self.keyboard_button()

    def keyboard_button(self):
        from . import keys
        typing = getattr(self, "keys", None)
        if typing is not None:
            self.line.set_keyboard_button(keys.button_wanted(self.mover.state, typing.deaf, typing.auto()))

    def start_life(self):
        """org.kiteos.Life1: what is paused, what runs behind, what ended."""
        try:
            from kitelife import client
        except ImportError:
            return
        self.life = client.Life(self.on_life)
        self.take_running(self.life.value("Running") or [])
        self.life.get("ListApps", self.take_apps)
        self.first_run()

    missed = None               # the light for what came while the screen was dark

    def start_missed(self):
        from . import missed
        self.missed = missed.start(self)

    def first_run(self):
        """What was chosen at the first start and belongs to this session
        (kite-setup-apply choices), taken over once."""
        import json
        base = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kite")
        mark = os.path.join(base, "first-run-done")
        if os.path.exists(mark):
            return
        try:
            with open("/var/lib/kite/first-run.json", encoding="utf-8") as f:
                chosen = json.load(f)
        except (OSError, ValueError):
            return
        if chosen.get("checkins") in ("often", "normal", "rarely"):
            self.life.do("SetSetting", "sv", "checkins", GLib.Variant("s", chosen["checkins"]))
        source = Gio.SettingsSchemaSource.get_default()
        interface = Gio.Settings.new("org.gnome.desktop.interface") if source is not None and \
            source.lookup("org.gnome.desktop.interface", True) is not None else None
        if chosen.get("large-text") == "on" and interface is not None:
            interface.set_double("text-scaling-factor", 1.3)
        if chosen.get("calm") == "on":                  # both, as Settings > Gestures writes them
            if interface is not None:
                interface.set_boolean("enable-animations", False)
            from . import device
            device.set_choice("reduce_motion", True)
        with open(mark, "w", encoding="ascii"):
            pass

    @staticmethod
    def phone_times():
        """When nobody touches it: darker after 45 s, dark after 60, locked at
        once after that (a laptop: 2, 5 and 10 minutes). Written once, where
        Settings > Battery changes it (kiteshell.idlepolicy, idle.conf)."""
        from kiteshell import idlepolicy
        path = idlepolicy.conf_path()
        if os.path.exists(path):
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "x", encoding="ascii") as f:
            f.write("DIM_ON_BATTERY=45\nSCREEN_OFF_ON_BATTERY=60\nSCREEN_OFF_PLUGGED_IN=60\nLOCK_AFTER=65\n")

    def start_looks(self):
        from . import cells, looks
        from .device import run

        def colour():
            c = cells.accent(self.home)
            return "#%02x%02x%02x" % tuple(int(round(v * 255)) for v in (c.red, c.green, c.blue))
        self.looks = looks.Looks(colour, run)

    def start_cardslot(self):
        from . import cardslot
        self.cardslot = cardslot.start(self)

    def start_service(self, name):
        if name == "power":
            self.phone_power()
        elif name == "tablet":
            self.phone_rotation()
        elif name == "backup":
            self.frugal_backup()
        elif name == "battery":
            from . import lowbattery
            lowbattery.use()
        laptop.start_module(self, name)
        if name == "power" and self.parts.get("power") is not None:
            button = self.parts["power"]
            button.show_menu = self.power_menu
            act = button.act
            # a press while it rings silences it, and neither locks nor darkens the phone
            button.act = lambda choice, how: act(choice, how) if how != "pressed" else self.phones_key("power", lambda: act(choice, how))

    @staticmethod
    def frugal_backup():
        """A backup into a folder on the network does not start by itself while the connection costs money. (It looks
        again after the next wake; Battery saver it knows itself, and "Back up now" goes on whatever it costs.)"""
        from kiteshell import backup
        consider = backup.Backup.consider

        def phone(self):
            if backup.engine.read_config().get("mount") and Gio.NetworkMonitor.get_default().get_network_metered():
                return
            consider(self)
        backup.Backup.consider = phone

    @staticmethod
    def phone_rotation():
        """A phone has no keyboard, so to kiteshell.tablet it is a tablet for good, and one of those turns whatever
        "Auto-rotate" says. Here the choice counts, always."""
        from kiteshell import tablet
        tablet.Policy.rotating = lambda policy: policy.has_accel and policy.unlocked

    @staticmethod
    def phone_power():
        """The power key as on a phone: a press locks and darkens the screen,
        a hold shows the menu; what Settings says goes first."""
        from kiteshell import power
        said = power.choices_now

        def choices():
            found = dict(said())
            if found.get("POWER_BUTTON", "ask") == "ask":
                found["POWER_BUTTON"] = "lock"
            if found.get("POWER_HOLD", "nothing") == "nothing":
                found["POWER_HOLD"] = "ask"
            found["POWER_HOLD_SEEN"] = True
            return found
        power.choices_now = choices

    def actions(self):
        """What kite-shell-action and other programs may ask for."""
        def add(name, call, kind=None):
            action = Gio.SimpleAction.new(name, GLib.VariantType.new(kind) if kind else None)

            def run(_action, value):
                try:
                    call(value.unpack()) if kind else call()
                except Exception as e:
                    log("%s: %s: %s" % (name, type(e).__name__, e))
            action.connect("activate", run)
            self.add_action(action)
        add("start", lambda: self.start.toggle())
        add("start-search", self.search)
        add("quick-settings", lambda: self.quick.toggle())
        add("calendar", lambda: self.shade.toggle())
        add("notifications", lambda: self.shade.toggle())
        add("close-popups", self.close_panels)
        add("home", self.go_home)
        add("task-view", self.task_view)
        add("back", lambda: self.mover.back())
        add("volume-up", lambda: self.volume_key("volume-up", 1))
        add("volume-down", lambda: self.volume_key("volume-down", -1))
        add("volume-mute", lambda: self.volume_key("volume-mute", 0))
        add("mic-mute", lambda: self.device.volume().toggle_mic_mute())
        add("brightness-up", lambda: self.device.light().step(5))
        add("brightness-down", lambda: self.device.light().step(-5))
        add("screenshot", self.screenshot)
        add("share", self.share, "as")
        add("share-text", self.share_text, "s")
        add("restart", self.on_restart)
        add("power-menu", self.power_menu)      # kite-shell's power service puts its own in this place
        add("torch", lambda: self.device.press("torch"))
        add("lock", self.lock)
        add("osk-toggle", lambda: self.keys.toggle())

    def volume_key(self, name, by):
        """While it rings or somebody talks the key is Phone's (silence, snooze,
        the call's volume)."""
        def ours():
            if not by or not self.shutter(lambda: self.volume.key(by)):
                self.volume.key(by)
        self.phones_key(name, ours)

    def phones_key(self, name, otherwise):
        """The calls service hears of a key first and says whether it used it; OTHERWISE() if not."""
        def answered(bus, result):
            try:
                if bus.call_finish(result).unpack()[0]:
                    return
            except GLib.Error:
                pass                                    # no such service
            otherwise()
        self.get_dbus_connection().call(
            "org.kiteos.Calls1", "/org/kiteos/Calls1", "org.kiteos.Calls1", "Key", GLib.Variant("(s)", (name,)),
            GLib.VariantType("(b)"), Gio.DBusCallFlags.NO_AUTO_START, 400, None, answered)

    pressed = 0.0               # a volume key held down comes again and again: one photo

    def shutter(self, otherwise):
        """The app in front takes photos with the volume keys: its launcher says
        X-KiteOS-Shutter=<its name on the bus>, and it has an action "shutter".
        -> the press is used up; OTHERWISE() when the app does not answer."""
        state = self.mover.state
        app = self.apps.by_key(state["app_id"]) if state["base"] == "app" and not state["panel"] and not self.locked else None
        name = app.info.get_string("X-KiteOS-Shutter") if app is not None else None
        if not name or not Gio.dbus_is_name(name):
            return False
        now, before = time.monotonic(), self.pressed
        self.pressed = now
        if now - before < .5:
            return True

        def answered(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error as e:
                log("shutter: %s" % e.message)
                otherwise()
        self.get_dbus_connection().call(
            name, "/" + name.replace(".", "/").replace("-", "_"), "org.gtk.Actions", "Activate",
            GLib.Variant("(sava{sv})", ("shutter", [], {})), None, Gio.DBusCallFlags.NO_AUTO_START, 1000, None, answered)
        return True

    def do_activate(self):
        pass

    def on_signal(self, sig):
        self.exit_status = 128 + sig
        self.quit()
        return False

    def on_restart(self):
        self.restart_wanted = True
        GLib.idle_add(lambda: self.quit() and False)

    def do_shutdown(self):
        if hasattr(self, "home"):
            self.home.flush()
        if getattr(self, "keys", None) is not None:
            self.keys.stop()
        for name, module in list(sys.modules.items()):
            if name.startswith("kiteshell.") and name[10:] in self.parts and callable(getattr(module, "stop", None)):
                try:
                    module.stop(self)
                except Exception as e:
                    log("%s: %s" % (name[10:], e))
        try:
            from kiteshell import notify
            notify.stop()
        except Exception as e:
            log("notifications: %s" % e)
        Gtk.Application.do_shutdown(self)

    # -- time
    def follow_clock(self):
        """12 or 24 hours, and the minutes themselves."""
        from .minutes import Minutes
        source = Gio.SettingsSchemaSource.get_default()
        if source is not None and source.lookup("org.gnome.desktop.interface", True) is not None:
            self.interface = Gio.Settings.new("org.gnome.desktop.interface")

            def changed(*_a):
                self.bar.twelve = self.interface.get_string("clock-format") == "12h"
                self.minute()
            self.interface.connect("changed::clock-format", changed)
            changed()
        self.minutes = Minutes(self.minute)
        self.minutes.start()

    def time_text(self, now):
        return "%d:%02d" % (now.hour % 12 or 12, now.minute) if self.bar.twelve else now.strftime("%H:%M")

    def minute(self):
        self.bar.tick()
        self.home.say()
        shade = getattr(self, "shade", None)
        if shade is not None and shade.where != "parked":
            shade.tick()

    # -- what changed
    def on_device(self):
        names, percent, said = self.device.signs()
        self.bar.set_signs(names, percent, said)

    def on_mover(self, state):
        """The compositor: another app in front, Home, Task view."""
        if not hasattr(self, "line"):
            return
        keys = {t["app_id"] for t in state["tasks"]}
        self.home.set_open({a.id for a in (self.apps.by_key(k) for k in keys) if a})
        for app_id in list(self.closed_apps):
            app = self.apps.all.get(app_id)
            if app and app.key in keys:
                self.closed_apps.remove(app_id)
        self.inks()
        self.keyboard_button()
        if state["base"] == "tasks" and hasattr(self, "heads") and self.heads.get_visible():
            self.heads.put_away()
        elif state["base"] != "tasks":
            self.ring_card()
        if hasattr(self, "zoom"):
            self.zoom.follow(state)
        if hasattr(self, "tasks") and self.tasks.is_open():
            self.tasks.update()

    def on_said(self, what, app_id):
        """What the compositor tells besides its state."""
        if what == "tick":
            from kitemobile.haptics import haptic
            haptic("tick")
        elif what == "kept-open":           # the card of an app that was ended to save memory
            app = self.apps.by_key(app_id)
            if app is None or not self.apps.launch(app.id):
                self.mover.launch_failed(app_id)
        elif what == "launch-failed":
            app = self.apps.by_key(app_id)
            self.home.kite_phone.snack("%s did not open" % (app.name if app else "The app"))

    def surface_moved(self, surface, state):
        if not hasattr(self, "line"):
            return
        self.inks()
        if surface is getattr(self, "shade", None):    # it has the time and the notes itself, larger
            self.bar.hush(state in ("arriving", "shown"))
        if surface in (getattr(self, "start", None), getattr(self, "shade", None), getattr(self, "quick", None)):
            if state == "arriving":                     # a small card does not stay over the panel
                for card in (self.heads, self.volume, self.shot) if hasattr(self, "shot") else ():
                    if card.get_visible():
                        card.put_away()
            elif state == "parked":
                give_back_memory()
                self.ring_card()

    def new_theme(self):
        look.backdrop().tell()
        self.home.pages.forget()
        for name in ("home", "shade", "quick", "start", "tasks"):
            surface = getattr(self, name, None)
            if surface is not None:
                surface.queue_draw()
        if hasattr(self, "shade"):
            self.shade._ink()
        self.device.tell()
        self.inks()
        return False

    def inks(self):
        """Dark or light words in the bars, by what is under them now."""
        state = self.mover.state
        backdrop = look.backdrop()
        _name, width, height = look.output()
        light = not look.dark()
        top = foot = light
        open_panel = next((s for s in (getattr(self, n, None) for n in ("start", "shade", "quick")) if s and
                           s.where in ("arriving", "shown")), None)
        if open_panel is not None:
            pass
        elif state["base"] == "tasks" or (hasattr(self, "tasks") and self.tasks.where in ("arriving", "shown")):
            top = foot = False
        elif state["base"] == "home":
            top = backdrop.ink(0, 0, width, 36)
            foot = backdrop.ink(width * .3, height - 24, width * .4, 24)
        else:
            top = foot = self.apps_light()
        if any(getattr(getattr(s, "kite_phone", None), "sheets", None) for s in
               (self.home, getattr(self, "start", None), getattr(self, "shade", None), getattr(self, "quick", None)) if s):
            foot = light                                # a sheet lies at the foot
        self.bar.set_ink(top)
        self.line.set_ink(foot)

    @staticmethod
    def apps_light():
        """Mixed mode: the shell is dark, the apps are light."""
        from kiteshell import shellconf
        mode = shellconf.get("theme_mode") or "light"
        return mode in ("light", "mixed")

    # -- notifications
    def on_note(self, note):
        """One came, or changed while its card is up."""
        if self.missed is not None:
            self.missed.came(note, self.notes.dnd(), note.urgency == notes.LOW)
        if hasattr(self, "heads") and self.heads.get_visible() and self.heads.held and not note.ringing:
            return                                      # an answer is being typed on that card: the new one is in the list
        record = next((r for r in self.notes.history() if r["id"] == note.id), None) or note.record()
        if note.file and note.app == "Screenshot":
            self.shot.show_shot(note.file)
            return
        if not hasattr(self, "heads"):
            return
        if self.heads.get_visible() and self.heads.record["id"] != note.id and self.notes.is_ringing(self.heads.record["id"]) \
                and not note.ringing:
            return                                      # it is in the list; what rings is not covered
        front = self.apps.by_key(self.mover.state["app_id"]) if self.mover.state["base"] == "app" else None
        sender = self.apps.for_note(record)
        if notes.comes_up(note.urgency, self.notes.dnd(), self.locked, self.shade.is_open(),
                          self.mover.state["fullscreen"], front is not None and sender is front):
            self.heads.show_note(record)
        elif self.heads.get_visible() and self.heads.record["id"] == record["id"]:
            self.heads.show_note(record)

    def ring_card(self):
        """What rings and has no page in front has its card, until its sender takes it back: it may have been swept away, or made
        way for a panel."""
        heads = getattr(self, "heads", None)
        if heads is None or heads.get_visible() or self.locked or self.mover.state["base"] == "tasks" or \
                any(s is not None and s.is_open() for s in (getattr(self, n, None) for n in ("start", "shade", "quick"))):
            return False
        record = self.notes.rings()
        if record is not None:
            heads.show_note(record)
        return False

    def on_notes(self):
        history = self.notes.history()
        if self.missed is not None:
            self.missed.there([r["id"] for r in history])
        from kiteshell.statusbar import note_apps
        self.bar.set_notes(*note_apps(history, 3))
        counts = self.apps.counts(history)
        self.home.set_counts(counts)
        if hasattr(self, "start"):
            self.start.set_counts(counts)
            if self.shade.where != "parked" or not self.shade.motion.available:
                self.shade.update()
        heads = getattr(self, "heads", None)
        if heads is not None and heads.get_visible() and not any(r["id"] == heads.record["id"] for r in history):
            heads.put_away()
        self.on_device()

    def show_app_of(self, record, opened=True):
        """The app a notification is from comes to the front; not OPENED: the notification has nothing to open of its
        own, so the app starts if it does not run."""
        if (record.get("category") or "").startswith(("call.incoming", "call.ongoing", "x-kite.clock")):
            return                                      # the page of the call or the alarm comes, not the app
        app = self.apps.for_note(record)
        if opened and app is not None and app.key == "org.kiteos.Browser":
            return                                      # it has a window for each web app too, and brings the one the tap is for
        if app is not None and any(t["app_id"] == app.key for t in self.mover.state["tasks"]):
            self.about_to_show(app.key)
            self.mover.launch(app.key, app.name)
        elif app is not None and not opened:
            self.launch(app.id, None)

    def mute_app(self, record):
        """Its notifications are off from now on; "Undo" on the shade."""
        from kiteshell import notifyprefs
        key = notifyprefs.app_key(record.get("app_name") or "", record.get("desktop_entry") or "")

        def put(on):
            apps, _new = notifyprefs.remember(notifyprefs.read(), key)
            notifyprefs.write([dict(a, on=on) if a["name"] == key else a for a in apps])
        put(False)
        self.notes.dismiss([record["id"]])
        self.shade.kite_phone.snack("%s is turned off" % (record.get("app_name") or "It"),
                                    undo=lambda: (put(True), self.notes.restore([record])))

    # -- what did not work
    def sorry(self, words, title="That did not work"):
        """WORDS where the person looks: on the panel that is open, else as a card that does not stay in the list."""
        panel = next((s for s in (getattr(self, n, None) for n in ("quick", "shade", "start")) if s is not None and s.is_open()), None)
        if panel is not None:
            panel.kite_phone.snack(words)
        elif getattr(self, "notes", None) is not None:
            self.tell(title, words)

    def tell(self, title, words, icon="dialog-information-symbolic"):
        hints = {"transient": GLib.Variant("b", True), "urgency": GLib.Variant("y", 1)}
        self.notes.server.notify(GLib.Variant("(susssasa{sv}i)", ("KiteOS", 0, icon, title, words, [], hints, -1)))

    # -- how apps live (org.kiteos.Life1)
    to_ask = ()
    life_there = False              # the service runs (without it nothing is paused)

    def on_life(self, what, value):
        if what == "there":
            self.life_there = value
            self.take_running((self.life.value("Running") or []) if value else [])
            if not value:
                return
        if what == "Running":
            self.take_running(value)
        elif what in ("apps", "there"):
            self.life.get("ListApps", self.take_apps)
        elif what == "ended":
            app_id, why = value
            launcher = app_id + ".desktop"
            if why == "memory" and launcher in self.apps.all and launcher not in self.closed_apps:
                self.closed_apps = ([launcher] + self.closed_apps)[:6]
        elif what == "ask":
            self.ask_background(*value)

    def take_running(self, found):
        """[(app, kind, words)] -> what the shade lists, with names."""
        out = []
        for app_id, kind, text in found:
            app = self.apps.by_key(app_id)
            out.append((app.id if app else app_id, app.name if app else app_id, text, kind))
        self.running = out
        if hasattr(self, "shade"):
            self.shade.set_running(out)
        self.tell_chips()

    def take_apps(self, found):
        self.life_apps = found or []
        self.tell_chips()

    life_apps = ()

    def tell_chips(self):
        from .taskview import chip_of
        chips = {a.get("id"): chip_of(a, [(r[0].replace(".desktop", ""),) + r[1:] for r in self.running]) for a in self.life_apps}
        self.chips = {k: v for k, v in chips.items() if v}      # the plug-in hears them from kitelife itself

    def about_to_show(self, key):
        if self.life is not None:
            self.life.about_to_show(key)

    def ask_memory(self):
        if self.life is not None:
            self.free = self.life.value("MemoryFree") or 0

    def memory_free(self):
        if self.free:
            return self.free
        try:
            with open("/proc/meminfo", encoding="ascii") as f:
                for line in f:
                    if line.startswith("MemAvailable:"):
                        return int(line.split()[1]) * 1024
        except (OSError, ValueError):
            pass
        return 0

    def stop_app(self, app_id, name):
        """Stop on the shade: the app ends; what plays stops first."""
        if self.life_there:
            self.life.do("Stop", "s", app_id.replace(".desktop", ""))
        else:
            app = self.apps.all.get(app_id)
            self.mover.close(app.key if app else app_id)
        self.shade.kite_phone.snack("%s stopped" % name)

    def close_all(self):
        self.closed_apps = []
        if self.life_there:                     # it lets the paused ones hear it, and leaves what runs in the background
            self.life.do("CloseAll")
        else:
            for task in list(self.mover.state["tasks"]):
                self.mover.close(task["app_id"])
        self.tasks.put_away()
        self.go_home()

    def forget_closed(self, app_id):
        if app_id in self.closed_apps:
            self.closed_apps.remove(app_id)
        self.tasks.update()

    def ask_background(self, app_id, policy):
        """"Let ... keep working?", once for each app, as a card at the thumb;
        asked while the phone is locked, it waits for the unlock."""
        if self.locked:
            self.to_ask = [q for q in self.to_ask if q[0] != app_id] + [(app_id, policy)]
            return
        app = self.apps.by_key(app_id)
        name = app.name if app else app_id
        from . import ask
        ask.background(self, app, app_id, name, policy)

    # -- doing
    def launch(self, app_id, icon, action=None):
        """Open an app out of ICON (its place on the screen, or None)."""
        app = self.apps.all.get(app_id)
        if app is None:
            return
        self.close_panels_later()
        if app_id in self.closed_apps:
            self.closed_apps.remove(app_id)
        self.about_to_show(app.key)
        runs = self.mover.launch(app.key, app.name, icon, self.apps.icon_file(app_id))
        if runs and not action:
            self.apps.used(app_id)
        elif not self.apps.launch(app_id, action):
            self.mover.launch_failed(app.key)
            self.home.kite_phone.snack("%s did not start" % app.name)

    def close_panels_later(self):
        """With the plug-in the launch itself takes the panels away."""
        if not self.mover.plugin:
            self.close_panels()

    def close_panels(self):
        for name in ("start", "shade", "quick", "tasks"):
            surface = getattr(self, name, None)
            if surface is not None and surface.is_open():
                surface.put_away()

    def go_home(self):
        if self.mover.state["base"] == "home":
            self.home.put_away()
        self.mover.home()
        self.close_panels_later()

    def task_view(self):
        if not self.mover.task_view():
            self.tasks.toggle()

    def search(self):
        self.start.asked_for = True
        self.start.bring()
        self.start.entry.grab_focus()

    def settings(self, page):
        app = self.apps.all.get("kite-settings.desktop")
        self.close_panels_later()
        if app is not None:
            self.mover.launch(app.key, app.name, None, self.apps.icon_file(app.id))
        from .device import run
        run(["kite-settings"] + ([page] if page else []))

    @staticmethod
    def settings_found(text):
        return words.settings_found(text)

    def app_info(self, app_id):
        self.settings("apps/" + app_id.replace(".desktop", ""))

    def uninstall(self, app_id):
        """On its page in Settings, which knows where the app came from and asks."""
        self.app_info(app_id)

    def open_uri(self, uri):
        from kiteshell import appscope
        self.close_panels_later()
        try:
            Gio.AppInfo.launch_default_for_uri(uri, appscope.launch_context())
        except GLib.Error as e:
            log("%s: %s" % (uri, e.message))
            self.home.kite_phone.snack("No app opens this")

    def on_network(self, client):
        from . import weblogin
        self.weblogin = weblogin.WebLogin(self, client)

    def choose_wallpaper(self):
        self.home.done()
        self.settings("appearance")

    def choose_output(self, surface):
        from . import ask
        ask.output(self, surface or self.home)

    hand_turned = None          # the app the picture was turned for by hand

    def turn(self, side=None):
        """Turn the picture by hand (the zoom card's button), and back: with the button, or by leaving that app (SIDE False)."""
        import subprocess

        from kiteshell import tablet
        name, width, height = look.output()
        side = height > width if side is None else side
        self.hand_turned = self.mover.state["app_id"] if side else None

        def now():
            subprocess.Popen(["wlr-randr", "--output", name, "--transform", "90" if side else "normal"],
                             stdin=subprocess.DEVNULL, start_new_session=True)
            return False
        if tablet.Screen.prepare_turn(name):    # the plug-in keeps the next frame: the old picture of the movement
            GLib.timeout_add(tablet.TURN_WAIT_MS, now)
        else:
            now()

    def ring_mode(self):
        from kiteshell import shellconf
        mode = self.new_ring or shellconf.get("ring_mode")
        return mode if mode in ("ring", "vibrate", "silent") else "ring"

    new_ring = None             # chosen, and not yet in the file

    def _ring_written(self, keys):
        from kiteshell import shellconf
        if "ring_mode" in keys and shellconf.get("ring_mode") == self.new_ring:
            self.new_ring = None

    def set_ring_mode(self, mode):
        """Kept in shell.ini; feedbackd hears of it, so that it buzzes or not."""
        from kiteshell import shellconf
        from . import cards, device
        shellconf.watch(self._ring_written)
        self.new_ring = mode if mode != shellconf.get("ring_mode") else None
        device.set_choice("ring_mode", mode)
        profile = next(m[3] for m in cards.MODES if m[0] == mode)
        try:
            self.get_dbus_connection().call(
                "org.sigxcpu.Feedback", "/org/sigxcpu/Feedback", "org.freedesktop.DBus.Properties", "Set",
                GLib.Variant("(ssv)", ("org.sigxcpu.Feedback", "Profile", GLib.Variant("s", profile))), None,
                Gio.DBusCallFlags.NO_AUTO_START, 1000, None, None)
        except (GLib.Error, AttributeError):
            pass

    def power_menu(self):
        if self.locked:                                 # the lock screen shows its own
            self.tell_lock("power-menu")
            return
        from . import cards
        if self.power_card is None:
            self.power_card = cards.PowerMenu(self)
        self.power_card.toggle()

    def end(self, how):
        """HOW: "shutdown" or "restart". Asks first when an app says that something would be lost."""
        from . import ask
        words = "Shut down" if how == "shutdown" else "Restart"

        def look(found):
            names = [self.name_of(a.get("id")) for a in found or [] if a.get("unsaved")]
            if not names:
                self.really_end(how)
                return
            ask.card(self, "%s %s work that is not saved" % (", ".join(names[:3]), "has" if len(names) == 1 else "have"),
                     "It is lost when the phone switches off.", [(words + " all the same", lambda: self.really_end(how), False), ("Go back", None, True)])
        if self.life is not None and self.life_there:
            self.life.get("ListApps", look)
        else:
            look(None)

    def name_of(self, app_id):
        app = self.apps.by_key(app_id)
        return app.name if app else app_id

    def really_end(self, how):
        from . import ask, ending
        laptop.mark_ending()

        def refused(words):
            try:
                os.unlink(laptop.ending_path())         # a shell that ends now is not to stay away
            except OSError:
                pass
            ask.card(self, "The phone stays on" if how == "shutdown" else "The phone did not restart", words, [("OK", None, True)])
        ending.end(how, refused)

    def lock(self, down=False):
        if down:
            os.makedirs(os.path.dirname(laptop.ending_path()), exist_ok=True)
            with open(os.path.join(os.path.dirname(laptop.ending_path()), "lock-down"), "w", encoding="ascii"):
                pass
        from .device import run
        run(["kite-lock"])

    @staticmethod
    def screenshot():
        from .device import run
        run(["/usr/lib/kite/shell/kite-screenshot"])

    def share(self, paths):
        from . import share
        share.ShareSheet(self, paths).open()

    def share_text(self, words):
        from . import share
        share.ShareSheet(self, words=words).open()

    def emergency(self):
        from . import emergency
        emergency.open_dialler(self)

    # -- the lock screen (a program of its own)
    def start_lock_watch(self):
        bus = self.get_dbus_connection()
        Gio.bus_watch_name_on_connection(bus, "org.kiteos.Lock", Gio.BusNameWatcherFlags.NONE,
                                         lambda *_a: self.lock_changed(True), lambda *_a: self.lock_changed(False))
        from . import lockfeed
        self.feed = lockfeed.Feed(self, bus)

    def lock_changed(self, locked):
        if locked == self.locked:
            return
        self.locked = locked
        if locked:
            self.close_panels()
            if self.heads.get_visible():
                self.heads.put_away()
            self.minutes.stop()                         # the lock screen has its own clock
        else:
            self.minutes.start()
            self.minute()
            self.ring_card()
            if hasattr(self, "cardslot"):
                self.cardslot.phone_unlocked()
            waiting, self.to_ask = self.to_ask, []
            for app_id, policy in waiting[:3]:
                self.ask_background(app_id, policy)

    def tell_lock(self, action):
        self.get_dbus_connection().call("org.kiteos.Lock", "/org/kiteos/Lock", "org.gtk.Actions", "Activate",
                                        GLib.Variant("(sava{sv})", (action, [], {})), None, Gio.DBusCallFlags.NO_AUTO_START,
                                        1000, None, None)


def give_back_memory():
    """What a closed panel let go of goes back to the system (glibc keeps it
    otherwise); once, a few seconds after the last one closed."""
    if _give["due"]:
        GLib.source_remove(_give["due"])

    def now():
        _give["due"] = 0
        import ctypes
        import gc
        gc.collect()
        try:
            ctypes.CDLL(None).malloc_trim(0)
        except (AttributeError, OSError):
            pass
        return False
    _give["due"] = GLib.timeout_add_seconds(4, now)


_give = {"due": 0}


def main(argv):
    if argv[1:2] in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    shell = Shell()
    try:
        shell.register(None)
    except GLib.Error as e:
        log("cannot start: %s" % e.message)
        return 1
    remote = shell.get_is_remote()
    status = shell.run(argv[:1])
    if shell.restart_wanted:
        sys.stdout.flush()
        os.execv(sys.executable, [sys.executable] + sys.argv)
    return laptop.ALREADY if remote else (status or shell.exit_status)

