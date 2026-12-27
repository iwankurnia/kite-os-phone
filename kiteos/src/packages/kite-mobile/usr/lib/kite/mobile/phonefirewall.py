"""KiteOS Firewall on a phone: Overview, Networks, Allowed and Blocked as tabs, the
settings behind the button beside the title; and which apps may use mobile data.

It reads what kite-firewall reads and changes things through the same helper with
pkexec (kitefirewall/, kite-firewall-helper). It waits on three files (inotify), only
while its window is there; nothing of it runs otherwise."""
import os
import subprocess

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from phoneparts import body, field_name, note, pair  # noqa: E402
from phonesettings.appinfo import own_process  # noqa: E402

PAGES = ("overview", "networks", "allowed", "blocked", "settings", "mobile")
WHAT = {"private": "Private", "public": "Public", "shared": "Hotspot"}


class Firewall(km.PhoneWindow):
    def __init__(self, base, **how):
        """BASE: kite-firewall's own module (ago, entry_title, PRESETS, KIND_ICONS, HELPER)."""
        super().__init__(title="Firewall", **how)
        from kitefirewall import blocked, config, metered, network
        self.base, self.blocked, self.config, self.metered, self.network = base, blocked, config, metered, network
        self.set_icon_name("kite-firewall")
        self.saved, self.monitors, self.queued, self.fillers = None, [], 0, {}
        self.pictures = {}
        self.gone = False
        self.stale = set()                      # what makes the pages that are of before the last change
        self.choices = {}                       # app -> what was chosen while the last choice was being made
        self.read()
        self.set_tabs([("overview", "Status"), ("networks", "Networks"), ("allowed", "Allowed"), ("blocked", "Blocked")],
                      {"overview": lambda: self.page("overview", "Firewall", self.fill_overview, gear=True),
                       "networks": lambda: self.page("networks", "Networks", self.fill_networks),
                       "allowed": lambda: self.page("allowed", "Allowed apps", self.fill_allowed),
                       "blocked": lambda: self.page("blocked", "Blocked", self.fill_blocked)}, on_change=self.on_tab)
        for path in (config.CONFIG, config.STATE, config.BLOCKED):
            monitor = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.NONE, None)
            monitor.connect("changed", lambda *_: self.soon())
            self.monitors.append(monitor)
        self.asking = False
        self.ask_saved()
        self.kite_phone.on_fit.append(self.freshen)
        self.connect("notify::is-active", self.freshen)
        self.connect("destroy", self.on_gone)

    def on_gone(self, *_):
        self.gone = True
        for monitor in self.monitors:
            monitor.cancel()
        if self.queued:
            GLib.source_remove(self.queued)
            self.queued = 0
        self.fillers.clear()

    # -- what is known
    def read(self):
        config = self.config
        self.conf = config.load()
        self.state = config.read_json(config.STATE, {}) or {}
        self.prefs = config.load_prefs()
        entries = [e for e in self.blocked.load()["entries"] if e.get("seq", 0) > self.prefs["cleared"]]
        self.entries = sorted(entries, key=lambda e: -e.get("last", 0))
        self.interfaces = {i.get("device"): i for i in self.state.get("interfaces") or []}
        self.on = bool(self.state.get("enabled")) if self.state else self.conf["enabled"]

    def profile_of(self, entry):
        return self.interfaces.get(entry.get("device"), {}).get("profile", "public")

    def ask_saved(self):
        if not self.asking:
            self.asking = True
            kiteui.run_async(self.network.saved, self.on_saved, lambda _e: self.on_saved([]))

    def on_saved(self, saved):
        self.asking = False
        self.saved = saved if saved is not None else []
        self.soon()

    def soon(self):
        if not self.queued and not self.gone:
            self.queued = GLib.timeout_add(200, self.again)

    def again(self):
        self.queued = 0
        before = set(self.interfaces)
        self.read()
        if set(self.interfaces) != before:      # a network joined since: is it saved now?
            self.ask_saved()
        self.stale = set(self.fillers)
        self.freshen()
        return False

    def freshen(self, *_):
        """Make the page in sight anew when something changed; the others when they come into sight, and none while
        another app is in front (each blocked connection would else make all of them)."""
        if self.gone or not any(w.is_active() for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.Window)):
            return
        top = self.stack.top_page()
        for fill in [f for f in self.stale if self.fillers.get(f) is top]:
            self.stale.discard(fill)
            fill(top)

    def page(self, _name, title, fill, gear=False):
        actions = [km.IconButton("emblem-system-symbolic", "Firewall settings", self.open_settings)] if gear else []
        page = km.Page(title, actions=actions)
        self.fillers[fill] = page               # one page of each kind; a former one goes from here with it
        page.connect("destroy", lambda gone: self.fillers.get(fill) is gone and self.fillers.pop(fill))
        fill(page)
        return page

    @staticmethod
    def put(page, *widgets):
        page.clear()
        page.add(*(w for w in widgets if w is not None))

    def on_tab(self, tab):
        self.set_fab(*(("list-add-symbolic", "Add an app or port", self.add_port) if tab == "allowed" else (None, None, None)))

    # -- Overview
    def fill_overview(self, page):
        on = self.on and bool(self.state)       # without its state the service has not started: nothing is blocked
        mark = kiteui.icon_image("security-high-symbolic" if on else "security-low-symbolic", km.ICON)
        mark.set_size_request(km.TARGET, km.TARGET)
        mark.set_valign(Gtk.Align.CENTER)
        kiteui.add_class(mark, "km-shield", None if on else "off")
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=km.HAIR)
        words.set_valign(Gtk.Align.CENTER)
        title = "You're protected" if on else "The firewall does not run" if self.on else "The firewall is off"
        words.pack_start(km.Label(title, lines=2, use="head"), False, False, 0)
        switch = km.Switch(self.on, "Firewall")
        switch.connect("state-set", self.on_switch)
        head = Gtk.Box(spacing=km.MARGIN)
        head.pack_start(mark, False, False, 0)
        head.pack_start(words, True, True, 0)
        head.pack_end(switch, False, False, 0)
        allowed, tried = len(self.conf["allowed"]), len(self.entries)
        line = ("Connections coming in are blocked unless you allow them. %s, %s." % (
            "%d app%s allowed" % (allowed, "" if allowed == 1 else "s") if allowed else "No apps allowed",
            "%d blocked since the phone started" % tried if tried else "nothing blocked since the phone started")
            if on else "It is switched on, but its service has not started, so nothing is blocked. Restart the phone."
            if self.on else "Anything on the networks you join can connect to the apps on this phone.")
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=km.GAP)
        hero.pack_start(head, False, False, 0)
        hero.pack_start(km.Label(line, lines=6, use="second"), False, False, 0)
        hero.set_border_width(km.MARGIN - 1)            # and the card's line
        whole = Gtk.ListBoxRow(selectable=False)        # all of it is the switch, as in every other row
        whole.on_activate = lambda: switch.get_sensitive() and switch.set_active(not switch.get_active())
        whole.add(hero)
        km.set_name(whole, "Firewall, %s" % ("on" if on else "on, but it does not run" if self.on else "off"))
        parts = [km.Card(whole)]
        if self.state.get("error"):
            parts.append(km.Card(km.Row("The rules could not be loaded", "The ones before are still in use: %s"
                                        % self.state["error"], icon="dialog-warning-symbolic", lines=4)))
        connections = self.state.get("interfaces") or []
        ask = [c for c in connections if c.get("profile") != "shared" and c.get("kind") in ("wifi", "ethernet")
               and c["uuid"] not in self.conf["networks"]]
        if on and ask:
            parts.append(self.trust(ask[0]))
        card = km.Card()
        for conn in connections:
            card.add_row(self.network_line(conn["uuid"], conn.get("name") or conn["device"], conn.get("kind"),
                                           conn.get("profile", "public")))
        if not connections:
            card.add_row(km.Row("Not connected", icon="network-offline-symbolic"))
        parts += [km.Section("Networks in use"), card]
        if self.metered.modem():
            kept = [a for a in self.conf["wifi_only"]]
            words = "1 app waits for Wi-Fi" if len(kept) == 1 else "%d apps wait for Wi-Fi" % len(kept)
            parts.append(km.Card(km.Row("Apps on mobile data", words if kept else "Every app may use it",
                                        icon="network-cellular-symbolic", on_activate=self.open_mobile)))
        recent = self.entries[:3]
        card = km.Card()
        for entry in recent:
            card.add_row(self.blocked_line(entry))
        if len(self.entries) > len(recent):
            card.add_row(km.Row("See all %d" % len(self.entries), icon="view-more-symbolic",
                                on_activate=lambda: self.show_tab("blocked")))
        if not recent:
            card.add_row(km.Row("Nothing", "Nobody has tried to connect to this phone since it started",
                                icon="object-select-symbolic"))
        self.put(page, *parts, km.Section("Recently blocked"), card)

    def on_switch(self, switch, want):
        if not want and not km.confirm(self, "Turn the firewall off?", "Anything on the networks you join will be able to "
                                       "connect to the apps on this phone.", ok="Turn off", danger=True):
            GLib.idle_add(lambda: switch.set_active(True) and False)
            return True
        if want != self.on:
            self.helper(["enable" if want else "disable"])
        return True                                 # the switch follows when it is so (again)

    def trust(self, conn):
        """Once for each network, as when joining one."""
        name = conn.get("name") or conn["device"]
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=km.SMALL)
        box.pack_start(km.Label("Do you trust %s?" % name, lines=3, use="head"), False, False, 0)
        box.pack_start(km.Label("Private at home or at work: your printer and your computers can find this phone. Public in "
                                "cafés, hotels and airports.", lines=6, use="second"), False, False, 0)
        buttons = pair(km.BigButton("Public", lambda: self.set_network(conn["uuid"], "public"), kind="plain"),
                       km.BigButton("Private", lambda: self.set_network(conn["uuid"], "private"), kind="plain"))      # no push
        buttons.set_margin_top(km.SMALL)
        box.pack_start(buttons, False, False, 0)
        return kiteui.add_class(kiteui.card_box(box, padding=km.MARGIN), "km-ask")

    # -- Networks
    def network_line(self, uuid, name, kind, profile):
        choose = None if profile == "shared" else lambda: self.pick_profile(uuid, name, profile)
        icon = self.base.KIND_ICONS.get(kind, "network-wired-symbolic")
        return km.Row(name, value=WHAT.get(profile, WHAT["public"]), icon=icon,
                      on_activate=choose)

    def pick_profile(self, uuid, name, profile):
        km.choose(self, name, [("public", "Public", "Nothing here can connect to this phone"),
                               ("private", "Private", "Devices here can find it and reach the apps you allow")],
                  profile, lambda choice: self.set_network(uuid, choice))

    def set_network(self, uuid, profile):
        self.helper(["network", uuid, profile])

    def fill_networks(self, page):
        if self.saved is None:
            page.set_state("loading", "Looking for your networks")
            return
        if not self.saved:
            page.set_state("empty", "No saved networks", "Networks you join appear here.", icon="network-offline-symbolic")
            return
        page.set_state("ready")
        active = {c["uuid"]: c for c in self.state.get("interfaces") or []}
        parts = [note("Nothing on a public network can connect to this phone. On a private one, devices nearby can find it and "
                      "reach the apps you allow. New networks start public.")]
        for title, here in (("Connected", True), ("Other saved networks", False)):
            networks = [n for n in self.saved if (n["uuid"] in active) == here]
            if networks:
                card = km.Card()
                for n in networks:
                    shared = active.get(n["uuid"], {}).get("profile") == "shared"
                    card.add_row(self.network_line(n["uuid"], n["name"], n["kind"], "shared" if shared else
                                                   self.conf["networks"].get(n["uuid"], "public")))
                parts += [km.Section(title), card]
        self.put(page, *parts)

    # -- Allowed
    def picture(self, name=None, program=None, size=32):
        """An app's picture, found as kite-firewall finds it: by its program or its name."""
        if not self.pictures:
            for info in Gio.AppInfo.get_all():
                icon = info.get_icon()
                if icon is not None:
                    self.pictures.setdefault("exe:" + os.path.basename(info.get_executable() or "").lower(), icon)
                    self.pictures.setdefault("name:" + (info.get_name() or "").lower(), icon)
        icon = self.pictures.get("exe:%s" % (program or "").lower()) if program else None
        icon = icon or self.pictures.get("name:%s" % (name or "").lower())
        known = self.base.PROGRAM_ICONS.get(program) or next((p[3] for p in self.base.PRESETS if p[0] == name), None)
        theme = Gtk.IconTheme.get_default()
        if icon is not None and theme.lookup_by_gicon(icon, size, 0) is not None:
            image = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.DND)
        else:
            image = Gtk.Image.new_from_icon_name(known if known and theme.has_icon(known) else self.base.FALLBACK_ICON,
                                                 Gtk.IconSize.DND)
        image.set_pixel_size(size)
        return image

    def fill_allowed(self, page):
        if not self.conf["allowed"]:
            page.set_state("empty", "No apps are allowed", "When the firewall blocks an app you use, allow it under Blocked. "
                           "The round button adds one by hand.", icon="security-high-symbolic")
            return
        page.set_state("ready")
        card = km.Card()
        for item in sorted(self.conf["allowed"], key=lambda i: i["name"].lower()):
            card.add_row(km.Row(item["name"], "%s port %s, %s" % (
                item["proto"].upper(), item["ports"], "private networks" if item["where"] == "private" else "all networks"),
                icon=self.picture(item["name"]), on_activate=lambda i=item: self.allowed_menu(i)))
        self.put(page, note("Other devices may connect to these. Everything else coming in is blocked."), card)

    def allowed_menu(self, item):
        def where(which):
            return lambda: self.helper(["allow", item["proto"], item["ports"], which, item["name"]])
        private = item["where"] == "private"
        km.ActionSheet(self, item["name"], [
            ("network-wireless-symbolic", "Allow on all networks" if private else "Allow on private networks only",
             where("all" if private else "private")),
            ("user-trash-symbolic", "Remove", lambda: self.remove(item), "danger")]).open()

    def remove(self, item):
        def back():
            self.helper(["allow", item["proto"], item["ports"], item["where"], item["name"]])
        self.helper(["remove", item["proto"], item["ports"]], lambda: self.snack("%s removed" % item["name"], undo=back))

    def add_port(self):
        self.push(AddPort(self))

    # -- Blocked
    def blocked_line(self, entry):
        where = self.interfaces.get(entry.get("device"), {}).get("name") or entry.get("device") or "a network"
        count = entry.get("count", 1)
        words = "%s port %s, from %s on %s%s, %s" % (entry["proto"].upper(), entry["port"], entry.get("source") or "somewhere",
                                                     where, ", %d times" % count if count > 1 else "",
                                                     self.base.ago(entry.get("last")))
        allowed = self.config.is_allowed(self.conf, entry["proto"], entry["port"], self.profile_of(entry))
        if entry.get("app"):
            icon, act = self.picture(entry.get("label"), entry["app"]), None if allowed else lambda: self.allow(entry)
        else:
            icon, act = kiteui.icon_image("network-error-symbolic", km.ICON), None
        return km.Row(self.base.entry_title(entry), words, icon=icon, value="Allowed" if allowed else None,
                      on_activate=act, lines=3)

    def allow(self, entry):
        name = entry.get("label") or entry.get("app")

        def then(where):
            return lambda: self.helper(["allow", entry["proto"], str(entry["port"]), where, name],
                                       lambda: self.snack("%s is allowed" % name))
        km.ActionSheet(self, "Allow %s?" % name, [
            ("go-home-symbolic", "On private networks", then("private")),
            ("network-wireless-symbolic", "On all networks", then("all"))],
            text="Other devices will be able to connect to it on %s port %s." % (entry["proto"].upper(), entry["port"])).open()

    def fill_blocked(self, page):
        if not self.entries:
            page.set_state("empty", "Nothing blocked", "Nobody has tried to connect to this phone since it started.",
                           icon="object-select-symbolic")
            return
        page.set_state("ready")
        parts = [note("Connections stopped since this phone started.")]
        for title, entries in (("Apps that were blocked", [e for e in self.entries if e.get("app")]),
                               ("Other attempts", [e for e in self.entries if not e.get("app")])):
            if entries:
                card = km.Card()
                for entry in entries:
                    card.add_row(self.blocked_line(entry))
                parts += [km.Section(title), card]
        if any(not e.get("app") for e in self.entries):
            parts.append(note("Nothing on this phone was listening on these ports, so nothing was missed: this is usually a "
                              "device or a scan looking around the network."))
        parts.append(km.Card(km.Row("Clear the list", icon="edit-clear-all-symbolic", on_activate=self.clear, chevron=False)))
        self.put(page, *parts)

    def clear(self):
        before = self.prefs["cleared"]

        def keep(number):
            self.prefs["cleared"] = number
            self.config.save_prefs(self.prefs)
            self.soon()
        keep(self.blocked.load().get("seq", 0))
        self.snack("List cleared", undo=lambda: keep(before))

    # -- settings, mobile data
    def open_settings(self):
        page = self.page("settings", "Firewall settings", self.fill_settings)
        self.push(page)

    def option(self, key, title, text):
        return km.SwitchRow(title, text, self.conf[key], lambda on: self.helper(["option", key, "on" if on else "off"]))

    def fill_settings(self, page):
        card = km.Card(self.option("notify", "Tell me when an app is blocked", "A notification with a button to allow it"))
        private = km.Card(self.option("discovery", "Let devices find this phone", "Printers and computers see it by name (mDNS)"),
                          self.option("ping", "Answer ping", "Others can check that this phone is there"))
        more = km.Card()
        quiet = len(self.prefs["quiet"])
        if quiet:
            more.add_row(km.Row("Tell me again about blocked apps", "%d you chose to keep blocked" % quiet,
                                on_activate=self.forget_quiet, chevron=False))
        more.add_row(km.Row("Restore the defaults", "On, every network public, no allowed apps", on_activate=self.reset,
                            chevron=False))
        self.put(page, card, km.Section("On private networks"), private, km.Section("More"), more)

    def forget_quiet(self):
        self.prefs["quiet"] = []
        self.config.save_prefs(self.prefs)
        self.soon()

    def reset(self):
        if km.confirm(self, "Restore the firewall's defaults?", "It is turned on, every network becomes public, the allowed apps "
                      "go and every app may use mobile data.", ok="Restore", danger=True):
            self.helper(["reset"])

    def open_mobile(self):
        page = km.Page("Apps on mobile data")
        self.push(page)
        page.set_state("loading")
        page.on_shown = lambda: self.fill_mobile(page)

    def fill_mobile(self, page):
        """The apps that run in a process of their own, the kept ones first."""
        kept, rows = set(self.conf["wifi_only"]), []
        for info in Gio.AppInfo.get_all():
            app = (info.get_id() or "")[:-8]
            if info.should_show() and app and (own_process(app) or app in kept):
                rows.append((app not in kept, (info.get_name() or app).lower(), info.get_name() or app, app, info.get_icon()))
        page.set_state("ready")
        if not rows:
            page.set_state("empty", "No app to choose", "Apps you install appear here. KiteOS's own use next to nothing.",
                           icon="network-cellular-symbolic")
            return
        card, theme = km.Card(), Gtk.IconTheme.get_default()
        for _k, _l, name, app, icon in sorted(rows, key=lambda r: r[:2]):
            known = icon is not None and theme.lookup_by_gicon(icon, km.APP, 0) is not None
            image = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.DND) if known else \
                kiteui.icon_image("application-x-executable", km.APP)
            image.set_pixel_size(km.APP)
            row = km.SwitchRow(name, active=app not in kept, icon=image)
            row.switch.connect("notify::active", self.on_mobile, app, name)
            card.add_row(row)
        self.put(page, note("An app that is off waits for Wi-Fi: over mobile data it reaches nothing, nor over a Wi-Fi "
                            "on which you save data. Web apps belong to the "
                            "browser they run in, and KiteOS's own small apps are not listed."), card)

    def on_mobile(self, switch, _what, app, name):
        """One change of an app after the other: tapped twice quickly, the last tap counts."""
        if getattr(switch, "kite_quiet", False):
            return
        busy = app in self.choices
        self.choices[app] = switch.get_active()
        if not busy:
            self.choose(switch, app, name)

    def choose(self, switch, app, name):
        on = self.choices[app]

        def done(problem):
            if self.gone:
                return
            if not problem and self.choices[app] != on:
                self.choose(switch, app, name)
                return
            del self.choices[app]
            if problem:
                switch.kite_quiet = True
                switch.set_active(self.metered.allowed(app))
                switch.kite_quiet = False
                self.snack("%s: %s" % (name, problem))
        kiteui.run_async(lambda: self.metered.ask(app, on), done, lambda e: done(str(e)))

    # -- changing
    def helper(self, args, done=None):
        try:
            child = Gio.Subprocess.new(["pkexec", self.base.HELPER, *args],
                                       Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_PIPE)
        except GLib.Error as e:
            self.snack("Not changed: %s" % e.message)
            self.soon()
            return

        def finished(process, result):
            try:
                _ok, _out, err = process.communicate_utf8_finish(result)
            except GLib.Error as e:
                err = e.message
            status = process.get_exit_status() if process.get_if_exited() else 1
            if self.gone:
                return
            if status == 0:
                if done:
                    done()
            elif status not in (126, 127):              # the PIN was not given: nothing changed, nothing to say
                km.message(self, "The firewall could not be changed", (err or "").strip()[-300:] or "The helper failed.")
            self.soon()
        child.communicate_utf8_async(None, None, finished)


