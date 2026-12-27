"""Settings > Storage on a phone: how full the phone and its memory card are, what
takes the room, cleaning up. The measuring and the clean-ups are the laptop's
page; what is inside a category or a folder takes the page's place, and Back goes
one folder up."""
import kitemobile as km
import kiteui
from gi.repository import Gio, GLib, Gtk

from ownstorage import built_in, nothing_open

from .. import desktop, host, parts

desk = desktop.module("pages.storage")
storage = desktop.module("storage")


class _Row(desktop.Row):
    """desk.SizeRow at a finger's size: words, size, and a bar under them."""

    def __init__(self, title, icon, on_activate=None, subtitle=None):
        self.bar = kiteui.add_class(Gtk.ProgressBar(), "km-meter")
        self.bar.set_hexpand(True)
        super().__init__(title, subtitle, icon, None, on_activate)
        self.size = km.Label("", "km-row-value", use="value")
        self._value_beside_title([self.size])
        self.title.get_parent().get_parent().pack_start(self.bar, False, False, 0)
        self.bar.set_margin_top(km.SMALL)
        self.bar.set_margin_bottom(km.HAIR)
        self._two_lines(True)                       # as high as a row with two lines of words

    def set_subtitle(self, text):
        super().set_subtitle(text)
        self._two_lines(True)

    def set_size(self, n, fraction, counting=False):
        words = desk.size_words(n)
        self.size.set_text(words + "…" if counting and n else "Measuring…" if counting else words)
        self.bar.set_fraction(max(0.0, min(1.0, fraction)))
        km.set_name(self, "%s, %s" % (self.title.get_text(), words))


class _More(km.Row):
    """desk.MoreRow as a row like the others."""

    def __init__(self, on_activate):
        super().__init__("Show more", icon="pan-down-symbolic", on_activate=on_activate, chevron=False)

    def set_open(self, shown):
        self.title.set_text("Show fewer" if shown else "Show more")
        self.lead.get_children()[0].set_from_icon_name("pan-up-symbolic" if shown else "pan-down-symbolic",
                                                       Gtk.IconSize.LARGE_TOOLBAR)


