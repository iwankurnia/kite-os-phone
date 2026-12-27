"""Web Apps: the page of all of them, adding one, and one app's own page. Names and icons are looked up as on the laptops
(kitewebapps.lookup, on a thread; each picture is decoded by a process of its own)."""
import os
import shutil
import tempfile
import threading
import time

import kiteui  # noqa: F401 - before the kit's metrics, which it loads in its own order
import kitedate
import kitemobile as km
import kitetime
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk
from kitemobile.metrics import TILE

from . import address, engine, webapps
from .webapps import records

from kitewebapps import fetch, lookup, made, pictures, rules, share, words  # noqa: E402

# Services people know, in the order most phones have them. Their names and drawings are the library's.
KNOWN = ("https://web.whatsapp.com/", "https://web.telegram.org/", "https://www.instagram.com/", "https://www.facebook.com/", "https://mail.google.com/",
         "https://outlook.live.com/mail/", "https://www.youtube.com/", "https://maps.google.com/", "https://x.com/", "https://www.reddit.com/",
         "https://discord.com/app", "https://app.slack.com/client")
# What does not fit a phone as it comes (seen on 27 December 2026, nobody signed in): Teams turns phones away, WhatsApp's page is wider than one
WIDE, ZOOM = ("teams",), {"whatsapp": 0.6}
SIZES = (0.5, 0.6, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5)
WAYS = ((records.OFF, "Off", "Its messages come only while it is open."),
        (records.TIMES, "Now and then", "The phone looks for a moment, without a window, and tells you what is new."),
        (records.ALWAYS, "Stay connected", "Messages come at once while the phone is awake or charging. Asleep, it looks at least once an hour. Uses the most battery, "
                                           "and about 300 MB of memory."))
EVERY = {15: "15 minutes", 30: "30 minutes", 60: "hour", 180: "3 hours"}


def picture(source, size):
    """An app's icon: a name of the theme's, or a file of ours (a PNG that pictures.py has made)."""
    if not os.path.isabs(source or ""):
        return km.AppIcon(source or "kite-webapps", size)
    try:
        pixels = GdkPixbuf.Pixbuf.new_from_file_at_size(source, size * 3, size * 3)
    except GLib.Error:
        return km.AppIcon("kite-webapps", size)
    image = Gtk.Image.new_from_surface(Gdk.cairo_surface_create_from_pixbuf(pixels, 3, None))
    image.set_size_request(size, size)
    return image


def icon_of(app, size):
    """For a row: the theme's name as it is, or a picture."""
    source = records.icon_of(app)
    return picture(source, size) if os.path.isabs(source) else source


def tick(on):
    mark = Gtk.Image.new_from_icon_name("object-select-symbolic", Gtk.IconSize.MENU)
    mark.set_opacity(1.0 if on else 0.0)
    return mark


def getter():
    """Asks as our own pages do: sites answer a program they do not know with less, or not at all."""
    try:
        import kiteproxy
        proxy = kiteproxy.env()
    except (ImportError, GLib.Error, OSError):
        proxy = None
    found = made.fetcher(proxy)
    found.agent, found.hints = engine.MOBILE, {}
    return found


def pace(app):
    """What a person should know of "Now and then", from what the checks of all apps take: how often, and how long the
    phone works for it."""
    every = [(a, records.state(a["id"])["usual"]) for a in webapps.installed() if a["id"] != app["id"]] + [(app, records.state(app["id"])["usual"])]
    took, really = rules.pace(app, every, True)
    usual = records.state(app["id"])["usual"]
    step = rules.interval(app)
    text = "Messages come %s later at most%s. " % ("an hour" if step == 3600 else words.about(step).removeprefix("about "),
                                                  "" if step >= 3600 else ", with the screen off up to an hour")
    if really > step * 1.2:
        text += "With these apps a round takes %s, and the phone rests after it: it is looked at %s. " % (words.about(took), "every " + words.about(really))
    a_day = (usual or rules.USUAL) * 86400 / max(step, really)
    return text + ("One look takes %s: %s of work a day." % (words.about(usual), words.about(a_day)) if usual else
                   "One look takes half a minute, a chat's a minute or more.")