class AddPort(km.Page):
    """What others may connect to, by hand."""

    def __init__(self, window):
        self.firewall = window
        self.button = km.BigButton("Allow", self.allow)
        super().__init__("Add an app or port", foot=self.button)
        config = window.config
        self.valid = lambda: config.parse_ports(self.ports.get_text().strip()) is not None
        self.name = km.Field("Name", placeholder="My web app")
        self.ports = km.Field("Port", placeholder="8080 or 6000-6010", on_change=lambda _t: self.check(),
                              on_done=lambda _t: self.valid() and self.allow())
        self.proto = km.Segmented([("tcp", "TCP"), ("udp", "UDP")], active="tcp", name="Protocol")
        self.where = km.Segmented([("private", "Private"), ("all", "All")], active="private",
                                  name="Allow it on")
        known = km.Card()
        for name, proto, ports, _icon in window.base.PRESETS:
            known.add_row(km.Row(name, "%s port %s" % (proto.upper(), ports), icon=window.picture(name), chevron=False,
                                 on_activate=lambda n=name, p=proto, s=ports: self.take(n, p, s)))
        self.add(body(self.name, self.ports, field_name("Protocol"), self.proto, field_name("Networks to allow it on"),
                      self.where, km.Section("Known ones"), known))
        self.check(quiet=True)

    def take(self, name, proto, ports):
        self.name.entry.set_text(name)
        self.ports.entry.set_text(ports)
        self.proto.set_active_id(proto)
        self.to_top()

    def check(self, quiet=False):
        self.button.set_sensitive(self.valid())
        if not quiet:
            self.ports.set_problem("" if self.valid() or not self.ports.get_text() else
                                   "A port is a number from 1 to 65535, or a range such as 6000-6010.")

    def allow(self):
        ports = self.ports.get_text().strip()
        name = self.firewall.config.clean_name(self.name.get_text()) or "Port %s" % ports
        self.firewall.helper(["allow", self.proto.get_active_id(), ports, self.where.get_active_id(), name],
                             lambda: self.firewall.snack("%s is allowed" % name))
        self.firewall.back()


