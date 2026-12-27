"""Settings > Apps: every app with what it does while you do not use it; a page for
each (apps/ID) with its background choice, battery, memory, notifications and
what KiteOS can really forbid it; the default and the start-up apps.

    background, battery, memory   org.kiteos.Life1 (../life.py)
    notifications                 the shell's notifications.conf (kiteshell.notifyprefs)
    mobile data                   the firewall's list (kitefirewall), enforced there
    files, network, devices       Flatpak's own overrides, for apps from Flathub only: another
                                  app has the rights of the person who starts it, and the page says so"""
import kitemobile as km
import kiteui
from gi.repository import GLib
from phoneparts import pair

from .. import appinfo, desktop, host, life

desk = desktop.module("pages.apps")
looks = desktop.module("looks")
autostart = desktop.module("autostart")
AT_ONCE = 14                    # rows made before the page is in sight; the rest follows in idle moments


class Page(host.PhonePage):
    rows = (("defaults", "Default apps", "browser mail music video open with"),
            ("startup", "Start-up apps", "autostart boot run"),
            ("background", "Apps in the background", "paused wakes always runs"))

    def build(self):
        self.life, self.apps, self.known, self.making = None, [], {}, 0
        self.list = km.Card()
        self.list.connect("destroy", lambda *_: self.left())
        self.lines = {}
        first = km.Card(self.keep("defaults", km.Row("Default apps", "Which app opens links, mail, music and files",
                                                     icon="emblem-default-symbolic",
                                                     on_activate=lambda: self.push(Defaults(self.window)))),
                        self.keep("startup", km.Row("Start-up apps", "Start by themselves with the phone",
                                                    icon="media-playback-start-symbolic",
                                                    on_activate=lambda: self.push(Startup(self.window)))),
                        km.Row("Web apps", "Sites with a window, a sign-in and messages of their own", icon="kite-apps-symbolic",
                               on_activate=lambda: GLib.spawn_async(["/usr/bin/kite-browser", "--webapps"])))
        self.search = km.SearchField("Search apps", lambda _t: self.refill())
        self.anchor("background", self.list)
        self.nothing = km.Label("Nothing found", xalign=0.5, use="second")
        self.nothing.set_no_show_all(True)
        return host.body(first, km.Section("All apps"), self.search, self.list, self.nothing)

    def part(self, name):
        return App(self.window, name)

    def shown(self):
        self.life = life.client(self.on_life)
        if not self.apps:
            self.later(appinfo.installed, self.fill)
        self.ask()

    def hidden(self):
        if self.life is not None:
            self.life.close_client()
            self.life = None

    def on_life(self, what, _value):
        if what in ("apps", "there"):
            self.ask()

    def ask(self):
        if self.life is not None:
            self.life.get("ListApps", self.on_states)

    def on_states(self, apps):
        self.known = {a["id"]: a for a in apps or ()}
        for app_id, row in self.lines.items():
            row.set_subtitle(self.words(app_id))

    def words(self, app_id):
        app = self.known.get(app_id)
        if app is None:
            return ""
        state = life.STATES.get(app.get("state"), "").split(". ")[0]
        policy = app.get("policy")
        return ", ".join(w for w in (state, life.POLICY_WORDS.get(policy, "").lower() if policy in ("checkin", "always")
                                     else "") if w)

    def fill(self, apps):
        self.apps = apps
        self.refill()

    def refill(self):
        if self.making:
            GLib.source_remove(self.making)
            self.making = 0
        words = self.search.get_text().lower().split()
        found = [a for a in self.apps if all(w in a.words for w in words)]
        self.list.clear()
        self.lines = {}
        host.show(self.nothing, bool(self.apps) and not found)
        host.show(self.list, bool(found))
        for app in found[:AT_ONCE]:
            self.add(app)
        rest = found[AT_ONCE:]
        if rest:
            def more():
                for app in rest[:4]:
                    self.add(app)
                del rest[:4]
                if not rest:
                    self.making = 0
                return bool(rest)
            self.making = GLib.idle_add(more, priority=GLib.PRIORITY_LOW)

    def left(self):
        if self.making:
            GLib.source_remove(self.making)
            self.making = 0

    def add(self, app):
        row = km.Row(app.name, self.words(app.id), icon=life.icon(app.id),
                     on_activate=lambda: self.push(App(self.window, app.id)))
        self.lines[app.id] = row
        self.list.add_row(row)
        row.show_all()


