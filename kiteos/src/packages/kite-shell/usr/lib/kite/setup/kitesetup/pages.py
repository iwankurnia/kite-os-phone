"""The setup's pages, in the order Windows asks: Region, Language and
formats, Keyboard, Network, Updates, Account, Sign-in, Extras, Getting
ready. Each page builds its part of the card once, says which buttons the
bar shows, and moves on through the app (app.forward()); whatever needs root
goes through the helper (kitesetup/helper.py), never on the main loop.
"""
import glob
import json
import os
import subprocess

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

import kiteui as ui  # noqa: E402

from . import helper, login, net, rules, view, world  # noqa: E402

AVATARS = os.environ.get("KITE_AVATARS", "/usr/share/kite/avatars")


def kite_update():
    return os.environ.get("KITE_UPDATE", "/usr/bin/kite-update")


class Page:
    id = ""
    dot = 0
    icons = ["image-missing"]
    title = ""
    text = None
    back = True
    skip = None
    primary = "Next"

    def __init__(self, app):
        self.app = app
        self.widget = None

    # what the frame asks
    def icon_names(self):
        return self.icons

    def title_text(self):
        return self.title

    def text_text(self):
        return self.text

    def buttons(self):
        return {"back": self.back, "skip": self.skip, "primary": self.primary, "primary_ok": self.ready()}

    def ready(self):
        return True

    # the life of a page
    def wanted(self):
        return True

    def build(self):
        return Gtk.Box()

    def enter(self):
        pass

    def leave(self):
        pass

    def focus(self):
        return None

    def on_primary(self):
        self.app.forward()

    def on_skip(self):
        self.app.forward()

    def on_back(self):
        self.app.backward()

    def refresh(self):
        """The bar and the side again (after the page's state changed)."""
        if self.app.current is self:
            self.app.frame.set_side(self.icon_names(), self.title_text(), self.text_text(), self.dot)
            self.app.frame.set_buttons(**self.buttons())


# ------------------------------------------------------------- region --
class RegionPage(Page):
    id = "region"
    icons = ["preferences-desktop-locale-symbolic", "globe-symbolic"]
    title = "Is this the right country or region?"
    text = "It sets the time zone and how dates and numbers look."
    back = False

    def build(self):
        names = self.app.countries
        items = [(code, name, None, code) for code, name in world.sorted_countries(names)]
        chosen = self.app.state.get("country") or self.app.guess_country()
        self.chooser = view.Chooser("Search countries", items, chosen, self.on_choose,
                                    chosen_icon=["mark-location-symbolic"])
        self.chooser.search.connect("activate", self.on_enter)
        return self.chooser

    def on_choose(self, code):
        self.refresh()

    def on_enter(self, entry):
        if not entry.get_text().strip():
            self.app.on_primary()

    def ready(self):
        return bool(self.chooser.chosen)

    def focus(self):
        return self.chooser.search

    def on_primary(self):
        code = self.chooser.chosen
        if code != self.app.state.get("country"):
            # a new country: its own time zone and formats, worked out again
            self.app.save(country=code, zone=None, formats=None)
        self.app.forward()


