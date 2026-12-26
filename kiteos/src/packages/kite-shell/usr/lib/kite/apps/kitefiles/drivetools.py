"""Drive tools in Files (owner, 2026-12-09: it lives in Files): Format…
(the whole drive), Partitions… (a bar of the layout; new, format, resize
and delete a partition), Format partition…, Check and repair, Eject and
Properties, from the right-click menu of a drive in the side bar and in
Computer.

Everything goes through UDisks (udisks.py). Whether a drive may be changed
at all is udisks.drive_access(), asked again right before anything is
changed: a removable drive needs a plain confirmation; an internal disk
with nothing in use needs its name typed for anything destructive, and
UDisks asks for the administrator password; the system's own disk only
ever gets Properties. What a file system type supports (resize, check,
format) is the UDisks Manager's own answer (Client.caps), never a guess.
The slow part runs as a job card at the bottom of the window (jobs.py) on
a worker thread; UDisks' own job progress (an erase) comes from its
signals. Nothing is polled.

A place is given as WHERE = (mount path, device, block object path), any
of them None: what locate() reads from a Gio object, or a block the side
bar got from UDisks."""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import names, udisks  # noqa: E402
from .dialogs import _dialog, _enter_submits  # noqa: E402

LABELS = {"format": "Format drive…", "partitions": "Partitions…", "format-partition": "Format partition…",
          "check": "Check and repair", "properties": "Properties"}


def locate(obj):
    """WHERE of a Gio.Mount, Gio.Volume or Gio.Drive."""
    path = dev = None
    if isinstance(obj, Gio.Mount):
        path = obj.get_root().get_path()
        volume = obj.get_volume()
        if volume is not None:
            dev = volume.get_identifier("unix-device")
    elif isinstance(obj, Gio.Volume):
        dev = obj.get_identifier("unix-device")
        mount = obj.get_mount()
        if mount is not None:
            path = mount.get_root().get_path()
    elif isinstance(obj, Gio.Drive):
        dev = obj.get_identifier("unix-device")
    return path, dev, None


def _where(where):
    where = tuple(where) + (None,) * (3 - len(where))
    return where[:3]


def _state(where):
    """(client, snapshot, block, drive); snapshot None while UDisks is not known."""
    client = udisks.Client.current()
    objs = client.snapshot() if client is not None else None
    if not objs:
        return client, None, None, None
    path, dev, block = _where(where)
    block, drive = udisks.resolve(objs, path, dev, block)
    return client, objs, block, drive


def actions_for(where):
    """[(label, action)] for a drive's right-click menu (none when UDisks
    does not know it, or is not ready yet)."""
    client, objs, block, drive = _state(where)
    if objs is None:
        return []
    acts = udisks.menu_actions(objs, block, drive, udisks.system_device_numbers(), client.caps)
    return [(LABELS[a], a) for a in acts]


def act(window, action, where):
    {"format": format_drive, "partitions": partitions, "format-partition": format_partition,
     "check": check_drive, "properties": properties}[action](window, where)


# ------------------------------------------------------------ eject ------

def eject(window, obj):
    """Eject a Gio.Mount (the window's own way), Gio.Volume or Gio.Drive."""
    if isinstance(obj, Gio.Mount):
        window._eject(obj)
        return
    op = Gtk.MountOperation(parent=window)
    name = obj.get_name()

    def done(o, result, how):
        try:
            getattr(o, how + "_finish")(result)
            window.status.set_text("“%s” can be removed now" % name)
        except GLib.Error as e:
            kiteui.message(window, "Could not eject “%s”" % name, e.message, error=True)
    if isinstance(obj, Gio.Drive) and not obj.can_eject() and obj.can_stop():
        obj.stop(Gio.MountUnmountFlags.NONE, op, None, done, "stop")
    else:
        obj.eject_with_operation(Gio.MountUnmountFlags.NONE, op, None, done, "eject_with_operation")


def can_eject(obj):
    if isinstance(obj, (Gio.Mount, Gio.Volume)):
        return obj.can_eject()
    if isinstance(obj, Gio.Drive):
        return obj.can_eject() or obj.can_stop()
    return False


def gio_drive_for(dev):
    """The Gio.Drive whose device is DEV (/dev/sda), for Eject."""
    for d in Gio.VolumeMonitor.get().get_connected_drives():
        if d.get_identifier("unix-device") == dev:
            return d
    return None


def open_block(window, block, on_open):
    """Open (mount) a file system GVfs does not list (an internal disk's
    partition): UDisks mounts it, asking for a password if it must, off the
    main loop. ON_OPEN(path) after."""
    def done(bus_, result):
        try:
            (point,) = bus_.call_finish(result).unpack()
        except GLib.Error as e:
            kiteui.message(window, "Could not open it", udisks.explain_error(e.message), error=True)
            return
        on_open(point)
    Gio.bus_get(Gio.BusType.SYSTEM, None,
                lambda _s, r: Gio.bus_get_finish(r).call(
                    udisks.NAME, block, udisks.FS, "Mount", udisks._variant("(a{sv})", (udisks.opts(),)),
                    GLib.VariantType.new("(s)"), Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION, -1, None,
                    done))


# ------------------------------------------------------- devices list ---

class Item:
    """One thing on a drive for the side bar and Computer: the udisks.Volume
    INFO, the Gio.Mount / Gio.Volume GVfs has for it (either may be None),
    TITLE, PATH (where it is open, else None), WHERE (for the drive tools),
    ICON (a symbolic icon name)."""

    def __init__(self, info, title, mount, gvolume, where, icon):
        self.info, self.title, self.mount, self.gvolume = info, title, mount, gvolume
        self.where, self.icon = where, icon
        self.path = info.mount or (mount.get_root().get_path() if mount is not None else None)

    @property
    def reason(self):
        if self.path:
            return ""
        return self.info.reason or "Not open"


def drive_icon(objs, drive):
    if udisks.prop(objs, drive, udisks.DRIVE, "ConnectionBus") == "sdio":
        return "media-flash-symbolic"
    return "drive-removable-media-symbolic" if udisks.removable(objs, drive) else "drive-harddisk-symbolic"