class App(host.PhonePage):
    """One app."""
    title = "App info"

    def __init__(self, window, app_id):
        super().__init__(window)
        self.app = app_id[:-8] if app_id.endswith(".desktop") else app_id
        self.id = "apps/" + self.app
        self.life, self.state, self.quiet = None, {}, False

    def build(self):
        self.source = appinfo.source(self.app)
        name = self.name = life.name(self.app)
        head = host.Head(life.icon(self.app, km.TILE), name, self.source.words, "")
        self.status = head.lines[1]
        self.start = km.BigButton("Open", self.on_open)
        self.stop = km.BigButton("Stop", self.on_stop, kind="plain")
        buttons = pair(self.stop, self.start)

        self.choices, choices = {}, km.Card()
        for policy, title, text, cost in life.POLICIES:
            mark = host.tick(False)
            row = km.Row(title, "%s %s." % (text, cost), control=mark, on_activate=lambda p=policy: self.choose(p),
                         chevron=False, lines=4)
            self.choices[policy] = (row, mark, title)
            choices.add_row(row)
        self.shared = host.note("")
        self.background = host.section("In the background", choices, self.shared)

        self.use = km.Row("Battery", "", icon="battery-symbolic", on_activate=lambda: self.window.show_page("battery/use"))
        self.memory = km.Row("Memory", "", icon="media-flash-symbolic", lines=4)
        self.usage = host.section("Today", km.Card(self.use, self.memory))

        self.allowed = km.Card()
        self.limits = host.note(self.source.limits)
        self.allowed_box = host.section("May use", self.allowed, self.limits)
        self.choosing = {}                      # what was tapped while the change before was being made
        self.fill_allowed()

        last = km.Card()
        if self.app.startswith("kite-webapp-"):         # its own page has the rest: how often, its sign-in, its name and data
            last.add_row(km.Row("Sign-in, name and data", "And how often it looks for messages", icon="kite-apps-symbolic",
                                on_activate=lambda: GLib.spawn_async(["/usr/bin/kite-browser", "--webapps=" + self.app])))
        if self.source.removable:
            last.add_row(km.Row("Uninstall", self.source.uninstall, icon="user-trash-symbolic", on_activate=self.uninstall,
                                chevron=False, destructive=True))
        host.show(last, self.source.removable)
        return host.body(head, buttons, self.background, self.usage, self.allowed_box, last)

    # -- in sight
    def shown(self):
        self.life = life.client(self.on_life)
        if self.life is None:
            host.show(self.background, False)
        else:
            self.life.values(lambda found: self.on_screen and host.show(self.background, bool(found)))
        self.ask()
        if self.life is not None:
            self.life.get("Usage", self.on_usage, "u", 24)

    def hidden(self):
        if self.life is not None:
            self.life.close_client()
            self.life = None

    def on_life(self, what, value):
        if what == "there" or what == "apps" and self.app in value:
            self.ask()

    def ask(self):
        if self.life is not None:
            self.life.get("GetApp", self.on_state, "s", self.app)

    def on_state(self, state):
        if not self.on_screen:
            return
        self.state = state = state or {}
        if self.mobile_row is not None:         # it runs in a browser's process: the kernel cannot tell them apart
            host.show(self.mobile_row, not state.get("shared-with"))
        now = state.get("state", "closed")
        why = ", ".join(state.get("reasons") or ())
        self.status.set_text(life.STATES.get(now, "") + (": " + why[:1].lower() + why[1:] if why and now == "running" else ""))
        self.stop.set_sensitive(now not in ("closed", "ended", "ending", "helper") and self.source.stoppable)
        policy = state.get("policy") or "paused"
        for name, (row, mark, title) in self.choices.items():
            mark.set_opacity(1.0 if name == policy else 0.0)
            context = row.get_style_context()
            (context.add_class if name == policy else context.remove_class)("km-chosen")
            km.set_name(row, title + (", chosen" if name == policy else ""))
        browser = state.get("shared-with")
        others = [life.name(a) for a in state.get("together") or () if a != self.app]
        words = "A web app runs in %s: what you choose here is for both." % life.name(browser) if browser else \
            "It shares its choice with %s: they run together." % ", ".join(others[:3]) if others else ""
        self.shared.set_text(words)
        host.show(self.shared, bool(browser or others))
        memory = state.get("memory") or 0
        self.memory.set_subtitle("%s now. Kept while the app is paused; when memory runs low KiteOS closes the app used "
                                 "longest ago" % kiteui.format_size(memory) if memory else "None: it does not run")

    def on_usage(self, usage):
        if not self.on_screen:
            return
        mine = next((a for a in (usage or {}).get("apps") or () if a["app"] == self.app), None)
        self.use.set_subtitle("%s of the battery. %s" % (life.percent(mine.get("percent", 0)).capitalize(), life.use_words(mine))
                              if mine else "Nothing in the last 24 hours")

    # -- what it does
    def on_open(self):
        info = life.info(self.app)
        if info is None:
            self.snack("This app is not there any more")
            return
        try:
            from kiteshell import appscope
            context = appscope.launch_context(info)
        except Exception:                               # the app still opens, only not in a scope of its own
            context = None
        try:
            info.launch([], context)
        except GLib.Error as e:
            self.snack("It did not start: %s" % e.message)

    def on_stop(self):
        if self.life is not None:
            self.life.do("Stop", "s", self.app)
            self.snack("%s stops. It starts again when you open it" % self.name)

    def choose(self, policy):
        if self.life is None:
            return
        self.life.do("SetPolicy", "ss", self.app, policy)
        self.on_state(dict(self.state, policy=policy))
        if policy == "always":
            self.window.snack("%s can now keep the phone from sleeping" % self.name)

    def uninstall(self):
        appinfo.open_app_centre(self.source)

    # -- what it may do
    def fill_allowed(self):
        self.allowed.clear()
        prefs = appinfo.notifications(self.name)
        if prefs is not None:
            bell = km.SwitchRow("Notifications", None, prefs, icon="notifications-symbolic",
                                on_change=lambda on: self.quiet or self.set_notifications(on, bell))
            self.allowed.add_row(bell)
        data = appinfo.mobile_data(self.app)
        self.mobile_row = None
        if data is not None:
            row = self.mobile_row = km.SwitchRow("Mobile data", "Off: it waits for Wi-Fi", data,
                                                 icon="network-cellular-symbolic",
                                                 on_change=lambda on: self.quiet or self.change("mobile", on, self.set_mobile, row))
            self.allowed.add_row(row)
        if self.source.flatpak:
            self.later_or_now(lambda: appinfo.flatpak_rights(self.source.flatpak), self.fill_rights)
        host.show(self.allowed, bool(self.allowed.get_children()))

    def later_or_now(self, work, done):
        kiteui.run_async(work, lambda r: self.allowed.get_parent() is not None and done(r))

    def fill_rights(self, found):
        rights, words = found
        for right, title, text, icon, on in rights:
            row = km.SwitchRow(title, text, on, icon=icon)
            row.switch.connect("notify::active", self.on_right, right, row)
            self.allowed.add_row(row)
        if rights:
            host.show(self.allowed)
        self.limits.set_text("%s %s" % (self.source.limits, words) if words else self.source.limits)

    def on_right(self, switch, _what, right, row):
        if not self.quiet:
            self.change(right, switch.get_active(), lambda on: self.set_right(right, on), row)

    def turn_back(self, row, on):
        """It did not work: the switch says how it is."""
        self.quiet = True
        row.switch.set_active(on)
        self.quiet = False

    def change(self, what, on, work, row):
        """WORK(on) -> "" or why not, off the main loop, one after the other: tapped twice quickly the last tap
        counts, whichever program would have been quicker."""
        busy = what in self.choosing
        self.choosing[what] = on
        if busy:
            return

        def done(problem):
            if not problem and self.choosing[what] != on:
                again = self.choosing.pop(what)
                self.change(what, again, work, row)
                return
            wanted = self.choosing.pop(what)
            if problem:
                self.turn_back(row, not wanted if wanted == on else wanted)
                self.snack("Not changed: %s" % problem)
            elif what != "mobile":
                self.snack("It counts when the app starts the next time")
        kiteui.run_async(lambda: work(on), done, lambda e: done(str(e) or "it did not work"))

    def set_notifications(self, on, row):
        if not appinfo.set_notifications(self.name, on):
            self.turn_back(row, not on)
            self.snack("Not saved: is the phone full?")

    def set_right(self, right, on):
        return "" if appinfo.set_flatpak_right(self.source.flatpak, right, on) else "Flatpak did not take it"

    def set_mobile(self, on):
        return appinfo.set_mobile_data(self.app, on)


