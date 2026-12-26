"""The browser's other screens: typing an address, the tabs, history, bookmarks, downloads, settings, reader."""
import math
import os
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from kitemobile import metrics  # noqa: E402
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from . import address, engine, reader, webapps  # noqa: E402

add_class = kiteui.add_class


class Address(km.Page):
    """Typing: the field stands right over the keyboard, the likeliest answer right over the field."""

    def __init__(self, browse, text):
        self.browse, self.app = browse, browse.app
        foot = Gtk.Box()
        self.entry = add_class(Gtk.Entry(text=text or ""), "km-search", "kb-entry")
        self.entry.set_placeholder_text("Search or type an address")
        self.entry.set_input_purpose(Gtk.InputPurpose.URL)
        self.entry.set_input_hints(Gtk.InputHints.NO_SPELLCHECK | Gtk.InputHints.LOWERCASE)
        self.entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "edit-clear-symbolic")
        self.entry.connect("icon-press", lambda e, *_: e.set_text(""))
        km.set_name(self.entry, "Search or type an address")
        self.entry.connect("changed", lambda *_: self.suggest())
        self.entry.connect("activate", lambda *_: self.leave(self.entry.get_text()))
        foot.pack_start(self.entry, True, True, 0)
        super().__init__("Search or address", foot=foot)
        self.first = text or ""
        self.typing = True                      # the keyboard comes with it
        self.column.set_valign(Gtk.Align.END)
        self.holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=metrics.GAP)
        self.add(self.holder)
        self.on_shown = self._shown
        self.suggest()

    def _shown(self):
        self.entry.grab_focus()
        self.entry.select_region(0, -1)

    def suggest(self):
        for child in self.holder.get_children():
            child.destroy()
        text = self.entry.get_text().strip()
        fresh = text == self.first.strip()
        rows = []
        private = self.browse.tab.private
        if text and not fresh:
            url = address.from_typed(text, self.app.search_address())
            is_site = url != self.app.search_address().replace("%s", address.up.quote_plus(text))
            rows.append(km.Row(address.shown_host(address.host_of(url)) if is_site else text, "Open the site" if is_site else "Search with %s" %
                               self.app.store.get("search", address.DEFAULT_SEARCH),
                               icon="globe-symbolic" if is_site else "edit-find-symbolic", on_activate=lambda: self.leave(text), chevron=False, lines=1))
            for found, title, marked in self.app.store.suggest(text, 5):
                before, site, after = address.shown(found, engine.site_of(found))
                rows.append(km.Row(title or site, (before + site + after)[:120], icon="starred-symbolic" if marked else "document-open-recent-symbolic",
                                   on_activate=lambda u=found: self.leave(u, known=True), chevron=False, lines=1))
            rows.reverse()                              # the best one nearest to the thumb
        elif fresh and text:
            rows = [km.Row("Copy the address", icon="edit-copy-symbolic", chevron=False,
                           on_activate=lambda: self._copy(address.cleaned(self.first)))]
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        if (fresh or not text) and not private and clip.wait_is_text_available():
            # Only that there is something: its words are read when this row is tapped.
            rows.append(km.Row("Open what you copied", icon="edit-paste-symbolic", on_activate=self._paste, chevron=False))
        if rows:
            self.holder.pack_start(km.Card(*rows), False, False, 0)
        self.holder.show_all()

    def _copy(self, text):
        from . import sheets
        sheets.copy(self.browse.window_, text)
        self.browse.window_.pop()

    def _paste(self):
        text = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text() or ""
        if len(text) > 4000 or not text.strip():
            return self.browse.window_.snack("That is not an address")
        self.leave(text)

    def leave(self, text, known=False):
        url = text if known else address.from_typed(text, self.app.search_address())
        self.browse.window_.pop()
        if url:
            self.browse.go(url, guessed=not known and "://" not in text)