def pair(objs, mounts, volumes, system_devices):
    """The drives UDisks knows (not the system's own: that is "File system"),
    each with its Items matched to GVfs' mounts and volumes:
    ([(DriveNode, [Item], gio_drive)], mounts left, volumes left). The ones
    left are not on a local drive (phones, network places, disc images)."""
    by_path, by_dev = {}, {}
    for m in mounts:
        path = m.get_root().get_path()
        if path:
            by_path[path] = m
    for v in volumes:
        dev = v.get_identifier("unix-device")
        if dev:
            by_dev[dev] = v
    used_m, used_v, groups = set(), set(), []
    for node in udisks.drive_tree(objs, system_devices):
        if node.system:
            for v in node.volumes:            # the system disk's own mounts are not listed again
                m = by_path.get(v.mount)
                if m is not None:
                    used_m.add(m)
            continue
        icon = drive_icon(objs, node.drive)
        items = []
        for v in node.volumes:
            mount = by_path.get(v.mount) if v.mount else None
            gvol = by_dev.get(udisks.device(objs, v.block)) or by_dev.get(udisks.device(objs, v.fs))
            if gvol is not None and mount is None and gvol.get_mount() is not None:
                mount = gvol.get_mount()
            for x, used in ((mount, used_m), (gvol, used_v)):
                if x is not None:
                    used.add(x)
            title = node.title if node.single else v.title
            if mount is not None and node.single is False:
                title = mount.get_name() or title
            items.append(Item(v, title, mount, gvol, (v.mount, udisks.device(objs, v.block), v.block), icon))
        groups.append((node, items, gio_drive_for(udisks.device(objs, udisks.whole_disk(objs, node.drive)))))
    return groups, [m for m in mounts if m not in used_m], [v for v in volumes if v not in used_v]


# --------------------------------------------------------- confirming ----

def _access(window, objs, drive, what):
    """drive_access, with the refusal said; the access or None."""
    access, why = udisks.drive_access(objs, drive, udisks.system_device_numbers())
    if access is None:
        kiteui.message(window, "Files will not %s this drive" % what, why, error=True)
    return access


def confirm(window, objs, drive, access, title, text, ok):
    """A destructive question. A removable drive: Cancel or OK. An internal
    disk: its name must be typed first, and UDisks will ask for the
    administrator password after."""
    if access != "internal":
        return kiteui.confirm(window, title, text, ok=ok, destructive=True)
    name = udisks.drive_words(objs, drive)
    d, area = _dialog(window, title, 460)
    area.pack_start(kiteui.label(title, "kite-title", "small", wrap=True), False, False, 0)
    area.pack_start(kiteui.label(text, wrap=True), False, False, 0)
    area.pack_start(kiteui.label("This is an internal disk. To go on, type its name: %s" % name, wrap=True,
                                 selectable=True), False, False, 0)
    entry = Gtk.Entry()
    kiteui.add_class(entry, "kite-field")
    entry.set_placeholder_text(name)
    area.pack_start(entry, False, False, 0)
    area.pack_start(kiteui.label("KiteOS will ask for the administrator password next.", "kite-muted",
                                 "kite-small", wrap=True), False, False, 0)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    button = d.add_button(ok, Gtk.ResponseType.OK)
    kiteui.add_class(button, "destructive-action")
    button.set_sensitive(False)
    entry.connect("changed", lambda e: button.set_sensitive(udisks.typed_name_matches(name, e.get_text())))
    _enter_submits(entry, d, button)
    d.set_default_response(Gtk.ResponseType.CANCEL)
    d.show_all()
    entry.grab_focus()
    r = d.run()
    typed = entry.get_text()
    d.destroy()
    return r == Gtk.ResponseType.OK and udisks.typed_name_matches(name, typed)


def _all_mount_points(objs, blocks):
    return [m for p in blocks for m in udisks.mount_points(objs, p)]


def _again(window, where, drive, what):
    """Snapshot again right before changing anything: the drive may have
    changed while the dialogs were open. (client, objs, block, access) or None."""
    client, objs, block, drive2 = _state(where)
    if objs is None or drive2 != drive:
        kiteui.message(window, "The drive is not there any more", "Nothing was changed.", error=True)
        return None
    access = _access(window, objs, drive, what)
    if access is None:
        return None
    return client, objs, block, access


def _run(window, client, blocks, title, verb, work, finished, icon="drive-removable-media-symbolic", after=None):
    """WORK(bus, cancel, progress) as a job card; FINISHED(result) after it
    worked (failures are shown by the job card's own message); AFTER() in
    any case."""
    progress = udisks.Progress()
    watch = udisks.JobWatch(client, blocks, progress)

    def stop():
        if not watch.cancel():
            progress.stopping = True

    cancel = udisks.Cancel(stop)

    def job(cancel_):
        return work(udisks.Client.bus(), cancel_, progress)

    def done(result, error):
        watch.stop()
        if error is None:
            finished(result)
        if after is not None:
            after()
    window.jobs.task(title, icon, verb, job, progress, cancel, done)


def _steps_job(window, client, objs, blocks, title, verb, steps, finished, after=None):
    """Run STEPS as a job; True (a job started, AFTER() follows it)."""
    window.leave_paths(_all_mount_points(objs, blocks))
    _run(window, client, blocks, title, verb,
         lambda bus, cancel, progress: udisks.run_steps(bus, steps, cancel, progress), finished, after=after)
    return True


def _missing(window, objs, drive):
    if objs is None or drive is None:
        kiteui.message(window, "Files cannot find this drive", "Plug it in again and try once more.", error=True)
        return True
    return False


def _write_protected(window, objs, block):
    if udisks.prop(objs, block, udisks.BLOCK, "ReadOnly"):
        kiteui.message(window, "The drive is write-protected",
                       "Slide its lock switch (SD cards have one on the side) and try again.", error=True)
        return True
    return False


# -------------------------------------------------------------- format ---