class Defaults(host.PhonePage):
    id, title = "apps/defaults", "Default apps"
    ICONS = {"browser": "globe-symbolic", "mail": "mail-unread-symbolic", "files": "folder-symbolic",
             "text": "text-x-generic-symbolic", "images": "image-x-generic-symbolic",
             "video": "video-x-generic-symbolic", "music": "audio-x-generic-symbolic"}

    def build(self):
        self.lines, self.found = {}, {}
        card = km.Card()
        for key, title, _kind, _kinds in looks.DEFAULT_APPS:
            row = km.Row(title, value="", icon=self.ICONS.get(key, "application-x-executable-symbolic"),
                         on_activate=lambda k=key: self.pick(k))
            self.lines[key] = card.add_row(row)
        return host.body(card)

    def shown(self):
        self.later(lambda: {key: looks.apps_for(kind) for key, _t, kind, _ks in looks.DEFAULT_APPS}, self.fill)

    def fill(self, found):
        self.found = found
        for key, row in self.lines.items():
            apps, default = found[key]
            row.set_value(dict(apps).get(default) or ("Choose" if apps else "None installed"))
            row.set_sensitive(bool(apps))

    def pick(self, key):
        title, kinds = next((t, ks) for k, t, _k, ks in looks.DEFAULT_APPS if k == key)
        apps, default = self.found.get(key) or ((), None)

        def chosen(app_id):
            self.lines[key].set_value(dict(apps)[app_id])
            kiteui.run_async(lambda: looks.set_default_app(app_id, kinds),
                             lambda failed: failed and self.snack("Some kinds of file could not be set"),
                             lambda e: self.snack("Not saved: %s" % e))
        km.choose(self.window, title, list(apps), default, chosen)


class Startup(host.PhonePage):
    id, title = "apps/startup", "Start-up apps"

    def build(self):
        self.list = km.Card()
        return host.body(self.list, host.note("They start when the phone starts and then pause, unless they may run in the "
                                              "background. A change counts from the next start."))

    def shown(self):
        self.later(autostart.entries, self.fill)

    def fill(self, entries):
        self.list.clear()
        for entry in entries:
            self.list.add_row(km.SwitchRow(entry["name"], entry["comment"], entry["enabled"],
                                           lambda on, f=entry["file"]: self.set(f, on),
                                           icon=kiteui.icon_image(entry["icon"], km.APP), lines=4))
        self.list.show_all()
        self.host.set_state("ready") if entries else self.host.set_state(
            "empty", "Nothing starts by itself", "Only KiteOS does.", icon="media-playback-start-symbolic")

    def set(self, file, on):
        try:
            autostart.set_enabled(file, on)
        except OSError as e:
            self.snack("Not saved: %s" % (e.strerror or e))
            self.shown()                        # the switches as they are