class Page(desk.Page):
    def actions(self):
        return (self.again,)

    def build(self):
        desk.SizeRow, desk.MoreRow = _Row, _More    # the page asks its module for its rows
        self.laptop = super().build()       # what is not taken out of it lives on in it
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.crumbs.set_no_show_all(True)
        self.crumbs.hide()
        self.volumes, self.volume_handlers = Gio.VolumeMonitor.get(), []
        self.cards = km.Card()
        self.status.set_no_show_all(True)            # when it was measured: nobody plans by that
        self.status.hide()
        self.card_box = host.section("Memory card and USB", self.cards)
        # the phone itself, as a row like those under it; measuring again is up beside the title
        self.whole = _Row("This phone", "smartphone-symbolic", None, "…")
        host.out(self.anchors["drive"])
        first = self.anchor("drive", km.Card(self.whole))
        self.again = km.IconButton("view-refresh-symbolic", "Measure again", lambda: self.start(force=True))
        host.out(self.refresh_button)
        self.anchors["categories"].kite_section = True
        self.anchors["categories"].set_spacing(km.SMALL)
        for place, part in enumerate((first, self.card_box)):
            self.overview.pack_start(part, False, False, 0)
            self.overview.reorder_child(part, place)
        self.anchor("card", self.card_box)
        return self.stack

    rows = desk.Page.rows + (("card", "Memory card", "sd card usb eject"),)

    def shown(self):
        for signal in ("mount-added", "mount-removed", "volume-added", "volume-removed"):
            self.volume_handlers.append(self.volumes.connect(signal, lambda *_: self.fill_cards()))
        self.fill_cards()
        super().shown()

    def hidden(self):
        for handler in self.volume_handlers:
            self.volumes.disconnect(handler)
        self.volume_handlers = []
        super().hidden()

    def show_snapshot(self, snap):
        super().show_snapshot(snap)
        total, used, free = snap["drive"]
        self.whole.set_size(used, used / float(total) if total else 0.0)
        self.whole.size.set_text("%s used" % desk.size_words(used) if total else "")
        self.whole.set_subtitle("%s free of %s" % (desk.size_words(free), desk.size_words(total)) if total else
                                "The storage could not be read")
        km.set_name(self.whole, "This phone, %s, %s" % (self.whole.size.get_text(), self.whole.subtitle.get_text()))

    # -- the memory card
    def fill_drives(self, others):
        """In a card of their own, with what can be done with them."""

    def fill_cards(self):
        self.cards.clear()
        found = False
        for volume in self.volumes.get_volumes():
            drive = volume.get_drive()
            if drive is not None and not (drive.is_media_removable() or drive.is_removable()) or built_in(volume):
                continue
            found = True
            mount = volume.get_mount()
            row = self.cards.add_row(km.Row(volume.get_name(), "Not in use" if mount is None else "", value="",
                                            icon="media-flash-symbolic", menu=lambda v=volume: self.card_menu(v),
                                            on_activate=lambda v=volume: self.card_menu(v), chevron=False))
            if mount is not None:
                mount.get_root().query_filesystem_info_async("filesystem::*", GLib.PRIORITY_DEFAULT, None, self.sized, row)
        for drive in self.volumes.get_connected_drives():
            if drive.is_media_removable() and drive.has_media() and not drive.get_volumes() and not built_in(drive):
                found = True
                self.cards.add_row(km.Row(drive.get_name(), "The phone cannot read what is on it. App Centre can erase it and set it up",
                                          icon="media-flash-symbolic", lines=4, on_activate=self.open_app_centre))
        if not found:
            self.cards.add_row(km.Row("No memory card", parts.about("card", "One that you put in shows here"),
                                      icon="media-flash-symbolic"))
        self.cards.show_all()

    @staticmethod
    def sized(file, result, row):
        try:
            info = file.query_filesystem_info_finish(result)
        except GLib.Error:
            return
        total = info.get_attribute_uint64("filesystem::size")
        free = info.get_attribute_uint64("filesystem::free")
        if row.get_parent() is not None and total:
            row.set_subtitle("%s free of %s" % (desk.size_words(free), desk.size_words(total)))

    def card_menu(self, volume):
        mount = volume.get_mount()
        actions = []
        if mount is not None:
            actions = [("folder-open-symbolic", "Open in Files", lambda: storage.open_with_files(mount.get_root().get_path())),
                       ("view-app-grid-symbolic", "Keep apps on it", self.open_app_centre),
                       ("media-eject-symbolic", "Take out safely", lambda: self.eject(mount))]
        elif volume.can_mount():
            actions = [("media-playback-start-symbolic", "Use it", lambda: self.mount(volume))]
        km.ActionSheet(self.window, volume.get_name(), actions).open()

    def open_app_centre(self):
        try:
            GLib.spawn_async(["kite-app-centre", "--page", "storage"], flags=GLib.SpawnFlags.SEARCH_PATH)
        except GLib.Error as e:
            self.window.snack("App Centre did not start: %s" % e.message)

    def mount(self, volume):
        def done(which, result):
            try:
                which.mount_finish(result)
            except GLib.Error as e:
                self.window.snack("The card could not be opened: %s" % e.message)
        volume.mount(Gio.MountMountFlags.NONE, Gio.MountOperation(), None, done)

    def eject(self, mount):
        drive = mount.get_drive()

        def done(which, result, ending):
            try:
                getattr(which, ending)(result)
            except GLib.Error as e:
                if not nothing_open(drive):
                    self.window.snack("Something is still using it." if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.BUSY) else
                                      "It cannot be taken out yet: %s" % e.message)
                    return
            self.window.snack("You can take it out now")
        if mount.can_eject():
            mount.eject_with_operation(Gio.MountUnmountFlags.NONE, None, None, done, "eject_with_operation_finish")
        else:
            mount.unmount_with_operation(Gio.MountUnmountFlags.NONE, None, None, done, "unmount_with_operation_finish")

    # -- inside a category
    def show_detail(self, trail, title):
        deeper = self.stack.get_visible_child_name() != "detail" or len(trail) > getattr(self, "depth", 0)
        self.depth = len(trail)
        self.window.kite_phone.motion.page("push" if deeper else "pop")
        super().show_detail(trail, title)
        self.host.set_title(title)
        self.host.quiet_back = True
        self.window.back_changed()
        self.host.to_top()

    def on_back(self):
        if self.stack.get_visible_child_name() != "detail":
            return False
        self.crumb(max(0, len(self.trail) - 1))
        if self.stack.get_visible_child_name() != "detail":
            self.window.kite_phone.motion.page("pop")
            self.depth = 0
            self.host.set_title("Storage")
            self.host.quiet_back = False
            self.window.back_changed()
            self.host.to_top()
        return True

    def refit(self, *_):
        self.window.refit()

    def scroll_top(self):
        self.host.to_top()