class TabCard(Gtk.Box):
    """One tab as a card: its picture, its name, Close. As in the design, the picture is what one knows it by."""
    WIDTH = 130                 # at least; the grid gives it half the page

    def __init__(self, page, tab, front, height=176):
        super().__init__()
        self.tab = tab
        site = address.shown_host(engine.site_of(tab.url)) if tab.url else ""
        name = tab.title or site or "New tab"
        box = add_class(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "kb-card", "kb-front" if front else None, "kb-private" if tab.private else None)
        head = Gtk.Box()
        words = km.Label(name, "km-t-second", "kb-card-name", lines=1)
        words.set_margin_start(metrics.GAP)
        head.pack_start(words, True, True, 0)
        close = km.IconButton("window-close-symbolic", "Close %s" % name, lambda: page.close(tab), size=metrics.MINOR)
        head.pack_end(close, False, False, 0)
        box.pack_start(head, False, False, 0)
        open_ = add_class(Gtk.Button(), "kb-card-open")
        open_.connect("clicked", lambda *_: page.open(tab))
        km.set_name(open_, "%s%s" % (name, ", " + site if site and site != name else ""))
        area = Gtk.DrawingArea()
        area.set_has_window(False)              # drawn with the page, so that the title row covers it
        area.set_size_request(self.WIDTH, height)
        area.pixbuf = picture(tab.picture)
        area.connect("draw", self._draw, site or name)
        open_.add(area)
        box.pack_start(open_, False, False, 0)
        self.pack_start(box, True, True, 0)

    def _draw(self, area, cr, site):
        width, height = area.get_allocated_width(), area.get_allocated_height()
        if area.pixbuf is not None:
            scale, r = width / area.pixbuf.get_width(), metrics.ROUND - 2          # inside the card's edge of 2
            cr.move_to(0, 0)
            cr.line_to(width, 0)
            cr.arc(width - r, height - r, r, 0, math.pi / 2)
            cr.arc(r, height - r, r, math.pi / 2, math.pi)
            cr.close_path()
            cr.clip()
            cr.scale(scale, scale)
            Gdk.cairo_set_source_pixbuf(cr, area.pixbuf, 0, 0)
            cr.paint()
            return
        # No picture yet (a tab from last time): the sign of the web, quietly.
        scale = area.get_scale_factor()
        info = Gtk.IconTheme.get_default().lookup_icon_for_scale("globe-symbolic" if site else "tab-new-symbolic", 32, scale, 0)
        if info is not None:
            pixbuf, _symbolic = info.load_symbolic_for_context(area.get_style_context())
            surface = Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, None)
            cr.set_source_surface(surface, (width - 32) / 2, (height - 32) / 2)
            cr.paint_with_alpha(0.45)


def picture(data):
    if not data:
        return None
    try:
        loader = GdkPixbuf.PixbufLoader.new_with_type("jpeg")
        loader.write(data)
        loader.close()
        return loader.get_pixbuf()
    except GLib.Error:
        return None