def format_drive(window, where, after=None):
    client, objs, _block, drive = _state(where)
    if _missing(window, objs, drive):
        return
    access = _access(window, objs, drive, "format")
    whole = udisks.whole_disk(objs, drive) if access else None
    if access is None or _write_protected(window, objs, whole):
        return
    answer = FormatDialog(window, objs, drive, client.caps).ask()
    if answer is None:
        return
    fstype, label, erase = answer
    size = udisks.prop(objs, whole, udisks.BLOCK, "Size", 0)
    name = udisks.drive_title(objs, drive)
    if not confirm(window, objs, drive, access, "Format “%s”?" % name,
                   "Everything on “%s” (%s) will be deleted: every file and partition on it. "
                   "This cannot be undone." % (name, names.format_size(size)), "Format"):
        return
    again = _again(window, where, drive, "format")
    if again is None:
        return
    client, objs, _block, access = again
    steps = udisks.format_steps(objs, drive, fstype, label, erase, remount=access == "removable")
    new_name = udisks.clean_label(fstype, label) or name
    return _steps_job(window, client, objs, udisks.blocks_of_drive(objs, drive), "Formatting “%s”" % name,
               "format “%s”" % name, steps,
               lambda point: window.status.set_text("“%s” is formatted and ready" % new_name if point else
                                                    "“%s” is formatted" % new_name), after)


def format_partition(window, where, after=None):
    client, objs, block, drive = _state(where)
    if _missing(window, objs, drive) or block is None:
        return
    access = _access(window, objs, drive, "format")
    if access is None or _write_protected(window, objs, block):
        return
    block = _partition_of(objs, block)
    answer = FormatDialog(window, objs, drive, client.caps, partition=block).ask()
    if answer is None:
        return
    fstype, label, erase = answer
    name = _partition_name(objs, block)
    if not confirm(window, objs, drive, access, "Format %s?" % name,
                   "Everything on %s (%s) will be deleted. The rest of the drive is left as it is. "
                   "This cannot be undone." % (name, names.format_size(udisks.prop(objs, block, udisks.BLOCK,
                                                                                    "Size", 0))), "Format"):
        return
    again = _again(window, (None, None, block), drive, "format")
    if again is None:
        return
    client, objs, _b, access = again
    was_open = bool(_all_mount_points(objs, udisks.subtree(objs, block)))
    steps = udisks.format_partition_steps(objs, block, fstype, label, erase,
                                          remount=access == "removable" or was_open)
    return _steps_job(window, client, objs, udisks.subtree(objs, block), "Formatting %s" % name,
                      "format %s" % name, steps, lambda _p: window.status.set_text("%s is formatted" % _cap(name)),
                      after)


def _partition_of(objs, block):
    """The partition itself when BLOCK is what was unlocked from it."""
    backing = udisks.prop(objs, block, udisks.BLOCK, "CryptoBackingDevice", udisks.NO_OBJECT)
    return backing if backing and backing != udisks.NO_OBJECT and backing in objs else block


def _cap(words):
    return words[:1].upper() + words[1:]


def _partition_name(objs, block):
    label = udisks.prop(objs, block, udisks.BLOCK, "IdLabel", "")
    number = udisks.prop(objs, block, udisks.PART, "Number", 0)
    if label:
        return "“%s”" % label
    return "partition %d" % number if number else "the partition"


