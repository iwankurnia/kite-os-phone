"""The browser's main screen: the page, the bar under it, and what comes up over it."""
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from kitemobile import glass, oskclient  # noqa: E402
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, WebKit2  # noqa: E402

from . import address, choose, engine, keeper, reader, sheets  # noqa: E402

add_class = kiteui.add_class
from kitemobile.metrics import GAP, HAIR, MARGIN, MINOR, SMALL, TILE, WIDE, text_scale  # noqa: E402

STRIP = WIDE


def label(text="", *classes, lines=1, **how):
    return km.Label(text, *classes, lines=lines, **how)


class TabsButton(km.IconButton):
    """How many tabs are open, in a square."""

    def __init__(self, on_click):
        super().__init__("view-app-grid-symbolic", "Tabs", on_click)
        self.remove(self.image)
        add_class(self, "kb-end")
        self.number = add_class(Gtk.Label(label="1"), "kb-count", "km-t-hint")
        self.number.set_halign(Gtk.Align.START)
        self.number.set_valign(Gtk.Align.CENTER)
        self.add(self.number)

    def show_count(self, count, private):
        self.number.set_text(str(count) if count < 100 else "99+")
        ctx = self.number.get_style_context()
        (ctx.add_class if private else ctx.remove_class)("kb-private")
        km.set_name(self, "Tabs, %d open%s" % (count, ", private" if private else ""))


class AddressBar(Gtk.Box):
    """Tabs, where one is, menu: one row at the foot, in reach of the thumb. A button at each side with its
    symbol on the page's margin, the address between them in the middle of the screen; in it Shields and
    Reload, one at each end, and the site's name in the middle."""

    def __init__(self, browse):
        super().__init__()
        add_class(self, "kb-bar")
        self.browse = browse
        # In a web app that has led elsewhere: the way back to it. Its window has no tabs.
        self.tabs = km.IconButton("go-home-symbolic", "Back to %s" % browse.web_app["name"], browse.go_home, side="start") \
            if browse.web_app else TabsButton(browse.show_tabs)
        self.pack_start(self.tabs, False, False, 0)
        self.pill = Gtk.Box()
        add_class(self.pill, "kb-pill")
        self.shield = km.IconButton("security-high-symbolic", "Shields", browse.shields_sheet, size=MINOR)
        self.pill.pack_start(self.shield, False, False, 0)
        self.where = Gtk.Button()
        add_class(self.where, "kb-where")
        line = Gtk.Box(spacing=HAIR, halign=Gtk.Align.CENTER)
        self.lock = Gtk.Image.new_from_icon_name("channel-insecure-symbolic", Gtk.IconSize.MENU)
        self.lock.set_no_show_all(True)
        line.pack_start(self.lock, False, False, 0)
        self.words = add_class(Gtk.Label(xalign=0.5, ellipsize=Pango.EllipsizeMode.START), "km-t-tab")
        line.pack_start(self.words, True, True, 0)
        self.where.add(line)
        self.where.connect("clicked", lambda *_: browse.type_address())
        self.pill.pack_start(self.where, True, True, 0)
        self.again = km.IconButton("view-refresh-symbolic", "Reload", browse.reload_or_stop, size=MINOR)
        self.pill.pack_start(self.again, False, False, 0)
        self.pack_start(self.pill, True, True, 0)
        self.menu = km.IconButton("view-more-horizontal-symbolic", "Menu", browse.menu, side="end")
        self.pack_start(self.menu, False, False, 0)

    def refresh(self, tab, count):
        before, important, _after = tab.shown() if tab.url else ("", "", "")
        self.words.set_ellipsize(Pango.EllipsizeMode.START if important else Pango.EllipsizeMode.END)
        # The site stands out; what stands before it is grey and is the part that gives way.
        if important:
            self.words.set_markup('<span alpha="62%%">%s</span>%s' % (GLib.markup_escape_text(before), GLib.markup_escape_text(important)))
        else:
            self.words.set_markup('<span alpha="70%%">%s</span>' % ("Empty page" if tab.view is not None else "Search or address"))
        insecure = bool(tab.url) and tab.secure is False and not tab.trouble and tab.url == tab.there
        self.lock.set_visible(insecure)
        km.set_name(self.where, "%s%s. Search or type an address" % ("Not secure. " if insecure else "", before + important or "New tab"))
        self.shield.set_visible(bool(tab.url))
        self.shield.image.set_from_icon_name("security-high-symbolic" if tab.shields else "security-low-symbolic", Gtk.IconSize.MENU)
        ctx = self.shield.get_style_context()
        (ctx.add_class if tab.shields else ctx.remove_class)("kb-shield-up")
        km.set_name(self.shield, "Shields up, %d blocked" % tab.blocked_count if tab.shields else "Shields down for this site")
        self.again.set_visible(bool(tab.url))
        self.again.image.set_from_icon_name("window-close-symbolic" if tab.loading else "view-refresh-symbolic", Gtk.IconSize.MENU)
        km.set_name(self.again, "Stop" if tab.loading else "Reload")
        if not self.browse.web_app:
            self.tabs.show_count(count, tab.private)


