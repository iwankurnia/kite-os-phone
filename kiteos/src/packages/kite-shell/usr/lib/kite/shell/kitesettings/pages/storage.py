"""Settings > Storage, as Windows 11's Settings > System > Storage (owner,
2026-12-20): how full the system drive is, what takes the room (installed
apps, your folders, temporary files, the system), the biggest things in each,
and clean-ups that say what they remove and ask first.

The measuring (kitesettings/storage.py, no GTK) runs in a worker thread when
the page is first opened in this Settings window and when Refresh is pressed:
os.scandir, no symbolic link followed, no other drive entered. The numbers
fill in as they arrive (a few updates a second); leaving the page stops it.
Results are kept for as long as the window is open, never on disk. Nothing
is cleaned up on its own: no timer, no Storage Sense.
"""
import os
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk, Pango  # noqa: E402

import kiteui  # noqa: E402

from .. import storage, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

DETAIL_ITEMS = 60               # rows a folder's detail shows, biggest first
FOLDER_KEYS = ("documents", "pictures", "videos", "music", "downloads", "desktop")


def size_words(n):
    return kiteui.format_size(n)


def when_words(seconds, now=None):
    """'3 months ago' for the age of an unused download."""
    age = max(0, (time.time() if now is None else now) - seconds)
    days = int(age // 86400)
    if days < 60:
        return "%d days ago" % days
    if days < 730:
        return "%d months ago" % (days // 30)
    return "%d years ago" % (days // 365)


def meter(fraction=0.0, css="kite-meter"):
    """A thin rounded bar (kite-ui.css kite-meter) with no low/high colours."""
    bar = Gtk.LevelBar(min_value=0.0, max_value=1.0)
    kiteui.add_class(bar, css)
    for name in ("low", "high", "full"):
        bar.remove_offset_value(name)
    bar.set_value(max(0.0, min(1.0, fraction)))
    return bar


class SizeRow(Gtk.ListBoxRow):
    """A row with an icon, a title and its size, and a bar under them; with
    ON_ACTIVATE it opens something (a category, a folder)."""

    def __init__(self, title, icon, on_activate=None, subtitle=None):
        super().__init__()
        self.on_activate = on_activate
        self.set_activatable(on_activate is not None)
        self.set_selectable(False)
        self.set_can_focus(on_activate is not None)
        box = Gtk.Box(spacing=12)
        kiteui.add_class(box, "kite-row", "kite-size-row")
        image = icon if isinstance(icon, Gtk.Widget) else kiteui.icon_image(icon, 20)
        image.set_valign(Gtk.Align.CENTER)
        box.pack_start(image, False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        text.set_valign(Gtk.Align.CENTER)
        top = Gtk.Box(spacing=12)
        self.title = kiteui.label(title, "kite-row-title", ellipsize=True)
        self.title.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.size = kiteui.label("", "kite-muted", xalign=1.0)
        top.pack_start(self.title, True, True, 0)
        top.pack_end(self.size, False, False, 0)
        text.pack_start(top, False, False, 0)
        self.subtitle = kiteui.label(subtitle or "", "kite-row-subtitle", ellipsize=True)
        self.subtitle.set_no_show_all(not subtitle)
        text.pack_start(self.subtitle, False, False, 0)
        self.bar = meter()
        text.pack_start(self.bar, False, False, 0)
        box.pack_start(text, True, True, 0)
        if on_activate is not None:
            box.pack_end(kiteui.icon_image("go-next-symbolic"), False, False, 0)
        self.add(box)

    def set_size(self, n, fraction, counting=False):
        self.size.set_text(("%s…" % size_words(n)) if counting and n else
                           ("Measuring…" if counting else size_words(n)))
        self.bar.set_value(max(0.0, min(1.0, fraction)))


class MoreRow(Gtk.ListBoxRow):
    """"Show more categories": opens the rest of the list in place (a
    chevron, as Windows' link; not a page arrow)."""

    def __init__(self, on_activate):
        super().__init__()
        self.on_activate = on_activate
        self.set_activatable(True)
        self.set_selectable(False)
        box = Gtk.Box(spacing=8)
        kiteui.add_class(box, "kite-row", "kite-more-row")
        self.title = kiteui.label("Show more categories", "kite-row-title", "kite-link")
        self.chevron = kiteui.icon_image("pan-down-symbolic", 16)
        box.pack_start(self.title, False, False, 0)
        box.pack_start(self.chevron, False, False, 0)
        box.set_margin_start(32)                # under the category names, past their icons
        self.add(box)

    def set_open(self, shown):
        self.title.set_text("Show fewer categories" if shown else "Show more categories")
        self.chevron.set_from_icon_name("pan-up-symbolic" if shown else "pan-down-symbolic", Gtk.IconSize.MENU)


class Page(BasePage):
    id = "storage"
    title = "Storage"
    icon = "drive-harddisk-symbolic"
    keywords = ("storage", "disk", "drive", "space", "free space", "full", "capacity", "used", "clean up",
                "cleanup", "clean", "temporary", "temp", "cache", "trash", "recycle bin", "large files",
                "unused files", "storage sense", "disk usage", "hard disk", "ssd")
    rows = (("drive", "Local disk", "system drive used free capacity c:"),
            ("categories", "What is using the space", "apps documents pictures videos music downloads desktop "
                                                      "temporary system"),
            ("cleanup", "Cleanup recommendations", "free up space clean temporary trash downloads"),
            ("trash", "Empty the Trash", "recycle bin deleted files"),
            ("temporary", "Temporary files", "cache thumbnails app packages apt"),
            ("unused", "Large or unused files", "downloads old 30 days"))

    def build(self):
        self.result = None              # the last finished Measure (kept for this window)
        self.snapshot = None            # what the page shows now
        self.generation = 0             # a newer measure makes the older one's updates stale
        self.cancel = None
        self.extras = {}                # downloads plan, flatpak size: after a measure
        self.detail_cache = {}          # folder -> [Item] for this window
        self.detail_path = None
        self.detail_cancel = None
        self.more_shown = False

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)
        self.stack.set_vhomogeneous(False)
        self.stack.set_hhomogeneous(False)
        self.stack.add_named(self.build_overview(), "overview")
        self.stack.add_named(self.build_detail(), "detail")
        self.stack.show_all()
        self.stack.set_visible_child_name("overview")
        return self.stack

    # -------------------------------------------------------------- overview --
    def build_overview(self):
        # the system drive, then any other internal drive
        self.drive_title = kiteui.label("Local disk", "kite-mode-title", ellipsize=True)
        self.drive_used = kiteui.label("", "kite-muted", xalign=1.0)
        head = Gtk.Box(spacing=12)
        head.pack_start(self.drive_title, True, True, 0)
        head.pack_end(self.drive_used, False, False, 0)
        self.drive_bar = meter(css="kite-storage-bar")
        self.drive_free = kiteui.label("", "kite-muted", "kite-small")
        drive = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        drive.pack_start(head, False, False, 0)
        drive.pack_start(self.drive_bar, False, False, 0)
        drive.pack_start(self.drive_free, False, False, 0)
        self.drives_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        drive.pack_start(self.drives_box, False, False, 0)
        drive_card = self.anchor("drive", kiteui.card_box(drive, padding=16))

        # what takes the room
        self.status = kiteui.label("", "kite-muted", "kite-small", ellipsize=True)
        self.spinner = Gtk.Spinner()
        self.spinner.set_no_show_all(True)
        self.refresh_button = kiteui.round_button("view-refresh-symbolic", "Measure again")
        self.refresh_button.connect("clicked", lambda _b: self.start(force=True))
        status = Gtk.Box(spacing=8)
        status.pack_start(kiteui.section_label("What is using the space"), False, False, 0)
        status.pack_start(self.spinner, False, False, 0)
        status.pack_start(self.status, True, True, 0)
        status.pack_end(self.refresh_button, False, False, 0)
        self.cat_card = kiteui.Card()
        self.cat_rows = {}
        for cat in storage.CATEGORIES:
            row = SizeRow(cat.title, cat.icon, on_activate=lambda k=cat.key: self.open_category(k))
            self.cat_rows[cat.key] = row
        self.more_row = MoreRow(self.toggle_more)
        cats = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        cats.pack_start(status, False, False, 0)
        cats.pack_start(self.cat_card, False, False, 0)
        self.anchor("categories", cats)

        # clean-ups: each says what it removes and asks
        self.clean_card = kiteui.Card()
        self.temp_button = kiteui.pill_button("Clean up…", compact=True)
        self.temp_button.connect("clicked", lambda _b: self.on_temporary())
        self.temp_row = self.clean_card.add_row(self.row("temporary", "", self.temp_button,
                                                         icon="user-trash-full-symbolic"))
        self.trash_button = kiteui.pill_button("Empty…", compact=True)
        self.trash_button.connect("clicked", lambda _b: self.on_trash())
        self.trash_row = self.clean_card.add_row(self.row("trash", "", self.trash_button,
                                                          icon="user-trash-symbolic"))
        self.unused_button = kiteui.pill_button("Review…", compact=True)
        self.unused_button.connect("clicked", lambda _b: self.on_unused())
        self.unused_row = self.clean_card.add_row(self.row("unused", "", self.unused_button,
                                                           icon="folder-download-symbolic"))
        self.flatpak_button = kiteui.pill_button("Remove…", compact=True)
        self.flatpak_button.connect("clicked", lambda _b: self.on_flatpak())
        self.flatpak_row = self.clean_card.add_row(kiteui.Row("Unused app runtimes", "", icon="package-x-generic-symbolic",
                                                              control=self.flatpak_button))
        self.flatpak_row.set_no_show_all(True)
        cleanup = self.anchor("cleanup", widgets.section("Cleanup recommendations", self.clean_card))
        about = widgets.note("Nothing is removed without asking you first, and KiteOS never cleans up on its "
                             "own. Files from Downloads go to the Trash, so you can still get them back.")
        self.overview = widgets.column(drive_card, cats, cleanup, about)
        self.fill_categories(None)
        self.fill_cleanup()
        return self.overview

    # ---------------------------------------------------------------- detail --
    def build_detail(self):
        # Storage › Documents › Work: the places above are buttons, the
        # last is where you are (Windows' title-bar breadcrumb)
        self.crumbs = kiteui.Wrap()
        kiteui.add_class(self.crumbs, "kite-crumbs")
        self.detail_title = kiteui.label("", "kite-mode-title", ellipsize=True)
        self.detail_title.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.detail_total = kiteui.label("", "kite-muted")
        self.detail_open = kiteui.pill_button("Open in Files", icon="folder-open-symbolic", compact=True)
        self.detail_open.connect("clicked", lambda _b: self.open_in_files())
        head = kiteui.Reflow(self.detail_total, self.detail_open)
        self.detail_status = kiteui.label("", "kite-muted", "kite-small", wrap=True)
        self.detail_card = kiteui.Card()
        self.detail_note = widgets.note("")
        self.detail_note.set_no_show_all(True)
        self.detail_extra = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        return widgets.column(self.crumbs, head, self.detail_status, self.detail_card, self.detail_extra,
                              self.detail_note, spacing=12)

    # ------------------------------------------------------------ life cycle --
    def shown(self):
        if self.result is None:
            self.start()
        else:
            self.show_measure(self.result)
        if self.stack.get_visible_child_name() == "detail" and self.detail_path and \
                self.detail_path not in self.detail_cache:
            self.load_folder(self.detail_path)

    def hidden(self):
        for cancel in (getattr(self, "cancel", None), getattr(self, "detail_cancel", None)):
            if cancel is not None:
                cancel.set()
        self.cancel = None
        self.detail_cancel = None
        if getattr(self, "spinner", None) is not None:
            self.spinner.stop()
            self.spinner.hide()

    # ------------------------------------------------------------- measuring --
    def start(self, force=False):
        if self.cancel is not None and not force:
            return
        if self.cancel is not None:
            self.cancel.set()
        if force:
            self.detail_cache.clear()
        self.generation += 1
        generation = self.generation
        cancel = threading.Event()
        self.cancel = cancel
        self.spinner.show()
        self.spinner.start()
        self.status.set_text("Measuring…")
        self.refresh_button.set_sensitive(False)

        def post(m):
            snap = snapshot(m)
            GLib.idle_add(self.on_progress, generation, snap)

        def work():
            try:
                m = storage.measure(cancel=cancel, progress=post)
                extras = gather_extras(cancel)
            except storage.Cancelled:
                return
            except Exception as e:                          # shown, never lost
                GLib.idle_add(self.on_failed, generation, str(e))
                return
            GLib.idle_add(self.on_done, generation, m, extras)

        threading.Thread(target=work, daemon=True).start()

    def on_progress(self, generation, snap):
        if generation == self.generation and self.on_screen:
            self.show_snapshot(snap)
        return False

    def on_done(self, generation, m, extras):
        if generation != self.generation:
            return False
        self.cancel = None
        self.result = m
        self.extras = extras
        if self.on_screen:
            self.show_measure(m)
        return False

    def on_failed(self, generation, error):
        if generation == self.generation:
            self.cancel = None
            self.spinner.stop()
            self.spinner.hide()
            self.status.set_text("Could not measure: %s" % error)
            self.refresh_button.set_sensitive(True)
        return False

    def show_measure(self, m):
        self.spinner.stop()
        self.spinner.hide()
        self.refresh_button.set_sensitive(True)
        self.status.set_text("Measured at %s" % util.kitetime.clock(m.finished)
                             + (". Some folders could not be read." if m.unreadable else ""))
        self.show_snapshot(snapshot(m))
        self.fill_cleanup()

    def show_snapshot(self, snap):
        self.snapshot = snap
        total, used, free = snap["drive"]
        self.drive_used.set_text("%s used of %s" % (size_words(used), size_words(total)) if total else "")
        self.drive_free.set_text("%s free" % size_words(free) if total else "The drive could not be read")
        self.drive_bar.set_value(used / float(total) if total else 0.0)
        if total and free < total * 0.1:            # Windows turns the bar red past 90 %
            kiteui.add_class(self.drive_bar, "kite-full")
        else:
            self.drive_bar.get_style_context().remove_class("kite-full")
        self.fill_drives(snap.get("others") or [])
        self.fill_categories(snap)

    def fill_drives(self, others):
        for child in self.drives_box.get_children():
            self.drives_box.remove(child)
        for d in others:
            total, used, free = d["usage"]
            head = Gtk.Box(spacing=12)
            head.pack_start(kiteui.label(d["label"], "kite-row-title", ellipsize=True), True, True, 0)
            head.pack_end(kiteui.label("%s used of %s" % (size_words(used), size_words(total)), "kite-muted"),
                          False, False, 0)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            box.pack_start(Gtk.Separator(), False, False, 0)
            box.pack_start(head, False, False, 0)
            box.pack_start(meter(used / float(total) if total else 0.0, "kite-storage-bar"), False, False, 0)
            box.pack_start(kiteui.label("%s free · %s" % (size_words(free), d["point"]), "kite-muted", "kite-small"),
                           False, False, 0)
            self.drives_box.pack_start(box, False, False, 0)
        self.drives_box.show_all()

    def fill_categories(self, snap):
        """The category rows, biggest first; the small ones behind "Show more
        categories" (as Windows). Bars are shares of what is used."""
        sizes = (snap or {}).get("sizes") or {}
        done = bool(snap and snap["done"])
        used = (snap or {}).get("drive", (0, 0, 0))[1] or 1
        order = sorted(storage.CATEGORIES, key=lambda c: (c.key == "system" and not done, -sizes.get(c.key, 0)))
        shown = []
        for i, cat in enumerate(order):
            row = self.cat_rows[cat.key]
            counting = not done and (snap is None or cat.key != "apps")
            row.set_size(sizes.get(cat.key, 0), sizes.get(cat.key, 0) / float(used), counting)
            if i < storage.SHOWN or self.more_shown:
                shown.append(row)
        self.more_row.set_open(self.more_shown)
        shown.append(self.more_row)
        if self.cat_card.get_children() == shown:
            return                      # the order stands: a click on a row counts while sizes come in

        def arrange():
            self.cat_card.clear()
            for row in shown:
                self.cat_card.add_row(row)
            self.cat_card.show_all()
            widgets.measure_rows(self.cat_card)
        widgets.keep_focus(self.cat_card, arrange)

    def toggle_more(self):
        self.more_shown = not self.more_shown
        self.fill_categories(self.snapshot)
        self.refit()

    def refit(self):
        refit = getattr(self.window, "refit", None)
        if refit is not None:
            GLib.idle_add(refit, self.id)

    # --------------------------------------------------------------- clean-up --
    def fill_cleanup(self):
        m = self.result
        if m is None:
            for row in (self.temp_row, self.trash_row, self.unused_row):
                row.set_subtitle("Measuring…")
            for button in (self.temp_button, self.trash_button, self.unused_button):
                button.set_sensitive(False)
            return
        temp = m.parts["cache"] + m.parts["thumbnails"] + m.parts["apt"]
        self.temp_row.set_subtitle("%s in app caches, thumbnails and downloaded app packages" % size_words(temp))
        self.temp_button.set_sensitive(temp > 0)
        trash = m.parts["trash"]
        self.trash_row.set_subtitle("%s in the Trash" % size_words(trash) if trash else "The Trash is empty")
        self.trash_button.set_sensitive(trash > 0)
        unused = self.extras.get("downloads") or []
        if unused:
            self.unused_row.set_subtitle("%d in Downloads not changed for %d days, %s" % (
                len(unused), storage.UNUSED_DAYS, size_words(sum(p.bytes for p in unused))))
        else:
            self.unused_row.set_subtitle("Nothing in Downloads is older than %d days" % storage.UNUSED_DAYS)
        self.unused_button.set_sensitive(bool(unused))
        flatpak = self.extras.get("flatpak")
        widgets.show(self.flatpak_row, flatpak is not None)
        if flatpak is not None:
            self.flatpak_row.set_subtitle("%s of runtimes no app needs any more" % size_words(flatpak)
                                          if flatpak else "No runtime is left over")
            self.flatpak_button.set_sensitive(flatpak > 0)

    def on_temporary(self):
        self.temp_button.set_sensitive(False)

        def done(plans):
            self.temp_button.set_sensitive(True)
            if not self.on_screen:
                return
            chosen = choose_plans(self.window, "Temporary files",
                                  "Ticked items are deleted. Apps make their caches again when they need them, "
                                  "so they may start a little slower the first time.", plans, "Remove files")
            if chosen:
                self.clean(chosen)

        kiteui.run_async(lambda: storage.temporary_plan(), done, self.failed)

    def on_trash(self):
        self.trash_button.set_sensitive(False)

        def done(plan):
            self.trash_button.set_sensitive(True)
            if not self.on_screen:
                return
            items = "%d item%s" % (plan.count, "" if plan.count == 1 else "s")
            if kiteui.confirm(self.window, "Empty the Trash?", "%s (%s) will be deleted for good." % (
                    items, size_words(plan.bytes)), ok="Empty Trash", destructive=True):
                self.clean([plan])

        kiteui.run_async(storage.trash_plan, done, self.failed)

    def on_unused(self):
        folder = storage.user_folders().get("downloads")
        if not folder:
            return
        self.unused_button.set_sensitive(False)

        def done(plans):
            self.unused_button.set_sensitive(True)
            if not self.on_screen:
                return
            chosen = choose_plans(self.window, "Large or unused files",
                                  "These came to Downloads, or last changed, more than %d days ago. Tick the "
                                  "ones you no longer need: they go to the Trash." % storage.UNUSED_DAYS,
                                  plans, "Move to Trash", destructive=False)
            if chosen:
                self.clean(chosen)

        kiteui.run_async(lambda: storage.downloads_plan(folder), done, self.failed)

    def on_flatpak(self):
        size = self.extras.get("flatpak") or 0
        if not kiteui.confirm(self.window, "Remove unused app runtimes?",
                              "Runtimes no installed app uses any more (%s) are removed. Apps that need one "
                              "again download it." % size_words(size), ok="Remove", destructive=True):
            return
        self.busy(True)
        kiteui.run_async(storage.flatpak_clean, lambda r: self.cleaned([] if r[0] else [("Runtimes", r[1])]),
                         self.failed)

    def clean(self, plans):
        """Carry out the chosen PLANS off the main loop: the user's first,
        then the root step (its password question) if one was chosen."""
        self.busy(True)

        def work():
            problems = storage.run_plans(plans, trash=gio_trash)
            if any(p.needs_root for p in plans):
                ok, words = storage.clean_apt()
                if not ok:
                    problems.append(("Downloaded app packages", words or "not removed"))
            return problems

        kiteui.run_async(work, self.cleaned, self.failed)

    def cleaned(self, problems):
        self.busy(False)
        if problems:
            names = "\n".join("%s: %s" % (title, path) for title, path in problems[:8])
            more = "\n…and %d more" % (len(problems) - 8) if len(problems) > 8 else ""
            kiteui.message(self.window, "Some things were not removed", names + more, error=True)
        self.start(force=True)

    def failed(self, error):
        self.busy(False)
        kiteui.message(self.window, "That did not work", str(error), error=True)

    def busy(self, on):
        for button in (self.temp_button, self.trash_button, self.unused_button, self.flatpak_button):
            button.set_sensitive(not on)

    # ---------------------------------------------------------------- details --
    def open_category(self, key):
        self.category = key
        if key in FOLDER_KEYS:
            folder = storage.user_folders().get(key)
            if folder:
                self.open_folder(folder, [(storage.TITLES[key], folder)])
            return
        if key == "other":
            home = storage.home()
            self.open_folder(home, [(storage.TITLES[key], home)], exclude=other_excludes())
            return
        self.detail_path = None
        self.show_detail([], storage.TITLES[key])
        self.detail_open.set_visible(False)
        if key == "apps":
            self.fill_apps()
        elif key == "temp":
            self.fill_temp()
        elif key == "system":
            self.fill_system()

    def show_detail(self, trail, title):
        """The detail view with a breadcrumb: Storage › TRAIL..."""
        for child in self.crumbs.get_children():
            self.crumbs.remove(child)
        self.trail = trail
        parts = [("Storage", None)] + list(trail[:-1])
        for i, (name, path) in enumerate(parts):
            button = Gtk.Button(label=name)
            kiteui.add_class(button, "flat", "kite-crumb")
            button.get_child().set_ellipsize(Pango.EllipsizeMode.END)
            button.get_child().set_max_width_chars(18)
            kiteui.tooltip_when_cut(button.get_child())
            button.connect("clicked", lambda _b, n=i: self.crumb(n))
            self.crumbs.pack_start(button)
            self.crumbs.pack_start(kiteui.label("›", "kite-crumb-sep"))
        self.detail_title.set_text(title)
        self.crumbs.pack_start(self.detail_title)
        self.crumbs.show_all()
        self.detail_total.set_text("")
        self.detail_card.clear()
        widgets.show(self.detail_card, True)
        for child in self.detail_extra.get_children():
            self.detail_extra.remove(child)
        self.detail_note.set_text("")
        widgets.show(self.detail_note, False)
        self.detail_status.set_text("")
        widgets.show(self.detail_status, False)
        self.detail_open.set_visible(True)
        self.stack.set_visible_child_name("detail")
        self.scroll_top()
        self.refit()

    def crumb(self, index):
        if self.detail_cancel is not None:
            self.detail_cancel.set()
            self.detail_cancel = None
        if index == 0:
            self.detail_path = None
            self.stack.set_visible_child_name("overview")
            self.refit()
            return
        name, path = self.trail[index - 1]
        self.open_folder(path, self.trail[:index], exclude=self.exclude if index == 1 else ())

    def scroll_top(self):
        scroller = getattr(self.window, "built", {}).get(self.id) if self.window is not None else None
        if scroller is not None:
            adj = scroller.get_vadjustment()
            adj.set_value(adj.get_lower())

    def open_folder(self, path, trail, exclude=()):
        self.exclude = exclude if len(trail) == 1 else getattr(self, "exclude", ())
        self.detail_path = path
        self.show_detail(trail, trail[-1][0])
        self.load_folder(path)

    def load_folder(self, path):
        if self.detail_cancel is not None:
            self.detail_cancel.set()
        exclude = self.exclude if len(self.trail) == 1 else ()
        cached = self.detail_cache.get(path)
        if cached is not None:
            self.fill_folder(path, cached, done=True)
            return
        cancel = threading.Event()
        self.detail_cancel = cancel
        self.detail_status.set_text("Measuring…")
        widgets.show(self.detail_status, True)

        def post(items):
            GLib.idle_add(lambda: (self.fill_folder(path, items, done=False), False)[1])

        def work():
            try:
                items = storage.children(path, cancel=cancel, progress=post, exclude=exclude)
            except storage.Cancelled:
                return
            except Exception as e:                          # shown, never "Measuring…" for ever
                GLib.idle_add(folder_failed, str(e))
                return
            GLib.idle_add(lambda: (self.folder_done(path, items, cancel), False)[1])

        def folder_failed(error):
            if self.detail_cancel is cancel:
                self.detail_cancel = None
                self.detail_status.set_text("Could not measure: %s" % error)
            return False

        threading.Thread(target=work, daemon=True).start()

    def folder_done(self, path, items, cancel):
        self.detail_cache[path] = items
        if self.detail_cancel is cancel:
            self.detail_cancel = None
        self.fill_folder(path, items, done=True)

    def fill_folder(self, path, items, done):
        if path != self.detail_path or not self.on_screen:
            return
        total = sum(i.bytes for i in items) or 1
        self.detail_total.set_text(size_words(sum(i.bytes for i in items)) + ("" if done else "…"))
        widgets.show(self.detail_status, not done)

        def make(item):
            icon = "folder-symbolic" if item.folder else "text-x-generic-symbolic"
            return SizeRow(item.name, icon, on_activate=(lambda: self.open_folder(
                item.path, self.trail + [(item.name, item.path)])) if item.folder else None)
        shown = items[:DETAIL_ITEMS]
        rows = [(item.path, item.folder, lambda i=item: make(i)) for item in shown]
        if not items and done:
            rows = [("", None, lambda: kiteui.Row("This folder is empty"))]
        widgets.sync_rows(self.detail_card, rows)
        for row, item in zip(self.detail_card.get_children(), shown):
            row.set_size(item.bytes, item.bytes / float(total))
        hidden = len(items) - DETAIL_ITEMS
        self.detail_note.set_text("…and %d smaller items. Open in Files to see everything." % hidden
                                  if hidden > 0 else "")
        widgets.show(self.detail_note, hidden > 0)
        if done:
            self.refit()

    def open_in_files(self):
        if self.detail_path:
            storage.open_with_files(self.detail_path)

    def fill_apps(self):
        m = self.result
        if m is not None:
            self.detail_total.set_text(size_words(m.parts["apps_dpkg"] + m.parts["apps_flatpak"]))
        open_centre = kiteui.pill_button("Open App Centre", icon="view-app-grid-symbolic", compact=True)
        open_centre.connect("clicked", lambda _b: self.open_app_centre())
        open_centre.set_halign(Gtk.Align.START)
        self.detail_extra.pack_start(open_centre, False, False, 0)
        self.detail_extra.show_all()

        def done(packages):
            if self.detail_path is not None or self.category != "apps":
                return                                      # another folder or category is open by now
            self.detail_card.clear()
            total = max((size for _n, size in packages), default=1) or 1
            if m is not None and m.parts["apps_flatpak"]:
                row = SizeRow("Flatpak apps and runtimes", "package-x-generic-symbolic")
                row.set_size(m.parts["apps_flatpak"], m.parts["apps_flatpak"] / float(max(total, m.parts["apps_flatpak"])))
                self.detail_card.add_row(row)
            for name, size in packages:
                row = SizeRow(name, "package-x-generic-symbolic")
                row.set_size(size, size / float(total))
                self.detail_card.add_row(row)
            self.detail_card.show_all()
            self.detail_note.set_text("The biggest of the installed packages, by the size each says it takes. "
                                      "Remove apps in App Centre.")
            widgets.show(self.detail_note, True)
            self.refit()

        kiteui.run_async(storage.biggest_packages, done, self.failed)

    def open_app_centre(self):
        try:
            Gio.Subprocess.new(["kite-app-centre"], Gio.SubprocessFlags.NONE)
        except GLib.Error as e:
            kiteui.message(self.window, "App Centre could not be started", e.message, error=True)

    def fill_temp(self):
        m = self.result
        parts = (("trash", "Trash", "user-trash-symbolic"), ("cache", "App caches", "folder-symbolic"),
                 ("thumbnails", "Thumbnails", "image-x-generic-symbolic"),
                 ("apt", "Downloaded app packages", "package-x-generic-symbolic"))
        total = sum(m.parts[k] for k, _t, _i in parts) if m is not None else 0
        self.detail_total.set_text(size_words(total))
        for key, title, icon in parts:
            row = SizeRow(title, icon)
            size = m.parts[key] if m is not None else 0
            row.set_size(size, size / float(total or 1))
            self.detail_card.add_row(row)
        self.detail_card.show_all()
        clean = kiteui.pill_button("Clean up…", compact=True, suggested=True)
        clean.connect("clicked", lambda _b: self.on_temporary())
        clean.set_halign(Gtk.Align.START)
        self.detail_extra.pack_start(clean, False, False, 0)
        self.detail_extra.show_all()

    def fill_system(self):
        sizes = (self.snapshot or {}).get("sizes") or {}
        self.detail_total.set_text(size_words(sizes.get("system", 0)))
        swap = storage.swap_files()
        for path, size in swap:
            row = SizeRow("Swap file", "drive-harddisk-symbolic",
                          subtitle="%s: memory kept on the disk, and room to hibernate" % path)
            row.set_size(size, size / float(sizes.get("system") or size or 1))
            self.detail_card.add_row(row)
        self.detail_card.show_all()
        widgets.show(self.detail_card, bool(swap))
        self.detail_note.set_text("KiteOS itself, the swap file, logs, other accounts' files and the room the "
                                  "file system keeps for its own records: everything on the drive that is not "
                                  "in another category. It cannot be cleaned up here.")
        widgets.show(self.detail_note, True)


# ----------------------------------------------------------- off the page --
def snapshot(m):
    """What the page shows of a Measure, copied (the worker keeps adding)."""
    return {"drive": m.drive, "sizes": dict(m.categories()), "done": m.done, "files": m.files,
            "others": list(m.others)}


def gather_extras(cancel):
    """After a measure: what the clean-ups would find in Downloads, and the
    Flatpak runtimes left over (only where App Centre's tool can say)."""
    extras = {"downloads": [], "flatpak": None}
    folder = storage.user_folders().get("downloads")
    if folder:
        extras["downloads"] = storage.downloads_plan(folder, cancel=cancel)
    if storage.flatpak_available():
        extras["flatpak"] = storage.flatpak_unused_size()
    return extras


def other_excludes():
    """What "Other files in your home" leaves out: the folders that are
    categories of their own."""
    folders = list(storage.user_folders().values())
    folders += [storage.cache_home(), os.path.join(storage.data_home(), "Trash"),
                os.path.join(storage.data_home(), "flatpak")]
    return tuple(folders)


def gio_trash(path):
    from gi.repository import Gio
    Gio.File.new_for_path(path).trash(None)


def choose_plans(parent, title, text, plans, ok, destructive=True):
    """A dialog that lists PLANS with a tick each and their sizes; returns
    the ticked ones (or [] when cancelled). A plan that cannot be removed
    now (in use) is shown greyed out."""
    if not plans:
        kiteui.message(parent, title, "There is nothing to clean up here.")
        return []
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dialog.set_default_size(480, -1)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    action = dialog.add_button(ok, Gtk.ResponseType.OK)
    kiteui.add_class(action, "destructive-action" if destructive else "suggested-action")
    area = dialog.get_content_area()
    area.set_spacing(0)
    head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    for side in ("top", "start", "end"):
        getattr(head, "set_margin_" + side)(20 if side == "top" else 24)
    head.pack_start(kiteui.label(title, "kite-dialog-title", wrap=True), False, False, 0)
    words = kiteui.label(text, "kite-muted", wrap=True)
    words.set_max_width_chars(56)
    head.pack_start(words, False, False, 0)
    area.pack_start(head, False, False, 0)

    listbox = Gtk.ListBox()
    listbox.set_selection_mode(Gtk.SelectionMode.NONE)
    kiteui.add_class(listbox, "kite-card", "kite-clean-list")
    ticks = []
    total = kiteui.label("", "kite-row-title")

    def update(*_):
        chosen = [p for p, t in ticks if t.get_active()]
        total.set_text("%s selected" % size_words(sum(p.bytes for p in chosen)) if chosen else "Nothing selected")
        action.set_sensitive(bool(chosen))

    for plan in plans:
        tick = widgets.speak(Gtk.CheckButton(), plan.title)
        tick.set_active(plan.ticked and not plan.busy)
        tick.set_sensitive(not plan.busy)
        tick.set_valign(Gtk.Align.CENTER)
        tick.connect("toggled", update)
        detail = plan.detail
        if plan.when:
            detail = "Downloaded or changed %s" % when_words(plan.when)
        line = Gtk.Box(spacing=12)
        kiteui.add_class(line, "kite-row")
        line.pack_start(tick, False, False, 0)
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text_box.set_valign(Gtk.Align.CENTER)
        name = kiteui.label(plan.title, "kite-row-title", ellipsize=True)
        name.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        text_box.pack_start(name, False, False, 0)
        if detail:
            text_box.pack_start(kiteui.label(detail, "kite-row-subtitle", ellipsize=True), False, False, 0)
        line.pack_start(text_box, True, True, 0)
        line.pack_end(kiteui.label(size_words(plan.bytes), "kite-muted"), False, False, 0)
        row = Gtk.ListBoxRow()
        row.set_activatable(not plan.busy)
        row.add(line)
        row.tick = tick
        listbox.add(row)
        ticks.append((plan, tick))
    listbox.connect("row-activated", lambda _l, row: row.tick.set_active(not row.tick.get_active()))
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroller.set_propagate_natural_height(True)
    scroller.set_max_content_height(360)
    scroller.add(listbox)
    kiteui.let_go(scroller)
    for side in ("top", "start", "end"):
        getattr(scroller, "set_margin_" + side)(16 if side == "top" else 24)
    area.pack_start(scroller, True, True, 0)
    total.set_margin_start(24)
    total.set_margin_end(24)
    total.set_margin_top(12)
    total.set_margin_bottom(16)
    area.pack_start(total, False, False, 0)
    update()
    kiteui.dialog_look(dialog)
    dialog.show_all()
    answer = dialog.run()
    chosen = [p for p, t in ticks if t.get_active()] if answer == Gtk.ResponseType.OK else []
    dialog.destroy()
    return chosen
