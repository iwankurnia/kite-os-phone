"""The Phone app's Photos and Manage pages (owner, 2026-12-08: an app
manager and a gallery, with drag and drop to Files). GTK 3; the Phone app
requires the versions before it imports this. The work on the phone is
kitephone.library's, run off the main loop.

Photos: the phone's photos and videos, newest first, 120 at a time (more as
the grid is scrolled to its end); thumbnails read in bundles and kept in the
cache. Double-click opens one here; dragging one or a selection into Files
(or anywhere that takes files) copies them there; Save puts the selection in
Pictures > Phone. Files dropped on the page go to the phone's Download folder.

Files: the phone's storage, folder by folder (hidden files behind a switch).
A click opens a folder or a file; dragging one into Files here copies it;
files and folders dropped on the page go into the folder shown. Its menu
saves to Downloads, renames and deletes (on the phone: there is no bin).

Manage: every app on the phone with its version and size (All, System or
User, the apps a person installed, first), sorted by name or size. Open, Stop, Save APK and
Uninstall (apps a person installed); dragging an app into Files saves its
APK there. An APK (or a folder of one app's APKs) dropped on the page, or
chosen with Install, is installed on the phone.

Battery: nothing is read until a page is shown, and nothing runs while it
is not; a drag copies only what it carries.
"""
import os
import time

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk

import kitepic
import kitetime
import kiteui
import kitetouch  # noqa: E402  (beside kiteui)

from . import adb as adbmod
from . import companion, library

URI_TARGETS = [Gtk.TargetEntry.new("text/uri-list", 0, 0)]
DEBUG = bool(os.environ.get("KITE_PHONE_DEBUG"))


def debug(*words):
    if DEBUG:
        import sys
        print("kite-phone:", *words, file=sys.stderr, flush=True)
DRAG_WAIT = 30 * 60             # a drop waits at most this long for the copy from the phone


def pictures_dir():
    return GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or \
        os.path.join(os.path.expanduser("~"), "Pictures")


def dropped_paths(data):
    out = []
    for uri in data.get_uris() or []:
        try:
            path, _host = GLib.filename_from_uri(uri)
        except GLib.Error:
            continue
        if path and os.path.exists(path):
            out.append(path)
    return out


class Lean(Gtk.Box):
    """A row of widgets in which FIRST gets its natural width before the
    others grow past their minimum, and FILL takes what is left: a head's
    buttons keep their words while the title's count or a search field
    gives way (a plain row shares the room out, and the buttons went to
    their narrow version first)."""
    __gtype_name__ = "KitePhoneLean"

    def __init__(self, spacing=8):
        super().__init__(spacing=spacing)
        self.first = self.fill = None

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        kids = [c for c in self.get_children() if c.get_visible()]
        if not kids:
            return
        sizes = [c.get_preferred_width() for c in kids]
        widths = [low for low, _nat in sizes]
        spare = allocation.width - sum(widths) - self.get_spacing() * (len(kids) - 1)
        order = sorted(range(len(kids)), key=lambda i: kids[i] is not self.first)
        for i in order:                         # FIRST, then the others in turn
            more = max(0, min(spare, sizes[i][1] - widths[i]))
            widths[i] += more
            spare -= more
        if spare > 0 and self.fill in kids:
            widths[kids.index(self.fill)] += spare
        x = allocation.x
        for child, width in zip(kids, widths):
            rect = Gdk.Rectangle()
            rect.x, rect.y, rect.width, rect.height = x, allocation.y, width, allocation.height
            child.size_allocate(rect)
            x += width + self.get_spacing()


def head_row(title, on_rescan=None):
    """A page's head: its title and a count at the left (head.lead), its
    buttons at the right (head.tools; the last of them, with ON_RESCAN,
    reads the phone again). The count gives way with "..." in a narrow
    window."""
    row = Lean()
    row.set_margin_start(24)
    row.set_margin_end(24)
    row.set_margin_top(20)
    row.set_margin_bottom(12)
    lead = Gtk.Box(spacing=8)
    name = kiteui.label(title, "kite-title")
    lead.pack_start(name, False, False, 0)
    count = kiteui.label("", "kite-muted", ellipsize=True)
    count.set_valign(Gtk.Align.END)
    count.set_margin_bottom(3)
    lead.pack_start(count, False, False, 0)
    tools = Lean()
    row.pack_start(lead, True, True, 0)
    row.pack_start(tools, False, False, 0)
    row.lead, row.tools = lead, tools
    row.first, row.fill = tools, lead
    row.again = None
    if on_rescan is not None:
        again = kiteui.round_button("view-refresh-symbolic", "Read the phone again", compact=True)
        again.connect("clicked", lambda *_: on_rescan())
        tools.pack_start(again, False, False, 0)
        row.again = again
    return row, count


def head_tools(head, full, compact):
    """FULL (buttons with words) in HEAD's tools while there is room for them,
    COMPACT (icons, a menu) in a narrow window: both at the right end."""
    for box in (full, compact):
        box.set_halign(Gtk.Align.END)
    squeezer = kiteui.Squeezer(full, compact)
    head.tools.pack_start(squeezer, False, False, 0)
    head.tools.reorder_child(squeezer, 0)       # before "read again"
    head.tools.first = squeezer
    return squeezer


def head_under(head):
    """HEAD's tools go under its title when there is no room beside it (the
    tools are wider than half a narrow window)."""
    head.remove(head.lead)
    head.remove(head.tools)
    reflow = kiteui.Reflow(head.lead, head.tools)
    head.pack_start(reflow, True, True, 0)
    head.first = head.fill = reflow


def small_search(placeholder):
    """A search field as wide as before, that can shrink to about twelve
    characters in a narrow window."""
    entry = kiteui.search_entry(placeholder)
    entry.set_width_chars(12)
    entry.set_max_width_chars(19)
    return entry


def menu_button(icon, tooltip, items, button=None):
    """An icon button (or BUTTON) whose menu opens under it. ITEMS() gives its
    entries: (label, callback), (label, callback, ticked) for a tick, (label,
    callback, ticked, True) for one of a choice, None for a line."""
    button = button or kiteui.round_button(icon, tooltip, compact=True)

    def pop(_b):
        menu = Gtk.Menu()
        menu.get_style_context().add_class("kite-menu")
        for item in items():
            if item is None:
                menu.append(Gtk.SeparatorMenuItem())
                continue
            if len(item) > 2:
                entry = Gtk.CheckMenuItem(label=item[0])
                entry.set_draw_as_radio(len(item) > 3 and bool(item[3]))
                entry.set_active(bool(item[2]))
            else:
                entry = Gtk.MenuItem(label=item[0])
            entry.connect("activate", lambda *_a, cb=item[1]: cb())
            menu.append(entry)
        menu.attach_to_widget(button, None)
        menu.connect("deactivate", lambda m: GLib.idle_add(m.destroy))
        # the open menu holds the pointer, so the button never hears it (or a
        # finger) leave and kept its hover look after (owner, 2026-12-15, as
        # the tray's on_menu_hidden): drop it when the menu goes
        menu.connect("hide", lambda _m: button.unset_state_flags(
            Gtk.StateFlags.PRELIGHT | Gtk.StateFlags.ACTIVE))
        menu.show_all()
        menu.popup_at_widget(button, Gdk.Gravity.SOUTH_EAST, Gdk.Gravity.NORTH_EAST, None)
    button.connect("clicked", pop)
    return button