class FindBar(Gtk.Box):
    """Find in page, in the bar's place."""

    def __init__(self, browse):
        super().__init__()
        add_class(self, "kb-bar")
        self.browse = browse
        self.entry = km.SearchField("Find in page", self.search)
        self.entry.set_width_chars(4)
        self.entry.connect("activate", lambda *_: self.step(True))
        self.entry.set_margin_start(MARGIN)
        self.entry.set_valign(Gtk.Align.CENTER)         # 48 high in a bar of 56, like the address
        self.pack_start(self.entry, True, True, 0)
        self.count = label("", "km-t-second")
        self.pack_start(self.count, False, False, SMALL)
        for icon, name, forward in (("go-up-symbolic", "Previous", False), ("go-down-symbolic", "Next", True)):
            self.pack_start(km.IconButton(icon, name, lambda f=forward: self.step(f)), False, False, 0)
        self.pack_start(km.IconButton("window-close-symbolic", "Close", browse.end_find, side="end"), False, False, 0)
        self.finder = None

    def attach(self, view):
        self.finder = view.get_find_controller()
        self.handlers = [self.finder.connect("counted-matches", lambda _f, n: self.count.set_text(str(n) if n < 1000 else "999+")),
                         self.finder.connect("failed-to-find-text", lambda _f: self.count.set_text("0" if self.entry.get_text() else ""))]

    def search(self, text):
        if self.finder is None:
            return
        how = WebKit2.FindOptions.CASE_INSENSITIVE | WebKit2.FindOptions.WRAP_AROUND
        if text:
            self.finder.search(text, how, 1000)
            self.finder.count_matches(text, how, 1000)
        else:
            self.finder.search_finish()
            self.count.set_text("")

    def step(self, forward):
        if self.finder is not None and self.entry.get_text():
            (self.finder.search_next if forward else self.finder.search_previous)()

    def detach(self):
        if self.finder is not None:
            self.finder.search_finish()
            for handler in self.handlers:
                self.finder.disconnect(handler)
        self.finder = None


class NewTab(Gtk.Box):
    """What a tab shows before it goes anywhere: ours, not a web page, so that no page can look like it
    or link to it."""

    def __init__(self, browse, private):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=SMALL)
        add_class(self, "kb-start")
        self.set_valign(Gtk.Align.END)
        store = browse.app.store
        if private:
            self.pack_start(km.StateView("empty", "Private tab", "No history, no cookies and no other trace stays on this phone once all "
                                         "private tabs are closed. Sites and your provider still see your visits.",
                                         icon="private-browsing-symbolic"), False, False, 24)
            return
        often = store.often(8)
        if often:
            grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=True, column_spacing=MARGIN, row_spacing=GAP)
            across = 4 if text_scale() <= 1.3 else 3
            for n in range(across):             # as many columns also with fewer sites
                grid.attach(Gtk.Box(), n, 0, 1, 1)
            for n, (url, title) in enumerate(often):
                grid.attach(self._site(browse, url, title), n % across, 1 + n // across, 1, 1)
            grid.set_row_homogeneous(False)
            self.pack_start(km.Section("Often visited"), False, False, 0)
            self.pack_start(grid, False, False, 0)
        else:
            self.pack_start(km.StateView("empty", "Where to?", "Search or type an address in the bar below.", icon="globe-symbolic"),
                            False, False, 60)
        blocked = store.blocked(30)
        if blocked:
            line = Gtk.Box(spacing=SMALL, halign=Gtk.Align.CENTER)
            line.set_margin_top(MARGIN)
            line.pack_start(add_class(Gtk.Image.new_from_icon_name("security-high-symbolic", Gtk.IconSize.MENU), "kb-shield-up"), False, False, 0)
            line.pack_start(label("%s ads and trackers blocked in 30 days" % f"{blocked:,}", "km-t-second", lines=2), False, False, 0)
            self.pack_start(line, False, False, 0)

    @staticmethod
    def _site(browse, url, title):
        host = address.host_of(url)
        name = address.shown_host(engine.site_of(host)).removeprefix("www.")
        button = add_class(Gtk.Button(), "kb-site")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SMALL)
        holder = Gtk.Overlay(halign=Gtk.Align.CENTER)
        holder.add(_round(Gtk.Image.new_from_icon_name("globe-symbolic", Gtk.IconSize.LARGE_TOOLBAR)))
        browse.app.icon(url, 32, lambda pixbuf: _put_icon(holder, pixbuf))
        box.pack_start(holder, False, False, 0)
        words = label(name.split(".")[0].capitalize(), "km-t-hint", xalign=0.5)
        box.pack_start(words, False, False, 0)
        button.add(box)
        km.set_name(button, "%s, %s" % (title or name, name))
        button.connect("clicked", lambda *_: browse.go(url))
        return button