class Tabs(km.Page):
    """All tabs. The newest are at the foot, where the thumb is; private ones behind their own word."""

    def __init__(self, browse):
        self.browse, self.app = browse, browse.app
        self.private = browse.tab.private
        foot = Gtk.Box()
        foot.pack_start(km.BigButton("New tab", self.new, icon="tab-new-symbolic"), True, True, 0)
        more = km.IconButton("view-more-symbolic", "More", self.more, side="end")
        self.kinds = km.Segmented([("open", "Tabs"), ("private", "Private")], self._kind, "private" if self.private else "open")
        # Across there is no room for a button of its own at the foot: it stands in the title row, and the cards are lower.
        self.plus = km.IconButton("tab-new-symbolic", "New tab", self.new)
        self.plus.set_no_show_all(True)
        self.plus.foreach(lambda w: w.show())
        self.across, self.flat = 2, False
        super().__init__("Tabs", actions=(self.plus, more), top=self.kinds, foot=foot)
        self.plus.hide()
        self.connect("size-allocate", self._sized)
        # Two equal columns, with the page's own margin between them too; four across.
        self.grid = Gtk.Grid(column_homogeneous=True, column_spacing=metrics.MARGIN, row_spacing=metrics.MARGIN)
        self.add(self.grid)
        self.on_shown = self._down
        self.fill_grid()

    def _sized(self, _page, room):
        across, flat = max(2, room.width // 176), room.height < 480
        if (across, flat) != (self.across, self.flat):
            self.across, self.flat = across, flat
            GLib.idle_add(self._turned)

    def _turned(self):
        if self.get_parent() is not None:
            self.plus.set_visible(self.flat)
            self.foot_holder.set_visible(not self.flat)
            self.fill_grid()
            self._room()
            self._down()
        return False

    def _kind(self, kind):
        self.private = kind == "private"
        self.fill_grid()

    def tabs(self):
        return [t for t in self.app.tabs if t.private == self.private]

    def fill_grid(self):
        for child in self.grid.get_children():
            child.destroy()
        tabs = self.tabs()
        for n, tab in enumerate(tabs):
            self.grid.attach(TabCard(self, tab, tab is self.browse.tab, 88 if self.flat else 176), n % self.across, n // self.across, 1, 1)
        for n in range(len(tabs), self.across):         # as many columns also with fewer tabs
            self.grid.attach(Gtk.Box(), n, 0, 1, 1)
        self.grid.show_all()
        self.set_title("%d tab%s" % (len(tabs), "" if len(tabs) == 1 else "s") if tabs else "Tabs")
        if tabs:
            self.set_state("ready")
        elif self.private:
            self.set_state("empty", "No private tabs", "What you open there leaves no trace on this phone.", icon="private-browsing-symbolic")
        else:
            self.set_state("empty", "No tabs open", "", icon="tab-new-symbolic")

    def _down(self):
        adj = self.scroller.get_vadjustment()

        GLib.idle_add(lambda: adj.set_value(adj.get_upper()) and False)

    def open(self, tab):
        self.browse.window_.pop()
        self.app.show_tab(tab)

    def new(self):
        self.browse.window_.pop()
        self.app.new_tab("", self.private)

    def close(self, tab):
        put_back = self.app.close_tab(tab, stay=True)
        self.fill_grid()
        if put_back:
            self.browse.window_.snack("%s closed" % (tab.title[:40] or "Tab"), undo=lambda: (put_back(), self.fill_grid()))

    def more(self):
        tabs = self.tabs()
        km.ActionSheet(self.browse.window_, "Tabs", [
            ("window-close-symbolic", "Close all %s" % ("private tabs" if self.private else "tabs"), lambda: self.close_all(tabs), None if tabs else "off"),
            ("document-open-recent-symbolic", "History", self.app.show_history)]).open()

    def close_all(self, tabs):
        tabs = sorted(tabs, key=lambda t: t is self.browse.tab)         # the front one last: else each next one would load
        backs = [self.app.close_tab(t, stay=True) for t in tabs]
        self.fill_grid()
        if not self.private:
            self.browse.window_.snack("%d tabs closed" % len(tabs), undo=lambda: ([b() for b in reversed(backs) if b], self.fill_grid()))


class Rows(km.Page):
    """A long list that is made in pieces, with a search field at the foot."""

    def __init__(self, title, browse, placeholder, actions=()):
        self.browse, self.app = browse, browse.app
        self.query = ""
        self.search = km.SearchField(placeholder, self._search)
        super().__init__(title, foot=self.search, actions=actions)
        self.fill_rows()

    def _search(self, text):
        self.query = text
        self.fill_rows()

    def go(self, url):
        self.browse.window_.pop(self.browse)
        self.browse.go(url)


class History(Rows):
    def __init__(self, browse):
        super().__init__("History", browse, "Search history", (km.IconButton("edit-clear-all-symbolic", "Clear", self._clear, side="end"),))

    def fill_rows(self):
        self.clear()
        found = self.app.store.history(self.query, 150)
        day = card = None
        clock = "%-I:%M %p" if twelve_hours() else "%H:%M"
        for url, title, at in found:
            name = _day(at)
            if name != day:
                day, card = name, km.Card()
                self.add(km.Section(name), card)
            before, site, _after = address.shown(url, engine.site_of(url))
            card.add_row(km.Row(title or site, "%s · %s" % (time.strftime(clock, time.localtime(at)), before + site), lines=1, chevron=False,
                                on_activate=lambda u=url: self.go(u), menu=lambda u=url, t=title: self._more(u, t)))
        for child in self.column.get_children():
            child.show_all()
        if found:
            self.set_state("ready")
        else:
            self.set_state("empty", "Nothing found" if self.query else "No history yet", "", icon="document-open-recent-symbolic")

    def _more(self, url, title):
        def remove():
            self.app.store.forget_history(url=url)
            self.fill_rows()
            self.browse.window_.snack("Removed", undo=lambda: (self.app.store.visited(url, title), self.fill_rows()))
        km.ActionSheet(self.browse.window_, title or url, [
            ("tab-new-symbolic", "Open in a new tab", lambda: (self.browse.window_.pop(self.browse), self.app.new_tab(url))),
            ("edit-delete-symbolic", "Remove from history", remove, "danger")]).open()

    def _clear(self):
        clear_sheet(self.browse, self.fill_rows)


def twelve_hours():
    """Settings > Date and time."""
    source = Gio.SettingsSchemaSource.get_default()
    return source is not None and source.lookup("org.gnome.desktop.interface", True) is not None and \
        Gio.Settings.new("org.gnome.desktop.interface").get_string("clock-format") == "12h"


def _day(at):
    days = (time.time() - at) / 86400
    then, now = time.localtime(at), time.localtime()
    if then[:3] == now[:3]:
        return "Today"
    if then[:3] == time.localtime(time.time() - 86400)[:3]:
        return "Yesterday"
    return time.strftime("%A" if days < 6 else "%-d %B %Y", then)


def clear_sheet(browse, done=None):
    """What is stored, and for how long back."""
    app = browse.app
    sheet = km.Sheet(browse.window_, "Clear browsing data")
    span = km.Segmented([("3600", "Hour"), ("86400", "Day"), ("604800", "Week"), ("0", "All")], None, "3600", name="From the last")
    history, sites = km.Switch(True), km.Switch(True)
    sheet.add(span, km.Card(km.Row("History", "And the list of downloads; the files stay", control=history), km.Row("Cookies and stored data", "Signs you out of the sites you used then", control=sites)))

    def go():
        seconds = int(span.get_active_id())
        if sites.get_active():                  # (first: the history says which sites were used in that time)
            app.engine.forget_all(seconds)
        if history.get_active():
            app.store.forget_history(time.time() - seconds if seconds else 0)
            app.downloads.forget_since(time.time() - seconds if seconds else 0)
            app.engine.forget_icons()
        sheet.close()
        browse.window_.snack("Cleared")
        if done:
            done()
    sheet.set_foot(km.BigButton("Clear", go, kind="danger"))
    sheet.open()


class Bookmarks(Rows):
    def __init__(self, browse):
        super().__init__("Bookmarks", browse, "Search bookmarks", (km.IconButton("document-import-symbolic", "Import and export", self._files, side="end"),))

    def fill_rows(self):
        self.clear()
        words = self.query.lower().split()
        rows = [r for r in self.app.store.bookmarks() if all(w in (r[1] + " " + r[2]).lower() for w in words)][:500]
        folder = card = None
        for _ident, url, title, where in rows:
            if card is None or where != folder:
                folder, card = where, km.Card()
                if where:
                    self.add(km.Section(where))
                self.add(card)
            before, site, _after = address.shown(url, engine.site_of(url))
            card.add_row(km.Row(title, before + site, lines=1, chevron=False, icon="starred-symbolic",
                                on_activate=lambda u=url: self.go(u), menu=lambda u=url, t=title, f=where: self._more(u, t, f)))
        for child in self.column.get_children():
            child.show_all()
        if rows:
            self.set_state("ready")
        elif self.query:
            self.set_state("empty", "Nothing found", "", icon="user-bookmarks-symbolic")
        else:
            self.set_state("empty", "No bookmarks yet", "The star in the menu adds a page.", icon="user-bookmarks-symbolic",
                           button=("Import from a file", self._import))

    def _more(self, url, title, folder):
        def remove():
            self.app.store.unbookmark(url)
            self.fill_rows()
            self.browse.window_.snack("Bookmark removed", undo=lambda: (self.app.store.bookmark(url, title, folder), self.fill_rows()))
        km.ActionSheet(self.browse.window_, title, [
            ("tab-new-symbolic", "Open in a new tab", lambda: (self.browse.window_.pop(self.browse), self.app.new_tab(url))),
            ("edit-delete-symbolic", "Remove", remove, "danger")]).open()

    def _files(self):
        km.ActionSheet(self.browse.window_, "Bookmarks", [
            ("document-import-symbolic", "Import from a file", self._import),
            ("document-export-symbolic", "Save to a file", self._export)],
            text="An HTML file, as every other browser can write and read.").open()

    def _import(self):
        from . import sheets

        def chosen(paths):
            if not paths:
                return
            try:
                with open(paths[0], encoding="utf-8", errors="replace") as f:
                    new = self.app.store.import_bookmarks(f.read(20 << 20))
                self.browse.window_.snack("%d bookmarks added" % new if new else "No new bookmarks in this file")
            except OSError as why:
                self.browse.window_.snack("The file cannot be read: %s" % why.strerror)
            self.fill_rows()
        sheets.pick_file(self.browse.window_, "Bookmarks file", chosen, accept="Import")

    def _export(self):
        from . import downloads
        path = downloads.free_path(downloads.folder(), "Bookmarks.html")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.app.store.export_bookmarks())
            self.browse.window_.snack("Saved in Downloads")
        except OSError as why:
            self.browse.window_.snack("It could not be saved: %s" % why.strerror)


class Downloads(km.Page):
    def __init__(self, browse):
        self.browse, self.app = browse, browse.app
        super().__init__("Downloads")
        self.rows = {}
        self.fill_list()
        self.app.downloads_page = self
        self.on_left = lambda: setattr(self.app, "downloads_page", None)

    def fill_list(self):
        self.clear()
        self.rows = {}
        items = self.app.downloads.items
        if not items:
            self.set_state("empty", "No downloads", "Files you save are in Downloads, in Files.", icon="folder-download-symbolic")
            return
        self.set_state("ready")
        card = km.Card()
        for item in items:
            row = km.Row(item.name or address.shown_host(item.host), item.words(), icon="text-x-generic-symbolic", chevron=False, lines=1,
                         on_activate=lambda i=item: self.open(i), menu=lambda i=item: self._more(i))
            self.rows[id(item)] = (row, item.state)
            card.add_row(row)
        self.add(card)

    def changed(self):
        """Something came in: only its words, unless a state or the list changed."""
        items = self.app.downloads.items
        if any(id(i) not in self.rows or self.rows[id(i)][1] != i.state for i in items) or len(items) != len(self.rows):
            return self.fill_list()
        for item in items:
            if item.state == "running":
                self.rows[id(item)][0].set_subtitle("%s, %d %%" % (item.words(), 100 * item.part()))

    def open(self, item):
        if item.again:
            return self.app.download_again(item)
        if item.state != "done":
            return None
        from . import sheets
        if not os.path.exists(item.path):
            return self.browse.window_.snack("%s is not there any more" % item.name)
        if item.risky:
            return self.browse.window_.snack("%s is a program. It is not opened from here." % item.name)
        try:
            Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(item.path, None), sheets.other_program())
        except GLib.Error:
            self.browse.window_.snack("No app on this phone opens this file")
        return None

    def _more(self, item):
        def remove():
            path = item.path
            try:
                if path and item.state == "done":
                    Gio.File.new_for_path(path).trash(None)
            except GLib.Error as why:
                if not why.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_FOUND):
                    return self.browse.window_.snack("%s was not moved: %s" % (item.name, why.message))
            self.app.downloads.forget(item)
            self.fill_list()
        actions = [("process-stop-symbolic", "Stop", lambda: self.app.downloads.stop(item))] if item.state == "running" else \
            [("view-refresh-symbolic", "Try again", lambda: self.app.download_again(item))] if item.again else \
            [("document-open-symbolic", "Open", lambda: self.open(item), None if item.state == "done" else "off")]
        actions += [("edit-clear-symbolic", "Take off this list", lambda: (self.app.downloads.forget(item), self.fill_list())),
                    ("user-trash-symbolic", "Move the file to the bin", remove, "danger" if item.state == "done" else "off")]
        km.ActionSheet(self.browse.window_, item.name or "Download", actions).open()