# ----------------------------------------------------------- language --
class LanguagePage(Page):
    id = "language"
    icons = RegionPage.icons
    title = "Language and formats"

    def build(self):
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(150)
        self.waiting = Gtk.Spinner()
        self.waiting.set_halign(Gtk.Align.CENTER)
        self.waiting.set_valign(Gtk.Align.CENTER)
        self.stack.add_named(self.waiting, "waiting")
        self.choosing = None
        self.choosers = {}
        self.fields = None
        return self.stack

    def enter(self):
        if self.fields is None:
            self.waiting.start()
            self.stack.set_visible_child_name("waiting")
            self.app.when_ready("locales", self.make_fields)
        else:
            self.update_fields()
            self.show("fields")

    def defaults(self):
        state, langs = self.app.state, self.app.locales
        language = state.get("language")
        if language not in langs:
            language = "en_GB.UTF-8" if "en_GB.UTF-8" in langs else sorted(langs)[0] if langs else "C.UTF-8"
        country = state.get("country") or "GB"
        formats = state.get("formats")
        if formats not in langs:
            formats = world.default_format(country, langs, language)
        zone = state.get("zone")
        zones = self.app.zones.get(country, [])
        if not zone or not world.zone_ok(zone, self.app.root):
            zone = zones[0] if zones else "UTC"
        return language, formats, zone

    def make_fields(self):
        self.waiting.stop()
        self.buttons_by = {}
        box = view.vbox(spacing=18)
        for key, caption in (("language", "Language"), ("formats", "Formats (dates, numbers, money)"),
                             ("zone", "Time zone")):
            button = Gtk.Button()
            ui.add_class(button, "kite-pill", "kx-field-button")
            inner = Gtk.Box(spacing=8)
            words = view.label("")
            words.set_ellipsize(Pango.EllipsizeMode.END)
            inner.pack_start(words, True, True, 0)
            inner.pack_end(ui.icon_image("pan-down-symbolic", 16), False, False, 0)
            button.add(inner)
            button.words = words
            button.connect("clicked", lambda _b, k=key: self.open(k))
            self.buttons_by[key] = button
            box.pack_start(view.field(caption, button), False, False, 0)
        box.pack_start(view.label("Change any of these later in Settings > Region and language.", "kx-text",
                                  wrap=True), False, False, 0)
        self.fields = box
        box.show_all()
        self.stack.add_named(box, "fields")
        self.update_fields()
        self.show("fields")

    def update_fields(self):
        language, formats, zone = self.defaults()
        self.app.save(language=language, formats=formats, zone=zone)
        labels = self.app.locales
        self.buttons_by["language"].words.set_text(world.language_label(labels.get(language, (language, ""))))
        example = world.format_example(formats, self.app.root)
        words = world.format_label(labels.get(formats, (formats, "")))
        territory = labels.get(formats, ("", ""))[1]
        alone = sum(1 for names in labels.values() if names[1] == territory) == 1
        self.buttons_by["formats"].words.set_text(" · ".join(p for p in (territory if territory and alone else words,
                                                                       example) if p))
        self.buttons_by["zone"].words.set_text(self.app.zone_labels.get(zone) or world.zone_label(zone))

    def open(self, key):
        language, formats, zone = self.defaults()
        country = self.app.state.get("country") or ""
        old = self.choosers.get(key)
        if old is not None and key == "zone" and getattr(old, "country", None) != country:
            # another country since: its cities first again
            self.stack.remove(old)
            del self.choosers[key]
        if key not in self.choosers:
            labels = self.app.locales
            if key == "language":
                items = sorted(((lang, world.language_label(names), None, lang) for lang, names in labels.items()),
                               key=lambda item: item[1].lower())
                chooser = view.Chooser("Search languages", items, language, lambda k: self.chosen("language", k))
            elif key == "formats":
                items = sorted(((lang, world.format_label(names), None, lang) for lang, names in labels.items()),
                               key=lambda item: item[1].lower())
                chooser = view.Chooser("Search countries and languages", items, formats,
                                       lambda k: self.chosen("formats", k))
            else:
                mine = self.app.zones.get(country, [])
                labels = self.app.zone_labels
                items = [(z, labels.get(z) or world.zone_label(z), z if z != "UTC" else None, z)
                         for z in mine + sorted((z for z in labels if z not in mine), key=world.zone_city)]
                chooser = view.Chooser("Search cities", items, zone, lambda k: self.chosen("zone", k), first=mine)
                chooser.country = country
            chooser.show_all()
            self.choosers[key] = chooser
            self.stack.add_named(chooser, key)
        else:
            self.choosers[key].set_chosen({"language": language, "formats": formats, "zone": zone}[key])
            self.choosers[key].show_all_rows()
        self.show(key)

    def chosen(self, key, value):
        self.app.save(**{key: value})
        self.update_fields()
        self.show("fields")

    def show(self, name):
        self.choosing = name if name not in ("fields", "waiting") else None
        self.stack.set_visible_child_name(name)
        if self.choosing:
            self.choosers[name].search.grab_focus()
        self.refresh()

    def buttons(self):
        if self.choosing:
            return {"back": True, "skip": None, "primary": None}
        return Page.buttons(self)

    def ready(self):
        return self.fields is not None

    def on_back(self):
        if self.choosing:
            self.show("fields")
        else:
            self.app.backward()

    def focus(self):
        return self.app.frame.primary