def _put_icon(holder, pixbuf):
    if pixbuf is None or holder.get_toplevel() is None:
        return
    for child in holder.get_children():
        holder.remove(child)
    holder.add(_round(Gtk.Image.new_from_surface(Gdk.cairo_surface_create_from_pixbuf(pixbuf, max(1, holder.get_scale_factor()), None))))
    holder.show_all()


def _round(image):
    """A site's icon on a white round, as every site draws its icon for."""
    back = add_class(Gtk.Box(), "kb-site-icon")
    back.set_size_request(TILE, TILE)
    image.set_hexpand(True)
    back.pack_start(image, True, True, 0)
    return back


_HEAD, _CLOCK = glass.Mica(72), glass.Mica(0)


class Browse(Gtk.Overlay):
    """The tab in front, full screen. A page of the kit's PageStack (it looks after its own room and Back)."""

    def __init__(self, app, window, web_app=None):
        super().__init__()
        self.app, self.window_, self.web_app = app, window, web_app
        self.tab = self.pending = None
        self.quiet_back = False
        self.window = None
        self.on_shown = self.on_left = None
        self.bars, self.full, self.finding = True, False, False
        self.insets = (km.STATUS_BAR, km.GESTURE_BAR)
        add_class(self, "km-page", "kb-browse")
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.status = add_class(Gtk.Box(), "kb-status")
        self.tint = Gtk.CssProvider()
        self.status.get_style_context().add_provider(self.tint, Gtk.STYLE_PROVIDER_PRIORITY_USER + 20)
        column.pack_start(self.status, False, False, 0)
        self.stage = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
        self.over = Gtk.Overlay()
        self.over.add(self.stage)
        column.pack_start(self.over, True, True, 0)
        self.last_look = None                   # the picture of a tab that is coming back
        self.asking = None                      # the sheet "This page does not answer"
        self.progress = add_class(Gtk.ProgressBar(), "kb-progress")
        self.progress.set_no_show_all(True)
        self.foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_class(self.foot, "kb-foot")
        self.bar = AddressBar(self)
        self.foot.pack_start(self.bar, False, False, 0)
        # What stays when the bar gives way: where one is. A page can draw a bar of its own, never this line.
        self.strip = add_class(Gtk.Button(), "kb-strip")
        self.strip_words = label("", "km-t-hint", xalign=0.5)
        self.strip.add(self.strip_words)
        self.strip.set_no_show_all(True)
        self.strip_words.show()
        self.strip.connect("clicked", lambda *_: self.set_bars(True))
        self.foot.pack_start(self.strip, False, False, 0)
        column.pack_start(self.foot, False, False, 0)
        self.add(column)
        # KiteOS's Mica where the page is not: under the clock, behind the bar, and at the head of our own screens.
        self.connect("draw", self._mica)
        glass.behind(self.foot, glass.Mica(0))
        self.progress.set_valign(Gtk.Align.END)
        self.add_overlay(self.progress)
        self.set_overlay_pass_through(self.progress, True)
        self.find, self._tinted = None, ""
        self.printing = None                    # the sheet for it
        self.chooser = None                     # while words of the page are chosen
        self.filling = self.offer = None        # keeper.py: the row that fills in, the card that asks whether to save
        self.foot.connect("size-allocate", lambda _w, a: self.progress.set_margin_bottom(a.height))

    # --- room ---------------------------------------------------------------------------
    def set_insets(self, top, bottom, _under):
        self.insets = (top, bottom)
        self.fit()

    def fit(self):
        top, bottom = self.insets
        self.status.set_size_request(-1, top)
        self.status.set_visible(not self.full)
        self.foot.set_visible(not self.full)
        home = bool(self.web_app) and self.at_home()
        busy = self.finding or self.chooser is not None or self.filling is not None
        self.bar.set_visible(self.bars and not busy and not home)
        self.strip.set_visible(not self.bars and not busy and not home)
        self.foot.set_margin_bottom(0)
        add = bottom if not self.window_.kite_phone.keyboard_up else 0
        self.bar.set_margin_bottom(add)
        self.strip.set_size_request(-1, STRIP + add)
        self.strip_words.set_margin_bottom(add)
        if self.find is not None:
            self.find.set_margin_bottom(add)
        if self.chooser is not None:
            self.chooser.bar.set_margin_bottom(add)
        if self.filling is not None:
            self.filling.set_margin_bottom(add)
        if self.offer is not None:
            self.offer.give_way(self.window_.kite_phone.keyboard_up)

    def set_bars(self, shown):
        if shown != self.bars and not (self.finding and not shown):
            self.bars = shown
            self.fit()

    def at_home(self):
        """In a web app: still on the site it was made from, and as safe as it was then. Anywhere else the window
        shows where one is, like the browser."""
        if self.tab is None or self.tab.trouble and self.tab.trouble[0] in ("certificate", "insecure", "fraud"):
            return False
        made = address.split(self.web_app["url"])
        return engine.site_of(self.tab.url) == engine.site_of(self.web_app["url"]) and (
            made.scheme == "http" or not self.tab.url.startswith("http:") and self.tab.secure is not False)

    def go_home(self):
        self.go(self.web_app["url"])

    def _mica(self, _widget, cr):
        own = self.stage.get_visible_child() is self.stage.get_child_by_name("own")
        if not self.full and (own or not self._tinted):
            glass.paint(self, cr, _HEAD if own else _CLOCK, height=self.insets[0] + (_HEAD.fade + 40 if own else 0))
        return False

    # --- tabs -----------------------------------------------------------------------------
    def show(self, tab):
        if self.app.outdated() and not self.app.busy() and not self.web_app and self.tab is not None:
            self.tab = tab                      # an update has replaced the engine: pages would not open any more
            return self.app.restart()
        old, self.tab = self.tab, tab
        self.pending = None
        if self.full and old is not tab:
            self.full = False                   # what filled the screen was the other tab
            self.app.keep_awake(False)
        self.end_find()
        self.end_choosing()
        self.end_filling()
        if old is not None and old is not tab and old.opener is not tab:
            self.end_offer()                    # (a window that somebody has signed in with leaves its question behind)
        tab.on = lambda name, *args: self.event(tab, name, *args)
        if old is not None and old is not tab:
            old.photograph()                    # (asked for while it is still on screen; it comes when it comes)
            old.hide()
        self._look_gone()
        if not self.app.filters_ready and tab.url:
            self.pending = tab
            self._own("wait", km.StateView("loading", "Getting the Shields ready", "This happens once after an update."))
            self.bar.refresh(tab, self.app.count(tab.private))
            return
        if tab.url or tab.view is not None:
            if tab.view is None and not tab.trouble:
                self._look(tab)
            view = tab.show()
            self._stage(view)
        else:
            tab.visible, tab.seen = True, time.monotonic()
            self._start_page()
        self.set_bars(True)
        self.refresh()

    def _look(self, tab):
        """A tab that was let go: how it was left stands there at once, until the page is back in its place. Without a
        picture, in dark mode: our own dark ground, until something of the page is drawn. An empty view is white."""
        from . import pages
        import kitetheme
        picture = pages.picture(tab.picture) if tab.picture else None
        self._look_gone()
        if picture is None and not kitetheme.is_dark():
            return
        area = self.last_look = Gtk.DrawingArea()
        area.picture = picture

        def draw(_area, cr):
            if picture is None:
                found, ground = area.get_style_context().lookup_color("kite_page")
                Gdk.cairo_set_source_rgba(cr, ground) if found else cr.set_source_rgb(0.11, 0.11, 0.11)
                return cr.paint()
            scale = area.get_allocated_width() / picture.get_width()
            cr.scale(scale, scale)
            Gdk.cairo_set_source_pixbuf(cr, picture, 0, 0)
            cr.paint()
        area.connect("draw", draw)
        self.over.add_overlay(area)
        self.over.set_overlay_pass_through(area, True)
        area.show()
        area.timer = GLib.timeout_add(6000, lambda: self._look_gone(area) and False)

    def _on_aside(self, tab, front):
        """An app's page works on behind other windows (a check, a connection): it leaves this window, so that it knows that
        nobody sees it, and its picture stands in for it. refresh() puts it back."""
        def out():
            if tab.view is None or tab.in_sight or not tab.working or tab.view.get_parent() is not self.stage:
                return
            self._look(tab)
            if self.last_look is not None:
                GLib.source_remove(self.last_look.timer)
                self.last_look.timer = GLib.timeout_add_seconds(86400, lambda: True)     # (until it is back)
            self.stage.remove(tab.view)
        if front and tab.view is not None and tab.view.get_parent() is self.stage:
            tab.photograph(done=out)

    def _look_gone(self, area=None):
        if self.last_look is not None and area in (None, self.last_look):
            if area is None:
                GLib.source_remove(self.last_look.timer)
            self.last_look.destroy()
            self.last_look = None

    def _on_unsent(self, _tab, _front):
        self.app.unsent_changed()

    def _on_there(self, _tab, front):
        if front:
            self._look_gone()

    def _on_drawn(self, _tab, front):
        if front and self.last_look is not None and self.last_look.picture is None:
            self._look_gone()

    def _stage(self, widget):
        if widget.get_parent() is None:
            self.stage.add(widget)
            if self.web_app and self.last_look is not None and self.tab.view is widget and not self.tab.loading:
                GLib.timeout_add(150, lambda: self._look_gone() and False)     # (it has its first picture by then)
        widget.show()
        self.stage.set_visible_child(widget)
        if self.web_app and widget is self.tab.view and self.tab.in_sight and not widget.is_focus():
            widget.grab_focus()                 # (a chat asks whether it has the focus: it is seen, and must not tell what one reads)
        # Our own screen goes for good, not only out of sight: a spinner left in one kept the window drawing
        # nothing sixty times a second.
        own = self.stage.get_child_by_name("own")
        if own is not None and own is not widget:
            own.destroy()

    def _start_page(self):
        self._own("start", NewTab(self, self.tab.private))

    def _own(self, name, widget):
        """One of our own screens in the page's place."""
        before = self.stage.get_child_by_name("own")
        holder = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        add_class(holder, "kb-own")
        holder.kind = name
        holder.add(widget)
        holder.show_all()
        if before is not None:
            before.destroy()
        self.stage.add_named(holder, "own")
        self.stage.set_visible_child(holder)

    def go(self, url, guessed=False):
        self.end_offer()
        if self.tab.view is None and not self.tab.url:
            self.tab.url = address.cleaned(url)
            self.tab.guessed = address.host_of(url) if guessed else None
            self.show(self.tab)
        else:
            self.tab.go(url, guessed)
            if self.tab.view is not None:
                self._stage(self.tab.view)
        self.app.save_soon()

    # --- what a tab reports -----------------------------------------------------------------
    def event(self, tab, name, *args):
        front = tab is self.tab
        handler = getattr(self, "_on_" + name.replace("-", "_"), None)
        if handler is not None:
            return handler(tab, front, *args)
        return None

    def _on_changed(self, tab, front):
        if front:
            self.refresh()

    def _on_progress(self, tab, front):
        if front:
            shown = tab.loading and tab.progress < 1
            self.progress.set_visible(shown)
            self.progress.set_fraction(max(0.05, tab.progress))

    def _on_committed(self, _tab, front):
        self.app.save_soon()
        self.app.unsent_changed()
        if front:
            self.end_find()
            self.end_choosing()

    def _on_blocked(self, tab, front, count):
        if not tab.private:
            self.app.count_blocked(count)
        if front:
            self.bar.refresh(tab, self.app.count(tab.private))

    def _on_bars(self, _tab, front, shown):
        if front and not self.full:
            if not shown:                       # the row gives way as the bar would: a page that scrolls by a script
                self.end_filling()              # could else tell the one from the other by its own height
            self.set_bars(shown)

    def _on_typing(self, _tab, front):
        if front:
            self.set_bars(True)

    def _on_popup(self, tab, front, uri):
        if front and uri.startswith(("http:", "https:")):
            self.window_.snack("A pop-up was blocked", action="Open", on_action=lambda: self.app.new_tab(uri, tab.private, opener=tab))

    def _on_new_tab(self, tab, _front, uri):
        return self.app.new_tab(uri, tab.private, opener=tab, related=True)

    def _on_link_tab(self, tab, _front, uri):
        GLib.idle_add(lambda: self.app.new_tab(uri, tab.private, opener=tab) and False)

    def _on_close(self, tab, _front):
        if tab.opener is not None:              # only what a page opened may close itself
            self._back_to_opener(tab)

    def _back_to_opener(self, tab):
        origin = self.app.web_app_of(tab.opener) if self.window_.is_active() else None      # (a page may close itself at any time)
        self.app.close_tab(tab)
        if origin is not None:                  # a web app led here (a link, a window to sign in): there it goes on
            origin.present()

    def _on_fullscreen(self, tab, front, on):
        if not front:
            return
        self.full = on
        self.fit()
        self.app.keep_awake(on)
        if on:
            site = address.shown_host(address.host_of(tab.there))
            self.window_.snack("%s fills the screen. Back leaves it." % site)

    def _on_hangs(self, tab, front):
        if front and self.asking is None:
            self.asking = sheets.hangs(self.window_, tab, lambda: setattr(self, "asking", None))

    def _on_answers(self, _tab, _front):
        if self.asking is not None:             # it has come round by itself: nothing to decide any more
            self.asking.close()

    def _on_other_app(self, tab, front, scheme, uri):
        if front:
            sheets.other_app(self.window_, tab, scheme, uri)

    def _on_permission(self, tab, front, what, answer, asker=None):
        sheets.permission(self.window_, tab, what, answer, asker) if front else answer(False)

    def _on_dialog(self, tab, _front, dialog):
        sheets.dialog(self.window_, tab, dialog)
        return True

    def _on_print(self, tab, front):
        """A page's own Print button. Its process waits until it has been told that it was heard, and one that is asked for its
        pages meanwhile falls over: so in the next moment."""
        tab.dialogs += 1
        if front and (tab.dialogs <= 3 or not self._on_enough_dialogs(tab, front)):
            GLib.timeout_add(100, lambda: self.tab is tab and self.print() and False)

    def print(self):
        from . import printing
        if self.printing is None and self.tab.view is not None and not self.tab.trouble:
            self.printing = printing.Printing(self, self.tab)

    def _on_enough_dialogs(self, _tab, front):
        if front:
            self.window_.snack("This page keeps asking. Its questions are not shown any more.")
        return True

    def _on_password(self, tab, front, request):
        if front:
            sheets.password(self, tab, request)
        else:
            request.cancel()
        return True

    def _on_files(self, tab, front, request):
        if front:
            sheets.files(self, request, tab.wants_camera())
        else:
            request.cancel()
        return True

    def _on_options(self, _tab, front, menu):
        return front and sheets.options(self.window_, menu)

    def _on_colour(self, _tab, front, request):
        return front and sheets.colour(self.window_, request)

    def _on_held(self, tab, front, facts):
        if not front:
            return
        if facts["word"] and facts["marked"]:
            self.end_find()
            self.end_choosing()
            self.chooser = choose.Chooser(self, tab)
            self.fit()
            self.refresh()
        else:                                   # a link or picture; or a word in a frame, where the handles cannot go
            sheets.held(self, tab, facts)

    def _on_chosen(self, _tab, front, ends):
        if front and self.chooser is not None:
            self.chooser.handles.place(ends)

    def end_choosing(self):
        if self.chooser is not None:
            chooser, self.chooser = self.chooser, None
            chooser.end()
            self.fit()
            self.refresh()

    # --- saved passwords (keeper.py) ----------------------------------------------------------
    def _on_signin_field(self, tab, front, ask):
        """Whatever is done here has to look the same to the page whether there is something for it or not."""
        if not front or self.finding or self.chooser is not None or self.full:
            return ask.answer()
        self.set_bars(True)
        if self.web_app and self.at_home():     # no bar whose place a row could take: so there is always one
            self.show_filling(ask, "Passwords", "For %s" % keeper.shown_place(ask.place), self.app.show_passwords)
        return self.app.keeper.field(self, tab, ask)

    def show_filling(self, ask, title, second, act):
        self.end_filling(keep=True)
        self.filling = keeper.Filling(self, ask, title, second, act)
        self.foot.pack_start(self.filling, False, False, 0)
        self.filling.show_all()
        self.fit()

    def end_filling(self, keep=False):
        """KEEP: a sheet goes on with the question."""
        if self.filling is not None:
            row, self.filling = self.filling, None
            if not keep:
                row.ask.answer()
            row.destroy()
            self.fit()

    def _on_signin_left(self, _tab, front):
        if front:
            self.end_filling()

    def _on_signed_in(self, tab, _front, attempt):
        if not tab.private:
            self.app.keeper.signed_in(self, attempt)

    def _on_signin_made(self, tab, _front, attempt):
        if not tab.private:
            self.app.keeper.made(self, attempt)

    def show_offer(self, offer):
        self.end_offer()
        self.offer = offer
        self.over.add_overlay(offer)
        offer.give_way(self.window_.kite_phone.keyboard_up)

    def end_offer(self):
        if self.offer is not None:
            offer, self.offer = self.offer, None
            offer.destroy()

    def _on_field_held(self, tab, front):
        if front:
            sheets.field_held(self, tab)

    def _on_notification(self, tab, _front, notification):
        self.app.notify(tab, notification)

    # --- drawing the state --------------------------------------------------------------------
    def refresh(self):
        tab = self.tab
        if tab is None or self.pending is not None:
            return
        self.bar.refresh(tab, self.app.count(tab.private))
        before, site, _after = tab.shown() if tab.url else ("", "", "")
        self.strip_words.set_text(("Not secure · " if tab.secure is False else "") + site)
        km.set_name(self.strip, "%s. Show the bar" % (site or "New tab"))
        self._on_progress(tab, True)
        own = self.stage.get_child_by_name("own")
        if tab.trouble:
            self._look_gone()
            if self.chooser is not None:        # (its page is gone: a crash, or one that did not come)
                self.end_choosing()
            if own is None or getattr(own, "trouble", None) is not tab.trouble:
                self._own("trouble", self._trouble(tab))
                self.stage.get_child_by_name("own").trouble = tab.trouble
            else:
                self.stage.set_visible_child(own)
            self.set_bars(True)
        elif tab.view is not None:
            self._stage(tab.view)
        elif tab.url and tab.in_sight:          # (let go while another app was in front)
            self._look(tab)
            self._stage(tab.show())
        if tab.held and tab.in_sight:
            GLib.idle_add(lambda: tab.in_sight and tab.ask_held() and False)
        self._colour(tab)
        # (the title is what Task view and everybody who may list the windows can read)
        self.window_.set_title("Private tab" if tab.private else tab.title or site or "Browser")
        ctx = self.get_style_context()
        (ctx.add_class if tab.private else ctx.remove_class)("kb-private")
        quiet = self.can_step_back()
        if quiet != self.quiet_back:
            self.quiet_back = quiet
            self.window_.back_changed()
        if self.web_app:
            self.fit()

    def _colour(self, tab):
        """The status bar's ground is the page's own colour where it names one (the clock over it is the shell's)."""
        colour = ""
        if tab.view is not None and not tab.trouble and not tab.private:
            found = tab.view.get_theme_color()
            found, rgba = found if isinstance(found, tuple) else (False, None)
            if found and rgba is not None and rgba.alpha > 0.9 and self._clock_reads_on(rgba):
                colour = "* { background-color: %s; }" % rgba.to_string()
        if colour != self._tinted:
            self._tinted = colour
            self.tint.load_from_data(colour.encode())

    @staticmethod
    def _clock_reads_on(rgba):
        """The shell draws clock and signs dark in light mode and light in dark mode, whatever the page wants."""
        import kitetheme
        words = (255, 255, 255) if kitetheme.is_dark() else (27, 27, 27)
        return kitetheme.contrast(words, tuple(round(255 * v) for v in (rgba.red, rgba.green, rgba.blue))) >= 4.5

    def _trouble(self, tab):
        kind, facts = tab.trouble
        host = address.shown_host(address.host_of(facts["uri"]))
        if kind == "offline":
            return km.StateView("offline", button=("Try again", tab.reload))
        if kind == "stopped":
            return km.StateView("failed", "This page stopped", "Something in it went wrong. Your other tabs are not affected.",
                                button=("Load it again", tab.reload))
        if kind == "failed":
            title, text = {
                engine.NO_NAME: ("There is no site %s" % host, "Check the address for a slip."),
                engine.NO_NAMES: ("This network does not answer", "The phone is connected, but no site can be found from here. Wait a moment, or try another network."),
                engine.SLOW: ("%s takes too long to answer" % host, "The site may be busy, or the network slow here."),
            }.get(facts.get("reason"), ("%s cannot be reached" % host, "The site may be down for a while."))
            return km.StateView("failed", title, text, icon="globe-symbolic", button=("Try again", tab.reload))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SMALL)
        box.set_margin_bottom(MARGIN)
        if kind == "fraud":
            state = km.StateView("failed", "%s is known for fraud" % host, "It is in a list of pages that pretend to be a bank, a shop or a service, to get at passwords "
                                 "and money.",
                                 icon="security-low-symbolic", button=("Go back", self.leave_trouble))
            more, action = "Open it all the same", lambda: sheets.sure_fraud(self.window_, tab, host)
        elif kind == "insecure":
            state = km.StateView("failed", "%s has no secure connection" % host,
                                 "Others on this network could read or change what you see and type there.",
                                 icon="channel-insecure-symbolic", button=("Go back", self.leave_trouble))
            more, action = "Open it all the same", tab.accept_insecure
        else:
            state = km.StateView("failed", "This may not be %s" % host, certificate_words(facts["errors"]) +
                                 (" This site has asked for a good one always, so it is not opened." if facts.get("strict") else
                                  " Somebody could be reading along. Do not enter anything there."),
                                 icon="security-low-symbolic", button=("Go back", self.leave_trouble))
            more, action = "Open it all the same", lambda: sheets.sure_certificate(self.window_, tab, host)
        state.set_margin_bottom(MARGIN)
        box.pack_start(state, True, True, 0)
        if not facts.get("strict"):
            box.pack_start(km.TextButton(more, action), False, False, 0)
        return box

    def leave_trouble(self):
        if not self.tab.back():
            if self.tab.opener is not None or self.app.count(self.tab.private) > 1:
                self.app.close_tab(self.tab)
            else:
                self.tab.trouble, self.tab.url = None, ""
                self._start_page()
                self.refresh()

    # --- Back -----------------------------------------------------------------------------------
    def can_step_back(self):
        tab = self.tab
        return bool(self.full or self.finding or self.chooser is not None or tab.trouble or tab.opener is not None or (tab.view is not None and tab.view.can_go_back()))

    def on_back(self):
        if self.full:
            self.tab.view.evaluate_javascript("document.exitFullscreen&&document.exitFullscreen()", -1, engine.WORLD, None, None, None)
            return True
        if self.finding:
            self.end_find()
            return True
        if self.chooser is not None:
            self.end_choosing()
            return True
        if self.tab.back():
            return True
        if self.tab.trouble:
            self.leave_trouble()
            return True
        if self.tab.opener is not None:
            self._back_to_opener(self.tab)
            return True
        return False

    # --- the bar's buttons ------------------------------------------------------------------------
    def reload_or_stop(self):
        (self.tab.stop if self.tab.loading else self.tab.reload)()

    def type_address(self, text=None):
        from . import pages
        self.window_.push(pages.Address(self, self.tab.url if text is None else text))

    def show_tabs(self):
        from . import pages
        self.tab.photograph(done=lambda: self.window_.push(pages.Tabs(self)))

    def shields_sheet(self):
        sheets.shields(self)

    def menu(self):
        sheets.menu(self)

    def start_find(self):
        if self.tab.view is None:
            return
        self.end_choosing()
        self.finding = True
        self.find = FindBar(self)
        self.foot.pack_start(self.find, False, False, 0)
        self.find.show_all()
        self.find.attach(self.tab.view)
        self.fit()
        self.find.entry.grab_focus()
        oskclient.ask("Show")                   # however long the menu took to go: this bar is for typing
        self.refresh()

    def end_find(self):
        if self.finding:
            self.finding = False
            self.find.detach()
            self.find.destroy()
            self.find = None
            self.fit()
            self.refresh()

    def read(self):
        """Reader view, or a word when the page is no article."""
        tab = self.tab

        def found(view, result):
            try:
                data = reader.parse(view.evaluate_javascript_finish(result).to_string())
            except GLib.Error:
                data = None
            markup = reader.page(data, round(18 * self.app.store.get("text size", 100) / 100)) if data else None
            if markup is None or tab is not self.tab:
                self.window_.snack("There is no article on this page")
                return
            from . import pages
            self.window_.push(pages.Reader(self, tab, markup, self.app.filters.for_page(tab.shields, tab.private)))
        tab.view.evaluate_javascript(reader.script(), -1, engine.WORLD, None, None, found)


def certificate_words(errors):
    flags = Gio.TlsCertificateFlags
    if errors & flags.EXPIRED:
        return "Its certificate has run out (or this phone's clock is wrong)."
    if errors & flags.BAD_IDENTITY:
        return "Its certificate belongs to another site."
    if errors & flags.REVOKED:
        return "Its certificate has been taken back."
    if errors & flags.NOT_ACTIVATED:
        return "Its certificate is not valid yet (or this phone's clock is wrong)."
    return "Its certificate comes from somebody this phone does not know."
