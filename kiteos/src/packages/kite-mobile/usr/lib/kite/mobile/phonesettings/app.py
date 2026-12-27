"""The window of the phone's Settings: the list with its search, and the pages
pushed over it.

One instance, org.kiteos.Settings, with the laptop's contract: `kite-settings
PAGE[/PART]` and the action `open-page` open a page in the window that is there.

What it costs: the list imports no page; a page is imported and built when it is
opened and goes when it is left. The page in sight listens to the phone; under
another page, or 15 s after another app came to the front, it does not."""
import os
import signal
import sys
import traceback

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from . import host, index  # noqa: E402

APP_ID = "org.kiteos.Settings"
CSS = os.environ.get("KITE_SETTINGS_CSS", "/usr/share/kite/shell/settings.css")
PHONE_CSS = os.path.join(os.environ.get("KITE_MOBILE_SHARE", "/usr/share/kite/mobile"), "settings.css")
REST_AFTER = 5                  # seconds another app is in front before the page stops listening: well before kitelife pauses Settings
                                # (policy.LEAVE), or a phone whose Bluetooth page was left would stay visible to everybody
MOST_FOUND = 30


class _Found:
    """A page as kitesettings.search wants it."""

    def __init__(self, entry, rows=()):
        self.id, self.title, self.keywords, self.rows = entry.id, entry.title, entry.words, rows


class SettingsWindow(km.PhoneWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Settings")
        self.set_icon_name("preferences-system")
        kiteui.add_class(self, "kite-settings", "kite-phone-settings")
        self.rows = {}
        self.values = None
        self.running = None             # the Host that listens now
        self.rest_timer = 0
        self.learnt, self.learning = {}, 0
        self.found = None

        self.search = km.SearchField("Search settings", self.on_search)
        self.search.connect("activate", self.on_search_enter)
        self.search.connect("stop-search", lambda *_: self.search.set_text(""))
        self.list = km.Page("Settings", top=self.search)
        self.list.on_shown = self.refresh_values
        self.list.on_back = self.on_list_back
        self.groups = host.body(km.Card(self.account_row()))
        for name, entries in index.GROUPS:
            card = km.Card()
            km.set_name(card, name)
            for entry in entries:
                if entry.id == "developer" and not developer_here():
                    continue
                row = km.Row(index.SHORT.get(entry.id, entry.title), icon=entry.icon, value="",
                             on_activate=lambda page=entry.id: self.show_page(page))
                self.rows[entry.id] = card.add_row(row)
            self.groups.pack_start(card, False, False, 0)
        self.results = km.Card()
        self.results.set_no_show_all(True)
        self.nothing = km.Label("Nothing found. Try another word.", lines=2, xalign=0.5, use="second")
        self.nothing.set_no_show_all(True)
        self.list.add(self.groups, self.results, self.nothing)
        self.push(self.list)
        self.kite_phone.on_fit.append(self.top_changed)
        self.connect("notify::is-active", self.on_active)
        self.connect("destroy", lambda *_: self.stop())

    def account_row(self):
        name = GLib.get_real_name()
        name = name if name and name != "Unknown" else GLib.get_user_name()
        face = os.path.expanduser("~/.face")
        picture = None
        if os.path.isfile(face):
            try:
                from gi.repository import GdkPixbuf
                picture = kiteui.Avatar(km.PICTURE)
                picture.set_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(face, 156, 156))
            except GLib.Error:
                picture = None
        row = km.Row(name, "Your account", icon=picture or km.Avatar(name, km.PICTURE), icon_size=km.PICTURE,
                     on_activate=lambda: self.show_page("account"))
        self.rows["account"] = row
        return kiteui.add_class(row, "km-account")

    # ---------------------------------------------------------- the list --
    def refresh_values(self):
        if self.values is None:
            from .values import Values
            self.values = Values(self.set_value)
        self.values.ask()

    def set_value(self, page_id, words):
        row = self.rows.get(page_id)
        if row is not None and row.value is not None:
            row.set_value(words)
            km.set_name(row, ", ".join(w for w in (index.PAGES[page_id].title, words) if w))

    # -------------------------------------------------------- the search --
    def learn(self):
        """The rows inside the pages, one page's module at a time, once
        somebody searches."""
        waiting = [i for i in index.page_ids() if i not in self.learnt]
        if not waiting or not self.search.get_text():
            self.learning = 0
            return False
        page_id = waiting[0]
        try:
            self.learnt[page_id] = tuple(getattr(host.page_class(page_id), "rows", ()))
        except Exception:
            host.log("%s has no rows for the search:\n%s" % (page_id, traceback.format_exc()))
            self.learnt[page_id] = ()
        self.found = None
        if len(waiting) == 1:
            self.show_found()
        return True

    def on_search(self, text):
        searching = bool(text.strip())
        host.show(self.groups, not searching)
        if not searching:
            host.show(self.results, False)
            host.show(self.nothing, False)
            return
        if not self.learning:
            self.learning = GLib.idle_add(self.learn, priority=GLib.PRIORITY_LOW)
        self.show_found()

    def hits(self):
        from kitesettings import search
        if self.found is None:
            self.found = search.build_index([_Found(e, self.learnt.get(e.id, ())) for e in index.PAGES.values()
                                             if e.id != "developer" or developer_here()])
        return search.search(self.found, self.search.get_text())[:MOST_FOUND]

    def show_found(self):
        if not self.search.get_text().strip():
            return
        self.results.clear()
        found = self.hits()
        for hit in found:
            self.results.add_row(km.Row(hit.title, hit.page_title if hit.row else None, icon=index.PAGES[hit.page].icon,
                                        on_activate=lambda h=hit: self.show_page(h.page, h.row)))
        host.show(self.results, bool(found))
        host.show(self.nothing, not found and not self.learning)
        self.list.to_top()

    def on_search_enter(self, _entry):
        found = self.hits() if self.search.get_text().strip() else []
        if found:
            self.show_page(found[0].page, found[0].row)

    def on_list_back(self):
        if self.search.get_text():
            self.search.set_text("")
            return True
        return False

    # --------------------------------------------------------- the pages --
    def show_page(self, address, row=None):
        """A page by its address ("battery/sleep"), over the list."""
        page_id, part = index.route(address)
        if page_id is None:
            host.log("there is no page called %r" % address)
            return False
        for sheet in list(self.kite_phone.sheets):
            sheet.close()
        self.set_focus(None)
        return self.open(host.make(self, page_id, part), row)

    def show_only(self, address):
        """The same from outside Settings: whatever was open there goes."""
        if len(self.stack.pages) > 1:
            self.pop(self.list)
        return self.show_page(address)

    def open(self, page, row=None):
        self.push(host.Host(self, page, row))
        return True

    def refit(self, _page_id=None):
        """kitesettings.page.BasePage.later() asks for it after a page filled in."""
        top = self.stack.top_page()
        if top is not None and top.scroller is not None:
            top.column.queue_resize()
        return False

    # -- who listens
    def top_changed(self):
        top = self.stack.top_page()
        if top is self.running or getattr(top, "kite_question", False):
            return                      # a form is a question of the page under it: that page waits for the answer, it does not rest
        if isinstance(self.running, host.Host):         # the list is a page of the kit's: nothing in it rests
            self.running.rest()
        came_back = isinstance(top, host.Host) and top.arrived or top is self.list and self.running is not None
        self.running = top
        if came_back:                   # after the movement, not in it
            GLib.timeout_add(260, self.run, top)

    def run(self, page):
        if page is self.running and self.stack.top_page() is page:
            if page is self.list:
                self.refresh_values()
            else:
                page.run()
        return False

    def on_active(self, *_):
        """Another app in front: the page may finish what it is doing, then it rests."""
        if self.rest_timer:
            GLib.source_remove(self.rest_timer)
            self.rest_timer = 0
        if self.is_active():
            if isinstance(self.running, host.Host):
                self.running.run()
            elif self.running is self.list:             # the battery's level is of before by now
                self.refresh_values()
        else:
            self.rest_timer = GLib.timeout_add_seconds(REST_AFTER, self.rest)

    def rest(self):
        self.rest_timer = 0
        ours = any(w.is_active() for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.Window))
        # a sheet of ours: look again, for nobody tells when another app covers it. Or a page that waits for how something ends
        # (joining a Wi-Fi network, while the shell's card asks for another password): it would never hear, nor say
        if ours or getattr(getattr(self.running, "page", None), "pending", None):
            self.rest_timer = GLib.timeout_add_seconds(REST_AFTER, self.rest)
        elif isinstance(self.running, host.Host):
            self.running.rest()
        return False

    def stop(self):
        if self.rest_timer:
            GLib.source_remove(self.rest_timer)
            self.rest_timer = 0
        if isinstance(self.running, host.Host):
            self.running.rest()