# ----------------------------------------------------------- keyboard --
class KeyboardPage(Page):
    id = "keyboard"
    dot = 1
    icons = ["input-keyboard-symbolic"]
    title = "Is this the right keyboard layout?"
    text = "Try a few keys in the box. You can add a second layout below."

    def build(self):
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(150)
        self.list = ui.Card()
        self.list.connect("row-activated", self.on_row)
        self.test = Gtk.Entry(placeholder_text="Type here to test the layout")
        self.test.set_hexpand(True)
        self.test.connect("activate", lambda _e: self.app.on_primary())
        self.second = Gtk.Box()
        main = view.vbox(self.list, self.test, self.second, spacing=12)
        self.stack.add_named(main, "main")
        self.chooser = None
        self.choosing = None
        self.names = {}
        return self.stack

    def layouts(self):
        current = self.app.state.get("layouts")
        if not current:
            current = [c for c in (world.keyboard_file(self.app.root).get("XKBLAYOUT") or "us").split(",") if c]
        return current[:2] or ["us"]

    def enter(self):
        self.app.when_ready("locales", self.fill)

    def fill(self):
        self.names = self.app.layouts
        layouts = self.layouts()
        self.list.clear()
        country = self.app.state.get("country") or ""
        for code in world.suggested_layouts(country, layouts[:1], self.names):
            row = view.PickRow(code, self.names.get(code, code),
                               icon_names=["input-keyboard-symbolic"] if code == layouts[0] else None)
            row.set_chosen(code == layouts[0])
            self.list.add(row)
        more = view.PickRow(None, "More layouts", icon_names=["view-more-horizontal-symbolic", "view-more-symbolic"],
                            end=ui.icon_image("go-next-symbolic", 16))
        self.list.add(more)
        self.list.show_all()
        for child in self.second.get_children():
            self.second.remove(child)
        if len(layouts) > 1:
            remove = ui.pill_button("Remove", flat=True)
            remove.connect("clicked", lambda _b: self.change(layouts[:1]))
            card = ui.Card()
            card.add_row(ui.Row(self.names.get(layouts[1], layouts[1]), "Second layout · switch with Alt+Shift",
                                icon="input-keyboard-symbolic", control=remove))
            self.second.pack_start(card, True, True, 0)
        else:
            add = ui.pill_button("Add a second layout", icon="list-add-symbolic", flat=True)
            add.set_halign(Gtk.Align.CENTER)
            add.set_hexpand(True)
            add.connect("clicked", lambda _b: self.open("second"))
            self.second.pack_start(add, True, True, 0)
        self.second.show_all()
        self.show("main")

    def on_row(self, _list, row):
        if row.key is None:
            self.open("first")
        elif row.key != self.layouts()[0]:
            self.change([row.key] + [c for c in self.layouts()[1:] if c != row.key])

    def open(self, which):
        self.choosing = which
        if self.chooser is None:
            items = sorted(((code, words, None, code) for code, words in self.names.items()),
                           key=lambda item: item[1].lower())
            self.chooser = view.Chooser("Search keyboard layouts", items, None, self.picked)
            self.chooser.show_all()
            self.stack.add_named(self.chooser, "more")
        layouts = self.layouts()
        self.chooser.set_chosen(layouts[0] if which == "first" else (layouts[1] if len(layouts) > 1 else None))
        self.chooser.show_all_rows()
        self.show("more")

    def picked(self, code):
        layouts = self.layouts()
        if self.choosing == "second":
            wanted = layouts[:1] + ([code] if code != layouts[0] else [])
        else:
            wanted = [code] + [c for c in layouts[1:] if c != code]
        self.choosing = None
        if wanted != layouts:
            self.change(wanted)
        else:
            self.show("main")

    def change(self, layouts):
        """A new layout is used once setup has started again: setup is
        saved at this page and quits, greetd starts it again with it."""
        self.app.change_keyboard(layouts)

    def show(self, name):
        self.stack.set_visible_child_name(name)
        if name == "more":
            self.chooser.search.grab_focus()
        else:
            self.choosing = None
            self.test.grab_focus()
        self.refresh()

    def buttons(self):
        if self.stack.get_visible_child_name() == "more":
            return {"back": True, "skip": None, "primary": None}
        return Page.buttons(self)

    def on_back(self):
        if self.stack.get_visible_child_name() == "more":
            self.show("main")
        else:
            self.app.backward()

    def focus(self):
        return self.test