def scanning(button, on):
    """The rescan button turns while the phone is read (owner, 2026-12-08:
    to see that it is scanning); only then: no animation runs otherwise."""
    if button is not None:
        ctx = button.get_style_context()
        (ctx.add_class if on else ctx.remove_class)("kite-phone-scanning")


class DragOut:
    """Files on the phone dragged out: copied here when the drag starts, and
    handed over as files when they are dropped (the window keeps drawing
    while the drop waits for the copy)."""

    def __init__(self, jobs, step=None):
        self.paths, self.pending, self.failed = [], len(jobs), 0
        self.step = step or (lambda: None)      # Page.copy_progress's, as each copy ends
        for job in jobs:
            kiteui.run_async(job, done=self.done, failed=self.fail)

    def done(self, path):
        debug("drag copy done", path)
        self.pending -= 1
        self.step()
        if path:
            self.paths.append(path)
        else:
            self.failed += 1

    def fail(self, _e):
        debug("drag copy failed", _e)
        self.pending -= 1
        self.step()
        self.failed += 1
        return False

    def wait(self):
        ctx = GLib.MainContext.default()
        until = time.monotonic() + DRAG_WAIT
        while self.pending > 0 and time.monotonic() < until:
            ctx.iteration(True)
        return list(self.paths)


class Page(Gtk.Box):
    """What both pages share: the phone they show, a note at their top."""

    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.win = win
        self.lib = None
        self.key = None
        self.shown = False
        # copies of several files (owner, 2026-12-15: "when copy many files,
        # please show progress bar"): a bar at the page's foot, counting
        # files as each ends; copies at once add up in one bar
        self.copy_total = self.copy_done = 0
        self.copy_verb = ""
        self.copy_bar = Gtk.ProgressBar(show_text=True)
        self.copy_bar.set_margin_start(24)
        self.copy_bar.set_margin_end(24)
        self.copy_bar.set_margin_top(8)
        self.copy_bar.set_margin_bottom(14)
        self.copy_bar.set_no_show_all(True)
        self.pack_end(self.copy_bar, False, False, 0)

    def set_phone(self, phone):
        """The phone (GetState's) or None. The same phone reached under
        another adb name (its address, its Wi-Fi announcement: the agent
        moves between them) carries on as it is; another phone, or the
        phone gone, starts again (found 2026-12-08: each move cleared the
        page, and a drag out of it lost its source)."""
        serial = phone.get("serial") if phone and phone.get("state") == "device" else None
        key = phone["id"] if serial else None
        if key is not None and key == self.key:
            self.lib.serial = serial
            return
        if key == self.key:
            return
        self.key = key
        self.lib = library.Library(adbmod.Adb(), serial, phone["id"]) if key else None
        self.reset()
        if self.shown:
            self.load()

    def reset(self):
        pass

    def load(self):
        pass

    def rescan(self):
        """Read the phone again and change only what changed."""
        self.load()

    def busy(self, on):
        self.loading = on
        scanning(getattr(self, "again", None), on)

    def show_now(self, on):
        self.shown = on
        if on:
            self.load()

    def note(self, text, kind=None):
        self.win.show_banner(text, kind)

    def copy_progress(self, verb, n):
        """For a copy of N files (two or more) the bar shows; the step()
        returned is called on the main loop as each file ends (one copy:
        no bar, the banner says it)."""
        if n < 2:
            return lambda: None
        self.copy_total += n
        self.copy_verb = verb
        self.show_copy()

        def step():
            self.copy_done += 1
            if self.copy_done >= self.copy_total:
                self.copy_total = self.copy_done = 0
            self.show_copy()
        return step

    def show_copy(self):
        if not self.copy_total:
            self.copy_bar.hide()
            return
        self.copy_bar.set_fraction(self.copy_done / self.copy_total)
        self.copy_bar.set_text("%s: %d of %d" % (self.copy_verb, self.copy_done, self.copy_total))
        self.copy_bar.show()


def each_with(step, jobs):
    """Run JOBS (off the main loop) one after another, STEP() on the main loop
    after each: how many gave something."""
    n = 0
    for job in jobs:
        if job():
            n += 1
        GLib.idle_add(lambda: (step(), False)[1])
    return n


def fill_list(owner, card, make, things, scroller):
    """MAKE(thing) adds a row, for each of THINGS, without holding the window
    up: 40 at a time while the main loop has nothing else to do, 200 at once
    at most, the next ones when SCROLLER is scrolled to its end (a camera's
    folder has thousands, and GTK measures every row again for each new one).
    A newer list of OWNER's ends the one before. CARD is emptied first; as many
    rows as were scrolled past come at once, so that the scroll stays."""
    bottom = scroller.get_vadjustment().get_value() + scroller.get_vadjustment().get_page_size()
    passed = sum(1 for row in card.get_children() if row.get_allocation().y < bottom)
    card.clear()

    def rows():
        for i, thing in enumerate(things, 1):
            make(thing)
            if i % 40 == 0 and i >= passed:
                yield i % 200 == 0              # True: wait for the scroll
    steps = owner.steps = rows()

    def step():
        return owner.steps is steps and next(steps, True) is False

    def go_on(*_a):
        if step():
            GLib.idle_add(step)
    if getattr(owner, "edge", 0):
        scroller.disconnect(owner.edge)
    owner.edge = scroller.connect("edge-reached",
                                  lambda _s, side: side == Gtk.PositionType.BOTTOM and go_on())
    go_on()


def under_more(button, menu):
    """BUTTON ("More") opens MENU(widget, event) on a press, and from the keyboard."""
    button.connect("button-press-event", lambda w, ev: menu(w, ev) or True)
    button.connect("clicked", lambda w: menu(w, None))

# ---------------------------------------------------------------- Photos
def no_touch_hover(widget):
    """No hover look from a finger (owner, 2026-12-10: "scrolling still
    hovering the item"; 2026-12-07: no hover from touch): a list lights the
    row under the pointer on an enter or a motion, and a finger brings both.
    Connect after a drag source: its handlers still see the finger."""
    def touch(_w, event):
        return kitetouch.touch_crossing(event) if event.type in (
            Gdk.EventType.ENTER_NOTIFY, Gdk.EventType.LEAVE_NOTIFY) else kitetouch.is_touch(event)
    widget.connect("enter-notify-event", touch)
    widget.connect("motion-notify-event", touch)


class TileFlash(kitetouch.GrabFlash):
    """The grabbed flash (kitetouch, as in KiteOS Files) over a held tile of
    a GtkFlowBox, painted over it after the list has drawn it."""

    def __init__(self, flow):
        self.flow = flow
        super().__init__(lambda _child: flow.queue_draw())
        flow.connect_after("draw", self._draw)

    def _draw(self, flow, cr):
        level = self.level()
        if level > 0 and self.item is not None:
            a = self.item.get_allocation()
            kitetouch.paint_grab(cr, a.x, a.y, a.width, a.height, kitetouch.accent_of(flow), level)
        return False