def developer_here():
    """The Developer page is for a phone with the image's test tools."""
    from .developer import installed
    return installed()


class Settings(kiteui.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.window = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        kiteui.init("kite-settings", extra_css=CSS)
        from kitemobile import look
        look.load()
        look.app_css(PHONE_CSS)
        action = Gio.SimpleAction.new("open-page", GLib.VariantType.new("s"))
        action.connect("activate", lambda _a, page: self.open(page.get_string()))
        self.add_action(action)

    def do_activate(self):
        self.open(None)

    def do_command_line(self, command_line):
        args = [a for a in command_line.get_arguments()[1:] if not a.startswith("-")]
        page = args[0] if args else None
        if page == "send-files" and args[1:]:       # the share sheet's "Bluetooth"
            from .pages import bluetooth
            bluetooth.Page.to_send = args[1:]
            page = "bluetooth"
        if page is not None and index.route(page)[0] is None:
            command_line.printerr_literal("kite-settings: there is no page called %s (pages: %s)\n"
                                          % (page, ", ".join(index.page_ids())))
            page = None
        self.open(page)
        return 0

    def open(self, page):
        if self.window is None:
            self.window = SettingsWindow(self)
            self.window.connect("destroy", self.on_destroyed)
        if page:
            self.window.show_only(page)
        self.window.present()

    def on_destroyed(self, *_):
        self.window = None

    def on_signal(self):
        if self.window is not None:
            self.window.stop()
        self.quit()
        return GLib.SOURCE_REMOVE


def main(argv):
    if "--list" in argv[1:]:
        print("\n".join(index.page_ids()))
        return 0
    if any(a in ("-h", "--help") for a in argv[1:]):
        print("kite-settings [PAGE[/PART]]\n\nPages: %s" % ", ".join(index.page_ids()))
        return 0
    GLib.set_prgname("kite-settings")
    app = Settings()
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, app.on_signal)
    return app.run(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