class FormatDialog:
    """Name, type (with what each is good for), erase first; ask() returns
    (fstype, label, erase) or None. PARTITION: format just that partition."""

    def __init__(self, parent, objs, drive, caps=None, partition=None):
        self.objs, self.drive, self.partition = objs, drive, partition
        whole = udisks.whole_disk(objs, drive)
        target = partition or whole
        self.size = udisks.prop(objs, target, udisks.BLOCK, "Size", 0)
        title = _partition_name(objs, partition) if partition else "“%s”" % udisks.drive_title(objs, drive)
        d, area = _dialog(parent, "Format", 480)
        self.dialog = d
        area.pack_start(kiteui.label("Format %s" % title, "kite-title", "small", wrap=True), False, False, 0)

        card = kiteui.Card()
        bus = udisks.prop(objs, drive, udisks.DRIVE, "ConnectionBus")
        card.add_row(kiteui.Row(udisks.drive_words(objs, drive), "%s · %s" % (
            names.format_size(udisks.prop(objs, whole, udisks.BLOCK, "Size", 0)),
            udisks.connection_words(objs, drive)),
            icon="media-flash-symbolic" if bus == "sdio" else "drive-removable-media-symbolic"))
        if partition:
            v = udisks.volume_of(objs, partition)
            card.add_row(kiteui.Row("This partition", "%s · %s" % (names.format_size(self.size),
                                                                    v.reason or v.title)))
        else:
            now = udisks.contents_words(objs, drive)
            card.add_row(kiteui.Row("On it now", ", ".join(now) if now else "Nothing Files can read"))
        area.pack_start(card, False, False, 0)

        area.pack_start(kiteui.section_label("Name"), False, False, 0)
        start = udisks.prop(objs, partition, udisks.BLOCK, "IdLabel", "") if partition else \
            udisks.default_label(objs, drive)
        self.entry = Gtk.Entry(text=start or "", activates_default=True)
        kiteui.add_class(self.entry, "kite-field")
        area.pack_start(self.entry, False, False, 0)
        self.hint = kiteui.label("", "kite-muted", "kite-small", wrap=True)
        area.pack_start(self.hint, False, False, 0)

        area.pack_start(kiteui.section_label("Type"), False, False, 0)
        group = None
        self.radios = {}
        types = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        table = udisks.prop(objs, whole, udisks.PTABLE, "Type", "") if partition else ""
        for fstype in udisks.FS_TYPES:
            radio = Gtk.RadioButton.new_with_label_from_widget(group, udisks.FS_NAMES[fstype])
            group = group or radio
            help_text = udisks.FS_HELP[fstype]
            if udisks.supported(caps, fstype, "format") is False:
                radio.set_sensitive(False)
                help_text = "Cannot be made here: %s is not installed" % udisks.missing_tool(caps, fstype, "format")
            elif fstype == "vfat" and not udisks.fat32_fits(self.size):
                radio.set_sensitive(False)
                help_text = "Not for drives over 2 TB"
            helper = kiteui.label(help_text, "kite-muted", "kite-small", wrap=True)
            helper.set_margin_start(26)
            types.pack_start(radio, False, False, 0)
            types.pack_start(helper, False, False, 0)
            radio.connect("toggled", self._changed)
            self.radios[fstype] = radio
        area.pack_start(types, False, False, 0)
        self.plan = kiteui.label("", "kite-muted", "kite-small", wrap=True)
        if partition and table:
            self.plan.set_text("The partition stays where it is on its %s drive; only what is on it changes."
                               % {"dos": "MBR", "gpt": "GPT"}.get(table, table))
        area.pack_start(self.plan, False, False, 0)

        self.erase = Gtk.CheckButton(label="Erase everything first (slow)")
        area.pack_start(self.erase, False, False, 0)
        erase_help = kiteui.label("Writes zeros over the whole %s, so nothing on it can be recovered. "
                                  "A big drive can take an hour or more." % ("partition" if partition else "drive"),
                                  "kite-muted", "kite-small", wrap=True)
        erase_help.set_margin_start(26)
        area.pack_start(erase_help, False, False, 0)

        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.ok = d.add_button("Format…", Gtk.ResponseType.OK)
        kiteui.add_class(self.ok, "destructive-action")
        d.set_default_response(Gtk.ResponseType.CANCEL)
        _enter_submits(self.entry, d, self.ok)
        self.entry.connect("changed", self._changed)
        for fstype in udisks.FS_TYPES:
            if self.radios[fstype].get_sensitive():
                self.radios[fstype].set_active(True)
                break
        self._changed()

    def fstype(self):
        for fstype, radio in self.radios.items():
            if radio.get_active():
                return fstype
        return "exfat"

    def _changed(self, *_):
        fstype = self.fstype()
        text = self.entry.get_text()
        why = udisks.label_problem(fstype, text)
        usable = why is None and self.radios[fstype].get_sensitive()
        if why is None and fstype == "vfat" and text != text.upper():
            why = "FAT32 keeps names in capitals: it will be “%s”." % udisks.clean_label(fstype, text)
        self.ok.set_sensitive(usable)
        self.hint.set_text(why or "")
        self.hint.set_visible(bool(why))
        if not self.partition:
            self.plan.set_text(udisks.plan_words(fstype, self.size))

    def ask(self):
        self.dialog.show_all()
        self._changed()
        self.entry.grab_focus()
        r = self.dialog.run()
        result = (self.fstype(), self.entry.get_text(), self.erase.get_active())
        self.dialog.destroy()
        if r != Gtk.ResponseType.OK or udisks.label_problem(result[0], result[1]) is not None:
            return None
        return result


# ---------------------------------------------------------- partitions ---

def partitions(window, where):
    _client, objs, _block, drive = _state(where)
    if _missing(window, objs, drive):
        return
    if _access(window, objs, drive, "change the partitions of") is None:
        return
    PartitionsDialog(window, drive).present()


COLOURS = {"open": (0.21, 0.52, 0.89), "closed": (0.36, 0.62, 0.92), "locked": (0.55, 0.45, 0.80),
           "swap": (0.85, 0.55, 0.25), "unknown": (0.55, 0.58, 0.62), "member": (0.55, 0.58, 0.62),
           "blank": (0.55, 0.58, 0.62)}