# ------------------------------------------------------------ network --
class NetworkPage(Page):
    id = "network"
    dot = 2
    icons = ["network-wireless-symbolic"]
    title = "Let’s connect you to a network"
    text = "With a network KiteOS gets the latest updates and the extras you choose."
    skip = "I don’t have internet"

    def build(self):
        self.devices = {"wired": False, "wifi": False, "wifi_connected": ""}
        self.found = []
        self.selected = None
        self.looking = False
        self.later = 0
        self.again = False
        self.looked = False         # the first scan has had its time
        self.list = ui.Card()
        self.list.connect("row-activated", self.on_row)
        self.scroll = ui.add_class(Gtk.ScrolledWindow(), "kx-scroll")
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_propagate_natural_height(True)
        self.scroll.set_max_content_height(342)
        self.scroll.add(self.list)
        self.empty = view.label("Looking for networks…", "kx-text", wrap=True)
        # the password (or a hidden network's name and password) under the list
        self.name_entry = Gtk.Entry()
        self.name_entry.set_hexpand(True)
        self.name_entry.connect("activate", lambda _e: self.password.grab_focus())
        self.name_field = view.field("Network name", self.name_entry)
        self.password = Gtk.Entry(visibility=False, input_purpose=Gtk.InputPurpose.PASSWORD)
        self.password.set_hexpand(True)
        self.password.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "view-reveal-symbolic")
        self.password.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, "Show the password")
        self.password.connect("icon-press", self.reveal)
        self.password.connect("activate", lambda _e: self.connect_selected())
        self.password_field = view.field("Password", self.password)
        self.password_caption = self.password_field.get_children()[0]
        self.join = ui.pill_button("Connect", suggested=True)
        self.join.set_halign(Gtk.Align.END)
        self.join.connect("clicked", lambda _b: self.connect_selected())
        self.form = view.vbox(self.name_field, self.password_field, self.join, spacing=10)
        self.form.set_no_show_all(True)
        return view.vbox(self.scroll, self.empty, self.form, spacing=12)

    def enter(self):
        self.look()
        # nmcli's first list may come before the first scan has: once more, later
        self.later = GLib.timeout_add_seconds(6, self.look_later)

    def leave(self):
        if self.later:
            GLib.source_remove(self.later)
            self.later = 0

    def reveal(self, entry, *_args):
        shown = not entry.get_visibility()
        entry.set_visibility(shown)
        entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY,
                                      "view-conceal-symbolic" if shown else "view-reveal-symbolic")
        entry.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, "Hide the password" if shown else "Show the password")

    def look_later(self):
        self.later = 0
        self.looked = True
        self.look()
        return GLib.SOURCE_REMOVE

    def net_changed(self):
        self.look()

    def look(self):
        if self.looking:
            self.again = True
            return
        self.looking = True
        ui.run_async(self.app.look_network, self.got, lambda e: self.got(({}, [])))

    def got(self, result):
        self.looking = False
        self.devices, self.found = result[0] or self.devices, result[1]
        self.show_list()
        if self.again:
            self.again = False
            self.look()

    def connected(self):
        return bool(self.devices.get("wired") or self.devices.get("wifi_connected") or self.app.online)

    def ready(self):
        return self.connected()

    def show_list(self):
        # Typing goes on while the list is made again: the text box keeps the keyboard, a row gets it back.
        keep = self.selected
        focus = self.app.window.get_focus()
        focus = getattr(focus, "key", None) if isinstance(focus, view.PickRow) else None
        self.list.clear()
        if self.devices.get("wired"):
            row = view.PickRow("wired", "Connected by cable", None, ["network-wired-symbolic"])
            row.set_chosen(True)
            self.list.add(row)
        for item in self.found:
            words = {"none": "Open", "wpa-psk": "Secured", "sae": "Secured"}.get(
                item["security"], "Set this one up later in Settings > Network")
            if item["in_use"]:
                words = "Connected"
            button = ui.pill_button("Connect", suggested=True)
            button.set_no_show_all(True)
            button.connect("clicked", lambda _b, s=item["ssid"]: self.pick(s, go=True))
            row = view.PickRow(item["ssid"], item["ssid"], words, [net.signal_icon(item["signal"])], end=button)
            row.item = item
            row.set_chosen(item["in_use"])
            self.list.add(row)
        if self.devices.get("wifi") or self.found:
            hidden = view.PickRow("hidden", "Hidden network", None,
                                  ["network-wireless-offline-symbolic"],
                                  end=ui.icon_image("go-next-symbolic", 16))
            self.list.add(hidden)
        self.list.show_all()
        nothing = not self.found and not self.devices.get("wired")
        self.empty.set_text("Looking for networks…" if self.devices.get("wifi") and not self.looked else
                            "No network found. Plug in a network cable, or go on without internet.")
        self.empty.set_visible(nothing)
        self.scroll.set_visible(bool(self.list.get_children()))
        if keep:
            self.pick(keep, focus=False)
        row = self.row_of(focus) if focus else None
        if row is not None:
            row.grab_focus()
        self.refresh()

    def row_of(self, key):
        return next((r for r in self.list.get_children() if r.key == key), None)

    def on_row(self, _list, row):
        if row.key == "wired":
            return
        self.pick(row.key)

    def pick(self, key, go=False, focus=True):
        """The network KEY is the chosen one: its password box shows and, when a person chose it (FOCUS), has the
        keyboard. GO: connect, where nothing has to be typed first."""
        self.selected = key
        for row in self.list.get_children():
            if row.end is not None and isinstance(row.end, Gtk.Button):
                row.end.set_visible(row.key == key and not getattr(row, "item", {}).get("in_use"))
        if key == "hidden":
            self.password_caption.set_text("Password (empty for an open network)")
            self.name_field.show_all()
            self.password_field.show_all()
            self.form.show()
            self.join.show()
            if focus:
                self.name_entry.grab_focus()
            return
        row = self.row_of(key)
        item = getattr(row, "item", None) if row is not None else None
        self.name_field.hide()
        if item is None or item["in_use"]:
            self.form.hide()
            return
        if item["security"] not in ("none", "wpa-psk", "sae"):
            self.form.hide()
            if not focus:
                return
            self.app.frame.say("%s needs a company sign-in: set it up after setup in Settings > Network."
                               % item["ssid"], error=False)
            return
        if item["security"] == "none":
            self.form.hide()
            if go:
                self.connect_selected()
            return
        self.password_caption.set_text("Password for %s" % item["ssid"])
        self.password_field.show_all()
        self.join.hide()
        self.form.show()
        if go and self.password.get_text():
            self.connect_selected()
        elif focus:
            self.password.grab_focus()

    def connect_selected(self):
        key = self.selected
        if key is None:
            return
        if key == "hidden":
            ssid = self.name_entry.get_text()
            security = "wpa-psk" if self.password.get_text() else "none"
            extra = ["--hidden"]
        else:
            row = self.row_of(key)
            if row is None or not hasattr(row, "item"):
                return
            ssid, security, extra = row.item["ssid"], row.item["security"], []
        psk = self.password.get_text() if security != "none" else ""
        problem = rules.ssid_problem(ssid) or rules.psk_problem(psk, security)
        if problem:
            self.app.frame.say(problem)
            return
        self.app.frame.set_busy("Connecting to %s…" % ssid)

        def done(rc, lines):
            self.app.frame.set_busy(None)
            if rc == 0:
                self.password.set_text("")
                self.form.hide()
                self.app.frame.say("Connected to %s." % ssid, error=False)
                self.app.save(offline=False)
            else:
                self.app.frame.say(helper.words(lines))
            self.look()
        helper.call(["wifi", ssid, security] + extra, done=done, secret=psk if security != "none" else None)

    def on_skip(self):
        self.app.save(offline=True)
        self.app.forward()

    def on_primary(self):
        self.app.save(offline=False)
        self.app.forward()

    def buttons(self):
        b = Page.buttons(self)
        if self.connected():
            b["skip"] = None
        return b

    def focus(self):
        return self.app.frame.primary if self.connected() else None