class PhotosPage(Page):
    PAGE = 120
    TILE = 132

    def __init__(self, win):
        super().__init__(win)
        self.items = []
        self.total = 0
        self.loading = False
        self.tiles = {}             # thumb name -> its Gtk.Image
        self.drag = None
        head, self.count = head_row("Photos", self.rescan)
        self.again = head.again
        self.save_button = kiteui.pill_button("Save to Pictures", icon="document-save-symbolic", compact=True)
        send = kiteui.pill_button("Send to phone…", icon="document-send-symbolic", compact=True, flat=True)
        # narrow: the same two as icons
        save_icon = kiteui.round_button("document-save-symbolic", "Save to Pictures", compact=True)
        send_icon = kiteui.round_button("document-send-symbolic", "Send to phone…", compact=True)
        self.save_buttons = (self.save_button, save_icon)
        for b in self.save_buttons:
            b.set_sensitive(False)
            b.connect("clicked", lambda *_: self.save_selected())
        for b in (send, send_icon):
            b.connect("clicked", lambda *_: self.choose_and_send())
        full, compact = Gtk.Box(spacing=8), Gtk.Box(spacing=8)
        full.pack_start(send, False, False, 0)
        full.pack_start(self.save_button, False, False, 0)
        compact.pack_start(send_icon, False, False, 0)
        compact.pack_start(save_icon, False, False, 0)
        head_tools(head, full, compact)
        self.pack_start(head, False, False, 0)

        self.flow = Gtk.FlowBox(homogeneous=True, selection_mode=Gtk.SelectionMode.MULTIPLE,
                                activate_on_single_click=False, max_children_per_line=40,
                                min_children_per_line=2, row_spacing=4, column_spacing=4,
                                valign=Gtk.Align.START)
        self.flow.connect("child-activated", kitetouch.unless_touch(lambda _f, child: self.open_item(child.item)))
        self.flow.connect("selected-children-changed", lambda *_: self.can_save(
            bool(self.flow.get_selected_children())))
        # A finger, as in KiteOS Files (owner, 2026-12-10): a tap selects a
        # photo, a tap on a selected photo opens it; a selected photo held
        # flashes (grabbed), lifted then it is the compositor's right click
        # (the menu below), moved past the drag distance it is dragged. A
        # slide only scrolls. Before the drag source and the right-click:
        # its handlers go first.
        self.flash = TileFlash(self.flow)
        kitetouch.hold_gate(self.flow, lambda x, y: self.flow.get_child_at_pos(int(x), int(y)),
                            on_hold=self.on_hold, on_unhold=self.on_unhold,
                            is_selected=lambda child: child.is_selected(),
                            select=lambda child: kitetouch.select_only(self.flow, child),
                            activate=lambda child: self.open_item(child.item))
        # a right-click: Open, Save to Pictures, Delete (owner, 2026-12-08)
        self.flow.connect("button-press-event", self.on_press)
        self.flow.connect("popup-menu", self.on_menu_key)
        self.empty = kiteui.label("", "kite-muted", wrap=True, xalign=0.5)
        self.empty.set_no_show_all(True)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=24)
        body.set_margin_top(0)
        body.pack_start(self.empty, False, False, 0)
        body.pack_start(self.flow, False, False, 0)
        self.more = kiteui.label("", "kite-muted", xalign=0.5)
        body.pack_start(self.more, False, False, 0)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        kiteui.let_go(scroller).add(body)
        scroller.connect("edge-reached", lambda _s, pos: pos == Gtk.PositionType.BOTTOM and self.load())
        self.pack_start(scroller, True, True, 0)

        # into Files: the selection; from Files: to the phone
        kitetouch.safe_drag(self.flow)
        self.flow.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, URI_TARGETS, Gdk.DragAction.COPY)
        self.flow.connect("drag-begin", self.on_drag_begin)
        self.flow.connect("drag-data-get", self.on_drag_get)
        self.flow.connect("drag-end", lambda *_: setattr(self, "drag", None))
        self.drag_dest_set(Gtk.DestDefaults.ALL, URI_TARGETS, Gdk.DragAction.COPY)
        self.connect("drag-data-received", self.on_drop)

    def can_save(self, on):
        for b in self.save_buttons:
            b.set_sensitive(on)

    def reset(self):
        self.items, self.total, self.tiles = [], 0, {}
        self.busy(False)
        for c in self.flow.get_children():
            self.flow.remove(c)
        self.count.set_text("")
        self.more.set_text("")
        self.show_empty("The phone is not connected. Its photos show here when it is." if not self.lib else "")

    def show_empty(self, text):
        self.empty.set_text(text)
        self.empty.set_visible(bool(text))

    def rescan(self):
        """The newest photos again: new ones go in at the top, gone ones go;
        the rest stays where it is (no clearing, the scroll kept)."""
        lib = self.lib
        if lib is None or self.loading:
            return
        if not self.items:
            self.load()
            return
        self.busy(True)
        count = max(self.PAGE, len(self.items))
        kiteui.run_async(lambda: lib.media(0, count), done=lambda res: self.got_rescan(lib, res),
                         failed=lambda e: self.got_rescan(lib, None))

    def got_rescan(self, lib, res):
        if lib is not self.lib:
            return False
        self.busy(False)
        if res is None:
            return False
        children = {c.item["id"]: c for c in self.flow.get_children()}
        fresh = res["items"]
        keep = {it["id"] for it in fresh}
        for item_id, child in children.items():
            if item_id not in keep:
                self.tiles.pop(companion.thumb_name(child.item), None)
                self.flow.remove(child)
        new = []
        for pos, it in enumerate(fresh):
            if it["id"] not in children:
                child = self.tile(it)
                self.flow.insert(child, pos)
                child.show_all()
                new.append(it)
        self.items = fresh + [it for it in self.items[len(fresh):] if it["id"] not in keep]
        self.total = res["total"]
        self.count.set_text("%d" % self.total)
        self.show_empty("" if self.items else "No photos or videos on the phone.")
        if new:
            self.read_thumbs(lib, new)
        return False

    def load(self):
        """The next PAGE photos (the first when there are none yet)."""
        lib = self.lib
        if lib is None or self.loading or (self.items and len(self.items) >= self.total):
            return
        self.busy(True)
        if not self.items:
            self.show_empty("Reading the phone's photos…")
        offset = len(self.items)
        kiteui.run_async(lambda: lib.media(offset, self.PAGE), done=lambda res: self.got_media(lib, res),
                         failed=lambda e: self.got_media(lib, None))

    def got_media(self, lib, res):
        if lib is not self.lib:
            return False
        self.busy(False)
        if res is None:
            self.show_empty("The phone's photos could not be read. They need the KiteOS Phone companion "
                            "1.0.27 or later on the phone (it is updated when the phone connects).")
            return False
        self.total = res["total"]
        new = res["items"]
        self.items += new
        if not self.items:
            self.show_empty("No photos or videos on the phone.")
            return False
        self.show_empty("")
        self.count.set_text("%d" % self.total)
        for it in new:
            self.flow.add(self.tile(it))
        self.flow.show_all()
        left = self.total - len(self.items)
        self.more.set_text("Scroll for more" if left > 0 else "")
        self.read_thumbs(lib, new)
        return False

    def tile(self, it):
        over = Gtk.Overlay()
        image = Gtk.Image()
        image.set_size_request(self.TILE, self.TILE)
        image.get_style_context().add_class("kite-phone-thumb")
        over.add(image)
        if it["kind"] == "video":
            badge = Gtk.Box(spacing=4, halign=Gtk.Align.END, valign=Gtk.Align.END)
            badge.get_style_context().add_class("kite-phone-badge")
            badge.pack_start(kiteui.icon_image("media-playback-start-symbolic", 12), False, False, 0)
            secs = it["duration"] // 1000
            badge.pack_start(kiteui.label("%d:%02d" % (secs // 60, secs % 60)), False, False, 0)
            over.add_overlay(badge)
        child = Gtk.FlowBoxChild()
        child.add(over)
        child.item = it
        when = kitetime.at("%-d %B %Y, ", it["taken"] / 1000) if it["taken"] else ""
        child.set_tooltip_text("\n".join(x for x in (it["name"], when, kiteui.format_size(it["size"])) if x))
        self.tiles[companion.thumb_name(it)] = image
        return child

    def read_thumbs(self, lib, items):
        """The pictures of ITEMS: copied here, decoded and cut square off the
        main loop (a page of 120 held the window up for a third of a second)."""
        scale = kitepic.scale_of(self.flow)

        def work():
            out = {}
            for name, path in lib.thumbs(items).items():
                try:
                    pb = GdkPixbuf.Pixbuf.new_from_file(path)
                except GLib.Error:
                    continue
                side = min(pb.get_width(), pb.get_height(), self.TILE * scale)
                out[name] = kiteui.square_pixbuf(pb, max(side, self.TILE))
            return out

        def done(pictures):
            for name, pixbuf in pictures.items() if lib is self.lib else ():
                image = self.tiles.get(name)
                if image is not None:
                    image.kite_pixbuf = pixbuf
                    image.set_from_surface(kitepic.surface(pixbuf, self.TILE))
        kiteui.run_async(work, done=done)

    def on_hold(self, child):
        self.flash.start(child)
        # held: the slide that follows drags instead of scrolling
        scroller = self.flow.get_ancestor(Gtk.ScrolledWindow)
        if scroller is not None:
            scroller.set_kinetic_scrolling(False)

    def on_unhold(self, _child):
        self.flash.stop()
        scroller = self.flow.get_ancestor(Gtk.ScrolledWindow)
        if scroller is not None:
            scroller.set_kinetic_scrolling(True)

    def selected_items(self):
        return [c.item for c in self.flow.get_selected_children()]

    def on_press(self, flow, event):
        if event.type != Gdk.EventType.BUTTON_PRESS or event.button != 3:
            return False
        child = flow.get_child_at_pos(int(event.x), int(event.y))
        if child is None:
            return False
        self.menu(child, event)
        return True

    def on_menu_key(self, flow):
        """The menu key or Shift+F10 on a photo."""
        child = flow.get_focus_child()
        if child is None:
            return False
        self.menu(child, None)
        return True

    def menu(self, child, event):
        flow = self.flow
        if not child.is_selected():
            flow.unselect_all()
            flow.select_child(child)
        items = self.selected_items()
        one = len(items) == 1
        kiteui.popup_menu(child, event, [
            ("Open", lambda: self.open_item(items[0]), one, "document-open-symbolic"),
            ("Save to Pictures", self.save_selected, True, "document-save-symbolic"),
            None,
            ("Delete…" if one else "Delete %d…" % len(items), lambda: self.delete_items(items), True,
             "user-trash-symbolic"),
        ])

    def delete_items(self, items):
        lib = self.lib
        what = items[0]["name"] if len(items) == 1 else "%d photos and videos" % len(items)
        if lib is None or not kiteui.confirm(self.win, "Delete %s?" % what,
                                             "They are deleted from the phone." if len(items) > 1 else
                                             "It is deleted from the phone.", ok="Delete", destructive=True):
            return

        def done(n):
            if n < len(items):
                self.note("%d of %d could not be deleted." % (len(items) - n, len(items)), "error")
            self.rescan()
        kiteui.run_async(lambda: sum(1 for it in items if lib.delete_media(it)), done=done)

    def open_item(self, item):
        lib = self.lib
        if lib is None:
            return

        def opened(path):
            if not path:
                self.note("%s could not be copied from the phone." % item["name"], "error")
                return
            try:
                Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(path), kiteui.launch_context())
            except GLib.Error as e:
                self.note("%s could not be opened: %s" % (item["name"], e.message), "error")
        kiteui.run_async(lambda: lib.cached(item), done=opened)

    def save_selected(self):
        lib, items = self.lib, self.selected_items()
        if lib is None or not items:
            return
        folder = os.path.join(pictures_dir(), "Phone")
        self.can_save(False)
        step = self.copy_progress("Copying from the phone", len(items))

        def work():
            return each_with(step, [(lambda it=it: lib.pull(it["path"], folder, it["name"])) for it in items])

        def done(n):
            self.can_save(True)
            if n == len(items):
                self.note("Saved %d to Pictures > Phone." % n if n > 1 else "Saved to Pictures > Phone.")
            else:
                self.note("%d of %d could not be copied from the phone." % (len(items) - n, len(items)), "error")
        kiteui.run_async(work, done=done)

    # dragging out
    def on_drag_begin(self, flow, ctx):
        items = self.selected_items()
        lib = self.lib
        if not items or lib is None:
            self.drag = None
            return
        self.drag = DragOut([(lambda it=it: lib.cached(it)) for it in items],
                            self.copy_progress("Copying from the phone", len(items)))
        image = self.tiles.get(companion.thumb_name(items[0]))
        pb = getattr(image, "kite_pixbuf", None)
        if pb is not None:
            picture = kitepic.surface(pb, 72)
            middle = -pb.get_width() / 2.0
            picture.set_device_offset(middle, middle)
            Gtk.drag_set_icon_surface(ctx, picture)

    def on_drag_get(self, _flow, _ctx, data, _info, _time):
        if self.drag is None:
            return
        paths = self.drag.wait()
        if self.drag.failed:
            self.note("%d could not be copied from the phone." % self.drag.failed, "error")
        data.set_uris([GLib.filename_to_uri(p) for p in paths])

    # to the phone
    def on_drop(self, _w, ctx, _x, _y, data, _info, time_):
        if Gtk.drag_get_source_widget(ctx) is self.flow:
            return                                  # dropped back on itself
        self.send(dropped_paths(data))

    def choose_and_send(self):
        dialog = Gtk.FileChooserNative.new("Send to the phone", self.win, Gtk.FileChooserAction.OPEN, "Send", None)
        dialog.set_select_multiple(True)
        if dialog.run() == Gtk.ResponseType.ACCEPT:
            self.send([f.get_path() for f in dialog.get_files() if f.get_path()])
        dialog.destroy()

    def send(self, paths):
        lib = self.lib
        files = [p for p in paths if os.path.isfile(p)]
        if not files:
            if paths:
                self.note("Only files can be sent to the phone, not folders.", "error")
            return
        if lib is None:
            self.note("The phone is not connected.", "error")
            return
        self.note("Sending %d to the phone…" % len(files) if len(files) > 1 else
                  "Sending %s to the phone…" % os.path.basename(files[0]))

        def done(n):
            if n == len(files):
                self.note("Sent to the phone's Download folder.")
                if self.shown:                      # a photo sent comes in at the top
                    self.rescan()
            else:
                self.note("%d of %d could not be sent." % (len(files) - n, len(files)), "error")
        step = self.copy_progress("Sending to the phone", len(files))
        kiteui.run_async(lambda: each_with(step, [(lambda p=p: lib.push(p)) for p in files]), done=done)


# ----------------------------------------------------------------- Files
class FilesPage(Page):
    ICON = 24

    def __init__(self, win):
        super().__init__(win)
        self.folder = library.PHONE_HOME
        self.entries = []
        self.places = []                # the phone's memory cards and USB drives (library.volumes)
        self.loading = False
        self.drag = None
        head, self.count = head_row("Files", self.rescan)
        self.again = head.again
        self.up = kiteui.round_button("go-up-symbolic", "Up a folder", compact=True)
        self.up.connect("clicked", lambda *_: self.go(os.path.dirname(self.folder)))
        self.where = kiteui.label("", "kite-muted")
        self.where.set_ellipsize(1)                 # the start of a long path goes first
        kiteui.tooltip_when_cut(self.where)
        self.where.set_xalign(0)
        # hidden files: a switch with its name (owner, 2026-12-08)
        self.hidden = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.hidden.connect("notify::active", lambda *_: self.fill())
        hidden_row = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        hidden_row.pack_start(kiteui.label("Hidden files"), False, False, 0)
        hidden_row.pack_start(self.hidden, False, False, 0)
        hidden_row.set_margin_end(8)
        new = kiteui.pill_button("New folder", icon="folder-new-symbolic", compact=True, flat=True)
        new.connect("clicked", lambda *_: self.new_folder())
        send = kiteui.pill_button("Send here…", icon="document-send-symbolic", compact=True)
        send.connect("clicked", lambda *_: self.choose_and_send())
        # narrow: Send as an icon, the hidden files and New folder in a menu
        send_icon = kiteui.round_button("document-send-symbolic", "Send here…", compact=True)
        send_icon.connect("clicked", lambda *_: self.choose_and_send())
        more = menu_button("view-more-symbolic", "More", lambda: [
            ("Hidden files", lambda: self.hidden.set_active(not self.hidden.get_active()),
             self.hidden.get_active()),
            None,
            ("New folder…", self.new_folder)])
        head.lead.remove(self.count)
        head.lead.pack_start(self.up, False, False, 0)
        head.lead.reorder_child(self.up, 0)         # before the title
        # the phone's storage or a memory card (owner, 2026-12-15), and the
        # folder in it, on a line of their own under the title ("make the
        # phone/sdcard > .... path below the Files"): the button names the
        # storage and chooses another when the phone has a card or a drive in
        self.place = menu_button(None, None, self.place_items, button=kiteui.pill_button(
            "Phone", icon="phone-symbolic", compact=True, flat=True))
        self.place.set_valign(Gtk.Align.CENTER)
        self.place.set_tooltip_text("Phone storage or memory card")
        self.place_label = [w for w in self.place.get_child().get_children() if isinstance(w, Gtk.Label)][0]
        self.place_icon = [w for w in self.place.get_child().get_children() if isinstance(w, Gtk.Image)][0]
        crumbs = Gtk.Box(spacing=6)
        crumbs.set_margin_start(16)                 # the flat button's own padding lines its icon up with the title
        crumbs.set_margin_end(24)
        crumbs.set_margin_bottom(8)
        crumbs.pack_start(self.place, False, False, 0)
        crumbs.pack_start(self.where, True, True, 0)
        head.set_margin_bottom(2)
        full, compact = Gtk.Box(spacing=8), Gtk.Box(spacing=8)
        for w in (hidden_row, new, send):
            full.pack_start(w, False, False, 0)
        compact.pack_start(more, False, False, 0)
        compact.pack_start(send_icon, False, False, 0)
        head_tools(head, full, compact)
        self.pack_start(head, False, False, 0)
        self.pack_start(crumbs, False, False, 0)
        # as Files here (owner, 2026-12-08): a click chooses (Ctrl or Shift
        # for more, to drag several), a double-click opens, a right-click
        # gives the menu
        self.card = kiteui.Card()
        self.card.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        self.card.set_activate_on_single_click(False)
        self.card.set_valign(Gtk.Align.START)
        # dragged into Files here: the list is the drag source, as the photo
        # grid is (a row's own drag never started once the list chose rows:
        # it took the press for choosing), carrying the chosen rows or the
        # one pressed on
        self.pressed = None
        self.card.connect("button-press-event", self.on_card_press)
        self.card.connect("popup-menu", self.on_menu_key)
        kitetouch.safe_drag(self.card)
        self.card.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, URI_TARGETS, Gdk.DragAction.COPY)
        self.card.connect("drag-begin", lambda _w, ctx: self.on_drag_begin(self.pressed, ctx))
        self.card.connect("drag-data-get", self.on_drag_get)
        self.card.connect("drag-failed", lambda _w, _c, result: debug("files drag failed:", result) or False)
        no_touch_hover(self.card)
        self.card.connect("drag-end", lambda *_: setattr(self, "drag", None))
        self.empty = kiteui.label("", "kite-muted", wrap=True, xalign=0.5)
        self.empty.set_no_show_all(True)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=24)
        body.set_margin_top(0)
        body.pack_start(self.empty, False, False, 0)
        body.pack_start(self.card, False, False, 0)
        self.scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        kiteui.let_go(self.scroller).add(body)
        self.pack_start(self.scroller, True, True, 0)
        self.drag_dest_set(Gtk.DestDefaults.ALL, URI_TARGETS, Gdk.DragAction.COPY)
        self.connect("drag-data-received", self.on_drop)

    def reset(self):
        self.folder, self.entries = library.PHONE_HOME, []
        self.places = []
        self.busy(False)
        self.card.clear()
        self.card.hide()
        self.where.set_text("")
        self.show_empty("The phone is not connected. Its files show here when it is." if not self.lib else "")

    def show_empty(self, text):
        self.empty.set_text(text)
        self.empty.set_visible(bool(text))

    def load(self):
        if not self.entries:
            self.read_places()
            self.go(self.folder)

    def rescan(self):
        self.read_places()
        self.go(self.folder, again=True)

    def read_places(self):
        """Which memory cards and USB drives the phone has, asked when the
        tab opens and on its rescan (one adb call, nothing while idle)."""
        lib = self.lib
        if lib is None:
            return

        def done(places):
            if lib is not self.lib:
                return
            self.places = places or []
            if self.place_of(self.folder)[0] is None:   # the card it showed was taken out
                self.go(library.PHONE_HOME)
            elif self.entries:
                self.fill()
        kiteui.run_async(lib.volumes, done=done, failed=lambda e: done([]))

    def place_of(self, folder):
        """(root, name) of the storage FOLDER is on, or (None, None)."""
        v = self.place_info(folder)
        return (v["path"], v["name"]) if v else (None, None)

    def place_info(self, folder):
        """The storage FOLDER is on ({path, name, icon}), or None."""
        norm = os.path.normpath(folder)
        for v in [{"path": library.PHONE_HOME, "name": "Phone", "icon": "phone-symbolic"}] + self.places:
            if norm == v["path"] or norm.startswith(v["path"] + "/"):
                return v
        return None

    def place_items(self):
        root, _name = self.place_of(self.folder)
        return [("Phone storage", lambda: self.go(library.PHONE_HOME), root == library.PHONE_HOME, True)] + [
            (v["name"], lambda p=v["path"]: self.go(p), root == v["path"], True) for v in self.places]

    def go(self, folder, again=False):
        """Show FOLDER; AGAIN: the same folder read again, the list changed
        only if what is in it did, the scroll kept."""
        lib = self.lib
        if lib is None or not library.phone_path_ok(folder):
            return
        self.busy(True)

        def done(entries):
            if lib is not self.lib:
                return
            self.busy(False)
            if entries is None:
                self.note("%s could not be opened on the phone." % folder, "error")
                return
            same = folder == self.folder
            if same and entries == self.entries and self.card.get_children():
                return
            self.folder, self.entries = folder, entries
            self.fill()
            if not (again and same):
                self.scroller.get_vadjustment().set_value(0)
        kiteui.run_async(lambda: lib.listing(folder), done=done, failed=lambda e: done(None))

    def fill(self):
        shown = [e for e in self.entries if self.hidden.get_active() or not e["name"].startswith(".")]
        root, name = self.place_of(self.folder)
        norm = os.path.normpath(self.folder)
        info = self.place_info(self.folder) or {"name": "Phone", "icon": "phone-symbolic"}
        self.place_label.set_text(info["name"])
        self.place_icon.set_from_icon_name(info["icon"], Gtk.IconSize.MENU)
        inside = norm[len(root):].strip("/") if root else norm.strip("/")
        self.where.set_text("".join("›  %s   " % part for part in inside.split("/") if part).rstrip())
        # Up stops at the top of the phone's storage or of a card
        self.up.set_sensitive(root is not None and norm != root)
        self.show_empty("" if shown else "This folder is empty.")
        self.card.set_visible(bool(shown))
        fill_list(self, self.card, lambda e: self.card.add_row(self.row(e)).show_all(), shown, self.scroller)

    def row(self, e):
        if e["dir"]:
            icon, words = "folder", ""
        else:
            kind, _sure = Gio.content_type_guess(e["name"], None)
            gicon = Gio.content_type_get_icon(kind)
            icon = next((n for n in gicon.get_names() if Gtk.IconTheme.get_default().has_icon(n)),
                        "text-x-generic") if hasattr(gicon, "get_names") else "text-x-generic"
            words = library.human_size(e["size"])
        when = kitetime.at("%-d %b %Y, ", e["mtime"]) if e["mtime"] else ""
        more = kiteui.round_button("view-more-symbolic", "More", compact=True)
        under_more(more, lambda w, ev: self.menu(w, ev, e))
        row = kiteui.Row(e["name"], " · ".join(x for x in (words, when) if x),
                         icon=kiteui.icon_image(icon, self.ICON), control=more)
        row.entry = e
        row.set_selectable(True)
        row.set_activatable(True)               # a double-click (activate_on_single_click off)
        row.set_can_focus(True)
        row.on_activate = (lambda: self.go(e["path"])) if e["dir"] else (lambda: self.open(e))
        return row

    def chosen(self, row):
        """The rows a drag or a menu acts on: the selection when ROW is in it,
        else ROW alone (now chosen)."""
        selected = self.card.get_selected_rows()
        if row is None or row in selected:
            return [r.entry for r in selected]
        self.card.unselect_all()
        self.card.select_row(row)
        return [row.entry]

    def menu(self, widget, event, e):
        row = widget if isinstance(widget, Gtk.ListBoxRow) else widget.get_ancestor(Gtk.ListBoxRow)
        if row is not None:
            self.chosen(row)
        kiteui.popup_menu(widget, event, [
            ("Open", lambda: self.go(e["path"]) if e["dir"] else self.open(e), True, "document-open-symbolic"),
            ("Save to Downloads", lambda: self.save(e), True, "document-save-symbolic"),
            ("Rename…", lambda: self.rename(e), True, "document-edit-symbolic"),
            None,
            ("Delete…", lambda: self.delete(e), True, "user-trash-symbolic"),
        ])
        return True

    def local_copy(self, e):
        """The file or folder in the cache here (for opening and dragging)."""
        lib = self.lib
        import hashlib
        folder = library.cache_dir("browse", lib.phone_id, hashlib.sha1(e["path"].encode()).hexdigest()[:16])
        if os.path.isdir(folder):
            import shutil
            shutil.rmtree(folder, ignore_errors=True)
        return lib.pull_any(e["path"], folder, e["name"])

    def open(self, e):
        if self.lib is None:
            return

        def opened(path):
            if not path:
                self.note("%s could not be copied from the phone." % e["name"], "error")
                return
            try:
                Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(path), kiteui.launch_context())
            except GLib.Error as err:
                self.note("%s could not be opened: %s" % (e["name"], err.message), "error")
        kiteui.run_async(lambda: self.local_copy(e), done=opened)

    def save(self, e):
        lib = self.lib
        if lib is None:
            return
        folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or os.path.expanduser("~")
        self.note("Copying %s from the phone…" % e["name"])
        kiteui.run_async(lambda: lib.pull_any(e["path"], folder, e["name"]), done=lambda path: self.note(
            "Saved %s in Downloads." % os.path.basename(path) if path else
            "%s could not be copied from the phone." % e["name"], None if path else "error"))

    def rename(self, e):
        lib = self.lib
        name = kiteui.ask_text(self.win, "Rename", None, value=e["name"], ok="Rename")
        if lib is None or not name or name == e["name"]:
            return
        kiteui.run_async(lambda: lib.rename(e["path"], name), done=lambda ok: (
            self.go(self.folder, again=True) if ok else self.note("%s could not be renamed (is the name taken?)." % e["name"],
                                                      "error")))

    def delete(self, e):
        lib = self.lib
        what = "the folder %s and everything in it" % e["name"] if e["dir"] else e["name"]
        if lib is None or not kiteui.confirm(self.win, "Delete %s?" % e["name"],
                                             "It is deleted from the phone for good: %s." % what,
                                             ok="Delete", destructive=True):
            return
        kiteui.run_async(lambda: lib.delete(e["path"]), done=lambda ok: (
            self.go(self.folder, again=True) if ok else self.note("%s could not be deleted." % e["name"], "error")))

    def new_folder(self):
        lib = self.lib
        name = kiteui.ask_text(self.win, "New folder", None, value="New folder", ok="Create")
        if lib is None or not name:
            return
        kiteui.run_async(lambda: lib.make_folder(self.folder, name), done=lambda ok: (
            self.go(self.folder, again=True) if ok else self.note("The folder could not be made.", "error")))

    def on_card_press(self, card, event):
        """The row under a press (the drag that may follow starts from it);
        a right-click gives that row's menu (the list has the clicks, not
        its rows)."""
        self.pressed = card.get_row_at_y(int(event.y)) if event.window == card.get_window() else None
        if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 3 and self.pressed is not None:
            self.menu(self.pressed, event, self.pressed.entry)
            return True
        return False

    def on_menu_key(self, card):
        """The menu key or Shift+F10 on a row."""
        row = card.get_focus_child()
        if row is None:
            return False
        self.menu(row, None, row.entry)
        return True

    def on_drag_begin(self, row, ctx):
        entries = self.chosen(row)
        if not entries:
            self.drag = None
            return
        debug("files drag begin", [x["path"] for x in entries], "lib", self.lib is not None)
        if self.lib is None:
            self.drag = None
            return
        self.drag = DragOut([(lambda x=x: self.local_copy(x)) for x in entries],
                            self.copy_progress("Copying from the phone", len(entries)))
        Gtk.drag_set_icon_name(ctx, "folder" if entries[0]["dir"] else "text-x-generic", 0, 0)

    def on_drag_get(self, _row, _ctx, data, _info, _time):
        debug("files drag data asked; drag", self.drag is not None)
        if self.drag is None:
            return
        paths = self.drag.wait()
        if not paths:
            self.note("It could not be copied from the phone.", "error")
        data.set_uris([GLib.filename_to_uri(p) for p in paths])

    def on_drop(self, _w, ctx, _x, _y, data, _info, _time):
        debug("files drop", data.get_uris(), "own", Gtk.drag_get_source_widget(ctx) is self.card)
        if Gtk.drag_get_source_widget(ctx) is self.card:
            return                                  # its own rows
        self.send(dropped_paths(data))

    def choose_and_send(self):
        dialog = Gtk.FileChooserNative.new("Send to the phone", self.win, Gtk.FileChooserAction.OPEN, "Send", None)
        dialog.set_select_multiple(True)
        if dialog.run() == Gtk.ResponseType.ACCEPT:
            self.send([f.get_path() for f in dialog.get_files() if f.get_path()])
        dialog.destroy()

    def send(self, paths):
        lib, folder = self.lib, self.folder
        if lib is None or not paths:
            return
        self.note("Sending %d to the phone…" % len(paths) if len(paths) > 1 else
                  "Sending %s to the phone…" % os.path.basename(paths[0].rstrip("/")))

        def done(n):
            if n == len(paths):
                self.note("Sent to %s on the phone." % (os.path.basename(folder) or "the phone"))
            else:
                self.note("%d of %d could not be sent." % (len(paths) - n, len(paths)), "error")
            if self.folder == folder:
                self.go(folder, again=True)
        step = self.copy_progress("Sending to the phone", len(paths))
        kiteui.run_async(lambda: each_with(step, [(lambda p=p: lib.push_into(p, folder)) for p in paths]),
                         done=done)