class PartitionsDialog(Gtk.Dialog):
    """The drive's layout as a bar (partitions in colour, free space grey),
    the same as a list below it, and what can be done with the chosen one:
    New partition…, Format…, Resize…, Delete…, and Format whole drive….
    A button that cannot be used says why underneath. It follows UDisks'
    signals while open (the shared client's listeners) and closes when the
    drive goes."""

    def __init__(self, window, drive):
        super().__init__(transient_for=window, modal=False, title="Partitions")
        self.files, self.drive = window, drive
        self.client = udisks.Client.current()
        self.objs = None
        self.segments = []
        self.selected = None             # (block) or ("free", offset)
        self.busy = False
        self.source = 0
        kiteui.add_class(self, "kite-files-dialog")
        kiteui.dialog_look(self)
        self.set_default_size(560, -1)
        self.set_resizable(False)
        area = self.get_content_area()
        area.set_spacing(12)
        for m in ("top", "bottom", "start", "end"):
            getattr(area, "set_margin_" + m)(18)
        self.title_label = kiteui.label("", "kite-title", "small", wrap=True)
        area.pack_start(self.title_label, False, False, 0)
        self.sub = kiteui.label("", "kite-muted")
        area.pack_start(self.sub, False, False, 0)
        self.bar = Gtk.DrawingArea()
        self.bar.set_size_request(-1, 40)
        self.bar.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.bar.connect("draw", self._draw)
        self.bar.connect("button-press-event", self._bar_pressed)
        area.pack_start(self.bar, False, False, 0)
        self.list = Gtk.ListBox()
        self.list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        kiteui.add_class(self.list, "kite-card")
        self.list.connect("row-selected", self._row_selected)
        area.pack_start(self.list, False, False, 0)
        buttons = Gtk.Box(spacing=8)
        self.b_new = kiteui.pill_button("New partition…")
        self.b_format = kiteui.pill_button("Format…")
        self.b_resize = kiteui.pill_button("Resize…")
        self.b_delete = kiteui.pill_button("Delete…", destructive=True)
        for b, cb in ((self.b_new, self._new), (self.b_format, self._format), (self.b_resize, self._resize),
                      (self.b_delete, self._delete)):
            b.connect("clicked", lambda *_a, cb=cb: cb())
            buttons.pack_start(b, False, False, 0)
        area.pack_start(buttons, False, False, 0)
        self.why = kiteui.label("", "kite-muted", "kite-small", wrap=True)
        area.pack_start(self.why, False, False, 0)
        whole = kiteui.pill_button("Format whole drive…", destructive=True, flat=True)
        whole.connect("clicked", lambda *_: self._run(lambda after: format_drive(
            self.files, (None, None, udisks.whole_disk(self.objs, self.drive)), after)))
        area.pack_start(whole, False, False, 0)
        close = self.add_button("Close", Gtk.ResponseType.CLOSE)
        kiteui.add_class(close, "suggested-action")
        self.connect("response", lambda *_: self.destroy())
        self.connect("destroy", self._destroyed)
        if self.client is not None:
            self.client.listen(self._queue)
        self.refresh()
        self.show_all()

    def _destroyed(self, *_):
        if self.client is not None:
            self.client.unlisten(self._queue)
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0

    def _queue(self):
        if not self.source:
            self.source = GLib.timeout_add(250, self._refresh_now)

    def _refresh_now(self):
        self.source = 0
        self.refresh()
        return False

    def refresh(self):
        objs = self.client.snapshot() if self.client is not None else None
        if not objs or self.drive not in objs or udisks.whole_disk(objs, self.drive) is None:
            self.destroy()
            return
        self.objs = objs
        whole = udisks.whole_disk(objs, self.drive)
        self.table = udisks.prop(objs, whole, udisks.PTABLE, "Type", "")
        self.size = udisks.prop(objs, whole, udisks.BLOCK, "Size", 0)
        self.access, _why = udisks.drive_access(objs, self.drive, udisks.system_device_numbers())
        self.title_label.set_text("Partitions on %s" % udisks.drive_words(objs, self.drive))
        self.sub.set_text(" · ".join(x for x in (names.format_size(self.size),
                                                 udisks.connection_words(objs, self.drive),
                                                 {"dos": "MBR", "gpt": "GPT"}.get(self.table, "No partition table"))
                                     if x))
        self.segments = udisks.layout(objs, self.drive) if self.table else []
        keep = self.selected
        for child in self.list.get_children():
            self.list.remove(child)
        select = None
        for seg in self.segments:
            row = Gtk.ListBoxRow()
            row.segment = seg
            box = Gtk.Box(spacing=12)
            kiteui.add_class(box, "kite-row")
            if seg.free:
                title, sub = "Free space", names.format_size(seg.size)
            else:
                v = udisks.volume_of(objs, seg.block)
                number = udisks.prop(objs, seg.block, udisks.PART, "Number", 0)
                title = "Partition %d" % number
                label = udisks.prop(objs, seg.block, udisks.BLOCK, "IdLabel", "")
                kind = udisks.prop(objs, seg.block, udisks.BLOCK, "IdType", "")
                bits = [names.format_size(seg.size)]
                if label:
                    bits.append("“%s”" % label)
                if kind:
                    bits.append(udisks.FS_NAMES.get(kind, kind))
                bits.append("open at %s" % v.mount if v.mount else v.reason or "not open")
                sub = " · ".join(bits)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            col.pack_start(kiteui.label(title, "kite-row-title"), False, False, 0)
            col.pack_start(kiteui.label(sub, "kite-row-subtitle", wrap=True), False, False, 0)
            box.pack_start(col, True, True, 0)
            row.add(box)
            self.list.add(row)
            key = ("free", seg.offset) if seg.free else seg.block
            if key == keep:
                select = row
        self.list.show_all()
        if select is None and self.list.get_row_at_index(0) is not None:
            select = self.list.get_row_at_index(0)
        if select is not None:
            self.list.select_row(select)
        else:
            self._update_buttons()
        self.bar.queue_draw()

    def _segment(self):
        row = self.list.get_selected_row()
        return row.segment if row is not None else None

    def _row_selected(self, _l, row):
        seg = row.segment if row is not None else None
        self.selected = (("free", seg.offset) if seg.free else seg.block) if seg is not None else None
        self._update_buttons()
        self.bar.queue_draw()

    def _update_buttons(self):
        seg = self._segment()
        objs = self.objs
        reasons = []
        new_ok = fmt_ok = resize_ok = delete_ok = False
        if self.busy:
            reasons.append("Wait for the drive to finish.")
        elif self.access is None:
            reasons.append(udisks.drive_access(objs, self.drive, udisks.system_device_numbers())[1])
        elif not self.table:
            reasons.append("This drive has no partition table: use Format whole drive.")
        elif seg is None:
            pass
        elif seg.free:
            new_ok, why = udisks.can_create(objs, self.drive, seg)
            if why:
                reasons.append(why)
        else:
            container = udisks.prop(objs, seg.block, udisks.PART, "IsContainer")
            fmt_ok = not container
            delete_ok = True
            resize_ok, why = udisks.resize_support(objs, seg.block, self.client.caps)
            if resize_ok:
                low, high = udisks.resize_limits(objs, self.drive, seg.block, self.client.caps)
                if low >= high:
                    resize_ok, why = False, "There is no room to make it bigger, and it cannot shrink."
            if why:
                reasons.append("Resize: " + why)
        self.b_new.set_sensitive(new_ok)
        self.b_format.set_sensitive(fmt_ok)
        self.b_resize.set_sensitive(resize_ok)
        self.b_delete.set_sensitive(delete_ok)
        self.why.set_text(" ".join(reasons))
        self.why.set_visible(bool(reasons))

    # the bar
    def _rects(self, width):
        total = float(self.size or 1)
        out = []
        for seg in self.segments:
            if udisks.prop(self.objs, seg.block, udisks.PART, "IsContained"):
                continue
            x = seg.offset / total * width
            w = max(3.0, seg.size / total * width)
            out.append((seg, x, w))
        return out

    def _draw(self, widget, cr):
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.15)
        cr.rectangle(0, 0, width, height)
        cr.fill()
        for seg, x, w in self._rects(width):
            if seg.free:
                cr.set_source_rgba(0.5, 0.5, 0.5, 0.3)
            else:
                state = udisks.volume_of(self.objs, seg.block).state
                cr.set_source_rgb(*COLOURS.get(state, COLOURS["unknown"]))
            cr.rectangle(x + 1, 1, max(1.0, w - 2), height - 2)
            cr.fill()
            key = ("free", seg.offset) if seg.free else seg.block
            if key == self.selected:
                fg = widget.get_style_context().get_color(widget.get_state_flags())      # seen in dark mode too
                cr.set_source_rgb(fg.red, fg.green, fg.blue)
                cr.set_line_width(2)
                cr.rectangle(x + 1, 1, max(1.0, w - 2), height - 2)
                cr.stroke()
        return False

    def _bar_pressed(self, widget, event):
        for seg, x, w in self._rects(widget.get_allocated_width()):
            if x <= event.x < x + w:
                for row in self.list.get_children():
                    if row.segment is seg:
                        self.list.select_row(row)
                return True
        return False

    # the actions
    def _run(self, start):
        """START(after): an action that returns True when it began a job
        (AFTER() then follows it); the buttons wait until it has finished."""
        self.busy = True
        self._update_buttons()

        def after():
            self.busy = False
            if self.get_realized():
                self.refresh()
        started = False
        try:
            started = start(after)
        finally:
            if not started:            # asked and cancelled, or refused: nothing runs
                self.busy = False
                if self.get_realized():
                    self._update_buttons()

    def _new(self):
        seg = self._segment()
        if seg is None or not seg.free:
            return
        self._run(lambda after: new_partition(self.files, self.drive, seg, after))

    def _format(self):
        seg = self._segment()
        if seg is not None and not seg.free:
            self._run(lambda after: format_partition(self.files, (None, None, seg.block), after))

    def _resize(self):
        seg = self._segment()
        if seg is not None and not seg.free:
            self._run(lambda after: resize_partition(self.files, self.drive, seg.block, after))

    def _delete(self):
        seg = self._segment()
        if seg is not None and not seg.free:
            self._run(lambda after: delete_partition(self.files, self.drive, seg.block, after))