# ------------------------------------------------------------ updates --
class UpdatesPage(Page):
    id = "updates"
    dot = 3
    icons = ["software-update-available-symbolic", "system-software-update-symbolic"]
    text = "KiteOS installs important fixes before you start. This may take a few minutes."

    def wanted(self):
        return self.app.online and not self.app.state.get("offline")

    def build(self):
        self.phase = "idle"          # checking, installing, done, failed
        self.pulse = 0
        self.bar = ui.add_class(Gtk.ProgressBar(), "kx-progress")
        self.bar.set_pulse_step(0.08)
        self.words = view.label("", "kx-text", wrap=True)
        self.note = ui.Card()
        self.note.add_row(ui.Row("Restart needed?", "No: the desktop opens straight after setup.",
                                 icon="emblem-ok-symbolic"))
        self.note.set_no_show_all(True)
        self.log = []
        return view.vbox(self.bar, self.words, self.note, spacing=14)

    def title_text(self):
        return {"installing": "Updating KiteOS", "done": "KiteOS is up to date",
                "failed": "Updates will wait"}.get(self.phase, "Checking for updates")

    def enter(self):
        if self.app.state.get("updated"):
            self.finish("done", "Updates are installed.")
            return
        if self.phase in ("checking", "installing"):
            return
        self.check()

    def leave(self):
        self.stop_pulse()

    def start_pulse(self):
        if not self.pulse:
            # only while kite-update works: nothing to measure, so the bar moves
            self.pulse = GLib.timeout_add(150, lambda: (self.bar.pulse(), True)[1])

    def stop_pulse(self):
        if self.pulse:
            GLib.source_remove(self.pulse)
            self.pulse = 0

    def check(self):
        self.phase = "checking"
        self.words.set_text("Asking for the newest KiteOS…")
        self.start_pulse()
        self.refresh()

        def work():
            r = subprocess.run([kite_update(), "--check", "--json"], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=120)
            return json.loads(r.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
        ui.run_async(work, self.checked, lambda e: self.finish("failed", "KiteOS can't look for updates now. "
                                                                          "App Centre's Updates page does it later."))

    def checked(self, answer):
        if self.phase != "checking" or self.app.current is not self:
            return
        state = answer.get("state") if isinstance(answer, dict) else "error"
        if state == "current":
            self.app.save(updated=True)
            self.finish("done", "KiteOS is up to date (%s)." % answer.get("tag", "") if answer.get("tag")
                        else "KiteOS is up to date.")
            return
        if state != "updates":
            self.finish("failed", (answer.get("message") or "KiteOS can't look for updates now.") +
                        " App Centre's Updates page does it later.")
            return
        packages = answer.get("packages") or []
        names = ["%s %s" % (p[0], p[2]) for p in packages if len(p) >= 3]
        shown = " · ".join(names[:2]) + (" · %d more" % (len(names) - 2) if len(names) > 2 else "")
        self.install(shown or "KiteOS %s" % answer.get("tag", ""))

    def install(self, shown):
        self.phase = "installing"
        self.words.set_text(shown)
        self.note.set_no_show_all(False)
        self.note.show_all()
        self.app.frame.set_busy("Installing… keep the computer on.")
        self.refresh()
        helper.call(["update"], done=self.installed, line=self.log.append)

    def installed(self, rc, lines):
        self.app.frame.set_busy(None)
        if rc == 0:
            self.app.save(updated=True)
            self.finish("done", "Updates are installed.")
        else:
            self.finish("failed", helper.words(lines))

    def finish(self, phase, words):
        self.phase = phase
        self.stop_pulse()
        self.bar.set_fraction(1.0 if phase == "done" else 0.0)
        self.words.set_text(words)
        self.refresh()

    def buttons(self):
        if self.phase == "installing":
            return {"back": False, "skip": None, "primary": None}
        if self.phase in ("done", "failed"):
            return {"back": True, "skip": None, "primary": "Next", "primary_ok": True}
        return {"back": True, "skip": "Skip for now", "primary": None}

    def on_skip(self):
        self.stop_pulse()
        self.phase = "idle"
        self.app.forward()

    def on_back(self):
        self.stop_pulse()
        if self.phase == "checking":
            self.phase = "idle"
        self.app.backward()

    def focus(self):
        return self.app.frame.skip if self.phase == "checking" else self.app.frame.primary


# ------------------------------------------------------------ account --
class AccountPage(Page):
    id = "account"
    dot = 4
    icons = ["avatar-default-symbolic", "system-users-symbolic"]
    title = "Who’s going to use this computer?"
    text = "This account can change settings and install apps. Add more people later in Settings."

    def build(self):
        state = self.app.state
        self.pictures = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=9,
                                    min_children_per_line=3, homogeneous=True)
        ui.add_class(self.pictures, "kite-round-picker")
        self.pictures.connect("child-activated", self.on_picture)
        self.picture = state.get("picture")
        files = sorted(glob.glob(os.path.join(AVATARS, "*.svg")))[:8]
        for path in [None] + files:
            child = ui.round_choice(ui.Avatar(52, path), 52)
            child.path = path
            child.get_accessible().set_name(os.path.splitext(os.path.basename(path))[0] if path else "No picture")
            if path == self.picture:
                ui.add_class(child, "kite-chosen")
            self.pictures.add(child)

        def entry(text="", password=False):
            e = Gtk.Entry(text=text or "", width_chars=8)
            e.set_hexpand(True)
            e.connect("activate", lambda _e: self.app.on_primary())     # Enter = Next
            if password:
                e.set_visibility(False)
                e.set_input_purpose(Gtk.InputPurpose.PASSWORD)
            return e
        self.full = entry(state.get("full_name"))
        self.user = entry(state.get("user"))
        self.pw1 = entry(password=True)
        self.pw2 = entry(password=True)
        self.host = entry(state.get("host"))
        self.auto_user = not state.get("user") or state.get("user") == rules.suggest_user(state.get("full_name", ""))
        self.auto_host = not state.get("host") or state.get("host") == rules.suggest_host(
            state.get("user", ""), self.app.chassis)
        self.setting = False
        self.full.connect("changed", self.on_full)
        self.user.connect("changed", self.on_user)
        for e in (self.full, self.user, self.pw1, self.pw2, self.host):
            e.connect("changed", lambda _e: self.app.current is self and self.app.frame.say(None))
        self.host.connect("changed", lambda _e: self.setting or setattr(self, "auto_host", False))
        grid = Gtk.Grid(row_spacing=14, column_spacing=16, column_homogeneous=True)
        grid.attach(view.field("Your name", self.full), 0, 0, 1, 1)
        grid.attach(view.field("User name", self.user), 1, 0, 1, 1)
        grid.attach(view.field("Password", self.pw1), 0, 1, 1, 1)
        grid.attach(view.field("Password again", self.pw2), 1, 1, 1, 1)
        grid.attach(view.field("Computer name", self.host), 0, 2, 1, 1)
        return view.vbox(self.pictures, grid, spacing=18)

    def on_picture(self, _box, child):
        self.picture = child.path
        for other in self.pictures.get_children():
            context = other.get_style_context()
            (context.add_class if other is child else context.remove_class)("kite-chosen")

    def on_full(self, _entry):
        if self.auto_user:
            self.setting = True
            self.user.set_text(rules.suggest_user(self.full.get_text(), self.taken()))
            self.setting = False

    def on_user(self, _entry):
        if not self.setting:
            self.auto_user = False
        if self.auto_host:
            self.setting = True
            self.host.set_text(rules.suggest_host(self.user.get_text(), self.app.chassis))
            self.setting = False

    def taken(self):
        ours = self.app.state.get("account_made")
        return {name for name in self.app.user_names() if name != ours}

    def focus(self):
        return self.full

    def on_primary(self):
        full, user, host = self.full.get_text().strip(), self.user.get_text().strip(), self.host.get_text().strip()
        pw1, pw2 = self.pw1.get_text(), self.pw2.get_text()
        made = self.app.state.get("account_made")
        same = (made == user and full == self.app.state.get("full_name") and self.picture == self.app.state.get("picture"))
        if same and not pw1 and not pw2 and not rules.host_problem(host):
            self.app.save(host=host)
            self.app.forward()
            return
        for problem in (rules.full_name_problem(full), rules.user_problem(user, self.taken()),
                        rules.password_problem(pw1, pw2), rules.host_problem(host)):
            if problem:
                self.app.frame.say(problem)
                return
        self.app.frame.set_busy("Making your account…")

        def done(rc, lines):
            self.app.frame.set_busy(None)
            if rc != 0:
                self.app.frame.say(helper.words(lines))
                return
            self.app.password = pw1             # memory only, for greetd at the end
            self.pw1.set_text("")
            self.pw2.set_text("")
            self.app.save(full_name=full, user=user, host=host, picture=self.picture, account_made=user)
            self.app.frame.say(None)
            self.app.forward()
        helper.call(["user", user, full] + ([self.picture] if self.picture else []), done=done, secret=pw1)