# ---------------------------------------------------------------- Manage
class ManagePage(Page):
    ICON = 32

    def __init__(self, win):
        super().__init__(win)
        self.apps = []
        self.icons = {}
        self.loading = False
        self.drag = None
        head, self.count = head_row("Manage apps", self.rescan)
        self.again = head.again
        self.search = small_search("Search apps")
        self.search.connect("search-changed", lambda *_: self.fill())
        self.search.connect("stop-search", lambda entry: entry.set_text(""))        # Escape
        self.sort = kiteui.pill_group([("name", "Name"), ("size", "Size")], on_change=lambda _i: self.fill())
        # which apps (owner, 2026-12-08): all of them, the phone's own
        # (system) or those a person installed (user, the first shown)
        self.kind = kiteui.pill_group([("all", "All"), ("system", "System"), ("user", "User")],
                                      on_change=lambda _i: self.fill(), active="user")
        install = kiteui.pill_button("Install…", icon="list-add-symbolic", compact=True)
        install.connect("clicked", lambda *_: self.choose_and_install())
        # narrow: the two choices in a menu, Install as an icon
        install_icon = kiteui.round_button("list-add-symbolic", "Install…", compact=True)
        install_icon.connect("clicked", lambda *_: self.choose_and_install())
        view = menu_button("view-sort-descending-symbolic", "Sort and show", lambda: [
            ("Sort by name", lambda: self.choose(self.sort, "name"), self.sort.get_active_id() == "name", True),
            ("Sort by size", lambda: self.choose(self.sort, "size"), self.sort.get_active_id() == "size", True),
            None,
            ("All apps", lambda: self.choose(self.kind, "all"), self.kind.get_active_id() == "all", True),
            ("System apps", lambda: self.choose(self.kind, "system"), self.kind.get_active_id() == "system",
             True),
            ("User apps", lambda: self.choose(self.kind, "user"), self.kind.get_active_id() == "user", True)])
        full, compact = Gtk.Box(spacing=8), Gtk.Box(spacing=8)
        for w in (self.sort, self.kind, install):
            full.pack_start(w, False, False, 0)
        compact.pack_start(view, False, False, 0)
        compact.pack_start(install_icon, False, False, 0)
        head_tools(head, full, compact)
        head.tools.pack_start(self.search, True, True, 0)
        head.tools.reorder_child(self.search, 0)
        head.tools.fill = self.search
        # its tools under the title when they do not fit beside it
        head_under(head)
        self.pack_start(head, False, False, 0)
        self.card = kiteui.Card()
        self.card.set_valign(Gtk.Align.START)
        # the list has the clicks (its rows have none of their own): a
        # right-click gives the app's menu, a drag into Files its APK
        self.pressed = None
        self.card.connect("button-press-event", self.on_card_press)
        self.card.connect("popup-menu", self.on_menu_key)
        kitetouch.safe_drag(self.card)
        self.card.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, URI_TARGETS, Gdk.DragAction.COPY)
        self.card.connect("drag-begin", lambda _w, ctx: self.on_drag_begin(
            self.pressed, ctx, self.pressed.app if self.pressed is not None else None))
        self.card.connect("drag-data-get", self.on_drag_get)
        self.card.connect("drag-end", lambda *_: setattr(self, "drag", None))
        self.empty = kiteui.label("", "kite-muted", wrap=True, xalign=0.5)
        self.empty.set_no_show_all(True)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=24)
        body.set_margin_top(0)
        body.pack_start(self.empty, False, False, 0)
        body.pack_start(self.card, False, False, 0)
        self.scroller = scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        kiteui.let_go(scroller).add(body)
        self.pack_start(scroller, True, True, 0)
        self.drag_dest_set(Gtk.DestDefaults.ALL, URI_TARGETS, Gdk.DragAction.COPY)
        self.connect("drag-data-received", self.on_drop)

    def choose(self, group, item_id):
        """A choice from the narrow window's menu: as a click in GROUP."""
        if group.get_active_id() != item_id:
            group.set_active_id(item_id)
            self.fill()

    def on_card_press(self, card, event):
        self.pressed = card.get_row_at_y(int(event.y)) if event.window == card.get_window() else None
        if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 3 and self.pressed is not None:
            self.menu(self.pressed, event, self.pressed.app)
            return True
        return False

    def on_menu_key(self, card):
        """The menu key or Shift+F10 on an app."""
        row = card.get_focus_child()
        if row is None:
            return False
        self.menu(row, None, row.app)
        return True

    def reset(self):
        self.apps, self.icons = [], {}
        self.busy(False)
        self.card.clear()
        self.card.hide()
        self.count.set_text("")
        self.show_empty("The phone is not connected. Its apps show here when it is." if not self.lib else "")

    def show_empty(self, text):
        self.empty.set_text(text)
        self.empty.set_visible(bool(text))

    def rescan(self):
        self.load(again=True)

    def load(self, again=False):
        lib = self.lib
        if lib is None or self.loading or (self.apps and not again):
            return
        self.busy(True)
        if not self.apps:
            self.show_empty("Reading the phone's apps…")

        def work():
            apps = lib.packages()
            icons = lib.icons([a["package"] for a in apps]) if apps else {}
            return apps, icons

        def done(res):
            if lib is not self.lib:
                return
            self.busy(False)
            apps, icons = res
            if apps is None:
                self.show_empty("The phone's apps could not be read. This needs the KiteOS Phone companion "
                                "1.0.27 or later on the phone (it is updated when the phone connects).")
                return
            if apps == self.apps and icons == self.icons and self.card.get_children():
                return                              # read again, nothing changed
            self.apps, self.icons = apps, icons
            self.fill()
        kiteui.run_async(work, done=done, failed=lambda e: done((None, {})))

    def fill(self):
        if not self.apps:
            return
        term = self.search.get_text().strip().lower()
        kind = self.kind.get_active_id()
        shown = [a for a in self.apps if (kind == "all" or (kind == "system") == bool(a["system"]))
                 and (not term or term in a["label"].lower() or term in a["package"].lower())]
        if self.sort.get_active_id() == "size":
            shown.sort(key=lambda a: -library.app_size(a))
        else:
            shown.sort(key=lambda a: a["label"].lower())
        self.count.set_text("%d" % len(shown))
        self.show_empty("" if shown else "No app is called that.")
        self.card.set_visible(bool(shown))
        fill_list(self, self.card, lambda a: self.card.add_row(self.row(a)).show_all(), shown, self.scroller)

    def row(self, a):
        image = None
        if a["package"] in self.icons:
            try:
                image = kitepic.file_image(self.icons[a["package"]], self.ICON)
            except GLib.Error:
                image = None
        image = image or kiteui.icon_image("application-x-executable", self.ICON)
        words = [w for w in (("Version %s" % a["version"]) if a["version"] else "",
                             library.human_size(library.app_size(a)) if library.app_size(a) else "",
                             "Off" if not a["enabled"] else "") if w]
        controls = Gtk.Box(spacing=6)
        if a["launchable"]:
            open_ = kiteui.pill_button("Open", compact=True, flat=True)
            open_.connect("clicked", lambda *_: self.win.launch(a["package"]))
            controls.pack_start(open_, False, False, 0)
        more = kiteui.round_button("view-more-symbolic", "More", compact=True)
        under_more(more, lambda w, ev: self.menu(w, ev, a))
        controls.pack_start(more, False, False, 0)
        row = kiteui.Row(a["label"], " · ".join(words), icon=image, control=controls)
        row.set_tooltip_text(a["package"])
        row.app = a
        return row

    def menu(self, widget, event, a):
        kiteui.popup_menu(widget, event, [
            ("Open", lambda: self.win.launch(a["package"]), a["launchable"], "window-new-symbolic"),
            ("Stop", lambda: self.stop(a), True, "process-stop-symbolic"),
            ("Save APK…", lambda: self.save_apk(a), True, "document-save-symbolic"),
            None,
            ("Uninstall…", lambda: self.uninstall(a), library.removable(a), "user-trash-symbolic"),
        ])
        return True

    def stop(self, a):
        lib = self.lib
        if lib:
            kiteui.run_async(lambda: lib.stop(a["package"]), done=lambda _r: self.note("%s stopped." % a["label"]))

    def save_apk(self, a):
        lib = self.lib
        if lib is None:
            return
        dialog = Gtk.FileChooserNative.new("Save %s" % a["label"], self.win, Gtk.FileChooserAction.SELECT_FOLDER,
                                           "Save here", None)
        dialog.set_current_folder(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
                                  or os.path.expanduser("~"))
        folder = dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None
        dialog.destroy()
        if not folder:
            return
        self.note("Copying %s from the phone…" % a["label"])

        def done(path):
            if path:
                self.note("Saved %s." % os.path.basename(path))
            else:
                self.note("%s could not be copied from the phone." % a["label"], "error")
        kiteui.run_async(lambda: lib.save_apk(a, folder), done=done)

    def uninstall(self, a):
        lib = self.lib
        if lib is None:
            return
        what = "Remove the update of %s?" % a["label"] if a.get("system") else "Uninstall %s?" % a["label"]
        text = ("The phone goes back to the version it came with." if a.get("system") else
                "It is removed from the phone with its data.")
        if not kiteui.confirm(self.win, what, text, ok="Uninstall", destructive=True):
            return

        def done(res):
            ok, words = res
            if ok:
                self.note("%s is uninstalled." % a["label"])
                self.load(again=True)
            else:
                self.note("%s was not uninstalled: %s" % (a["label"], words or "the phone refused."), "error")
        kiteui.run_async(lambda: lib.uninstall(a["package"]), done=done)

    def on_drag_begin(self, row, ctx, a):
        lib = self.lib
        if lib is None or a is None:
            self.drag = None
            return
        folder = library.cache_dir("apks", lib.phone_id, a["package"])

        def job():
            if os.path.isdir(folder):
                import shutil
                shutil.rmtree(folder, ignore_errors=True)
            return lib.save_apk(a, folder)
        self.drag = DragOut([job])
        path = self.icons.get(a["package"])
        if path:
            try:
                picture = kitepic.file_surface(path, 48)
                picture.set_device_offset(-picture.get_width() / 2.0, -picture.get_height() / 2.0)
                Gtk.drag_set_icon_surface(ctx, picture)
            except GLib.Error:
                pass

    def on_drag_get(self, _row, _ctx, data, _info, _time):
        if self.drag is None:
            return
        paths = self.drag.wait()
        if not paths:
            self.note("The app could not be copied from the phone.", "error")
        data.set_uris([GLib.filename_to_uri(p) for p in paths])

    def on_drop(self, _w, ctx, _x, _y, data, _info, _time):
        if Gtk.drag_get_source_widget(ctx) is self.card:
            return                                  # one of its own rows
        for path in dropped_paths(data):
            self.install(path)

    def choose_and_install(self):
        dialog = Gtk.FileChooserNative.new("Install on the phone", self.win, Gtk.FileChooserAction.OPEN,
                                           "Install", None)
        apk = Gtk.FileFilter()
        apk.set_name("Android apps (APK)")
        apk.add_pattern("*.apk")
        dialog.add_filter(apk)
        path = dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None
        dialog.destroy()
        if path:
            self.install(path)

    def install(self, path):
        lib = self.lib
        if lib is None:
            self.note("The phone is not connected.", "error")
            return
        name = os.path.basename(path)
        if not (os.path.isdir(path) or name.lower().endswith(".apk")):
            self.note("%s is not an Android app (APK)." % name, "error")
            return
        self.note("Installing %s on the phone… The phone may ask you to allow it." % name)

        def done(res):
            ok, words = res
            if ok:
                self.note("%s is installed on the phone." % name)
                self.load(again=True)
            else:
                self.note("%s was not installed: %s" % (name, words.splitlines()[-1] if words else
                                                        "the phone refused."), "error")
        kiteui.run_async(lambda: lib.install(path), done=done)


CSS = b"""@keyframes kite-phone-spin { from { -gtk-icon-transform: rotate(0turn); }
    to { -gtk-icon-transform: rotate(1turn); } }
.kite-phone-scanning image { animation: kite-phone-spin 0.9s linear infinite; }
.kite-phone-thumb { background-color: alpha(@theme_fg_color, 0.06); border-radius: 4px; }
.kite-phone-badge { background-color: alpha(black, 0.55); color: white; border-radius: 999px;
    padding: 2px 7px; margin: 6px; font-size: 0.85em; }
flowboxchild:selected .kite-phone-thumb { opacity: 0.75; }
flowboxchild { padding: 3px; border-radius: 6px; }
flowboxchild:selected { background-color: @theme_selected_bg_color; }
"""