def _size_field(low, high, value):
    """A size in MB (1,000,000 bytes, as Files writes sizes)."""
    adj = Gtk.Adjustment(value=value / 1e6, lower=low / 1e6, upper=high / 1e6, step_increment=1,
                         page_increment=1000)
    spin = Gtk.SpinButton(adjustment=adj, digits=0, numeric=True)
    spin.set_hexpand(False)
    return spin


def new_partition(window, drive, segment, after=None):
    client = udisks.Client.current()
    objs = client.snapshot() if client is not None else None
    if _missing(window, objs, drive if objs and drive in objs else None):
        return
    access = _access(window, objs, drive, "change the partitions of")
    if access is None:
        return
    d, area = _dialog(window, "New partition", 440)
    area.pack_start(kiteui.label("New partition", "kite-title", "small"), False, False, 0)
    area.pack_start(kiteui.label("In %s of free space on %s." % (names.format_size(segment.size),
                                                                 udisks.drive_words(objs, drive)),
                                 "kite-muted", wrap=True), False, False, 0)
    row = Gtk.Box(spacing=8)
    spin = _size_field(udisks.MIN_FREE, segment.size, segment.size)
    row.pack_start(kiteui.label("Size"), False, False, 0)
    row.pack_start(spin, False, False, 0)
    row.pack_start(kiteui.label("MB"), False, False, 0)
    area.pack_start(row, False, False, 0)
    area.pack_start(kiteui.section_label("Name"), False, False, 0)
    entry = Gtk.Entry(text="")
    kiteui.add_class(entry, "kite-field")
    area.pack_start(entry, False, False, 0)
    hint = kiteui.label("", "kite-muted", "kite-small", wrap=True)
    area.pack_start(hint, False, False, 0)
    area.pack_start(kiteui.section_label("Type"), False, False, 0)
    group, radios = None, {}
    for fstype in udisks.FS_TYPES:
        radio = Gtk.RadioButton.new_with_label_from_widget(group, "%s: %s" % (udisks.FS_NAMES[fstype],
                                                                              udisks.FS_HELP[fstype]))
        group = group or radio
        if udisks.supported(client.caps, fstype, "format") is False or \
                (fstype == "vfat" and not udisks.fat32_fits(segment.size)):
            radio.set_sensitive(False)
        radios[fstype] = radio
        area.pack_start(radio, False, False, 0)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = d.add_button("Create", Gtk.ResponseType.OK)
    kiteui.add_class(ok, "suggested-action")

    def chosen():
        return next((t for t, r in radios.items() if r.get_active()), "exfat")

    def check(*_):
        why = udisks.label_problem(chosen(), entry.get_text())
        hint.set_text(why or "")
        ok.set_sensitive(why is None and radios[chosen()].get_sensitive())
    entry.connect("changed", check)
    for r in radios.values():
        r.connect("toggled", check)
    for t in udisks.FS_TYPES:
        if radios[t].get_sensitive():
            radios[t].set_active(True)
            break
    d.show_all()
    check()
    r = d.run()
    fstype, label = chosen(), entry.get_text()
    size = min(segment.size, int(spin.get_value() * 1e6) // udisks.MIB * udisks.MIB)
    d.destroy()
    if r != Gtk.ResponseType.OK or udisks.label_problem(fstype, label) is not None:
        return
    again = _again(window, (None, None, udisks.whole_disk(objs, drive)), drive, "change the partitions of")
    if again is None:
        return
    client, objs, _b, access = again
    if not any(s.free and s.offset == segment.offset for s in udisks.layout(objs, drive)):
        kiteui.message(window, "That free space has changed", "Look at the drive again and try once more.",
                       error=True)
        return
    steps = udisks.create_steps(objs, drive, segment.offset, size, fstype, label, remount=access == "removable")
    return _steps_job(window, client, objs, [], "Making a partition", "make the partition", steps,
               lambda _p: window.status.set_text("The new partition is ready"), after)


def delete_partition(window, drive, block, after=None):
    client, objs, block, drive_now = _state((None, None, block))
    if _missing(window, objs, drive_now) or drive_now != drive or block is None:
        return
    access = _access(window, objs, drive, "change the partitions of")
    if access is None:
        return
    name = _partition_name(objs, block)
    size = udisks.prop(objs, block, udisks.BLOCK, "Size", 0)
    if not confirm(window, objs, drive, access, "Delete %s?" % name,
                   "Everything on %s (%s) will be deleted, and its space left free. This cannot be undone."
                   % (name, names.format_size(size)), "Delete"):
        return
    again = _again(window, (None, None, block), drive, "change the partitions of")
    if again is None:
        return
    client, objs, _b, access = again
    steps = udisks.delete_steps(objs, block)
    return _steps_job(window, client, objs, udisks.subtree(objs, block), "Deleting %s" % name,
                      "delete %s" % name, steps, lambda _p: window.status.set_text("%s is deleted" % _cap(name)),
                      after)


def resize_partition(window, drive, block, after=None):
    client, objs, block, drive_now = _state((None, None, block))
    if _missing(window, objs, drive_now) or drive_now != drive or block is None:
        return
    access = _access(window, objs, drive, "change the partitions of")
    if access is None:
        return
    ok, why = udisks.resize_support(objs, block, client.caps)
    if not ok:
        kiteui.message(window, "This partition cannot be resized", why, error=True)
        return
    points = udisks.mount_points(objs, block)
    if points:          # how full it is, asked off the main loop, then the question
        Gio.File.new_for_path(points[0]).query_filesystem_info_async(
            "filesystem::free,filesystem::size", GLib.PRIORITY_DEFAULT, None,
            lambda f, res: _resize_ask(window, client, objs, drive, block, access, _used(f, res), after))
    else:
        _resize_ask(window, client, objs, drive, block, access, None, after)
    return True         # AFTER() is called whatever the answer


def _used(f, result):
    try:
        info = f.query_filesystem_info_finish(result)
    except GLib.Error:
        return None
    return info.get_attribute_uint64("filesystem::size") - info.get_attribute_uint64("filesystem::free")


def _resize_ask(window, client, objs, drive, block, access, used, after):
    if not _resize_ask_inner(window, client, objs, drive, block, access, used, after) and after is not None:
        after()


def _resize_ask_inner(window, client, objs, drive, block, access, used, after):
    low, high = udisks.resize_limits(objs, drive, block, client.caps, used)
    current = udisks.prop(objs, block, udisks.PART, "Size", 0)
    name = _partition_name(objs, block)
    d, area = _dialog(window, "Resize", 440)
    area.pack_start(kiteui.label("Resize %s" % name, "kite-title", "small", wrap=True), False, False, 0)
    area.pack_start(kiteui.label("Now %s. It can be from %s to %s." % (
        names.format_size(current), names.format_size(low), names.format_size(high)), "kite-muted", wrap=True),
        False, False, 0)
    row = Gtk.Box(spacing=8)
    spin = _size_field(low, high, current)
    row.pack_start(kiteui.label("New size"), False, False, 0)
    row.pack_start(spin, False, False, 0)
    row.pack_start(kiteui.label("MB"), False, False, 0)
    area.pack_start(row, False, False, 0)
    note = "It is closed while it is resized and opened again after. Copy anything important off first: " \
           "a resize that is cut short (the drive pulled out) can lose what is on it."
    if used is None and low < current:
        note += " Files cannot see how full it is; if the size is too small for what is on it, the resize " \
                "stops before anything is changed."
    area.pack_start(kiteui.label(note, "kite-muted", "kite-small", wrap=True), False, False, 0)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = d.add_button("Resize", Gtk.ResponseType.OK)
    kiteui.add_class(ok, "suggested-action")
    d.show_all()
    r = d.run()
    new = int(spin.get_value() * 1e6) // udisks.MIB * udisks.MIB
    d.destroy()
    new = max(low, min(high, new))
    if r != Gtk.ResponseType.OK or abs(new - current) < udisks.MIB:
        return False
    if new < current and not confirm(window, objs, drive, access, "Shrink %s?" % name,
                                     "It goes from %s to %s." % (names.format_size(current), names.format_size(new)),
                                     "Shrink"):
        return False
    again = _again(window, (None, None, block), drive, "change the partitions of")
    if again is None:
        return False
    client, objs, _b, access = again
    steps = udisks.resize_steps(objs, block, new)
    return _steps_job(window, client, objs, udisks.subtree(objs, block), "Resizing %s" % name, "resize %s" % name,
               steps, lambda _p: window.status.set_text("%s is now %s" % (name, names.format_size(new))), after)


# ---------------------------------------------------- check and repair ---

def check_drive(window, where):
    client, objs, block, drive = _state(where)
    if _missing(window, objs, drive) or block is None:
        return
    if _access(window, objs, drive, "check") is None:
        return
    fstype = udisks.prop(objs, block, udisks.BLOCK, "IdType", "")
    points = udisks.mount_points(objs, block)
    name = udisks.prop(objs, block, udisks.BLOCK, "IdLabel", "") or udisks.drive_title(objs, drive)
    read_only = bool(udisks.prop(objs, block, udisks.BLOCK, "ReadOnly"))
    window.leave_paths(points)

    def work(bus, _cancel, progress):
        try:
            consistent = udisks.check_filesystem(bus, block, fstype, bool(points), progress=progress)
        except udisks.DriveError:
            if points:
                udisks.mount(bus, block)        # put it back as it was
            raise
        if consistent and points:
            progress.stage = "Opening the drive…"
            udisks.mount(bus, block)
        return consistent

    def checked(consistent):
        if consistent:
            kiteui.message(window, *udisks.check_words(name, True))
            return
        title, text = udisks.check_words(name, False)
        if read_only:
            kiteui.message(window, title, "The drive is write-protected, so it cannot be repaired here.", error=True)
            again = False
        elif udisks.supported(client.caps, fstype, "repair") is False:
            kiteui.message(window, title, "Files cannot repair it: %s is not installed."
                           % udisks.missing_tool(client.caps, fstype, "repair"), error=True)
            again = False
        else:
            again = kiteui.confirm(window, title, text, ok="Repair", cancel="Not now")
        if again:
            _repair(window, client, block, fstype, name, bool(points))
        elif points:
            _run(window, client, [block], "Opening “%s”" % name, "open “%s”" % name,
                 lambda bus, _c, _p: udisks.mount(bus, block), lambda _r: None)

    _run(window, client, [block], "Checking “%s”" % name, "check “%s”" % name, work, checked,
         icon="emblem-ok-symbolic")


def _repair(window, client, block, fstype, name, remount):
    def work(bus, _cancel, progress):
        try:
            repaired = udisks.check_filesystem(bus, block, fstype, False, repair=True, progress=progress)
        finally:
            if remount:
                progress.stage = "Opening the drive…"
                udisks.mount(bus, block)
        return repaired

    def repaired(ok):
        title, text = udisks.repair_words(name, ok)
        kiteui.message(window, title, text, error=not ok)
    _run(window, client, [block], "Repairing “%s”" % name, "repair “%s”" % name, work, repaired,
         icon="emblem-ok-symbolic")


# ---------------------------------------------------------- properties ---

def properties(window, where):
    _client, objs, block, drive = _state(where)
    if _missing(window, objs, drive):
        return
    DriveProperties(window, objs, block, drive, _where(where)[0])


class DriveProperties(Gtk.Dialog):
    """Model, size, how full, file system, partition table, connection,
    device. (No health: USB drives do not report it.)"""

    def __init__(self, parent, objs, block, drive, mount_path):
        super().__init__(transient_for=parent, modal=False, title="Properties")
        kiteui.add_class(self, "kite-files-dialog")
        kiteui.dialog_look(self)
        self.set_default_size(440, -1)
        self.set_resizable(False)
        area = self.get_content_area()
        area.set_spacing(14)
        for m in ("top", "bottom", "start", "end"):
            getattr(area, "set_margin_" + m)(18)
        u = udisks
        whole = u.whole_disk(objs, drive)
        block = block or whole
        size = u.prop(objs, whole, u.BLOCK, "Size", 0) or u.prop(objs, drive, u.DRIVE, "Size", 0)
        label = u.prop(objs, block, u.BLOCK, "IdLabel", "")

        head = Gtk.Box(spacing=14)
        bus = u.prop(objs, drive, u.DRIVE, "ConnectionBus", "")
        icon = "media-flash-symbolic" if bus == "sdio" else \
            "drive-removable-media-symbolic" if u.removable(objs, drive) else "drive-harddisk-symbolic"
        head.pack_start(kiteui.icon_image(icon, 40), False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        col.set_valign(Gtk.Align.CENTER)
        col.pack_start(kiteui.label(label or u.drive_words(objs, drive), "kite-title", "small", wrap=True,
                                    selectable=True), False, False, 0)
        col.pack_start(kiteui.label(u.connection_words(objs, drive), "kite-muted"), False, False, 0)
        head.pack_start(col, True, True, 0)
        area.pack_start(head, False, False, 0)

        card = kiteui.Card()
        card.add_row(kiteui.Row("Model", u.drive_words(objs, drive)))
        card.add_row(kiteui.Row("Drive size", names.format_bytes_exact(size)))
        if block != whole:
            card.add_row(kiteui.Row("Partition size", names.format_bytes_exact(u.prop(objs, block, u.BLOCK,
                                                                                     "Size", 0))))
        v = u.volume_of(objs, block, whole=block == whole)
        fs_block = v.fs
        points = u.mount_points(objs, fs_block)
        mount_path = mount_path or (points[0] if points else None)
        self.used = card.add_row(kiteui.Row("Used", "…" if mount_path else "Open it to see how full it is"))
        kind = u.prop(objs, fs_block, u.BLOCK, "IdType", "")
        fs = u.FS_NAMES.get(kind, kind) if kind else (v.reason or "None")
        if label:
            fs += ", named “%s”" % label
        card.add_row(kiteui.Row("File system", fs))
        table = u.prop(objs, whole, u.PTABLE, "Type", None) if u.has(objs, whole, u.PTABLE) else None
        card.add_row(kiteui.Row("Partition table", {"dos": "MBR", "gpt": "GPT"}.get(table, table or "None")))
        card.add_row(kiteui.Row("Connection", u.connection_words(objs, drive)))
        dev = u.device(objs, block)
        if block != whole:
            dev += " (on %s)" % u.device(objs, whole)
        card.add_row(kiteui.Row("Device", dev))
        if mount_path:
            card.add_row(kiteui.Row("Open at", mount_path))
        if u.prop(objs, whole, u.BLOCK, "ReadOnly"):
            card.add_row(kiteui.Row("Write-protected", "Files can read it but not change it"))
        access, why = u.drive_access(objs, drive, u.system_device_numbers())
        if access is None:
            card.add_row(kiteui.Row("Changes", "Files will not format or change it: " + why[:1].lower() + why[1:]))
        area.pack_start(card, False, False, 0)

        close = self.add_button("Close", Gtk.ResponseType.CLOSE)
        kiteui.add_class(close, "suggested-action")
        close.grab_focus()
        self.cancel = Gio.Cancellable()
        self.connect("response", lambda *_: self.destroy())
        self.connect("destroy", lambda *_: self.cancel.cancel())
        self.connect("key-press-event", lambda _w, ev: (self.destroy(), True)[1]
                     if ev.keyval == Gdk.KEY_Escape else False)
        self.show_all()
        self.present()
        if mount_path:
            Gio.File.new_for_path(mount_path).query_filesystem_info_async(
                "filesystem::free,filesystem::size", GLib.PRIORITY_LOW, self.cancel, self._space)

    def _space(self, f, result):
        try:
            info = f.query_filesystem_info_finish(result)
        except GLib.Error:
            return
        free = info.get_attribute_uint64("filesystem::free")
        size = info.get_attribute_uint64("filesystem::size")
        self.used.set_subtitle("%s used, %s free" % (names.format_size(size - free), names.format_size(free))
                               if size else "Unknown")