# ------------------------------------------------------------ sign-in --
class SigninPage(Page):
    id = "signin"
    dot = 5
    skip = "Later"

    def wanted(self):
        hw = self.app.hardware or {}
        return bool(self.app.state.get("account_made")) and bool(hw.get("face") or hw.get("fingerprint"))

    def kinds(self):
        hw = self.app.hardware or {}
        return [k for k in ("face", "fingerprint") if hw.get(k)]

    def icon_names(self):
        return ["camera-web-symbolic", "auth-face-symbolic"] if "face" in self.kinds() else \
            ["auth-fingerprint-symbolic", "fingerprint-symbolic"]

    def title_text(self):
        kinds = self.kinds()
        return "Sign in with your %s?" % (" or ".join({"face": "face", "fingerprint": "fingerprint"}[k]
                                                         for k in kinds) or "face")

    def text_text(self):
        kinds = self.kinds()
        what = {"face": "a face-recognition camera", "fingerprint": "a fingerprint reader"}
        return "This computer has %s. Your password always works too." % " and ".join(what[k] for k in kinds)

    def build(self):
        self.added = set(self.app.state.get("signin_added") or [])
        self.card = ui.Card()
        self.rows = {}
        for kind, words, how, icon in (("face", "Face", "Look at the camera for a few seconds",
                                        "camera-web-symbolic"),
                                       ("fingerprint", "Fingerprint", "Touch the reader a few times",
                                        "auth-fingerprint-symbolic")):
            here = kind in self.kinds()
            button = ui.pill_button("Set up", suggested=True)
            button.connect("clicked", lambda _b, k=kind: self.enrol(k))
            missing = "No face-recognition camera found" if kind == "face" else "No fingerprint reader found"
            row = ui.Row(words, how if here else missing, icon=icon, control=button if here else None)
            row.button = button
            self.rows[kind] = row
            self.card.add_row(row)
        self.switches = {}
        places = ui.Card()
        for place, words, sub, on in (("login", "Signing in", None, True),
                                      ("lock", "Unlocking the screen", None, True),
                                      ("admin", "Admin passwords", "Installing apps, changing system settings", False)):
            switch = Gtk.Switch(active=self.app.state.get("signin_places", {}).get(place, on))
            self.switches[place] = switch
            places.add_row(ui.Row(words, sub, control=switch))
        self.places = places
        self.mark()
        return view.vbox(self.card, view.label("Use it for", "kite-section"), places, spacing=12)

    def mark(self):
        for kind, row in self.rows.items():
            if kind in self.added:
                row.set_subtitle("Added")
                row.button.set_label("Again")
                row.button.get_style_context().remove_class("suggested-action")

    def enrol(self, kind):
        row = self.rows[kind]
        row.set_subtitle("Look at the camera…" if kind == "face" else "Touch the reader…")
        self.app.frame.set_busy("Setting up %s…" % ("face sign-in" if kind == "face" else "your fingerprint"))

        def line(text):
            words = step_words(text)
            if words:
                row.set_subtitle(words)

        def done(rc, lines):
            self.app.frame.set_busy(None)
            if rc == 0:
                self.added.add(kind)
                self.app.save(signin_added=sorted(self.added))
                self.mark()
            else:
                row.set_subtitle("Not added. Try again.")
                self.app.frame.say(helper.words(lines))
        helper.call(["signin", "add", kind], done=done, line=line)

    def on_primary(self):
        """The choices are saved and switched on during Getting ready, after
        greetd has checked the password: a face or a finger ticked for the
        login screen now would let PAM skip the password, and the keyring
        would not be opened with it."""
        self.app.save(signin_places={place: s.get_active() for place, s in self.switches.items()})
        self.app.forward()

    def focus(self):
        kind = next((k for k in self.kinds() if k not in self.added), None)
        return self.rows[kind].button if kind else self.app.frame.primary