class WebApps(km.Page):
    def __init__(self, app, window):
        super().__init__("Web Apps")
        self.app, self.window_ = app, window
        self.on_shown = self.fill_list
        self.fill_list()

    def fill_list(self):
        self.clear()
        new = km.Row("Add a web app", "A site with a window, an icon and a sign-in of its own", icon="list-add-symbolic",
                     on_activate=lambda: self.window_.push(Add(self.app, self.window_)))
        self.add(km.Card(new))
        found = webapps.installed()
        if found:
            background = dict(records_words())
            self.add(km.Section("On this phone"), km.Card(*(km.Row(
                a["name"], background[a["background"]], icon=icon_of(a, km.APP), icon_size=km.APP,
                on_activate=lambda i=a["id"]: self.window_.push(App(self.app, self.window_, i))) for a in found)))
        there = {lookup.drawn(a["url"]) for a in found}
        more = [url for url in KNOWN if lookup.drawn(url) not in there]
        if more:
            self.add(km.Section("Well known"), km.Card(*(km.Row(
                lookup.CALLED[lookup.drawn(url)], address.shown_host(address.host_of(url)), icon=lookup.drawn(url), icon_size=km.APP,
                on_activate=lambda u=url: self.window_.push(Add(self.app, self.window_, u))) for url in more)))
        self.show_all()


def records_words():
    return ((records.OFF, "Nothing in the background"), (records.TIMES, "Looks for messages now and then"), (records.ALWAYS, "Stays connected"))


class Add(km.Page):
    """An address, then what was found there. TAB: the browser's page it is made from."""

    def __init__(self, app, window, url="", tab=None):
        super().__init__("Add a web app")
        self.app, self.window_, self.tab, self.turn = app, window, tab, 0
        self.found, self.icons, self.icon, self.folder = None, [], None, tempfile.mkdtemp(prefix="kite-webapp-")
        self.connect("destroy", lambda *_: shutil.rmtree(self.folder, ignore_errors=True))
        if url:
            GLib.idle_add(lambda: self.look(url) and False)
        self.ask(url)

    def ask(self, url, problem=""):
        self.clear()
        self.address = km.Field("Address", url, "chat.example.org", purpose="url", on_done=lambda *_: self.look(self.address.entry.get_text()))
        self.go = km.BigButton("Look it up", lambda: self.look(self.address.entry.get_text()))
        self.add(self.address)
        if problem:
            self.add(km.Label(problem, "km-t-second", lines=4))
        self.add(self.go)
        self.show_all()

    def look(self, text):
        try:
            url = lookup.address(text)
        except fetch.Failed as why:
            return self.ask(text, words.LOOK_UP[why.why])
        if url.startswith("http:") and not km.confirm(self.window_, "Use an address without a safe connection?",
                                                      "Others on the same network could read what you write there.", ok="Use it", danger=True):
            return self.ask(text)
        self.turn += 1
        turn, folder = self.turn, self.folder
        self.set_state("loading", "Looking at %s" % address.shown_host(address.host_of(url)))
        ask = getter()

        def work():
            icons = []
            try:
                found = lookup.look_up(url, ask)
                icons = lookup.icons(found, folder, ask, stop=lambda: turn != self.turn)
            except fetch.Failed as why:
                found = lookup.Found(url)
                found.name, found.blocked = lookup.host_name(url), why.why
            except OSError:
                found = lookup.Found(url)
                found.name = lookup.host_name(url)
            GLib.idle_add(lambda: turn == self.turn and self.window is not None and self.offer(found, icons) and False)
        threading.Thread(target=work, daemon=True, name="look-up").start()
        return None

    window = True                               # (False once the page has gone)

    def offer(self, found, icons):
        self.found, self.icons = found, icons
        self.set_state("ready")
        self.clear()
        if found.blocked:
            self.add(km.Label(words.LOOK_UP.get(found.blocked, words.LOOK_UP[fetch.REFUSED]).replace("this computer", "this phone"), "km-t-second", lines=4))
        self.name = km.Field("Name", found.name)
        self.add(self.name)
        drawn = lookup.drawn(found.url)
        choices = ([("theme", drawn)] if drawn else []) + [("site", i["file"]) for i in icons] + [("letter", None)]
        self.icon = choices[0]
        row = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.SINGLE, max_children_per_line=5, min_children_per_line=4, homogeneous=True, activate_on_single_click=True)
        for kind, source in choices:
            if kind == "letter":
                source = pictures.letter(found.name, os.path.join(self.folder, "letter.png"), found.colour)
            shown = picture(source, TILE)
            shown.set_margin_top(8)
            shown.set_margin_bottom(8)
            row.add(shown)
            km.set_name(row.get_children()[-1], {"theme": "KiteOS's icon", "letter": "A letter"}.get(kind, "The site's icon"))
        row.get_style_context().add_class("kb-icons")
        row.select_child(row.get_child_at_index(0))
        row.connect("child-activated", lambda _b, child: setattr(self, "icon", choices[child.get_index()]))
        own = km.Row("A picture of your own", icon="image-x-generic-symbolic", on_activate=self.own_picture)
        self.add(km.Section("Icon"), row, km.Card(own))
        self.start = lookup.starts(found)[0]
        starts = lookup.starts(found)
        if len(starts) > 1:
            self.add(km.Section("Starts at"), self.pick([(u, address.cleaned(u).split("://")[1], None) for u in starts], self.start,
                                                        lambda u: setattr(self, "start", u)))
        signed = self.tab is not None
        self.shared = False
        self.add(km.Section("Signed in"), self.pick(
            [(False, "By itself", "Its own sign-in: a second account is possible, and clearing the browser does not sign it out." +
              (" Where the site goes by cookies you are signed in already." if signed else "")),
             (True, "Together with the browser", "The same account in both. Clearing the browser's data signs it out.")], False,
            lambda v: setattr(self, "shared", v)))
        self.add(km.BigButton("Add", self.make))
        self.show_all()
        return False

    def pick(self, choices, now, then):
        """One of several: [(value, title, words)]"""
        card, rows = km.Card(), []

        def chosen(value):
            for v, row, mark in rows:
                mark.set_opacity(1.0 if v == value else 0.0)
            then(value)
        for value, title, text in choices:
            mark = tick(value == now)
            row = km.Row(title, text, control=mark, on_activate=lambda v=value: chosen(v), chevron=False, lines=5)
            rows.append((value, row, mark))
            card.add_row(row)
        return card

    def own_picture(self):
        from . import sheets
        only = Gtk.FileFilter()
        only.add_mime_type("image/*")
        sheets.pick_file(self.window_, "Choose a picture", lambda paths: paths and self.took(paths[0]), only=only)

    def took(self, path):
        out = os.path.join(self.folder, "own-%d.png" % int(time.time() * 1000))
        try:
            with open(path, "rb") as f:
                raw = f.read(pictures.BYTES + 1)
        except OSError:
            raw = b""
        if not raw or len(raw) > pictures.BYTES or pictures.apart(raw, out) is None:
            return self.window_.snack("This picture cannot be used")
        self.icon = ("own", out)
        return self.window_.snack("The app gets this picture")

    def make(self):
        found, name = self.found, self.name.entry.get_text().strip() or self.found.name
        app = webapps.install(name, self.start, found.scope if webapps.belongs({"url": self.start}, found.scope or "x") else "", shared=self.shared,
                              icon=self.icon, colour=found.colour, looked_up=not found.blocked, wide=lookup.drawn(self.start) in WIDE)
        share.keep(app, found.share)
        size = ZOOM.get(lookup.drawn(self.start))
        if size:
            self.app.behind.size(app["id"], size)

        def done(*_):
            if app["id"] not in self.app.behind.pages:
                self.app.engine.end_own(app["id"])
            self.window_.pop()
            self.window_.snack("%s is in Start" % app["name"], action="Open", on_action=lambda: self.app._open_app(app["id"]))
        if self.tab is not None and not self.shared:
            own = self.app.engine.own(app["id"], records.profile_dir(app["id"]), records.cache_dir(app["id"]))
            self.app.engine.bring_cookies(own, engine.site_of(app["url"]), done)
        else:
            done()