class App(kiteui.Application):
    def __init__(self, base):
        super().__init__(application_id=base.APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.base, self.window = base, None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        kiteui.init(self.base.APP_ID)
        from kitemobile import look
        look.load()
        look.app_css(os.path.join(os.environ.get("KITE_MOBILE_SHARE", "/usr/share/kite/mobile"), "firewall.css"))

    def do_activate(self):
        self.open(None)

    def do_command_line(self, line):
        words = [a for a in line.get_arguments()[1:] if not a.startswith("-")]
        self.open(words[0] if words and words[0] in PAGES else None)
        return 0

    def open(self, page):
        if self.window is None:
            self.window = Firewall(self.base, application=self)
            self.window.connect("destroy", lambda *_: setattr(self, "window", None))
            self.start_notifier()
        window = self.window
        if page and len(window.stack.pages) > 1:
            window.pop(window.stack.pages[0])
        if page == "settings":
            window.open_settings()
        elif page == "mobile":
            window.open_mobile()
        elif page:
            window.show_tab(page)
        window.present()

    def start_notifier(self):
        """The part that tells of a blocked app belongs to the session; installed since the last start, it does
        not run yet."""
        def told(bus, result):
            try:
                there = bus.call_finish(result).unpack()[0]
            except GLib.Error:
                return
            if not there and os.path.exists(self.base.NOTIFIER):
                subprocess.Popen([self.base.NOTIFIER], start_new_session=True, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            return
        bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                 GLib.Variant("(s)", ("org.kiteos.FirewallNotify",)), None, Gio.DBusCallFlags.NONE, 2000, None, told)


def make_app(base):
    return App(base)