def step_words(line):
    """fprintd-enroll's and Howdy's lines in plain words (Settings' own)."""
    try:
        from kitesettings import signin
        words = signin.step_words(line)
        if words:
            return words
    except Exception:                       # noqa: BLE001 - only the words are lost
        pass
    low = line.lower()
    if "scan complete" in low or "face model saved" in low:
        return "Done: your face is added."
    if "no face" in low:
        return "No face seen. Look at the camera."
    return None


# ------------------------------------------------------------- extras --
EXTRAS = (
    ("kite-phone", "Phone", "Your Android phone’s apps and notifications on KiteOS", "phone-symbolic"),
    ("kite-firewall", "Firewall", "Block incoming connections, per network", "security-high-symbolic"),
    ("kite-notes", "Notes", "Notebooks for typing, touch and pen", "accessories-text-editor-symbolic"),
    ("kite-machines", "Machines", "Containers and virtual machines, like Docker Desktop and VMware",
     "computer-symbolic"),
    ("kite-git-credentials", "Git Credential Manager", "Signs git in to GitHub, Bitbucket and others",
     "dialog-password-symbolic"),
    ("kite-wifi-channels", "Wi-Fi channels", "All 5 GHz channels on this Intel Wi-Fi card",
     "network-wireless-symbolic"),
)


class ExtrasPage(Page):
    id = "extras"
    dot = 6
    icons = ["system-software-install-symbolic"]
    title = "Add KiteOS extras?"
    text = "The ones switched on suit this computer. All of them can be added or removed later in App Centre."
    skip = "Skip"

    def wanted(self):
        return self.app.online and not self.app.state.get("offline")

    def build(self):
        self.card = ui.Card()
        self.switches = {}
        self.box = view.vbox(self.card, view.label("They are downloaded while KiteOS gets ready.", "kx-text", wrap=True),
                             spacing=12)
        self.filled = False
        return self.box

    def enter(self):
        if not self.filled:
            self.app.when_ready("hardware", self.fill)

    def fill(self):
        self.filled = True
        hw = self.app.hardware or {}
        have = self.app.installed_extras
        chosen = self.app.state.get("extras")
        for pkg, name, words, icon in EXTRAS:
            if pkg == "kite-wifi-channels" and not hw.get("intel_wifi"):
                continue
            on = {"kite-phone": True, "kite-firewall": True, "kite-notes": bool(hw.get("pen") or hw.get("touch")),
                  "kite-wifi-channels": False, "kite-machines": False, "kite-git-credentials": False}[pkg]
            if chosen is not None:
                on = pkg in chosen
            if pkg == "kite-notes" and hw.get("pen"):
                words += " (pen found)"
            switch = Gtk.Switch(active=on or pkg in have)
            if pkg in have:
                switch.set_sensitive(False)
                words = "Installed"
            self.switches[pkg] = switch
            self.card.add_row(ui.Row(name, words, icon=icon, icon_size=28, control=switch))
        self.card.show_all()

    def on_primary(self):
        have = self.app.installed_extras
        self.app.save(extras=[p for p, s in self.switches.items() if s.get_active() and p not in have])
        self.app.forward()

    def on_skip(self):
        self.app.save(extras=[])
        self.app.forward()

    def focus(self):
        return self.app.frame.primary


