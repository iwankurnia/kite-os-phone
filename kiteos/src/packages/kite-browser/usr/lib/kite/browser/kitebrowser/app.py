"""The program: one process for all tabs and web apps, what is kept between
starts, and the ways in (a link from another app, Start, a web app)."""
import argparse
import ctypes
import os
import resource
import signal
import sys
import time

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
import kitemobile as km  # noqa: E402
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from . import CACHE, SHARE, address, apppages, behind, downloads, engine, filters, keeper, memory, pages, passpages, shut, store, ui, webapps  # noqa: E402

APP_ID = "org.kiteos.Browser"
SAVE_AFTER = 5
WEB_APPS = """<node><interface name="org.kiteos.Browser.WebApps1">
<method name="Check"><arg type="s" direction="in"/><arg type="b" direction="in"/><arg type="s" direction="out"/></method>
<method name="Connect"/></interface></node>"""
LEFT_AFTER = 4                  # the shade pulled down for a moment is not leaving; KiteOS pauses after 10


class App(km.Application):
    def __init__(self):
        super().__init__(APP_ID, None, name=APP_ID, css=os.path.join(SHARE, "browser.css"), flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.engine = self.browse = self.keeper = self.behind = None
        self.waiting = []               # what waits for the Shields, see when_ready()
        self.tabs = []                  # the browser's own, in their order; web apps have their own window
        self.webapps, self.apps_window = {}, None
        self.downloads = downloads.Downloads(self._downloads_changed, self._download_done, self._download_started)
        self.downloads_page = None
        self._saving = self._blocked = 0
        self._awake = None
        self._told_unsaved = False
        self._leaving = self._errands = 0
        self.told = {}                  # notifications of sites that stand in the shade: {name: (tab, notification)}
        for name, act in (("site-told", self._told_tapped), ("downloads", lambda *_: self.show_downloads())):
            action = Gio.SimpleAction.new(name, GLib.VariantType("s") if name == "site-told" else None)
            action.connect("activate", act)
            self.add_action(action)

    # --- start --------------------------------------------------------------------------------
    def _ready(self):
        if self.engine is not None:
            return
        data = os.path.join(GLib.get_user_data_dir(), "kite-browser")
        cache = os.path.join(CACHE, "kite-browser")
        self.store = store.Store(data)
        self.downloads.load(self.store)
        self.filters = filters.Filters(os.path.join(cache, "filters"), self.store)
        self.engine = engine.Engine(self.store, os.path.join(data, "sites"), cache, self.filters)
        if self.get_dbus_connection() is not None:
            shut.listen(self.get_dbus_connection(), self.engine.may_film)
        self.engine.on_download = self._download
        moved = webapps.bring_over(self.store)
        if moved:
            webapps.write_moved(moved)
        webapps.sweep()                         # (before any page of theirs could be there again)
        self.behind = behind.Behind(self)
        self.keeper = keeper.Keeper(self, data)
        self.filters.on_change = self._filters_changed
        self.filters_ready = False
        self.filters.start(self._shields_up)
        if not engine.media_right():            # the very first start: before somebody opens a page with a film
            engine.media_register()
        GLib.timeout_add_seconds(20, self._later)
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGTERM, self._asked_to_end)

    def _shields_up(self):
        """The rules are in place: 20 ms after the start, or once after an update as long as they take to
        prepare. No page is asked for before that."""
        self.filters_ready = True
        for browse in [self.browse, *(w.browse for w in self.webapps.values())]:
            if browse is not None and browse.pending is not None:
                browse.show(browse.pending)
        waiting, self.waiting = self.waiting, []
        for then in waiting:
            then()

    def when_ready(self, then):
        """THEN() once the rules are in place: no page is asked for before."""
        if self.filters_ready:
            then()
        elif then not in self.waiting:
            self.waiting.append(then)

    # --- kitelife (kitelife/webapps.py) asks for web apps to be looked at
    def do_dbus_register(self, connection, path):
        """Before the name is ours: who starts us for a check calls at once."""
        if not km.Application.do_dbus_register(self, connection, path):
            return False
        from gi.repository import Gio as gio
        connection.register_object("/org/kiteos/Browser/WebApps", gio.DBusNodeInfo.new_for_xml(WEB_APPS).interfaces[0], self._called, None, None)
        return True

    def _called(self, _bus, _sender, _path, _interface, method, params, invocation):
        self._ready()
        if method == "Connect":
            self.behind.connect()
            return invocation.return_value(None)
        ident, tell = params.unpack()

        def over(result):
            if tell:
                self.behind.answer(ident)
            invocation.return_value(GLib.Variant("(s)", (result,)))
        return self.behind.check(ident, over)

    def may_stay(self, app):
        """Does the moment let APP stay connected? (Without a network it waits for one.)"""
        from kiteshell import checkin
        from kitewebapps import rules
        return rules.reason(app, rules.Now(metered=self.behind.net.get_network_metered(), saving=checkin.read_power_state() == "saving")) is None

    def _later(self):
        """Once per start, when the first page is there: nothing else of ours runs by the clock."""
        self.store.tidy()
        self.filters.update()
        engine.media_register()
        self.engine.camera_asks()               # (the first start, and after a crash in the moment of an answer)
        try:
            from kitemedia import leftovers
            leftovers.throw_away()              # what was taken or copied for a page
        except ImportError:
            pass
        return False

    def _filters_changed(self):
        for tab in self.engine.tabs:
            tab._apply_filters(tab.url)

    def do_command_line(self, line):
        parser = argparse.ArgumentParser(prog="kite-browser", description="KiteOS's browser")
        parser.add_argument("--private", action="store_true", help="open in a private tab")
        parser.add_argument("--app", metavar="ID", help="open a web app, at ADDRESS if one is given")
        parser.add_argument("--check", metavar="ID", help="look whether a web app has news, without a window")
        parser.add_argument("--webapps", metavar="ID", nargs="?", const="", help="the page of all web apps, or of one")
        parser.add_argument("--background", action="store_true", help="wait for kitelife, without a window")
        parser.add_argument("--new-tab", action="store_true", help="open a new tab")
        parser.add_argument("address", nargs="*", help="web addresses or words to search for")
        try:
            args = parser.parse_args(line.get_arguments()[1:])
        except SystemExit as stop:
            return int(stop.code or 0)
        if args.app is not None:                # (one that is gone opens nothing: not the browser at some address either)
            return 0 if self._open_app(args.app, args.address[0] if args.address else "") else 1
        if args.check is not None:
            return self._check_now(args.check)
        if args.webapps is not None:
            self.show_web_apps(args.webapps)
            return 0
        if args.background:
            self._ready()
            self.behind.wait()
            return 0
        self.activate()
        for text in args.address:
            url = self._from_outside(text, line)
            front = self.browse.tab
            if url and front.view is None and not front.url and front.private == args.private:
                self.browse.window_.pop(self.browse)
                self.browse.go(url)             # an empty tab is there already
            elif url:
                self.new_tab(url, args.private)
        if (args.new_tab or args.private) and not args.address:
            self.new_tab("", args.private)
        return 0

    def _from_outside(self, text, line):
        """An address another program hands over. Files of this phone open when a person gave them
        (Files, a terminal); a web page has no way to call this program."""
        parts = address.split(text)
        if parts and parts.scheme in ("http", "https"):
            return address.cleaned(text)
        found = line.create_file_for_arg(text)
        path = found.get_path()
        if path and os.path.isfile(path) and path.lower().endswith((".html", ".htm", ".xhtml", ".svg", ".mhtml")):
            return found.get_uri()
        return address.from_typed(text, self.search_address())

    def do_activate(self):
        self._ready()
        if self.window is None:
            self.make = self._window
        super().do_activate()

    def _window(self, _app):
        window = km.PhoneWindow(application=self, title="Browser")
        self.browse = ui.Browse(self, window)
        self.window = window
        self.watch(window)
        window.connect("window-state-event", self._state)
        window.connect("destroy", self._ended)
        front = None
        for key, url, title, state, left, seen, was_front, picture in (self.store.tabs() if self.store.get("keep tabs", True) else []):
            tab = engine.Tab(self.engine, url, title=title, state=engine.without_typed(state) if state else None, left=left)
            tab.key, tab.picture, tab.seen = key, picture, time.monotonic() - max(0, time.time() - (seen or 0))
            self.tabs.append(tab)
            if was_front:
                front = tab
        if not self.tabs:
            self.tabs.append(self._tab(""))
        self.browse.tab = front or self.tabs[-1]            # (the page asks for it while it is put in place)
        first, self.browse.tab = self.browse.tab, None
        self.browse.show(first)
        window.push(self.browse)
        return window

    def watch(self, window):
        window.connect("notify::is-active", self._front_changed)

    def _front_changed(self, *_):
        if self._leaving:
            GLib.source_remove(self._leaving)
            self._leaving = 0
        if not any(w.is_active() for w in Gtk.Window.list_toplevels()):
            if self.keeper.gate.asking or self._errands:        # the shell's card with the PIN has the focus, for us; or Camera
                return
            self._leaving = GLib.timeout_add_seconds(LEFT_AFTER, self._left)
            return
        self.engine.set_hidden(False)           # (Wayland does not say when a window comes back from being put away)
        browse = self._browse_in_front()
        if browse is not None and browse.tab is not None:
            self.engine.set_front(browse.tab)
            browse.refresh()                    # its page may have been let go meanwhile
            self.keep_awake(browse.full)
        if self.filters_ready:
            self.filters.update()               # (once a day at most: a browser can stay open for weeks)

    def browses(self):
        return [b for b in [self.browse, *(w.browse for w in self.webapps.values())] if b is not None]

    def pin_asked(self):
        """The card with the PIN has gone. If another app came in front meanwhile, we have been left after all."""
        GLib.timeout_add(500, lambda: self.keeper is not None and self._front_changed() and False)

    def on_errand(self, begins):
        """Another program works for a page here (Camera takes the picture it wants), or has done so."""
        self._errands += 1 if begins else -1
        if not self._errands:
            self.pin_asked()

    def _browse_in_front(self):
        window = next((w for w in Gtk.Window.list_toplevels() if w.is_active()), None)
        while window is not None and window.get_transient_for() is not None:
            window = window.get_transient_for()
        return next((b for b in [self.browse, *(w.browse for w in self.webapps.values())] if b is not None and b.window_ is window), None)

    def _left(self):
        """Another app or Home has been in front for a moment. Soon KiteOS stops this program, and may end it
        later without another word (org.kiteos.Life1): so what is open is written down now."""
        self._leaving = 0
        self.keeper.left()
        self.engine.sweep()
        if self.browse is not None:
            self.save()
            if self.outdated() and not self.busy():
                self.quit()                     # it comes back as the new one, with all tabs
                return False
            # What stands still cannot give memory back when it is wanted: so some of it now. A small browser
            # is also the last one KiteOS has to end.
            self.engine.think(memory.SHORT)
        # And the page in front stands still like the others: before this it went on drawing and asking for nobody.
        self.engine.set_hidden(True)
        self.engine.think(memory.SHORT)
        self.keep_awake(False)
        return False

    def outdated(self):
        """The engine's library was replaced by an update while we run. Its new helpers do not fit the old
        library we have in memory, and the old one has the faults the new one mends."""
        try:
            with open("/proc/self/maps", encoding="utf-8", errors="replace") as f:
                return any("libwebkit2gtk" in line and line.rstrip().endswith("(deleted)") for line in f)
        except OSError:
            return False

    def busy(self):
        """Something would be lost, or somebody is listening."""
        return bool(self.downloads.running() or self.behind.current or any(t.unsent or t.has_sound() or t.captures() or t.private for t in self.engine.tabs))

    def windows_open(self):
        return bool(self.window is not None or self.apps_window is not None or self.webapps)

    def restart(self):
        """The same program anew, in its own place, a second later with the same tabs."""
        self.save()
        for tab in list(self.engine.tabs):
            tab.close()
        os.execv(sys.executable, [sys.executable, "-I", sys.argv[0]])

    def _asked_to_end(self):
        """Two seconds, says docs/BACKGROUND.md; writing the tabs down takes a few milliseconds."""
        self.save()
        self.quit()
        return False

    def unsent_changed(self):
        """Text that is typed and not sent: KiteOS ends such an app last."""
        now = any(t.unsent for t in self.engine.tabs)
        if now != self._told_unsaved:
            self._told_unsaved = now
            try:
                from kitelife import client
                client.unsaved(now)
            except (ImportError, GLib.Error):
                pass                                    # a KiteOS without it

    def _state(self, _window, event):
        """Off screen: every page rests. (KiteOS stops the whole program a little later.)"""
        away = Gdk.WindowState.ICONIFIED | Gdk.WindowState.WITHDRAWN
        if event.changed_mask & away:
            hidden = bool(event.new_window_state & away)
            if hidden:
                self.save()
            self.engine.set_hidden(hidden and not any(w.is_active() for w in self.webapps.values()))
        return False

    def _ended(self, *_):
        self.save()
        for tab in list(self.tabs):
            tab.close()
        self.tabs, self.browse = [], None

    # --- tabs -----------------------------------------------------------------------------------
    def _tab(self, url, private=False, opener=None):
        tab = engine.Tab(self.engine, url, private=private)
        tab.opener = opener
        return tab

    def count(self, private):
        return sum(t.private == private for t in self.tabs)

    def new_tab(self, url="", private=False, opener=None, related=False, front=True):
        """RELATED: a page's own new window (it gets its view from the page that opened it)."""
        if self.browse is None:
            self.activate()
        # A page's own new window shows no address until it has one: what it asked for is not what is in it yet.
        tab = self._tab(address.cleaned(url) if url and not related else "", private, opener)
        at = self.tabs.index(opener) + 1 if opener in self.tabs else len(self.tabs)
        self.tabs.insert(at, tab)
        if not front:
            tab.on = lambda *args: None
            if self.filters_ready:
                tab.show()                          # it loads, then rests like every tab out of sight
                tab.hide()
            (self._browse_in_front() or self.browse).window_.snack("Opened in a new tab", action="Show", on_action=lambda: self.show_tab(tab))
        elif related:
            GLib.idle_add(lambda: tab in self.tabs and self.browse.show(tab) and False)
        else:
            self.browse.show(tab)
            if not url:
                GLib.idle_add(lambda: self.browse.tab is tab and not tab.url and self.browse.type_address("") and False)
        if front and self._browse_in_front() not in (None, self.browse):
            self.window.present()                   # asked for in a web app: the browser comes forward with it
        self.browse.refresh()
        self.save_soon()
        return tab

    def show_tab(self, tab):
        if tab in self.tabs:
            self.browse.window_.pop(self.browse)
            self.browse.show(tab)
            self.window.present()

    def web_app_of(self, tab):
        """The window of the web app whose page TAB is, or None."""
        return next((w for w in self.webapps.values() if tab is not None and w.browse.tab is tab), None)

    def close_tab(self, tab, stay=False):
        """Returns what opens it again (not for private tabs). STAY: the page of all tabs is in front."""
        if tab not in self.tabs:
            if tab in self.engine.tabs:             # a web app's
                tab.close()
            return None
        at, opener = self.tabs.index(tab), tab.opener
        kept = None if tab.private or not tab.url else (tab.url, tab.title, tab.session_state(), tab.left, tab.picture)
        front = self.browse.tab is tab
        self.tabs.remove(tab)
        for other in self.tabs:
            if other.opener is tab:
                other.opener = None
        site = tab.site
        tab.close()
        if tab.private and not self.count(True):
            for item in [i for i in self.downloads.items if i.private and i.state != "running"]:
                self.downloads.forget(item)         # (the files stay, the list forgets them)
        if site and not tab.private and self.store.site(site, "forget", False) and not any(t.site == site for t in self.engine.tabs):
            self.engine.forget_site(site)
            self.downloads.forget_since(site=site, site_of=engine.site_of)
            for url, _title, _at in self.store.history(site, 1000):
                if engine.site_of(url) == site:
                    self.store.forget_history(url=url)
            kept = None
        if front:
            same = [t for t in self.tabs if t.private == tab.private] or [t for t in self.tabs if not t.private]
            following = opener if opener in self.tabs else max(same, key=lambda t: t.seen) if same else None
            if following is None:
                following = self._tab("")
                self.tabs.append(following)
            self.browse.tab = None
            self.browse.show(following)
        self.browse.refresh()
        self.save_soon()

        def back():
            url, title, state, left, picture = kept
            new = engine.Tab(self.engine, url, title=title, state=state, left=left)
            new.opener, new.picture = None, picture
            self.tabs.insert(min(at, len(self.tabs)), new)
            self.browse.refresh()
            self.save_soon()
        return back if kept else None

    # --- keeping ----------------------------------------------------------------------------------
    def save_soon(self):
        """Several changes, one write."""
        if not self._saving:
            self._saving = GLib.timeout_add_seconds(SAVE_AFTER, self._save_now)

    def _save_now(self):
        self._saving = 0
        self.save()
        return False

    def save(self):
        if self._saving:
            GLib.source_remove(self._saving)
            self._saving = 0
        if self._blocked:
            self.store.count_blocked(self._blocked)
            self._blocked = 0
        if self.browse is None:
            return
        now, clock = time.monotonic(), time.time()
        forget = self.store.sites_with("forget")
        self.store.save_tabs([] if not self.store.get("keep tabs", True) else [
            (t.key, t.kept_url, t.title, t.session_state(), t.left, clock - (now - t.seen), t is self.browse.tab, t.picture)
            for t in self.tabs if not t.private and t.url and not forget.get(t.site)])

    def count_blocked(self, count):
        self._blocked += count
        self.save_soon()

    # --- other screens ------------------------------------------------------------------------------
    def _main(self):
        """The browser's own window, also when only a web app is open."""
        if self.browse is None:
            self.activate()
        self.window.present()
        return self.browse

    def show_history(self):
        browse = self._main()
        browse.window_.push(pages.History(browse))

    def show_bookmarks(self):
        browse = self._main()
        browse.window_.push(pages.Bookmarks(browse))

    def show_downloads(self):
        browse = self._main()
        browse.window_.push(pages.Downloads(browse))

    def show_settings(self):
        browse = self._main()
        browse.window_.push(pages.Settings(browse))

    def show_passwords(self):
        browse = self._main()
        browse.window_.push(passpages.Passwords(browse))

    def search_address(self):
        return address.SEARCH.get(self.store.get("search", address.DEFAULT_SEARCH), address.SEARCH[address.DEFAULT_SEARCH])

    def text_size_changed(self, percent):
        for tab in self.engine.tabs:
            if tab.view is not None:
                tab.view.get_settings().set_default_font_size(round(16 * percent / 100))

    def icon(self, url, size, done):
        """The icon of a site that was visited (never asks the network)."""
        database = self.engine.context.get_favicon_database()
        if database is None:
            return

        def found(db, result):
            try:
                surface = db.get_favicon_finish(result)
            except GLib.Error:
                return
            if surface is None:
                return
            window = self.window.get_window() if self.window else None
            pixels = size * (window.get_scale_factor() if window else 1)
            pixbuf = Gdk.pixbuf_get_from_surface(surface, 0, 0, surface.get_width(), surface.get_height())
            if pixbuf is not None and pixbuf.get_width() >= 16:
                done(pixbuf.scale_simple(pixels, pixels, GdkPixbuf.InterpType.BILINEAR))
        database.get_favicon(url, None, found)

    # --- downloads ------------------------------------------------------------------------------------
    def _download(self, download, private):
        """A page may send a file or two by itself; more than that, one after the other, it may not."""
        view = download.get_web_view()
        tab = next((t for t in self.engine.tabs if t.view is not None and t.view is view), None)
        if tab is not None and tab.app and not tab.visible:
            return download.cancel()            # (nobody has asked for a file: there is no window)
        if tab is not None:
            tab.saved += 1
            if tab.saved > 3:
                download.cancel()
                if tab.saved == 4 and self._window_in_front() is not None:
                    self._window_in_front().snack("This page sends one file after the other. The rest are not saved.")
                return
        item = self.downloads.add(download, private)
        item.url = "" if tab is not None and tab.signin.holds(item.url) else address.without_login(item.url)     # (no password is written down)

    def download_again(self, item):
        """One that did not come, from the start: WebKit cannot go on in the middle."""
        context = self.engine.private_context() if item.private else self.engine.context
        self.downloads.forget(item)
        context.download_uri(item.url)          # (it comes back as any other: _download)

    def _download_started(self, item):
        window = self._window_in_front()
        if window is not None:
            window.snack("Saving %s" % item.name, action="Show", on_action=self.show_downloads)

    def _window_in_front(self):
        """The one a person looks at; when none has the focus (a sheet is just closing) the browser's."""
        browse = self._browse_in_front() or self.browse
        return browse.window_ if browse is not None else None

    def _downloads_changed(self):
        if self.downloads_page is not None:
            self.downloads_page.changed()

    def _download_done(self, item):
        front, good, name = self._browse_in_front(), item.state == "done", item.name or "The file"
        if front is not None:
            front.window_.snack("%s is in Downloads" % name if good else "%s was not saved: %s" % (name, item.why), action="Show",
                                on_action=self.show_downloads)
        elif not item.private:
            note = Gio.Notification.new("Download finished" if good else "Download failed")
            note.set_body(GLib.markup_escape_text(name if good else "%s: %s" % (name, item.why)))
            note.set_default_action("app.downloads")
            self.send_notification("download", note)

    # --- the system -------------------------------------------------------------------------------------
    def notify(self, tab, notification):
        """A site's notification, under the site's name; it goes when the site takes it back."""
        if tab.private or tab.answer_for("notifications") is False:     # (private ones may not ask: this would stay in the shade; and a no
            return                                      # in the Shields sheet counts at once, whatever the page's process still thinks)
        note = Gio.Notification.new(address.safe_text(notification.get_title() or "")[:200])
        note.set_body(GLib.markup_escape_text("%s\n%s" % (address.safe_text(notification.get_body() or "")[:500],
                                                          address.shown_host(address.host_of(tab.there)))))
        ident = "site-%d" % notification.get_id()
        note.set_default_action_and_target("app.site-told", GLib.Variant("s", ident))
        self.told[ident] = (tab, notification)
        self.send_notification(ident, note)

        def closed(*_):
            self.told.pop(ident, None)
            self.withdraw_notification(ident)
        notification.connect("closed", closed)

    def _told_tapped(self, _action, ident):
        """A site's notification was tapped: its page comes to the front, in the window it lives in, and hears of it."""
        tab, notification = self.told.pop(ident.unpack(), (None, None))
        window = self.web_app_of(tab)
        if window is not None:
            window.present()
        elif tab in self.tabs:
            self.show_tab(tab)
        else:
            return self.activate()                  # its page is gone, or it is from before the last start
        notification.clicked()

    def keep_awake(self, on):
        """A film that fills the screen keeps it lit; nothing else does."""
        if self._awake:
            self.uninhibit(self._awake)
            self._awake = None
        if on and self.window is not None:
            self._awake = self.inhibit(self.window, Gtk.ApplicationInhibitFlags.IDLE, "A video fills the screen")

    def is_default(self):
        info = Gio.AppInfo.get_default_for_uri_scheme("https")
        return info is not None and info.get_id() == APP_ID + ".desktop"

    def make_default(self):
        try:
            info = Gio.DesktopAppInfo.new(APP_ID + ".desktop")
        except TypeError:                               # not installed
            return False
        for kind in ("x-scheme-handler/http", "x-scheme-handler/https", "text/html", "application/xhtml+xml"):
            info.set_as_default_for_type(kind)
        return True

    # --- web apps ---------------------------------------------------------------------------------------
    def show_web_apps(self, ident=""):
        """The page of all of them, in a window of its own beside the browser's; or that of one."""
        self._ready()
        window = self.apps_window
        if window is None:
            self.style()
            window = self.apps_window = km.PhoneWindow(application=self, title="Web Apps")
            window.kite_app_id = APP_ID + ".WebApps"
            window.connect_after("map", lambda w: _app_id(w, APP_ID + ".WebApps"))
            self.watch(window)
            window.apps = apppages.WebApps(self, window)
            window.push(window.apps)
            window.connect("destroy", lambda *_: setattr(self, "apps_window", None))
        if webapps.ident_of(ident):
            window.pop(window.apps)
            window.push(apppages.App(self, window, webapps.ident_of(ident)))
        window.present()

    def add_web_app(self, browse, tab):
        """From the browser's menu: the page that is there."""
        browse.window_.push(apppages.Add(self, browse.window_, tab.url, tab))

    def _check_now(self, name):
        """Somebody pressed "Check for messages now" on the app's icon. kitelife holds the phone awake for it."""
        ident = webapps.ident_of(name)
        if not ident:
            return 1
        self._ready()

        def answered(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error:                  # a KiteOS without it
                self.behind.check(ident, lambda _result: self.behind.answer(ident))
        self.get_dbus_connection().call("org.kiteos.Life1", "/org/kiteos/Life1", "org.kiteos.Life1", "CheckWebApp", GLib.Variant("(s)", (ident,)),
                                        None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None, answered)
        return 0

    def _open_app(self, name, url=""):
        """URL: of a message that was tapped, or of words that were shared."""
        ident = webapps.ident_of(name)
        if not ident:
            return False
        self._ready()
        page = self.behind.page(ident)
        window = self.webapps.get(ident)
        if window is None:
            self.style()
            window = km.PhoneWindow(application=self, title=page.app["name"])
            self.watch(window)
            window.kite_app_id = webapps.outside(ident)
            window.connect_after("map", lambda w: _app_id(w, webapps.outside(ident)))
            window.browse = ui.Browse(self, window, web_app=page.app)
            self.webapps[ident] = window
            self._go_in_app(page, url)
            window.browse.show(page.tab)
            window.push(window.browse)

            def ended(*_):
                self.webapps.pop(ident, None)
                view = page.tab.view
                if view is not None and view.get_parent() is not None:
                    view.get_parent().remove(view)          # (it may stay connected: not to go with the window)
                page.tab.on, page.tab.visible = lambda *_args: None, False
                self.behind.left(ident, page.title)
            window.connect("destroy", ended)
        elif url:
            self._go_in_app(page, url)
        window.present()
        self.behind.opened(ident)
        return True

    def _go_in_app(self, page, url):
        url = webapps.belongs(page.app, url) if url else None
        url = page.pressed(url) if url else None
        if url and page.tab.view is not None:
            page.tab.go(url)
        elif url:
            page.tab.url, page.tab.state, page.tab.left = url, None, None

    def clear_app(self, ident, done):
        """Everything its site has stored goes; the app stays, signed out. WebKit writes on for a moment after its pages have
        gone, so its files go once it has let go of them."""
        window = self.webapps.get(ident)
        if window is not None:
            window.destroy()
        self.behind.end(ident)

        def gone():
            webapps.records.forget_data(ident)
            self.behind.connect()
            done()
            return False
        GLib.timeout_add_seconds(2, gone)

    def forget_app(self, ident):
        """It was removed: its window and page go, and what its site had stored, after WebKit has let go of it."""
        window = self.webapps.get(ident)
        if window is not None:
            window.destroy()
        self.behind.end(ident)
        if webapps.records.is_id(ident) and not webapps.ident_of(ident):
            self.was_removed(ident)

    @staticmethod
    def was_removed(ident):
        """Whoever removed it, and whether it has a page here or had one: WebKit writes on for some seconds."""
        webapps.is_gone(ident)
        for seconds in (2, 6, 18):
            GLib.timeout_add_seconds(seconds, webapps.sweep)

    def style(self):
        import kiteui
        from kitemobile import look
        kiteui.init()
        look.load()
        look.app_css(self.css)


def _app_id(window, ident):
    """Its own name for the compositor, so that Task view and Start know the web app by its icon. GTK gives a window that is not
    shown yet no name and says nothing, and each showing begins with the program's own."""
    try:
        gdk = ctypes.CDLL("libgdk-3.so.0")
        gdk.gdk_wayland_window_set_application_id.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        gdk.gdk_wayland_window_set_application_id(hash(window.get_window()), ident.encode())
    except (OSError, AttributeError):
        pass


def main():
    # What pages and the saved passwords leave in memory is never written into a file when something crashes: neither
    # by this program nor by those it starts.
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    GLib.set_application_name("Browser")
    return App().run(sys.argv)