class Settings(km.Page):
    def __init__(self, browse):
        self.browse, self.app = browse, browse.app
        super().__init__("Settings")
        store, window = self.app.store, browse.window_

        def switch(name, default, then=None):
            s = km.Switch(store.get(name, default))
            s.connect("notify::active", lambda w, _p: (store.set(name, w.get_active()), then and then()))
            return s
        self.search_row = km.Row("Search with", value=store.get("search", address.DEFAULT_SEARCH), icon="edit-find-symbolic", on_activate=self._search)
        self.default_row = km.Row("Default browser", icon="web-browser-symbolic", value="Yes" if self.app.is_default() else "No",
                                  on_activate=None if self.app.is_default() else self._default)
        self.add(km.Card(self.search_row, self.default_row))
        size = km.Slider(store.get("text size", 100), 80, 200, 10, lambda v: self._size(v), name="Text size on pages")
        self.size_row = km.Row("Text size on pages", "%d %%" % store.get("text size", 100), icon="kite-text-size-symbolic", control=size)
        self.add(km.Section("Pages"), km.Card(self.size_row, km.Row("Keep tabs", control=switch("keep tabs", True),
                                                                    icon="tab-new-symbolic")))
        rules = self.app.filters
        when = rules._state().get("at")
        words = "%s rules" % f"{rules.counts.get('network', 0) + rules.counts.get('selectors', 0):,}" if rules.main else rules.problem or "Being prepared"
        if when:
            words += ", from %s" % _day(when).lower()
        self.lists = km.Row("Ads and trackers", words, icon="security-high-symbolic", on_activate=self._update, chevron=False)
        self.add(km.Section("Shields"), km.Card(
            self.lists,
            km.Row("Hide cookie questions", "The banners that ask before one can read", icon="view-conceal-symbolic",
                   control=switch("list cookies", False, lambda: rules.update(lambda new: new or rules.build(), force=True))),
            km.Row("Warn of known fraud", "By a list on this phone, which knows some pages and not all", icon="security-low-symbolic", control=switch(
                "warn of fraud", True, lambda: not rules.fraud.count and rules.update(force=True)))))
        self.add(km.Section("On this phone"), km.Card(
            km.Row("Passwords", icon="dialog-password-symbolic", on_activate=self.app.show_passwords),
            km.Row("Clear browsing data", icon="edit-clear-all-symbolic", on_activate=lambda: clear_sheet(browse)),
            km.Row("Web apps", value=str(len(webapps.installed())), icon="kite-apps-symbolic", on_activate=lambda: window.push(WebApps(browse)))))
        self.add(km.Label("Pages by WebKit %s, kept up to date by Debian. This browser reports nothing to anybody." % engine.VERSION,
                          "km-t-second", lines=4))

    def _search(self):
        now = self.app.store.get("search", address.DEFAULT_SEARCH)

        def chosen(name):
            self.app.store.set("search", name)
            self.search_row.set_value(name)
        km.choose(self.browse.window_, "Search with", [(n, n) for n in address.SEARCH], now, chosen)

    def _default(self):
        if self.app.make_default():
            self.default_row.set_value("Yes")
            self.browse.window_.snack("Links now open here")
        else:
            self.browse.window_.snack("That did not work")

    def _size(self, value):
        value = int(round(value / 10) * 10)
        if value != self.app.store.get("text size", 100):
            self.app.store.set("text size", value)
            self.size_row.set_subtitle("%d %%" % value)
            self.app.text_size_changed(value)

    def _update(self):
        self.lists.set_subtitle("Looking for newer lists")

        def done(new):
            if self.get_toplevel().is_toplevel():
                self.lists.set_subtitle(self.app.filters.problem or ("New lists are in use" if new else "The lists are up to date"))
        self.app.filters.update(done, force=True)


class WebApps(km.Page):
    def __init__(self, browse):
        super().__init__("Web apps")
        self.browse = browse
        self.fill_list()

    def fill_list(self):
        self.clear()
        found = webapps.installed()
        if not found:
            self.set_state("empty", "No web apps", "“Install as an app” in the menu puts a site in Start, with a window of its own.", icon="kite-apps-symbolic")
            return
        self.set_state("ready")
        self.add(km.Card(*(km.Row(a["name"], address.shown_host(a["scope"]), chevron=False, menu=lambda i=ident, n=a["name"]: self._more(i, n))
                           for ident, a in found.items())))

    def _more(self, ident, name):
        km.ActionSheet(self.browse.window_, name, [("edit-delete-symbolic", "Remove", lambda: (webapps.remove(ident), self.fill_list()), "danger")]).open()


class Reader(km.Page):
    def __init__(self, browse, tab, markup, rules):
        _before, site, _after = tab.shown()
        super().__init__(site, scroll=False)
        context = tab.view.get_context()
        self.view = reader.view(context, markup, tab.url, rules)
        self.fill(self.view)
        self.on_left = lambda: self.view.destroy()