class App(km.Page):
    """One app: its messages, its background, its data, the end of it."""

    def __init__(self, app, window, ident):
        self.record = records.load(ident)
        super().__init__(self.record["name"])
        self.app, self.window_, self.ident = app, window, ident
        self.timer = 0
        self.on_shown = self.fill_page
        self.fill_page()

    def fill_page(self):
        app = self.record = records.load(self.ident)
        self.clear()
        if app is None:
            return self.set_state("empty", "This app was removed", icon="kite-apps-symbolic")
        head = km.Row(app["name"], address.shown_host(address.host_of(app["url"])), icon=icon_of(app, TILE), icon_size=TILE, chevron=False,
                      on_activate=lambda: self.app._open_app(self.ident))
        self.add(km.Card(head), km.BigButton("Open", lambda: self.app._open_app(self.ident)))
        self.add(km.Section("Messages"), km.Card(km.SwitchRow("Notifications", "Under its own name and icon", app["notifications"],
                                                              lambda on: self.change(notifications=on), icon="preferences-system-notifications-symbolic")))
        ways, self.marks = km.Card(), []
        for value, title, text in WAYS:
            mark = tick(app["background"] == value)
            ways.add_row(km.Row(title, text, control=mark, on_activate=lambda v=value: self.background(v), chevron=False, lines=6))
        self.add(km.Section("In the background"), ways)
        state = records.state(self.ident)
        if app["background"] == records.TIMES:
            self.add(km.Label(pace(app), "km-t-second", lines=8))
            self.add(km.Card(km.Row("Look every", value=EVERY[app["every"]], icon="alarm-symbolic", on_activate=self.every),
                             self.metered(app),
                             km.Row("Look now", words.last_check(state, self.clock), icon="view-refresh-symbolic", chevron=False, on_activate=self.now, lines=3)))
        elif app["background"] == records.ALWAYS:
            self.add(km.Card(km.Row("Now", words.connected(state, self.clock), icon="network-wireless-symbolic", lines=3), self.metered(app)))
        self.add(km.Section("Signed in"), km.Card(
            km.Row("Together with the browser" if app["shared"] else "By itself", "Its data goes with the browser's" if app["shared"] else
                   "What it has stored is its own", icon="system-users-symbolic"),
            *([] if app["shared"] else [km.Row("Clear its data", "Signs you out and forgets what the site has stored here", icon="edit-clear-symbolic",
                                               chevron=False, on_activate=self.clear_data)])))
        self.add(km.Section("The page"), km.Card(
            km.SwitchRow("Made for computers", "For sites that turn phones away", app["wide"], lambda on: self.change(wide=on), icon="computer-symbolic"),
            km.Row("Size", value="%d %%" % round(100 * self.zoom()), icon="kite-text-size-symbolic", on_activate=self.size)))
        self.add(km.Card(km.Row("Name", value=app["name"], icon="document-edit-symbolic", on_activate=self.rename),
                         km.Row("Remove", "The app, its sign-in and all it has stored" if not app["shared"] else "The app; the browser keeps its sign-in",
                                icon="user-trash-symbolic", destructive=True, chevron=False, on_activate=self.remove)))
        self.show_all()
        return None

    def metered(self, app):
        return km.SwitchRow("Also on mobile data", "When the connection is paid by use", app["metered"], lambda on: self.change(metered=on),
                            icon="network-cellular-symbolic")

    @staticmethod
    def clock(when):
        """As the person writes the time of day, and the day when it was another one."""
        at = time.localtime(when)
        return kitetime.clock(at) if at[:3] == time.localtime()[:3] else "%s, %s" % (kitedate.date(at), kitetime.clock(at))

    def change(self, **what):
        records.change(self.ident, **what)

    def background(self, way):
        app = records.load(self.ident)
        if way == records.ALWAYS and app["background"] != way and not km.confirm(
                self.window_, "Stay connected?", "The site stays open behind everything else. That costs battery all day; “Now and then” costs a fraction of it.",
                ok="Stay connected"):
            return
        more = {"notifications": True} if way != records.OFF else {}
        self.change(background=way, **more)
        self.fill_page()

    def every(self):
        km.choose(self.window_, "Look every", [(str(n), EVERY[n]) for n in records.EVERY], str(self.record["every"]),
                  lambda n: (self.change(every=int(n)), self.fill_page()))

    def now(self):
        self.window_.snack("Looking at %s" % self.record["name"])
        self.app._check_now(self.ident)

    def zoom(self):
        return self.app.behind.size(self.ident)

    def size(self):
        km.choose(self.window_, "Size of the page", [(str(s), "%d %%" % round(100 * s)) for s in SIZES], str(self.zoom()),
                  lambda s: (self.app.behind.size(self.ident, float(s)), self.fill_page()))

    def rename(self):
        name = km.ask_text(self.window_, "Name of the app", value=self.record["name"], ok="Save")
        if name and records.load(self.ident):
            made.rename(records.load(self.ident), name)
            self.set_title(name)
            self.fill_page()

    def clear_data(self):
        if km.confirm(self.window_, "Clear the data of %s?" % self.record["name"], "You are signed out, and what the site has stored on this phone is gone.",
                      ok="Clear", danger=True):
            self.app.clear_app(self.ident, lambda: self.window_.snack("Its data is gone"))

    def remove(self):
        name = self.record["name"]
        text = "The sign-in of the browser stays." if self.record["shared"] else "You are signed out, and what it has stored on this phone is gone."
        if km.confirm(self.window_, "Remove %s?" % name, text, ok="Remove", danger=True):
            webapps.remove(self.ident)
            self.app.forget_app(self.ident)
            self.window_.pop()
            self.window_.snack("%s is removed" % name)