# -------------------------------------------------------------- ready --
class ReadyPage(Page):
    """Applies everything, then opens the desktop: the new account is logged
    in through greetd (kitesetup/login.py) with the password typed on the
    Account page, so its keyring opens as at any login. In this order:
    language, time zone, computer name, extras; greetd checks the password;
    the sign-in places; `kite-setup-apply finish` (the normal login screen
    from now on, setup switched off); greetd starts the session and setup
    exits.

    Without the password (setup was restarted after the Account page: it is
    never written down) or when greetd will not log in, setup just finishes
    and exits, and greetd starts the login screen in its place
    (kite-setup-cage starts kite-greeter once nothing is pending)."""
    id = "ready"
    dot = 7
    icons = ["emblem-ok-symbolic"]
    title = "Getting things ready"
    text = "This takes a minute. Your desktop opens by itself."
    back = False
    primary = None

    def build(self):
        self.failed = False
        self.notes = []
        self.spinner = ui.add_class(Gtk.Spinner(), "kx-spin")
        self.spinner.set_size_request(48, 48)
        self.spinner.set_halign(Gtk.Align.CENTER)
        self.line = view.label("", "kx-text", wrap=True, xalign=0.5)
        self.line.set_justify(Gtk.Justification.CENTER)
        self.line2 = view.label("", "kx-text", wrap=True, xalign=0.5)
        self.line2.set_justify(Gtk.Justification.CENTER)
        box = view.vbox(self.spinner, self.line, self.line2, spacing=12)
        box.set_valign(Gtk.Align.CENTER)
        return box

    def buttons(self):
        if self.failed:
            return {"back": True, "skip": None, "primary": "Try again"}
        return {"back": False, "skip": None, "primary": None}

    def steps(self):
        s = self.app.state
        out = []
        if s.get("language"):
            out.append(("Setting the language", ["locale", s["language"], s.get("formats") or s["language"]]))
        if s.get("zone"):
            out.append(("Setting the time zone", ["timezone", s["zone"]]))
        if s.get("host"):
            out.append(("Naming this computer", ["hostname", s["host"]]))
        extras = [p for p in (s.get("extras") or []) if self.app.online]
        if extras:
            names = [n for p, n, _w, _i in EXTRAS if p in extras]
            words = "Installing %s" % (", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0])
            out.append((words, ["extras"] + extras))
        return out

    def signin_steps(self):
        s = self.app.state
        places = s.get("signin_places") or {}
        return [["signin", "use", kind, place, "on" if on else "off"]
                for kind in s.get("signin_added") or [] for place, on in sorted(places.items())]

    def enter(self):
        self.failed = False
        self.notes = []
        self.login = None
        self.refresh()
        self.spinner.start()
        self.line2.set_text("")
        self.run(self.steps(), self.check_password)

    def run(self, todo, then):
        """The helper steps in TODO one after the other (a failure is noted,
        not fatal), then THEN()."""
        def step(rc=0, lines=(), started=False):
            if started and rc != 0:
                self.notes.append(helper.words(lines))
            if not todo:
                then()
                return
            words, args = todo.pop(0)
            if words:
                self.line.set_text(words)
            helper.call(args, done=lambda rc, lines: step(rc, lines, True))
        step()

    def check_password(self):
        name, password = self.app.state.get("account_made"), self.app.password
        if not (name and password and os.environ.get("GREETD_SOCK")):
            # restarted since the Account page (the password is never kept on
            # disk), or not run by greetd: the login screen takes over
            self.after_login(None)
            return
        self.line.set_text("Opening your desktop")
        ui.run_async(lambda: login.authenticate(name, password), self.after_login,
                     lambda e: self.after_login(None, e))

    def after_login(self, attempt, error=None):
        if error is not None:
            print("kite-setup: greetd did not log the account in: %s" % error)
        self.login = attempt
        self.run([(None, args) for args in self.signin_steps()], self.finish)

    def finish(self):
        self.line.set_text("Opening your desktop" if self.login else "Opening the login screen")

        def done(rc, lines):
            if rc != 0:
                if self.login is not None:
                    ui.run_async(lambda attempt=self.login: login.cancel(attempt))
                    self.login = None
                self.fail(helper.words(lines))
                return
            self.app.finished()
            if self.login is None:
                self.app.quit()
                return
            ui.run_async(lambda attempt=self.login: login.start(attempt), lambda _r: self.app.quit(),
                         lambda e: (print("kite-setup: greetd did not start the session: %s" % e),
                                    self.app.quit()))
        helper.call(["finish", self.app.state.get("account_made") or ""], done=done)

    def fail(self, words):
        self.failed = True
        self.spinner.stop()
        self.line.set_text("Setup could not finish.")
        self.line2.set_text("\n".join([words] + self.notes))
        self.refresh()

    def on_primary(self):
        if self.failed:
            self.enter()

    def on_back(self):
        self.failed = False
        self.app.backward()


PAGES = (RegionPage, LanguagePage, KeyboardPage, NetworkPage, UpdatesPage, AccountPage, SigninPage, ExtrasPage,
         ReadyPage)
