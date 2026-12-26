"""New virtual machine, a view of the Virtual machines page.

1. Where the system comes from: an installer file (ISO) of your own, or a
   download (Debian, Ubuntu: the current file is found from the vendor's
   SHA256SUMS and checked against it), with a word on Windows (Microsoft
   does not allow others to hand out its ISO).
2. What it is (libosinfo reads the ISO; the person can choose another),
   name, memory, processors, disk, with defaults for this computer and
   warnings (memory, Windows 11's needs, no KVM).
3. Create: the disk is made, the machine defined and started, and its
   screen opens on the installer.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import osinfo, ui_vms, virt  # noqa: E402

GiB = 1024 ** 3
WINDOWS_URL = "https://www.microsoft.com/software-download/windows11"


def downloads_dir():
    try:
        folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
    except Exception:
        folder = None
    return folder or os.path.expanduser("~/Downloads")



def sha256_of(path, cancel=None):
    """The SHA-256 of PATH in hex (read in 1 MiB pieces; "" when CANCEL is set)."""
    import hashlib
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for piece in iter(lambda: f.read(1 << 20), b""):
            if cancel is not None and cancel.is_set():
                return ""
            digest.update(piece)
    return digest.hexdigest()

class NewVmView(Gtk.Box):
    def __init__(self, page):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.page = page
        self.ctx = page.ctx
        self.host = virt.host()
        self.iso = None
        self.entry = None
        self.defaults = None
        self.creating = False
        self.inner = Gtk.Stack()
        self.inner.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.inner.set_transition_duration(100)
        self.inner.add_named(self.build_source(), "source")
        self.pack_start(self.inner, True, True, 0)

    def shown(self):
        pass

    def hidden(self):
        pass

    # ---- 1. where from ----
    def build_source(self):
        frame, _head, body = ui_vms.view_frame(self.page, "New virtual machine")
        body.pack_start(kiteui.label("Choose the installer of the system you want to run in a window.",
                                     "kite-muted", wrap=True), False, False, 0)
        card = kiteui.Card()
        card.add_row(kiteui.Row("Use an installer file", "An ISO file you have, such as Windows, Debian or Ubuntu",
                                icon="media-optical-symbolic", on_activate=self.choose_iso))
        body.pack_start(card, False, False, 0)

        body.pack_start(kiteui.section_label("Download a system"), False, False, 0)
        dl = kiteui.Card()
        for item in osinfo.DOWNLOADS:
            button = kiteui.pill_button("Download", compact=True)
            button.connect("clicked", lambda _b, it=item: self.download(it))
            dl.add_row(kiteui.Row(item["name"], item["detail"], icon="folder-download-symbolic", control=button))
        link = Gtk.LinkButton.new_with_label(WINDOWS_URL, "Microsoft's download page")
        link.set_halign(Gtk.Align.START)
        dl.add_row(kiteui.Row("Windows 11", "Microsoft gives out the installer itself: download the ISO from its "
                              "page, then use it here.", icon="computer-symbolic", control=link))
        body.pack_start(dl, False, False, 0)
        body.pack_start(kiteui.label("Downloads go to your Downloads folder and are checked against the "
                                     "maker's checksums.", "kite-muted", wrap=True), False, False, 0)
        return frame

    def choose_iso(self):
        dialog = Gtk.FileChooserNative.new("Choose an installer (ISO)", self.get_toplevel(),
                                           Gtk.FileChooserAction.OPEN, "Choose", "Cancel")
        filt = Gtk.FileFilter()
        filt.set_name("Disc images (.iso)")
        for pattern in ("*.iso", "*.ISO", "*.img"):
            filt.add_pattern(pattern)
        dialog.add_filter(filt)
        dialog.set_current_folder(downloads_dir())
        answer = dialog.run()
        path = dialog.get_filename() if answer == Gtk.ResponseType.ACCEPT else None
        dialog.destroy()
        if path:
            self.use_iso(path)

    def download(self, item):
        task = ui_vms.TaskView(self.page, "Downloading %s" % item["name"], "Finding the current version",
                               cancellable=True)

        def work():
            url, digest, fname = osinfo.resolve_download(item)
            dest = os.path.join(downloads_dir(), fname)
            if os.path.isfile(dest):
                # an earlier download is used only when it is the published
                # file (a half-written or other file of that name is not)
                if not digest or sha256_of(dest, task.cancel_event) == digest.lower():
                    return dest
                if task.cancel_event.is_set():
                    raise RuntimeError("Cancelled")
            task.progress(0.0, "Downloading %s" % fname)

            def on(done, total):
                if total:
                    task.progress(done / float(total), "%s of %s" % (kiteui.format_size(done),
                                                                     kiteui.format_size(total)))
            return osinfo.download(url, dest, progress=on, cancel=task.cancel_event, sha256=digest)

        def done(path):
            if task.finish():
                self.use_iso(path)
            else:                           # somebody went elsewhere meanwhile
                self.page.ctx.toast("%s is in Downloads" % os.path.basename(path))

        def failed(error):
            task.finish()
            if not task.cancel_event.is_set():
                kiteui.message(self.get_toplevel(), "The download did not finish", ui_vms.words(error), error=True)
            return False
        self.page.push(task)
        self.ctx.run(work, done, failed)

    # ---- 2. details ----
    def use_iso(self, path):
        self.iso = path

        def work():
            entry = osinfo.identify(path)
            return entry

        def done(entry):
            self.show_details(entry)

        def failed(error):
            self.show_details(None)
            return False
        self.ctx.run(work, done, failed)

    def show_details(self, entry):
        found = entry is not None
        self.entry = entry or osinfo.generic("other")
        old = self.inner.get_child_by_name("details")
        if old is not None:
            self.inner.remove(old)
            old.destroy()
        frame, _head, body = ui_vms.view_frame(self.page, "New virtual machine", back=False)
        back = kiteui.round_button("go-previous-symbolic", "Back")
        back.connect("clicked", lambda _b: self.inner.set_visible_child_name("source"))
        _head.pack_start(back, False, False, 0)
        _head.reorder_child(back, 0)

        system = kiteui.Card()
        self.os_row = kiteui.Row(self.entry["name"], "", icon="kite-machines-vm-symbolic",
                                 control=self.os_button())
        system.add_row(self.os_row)
        iso_row = kiteui.Row("Installer", os.path.basename(self.iso), icon="media-optical-symbolic")
        system.add_row(iso_row)
        body.pack_start(system, False, False, 0)
        self.os_found = found

        body.pack_start(kiteui.section_label("The machine"), False, False, 0)
        form = kiteui.Card()
        self.name_entry = Gtk.Entry()
        kiteui.add_class(self.name_entry, "kite-field")
        self.name_entry.set_width_chars(24)
        form.add_row(kiteui.Row("Name", None, icon="edit-rename-symbolic", control=self.name_entry))
        mem_max = max(1.0, self.host["memory_bytes"] / GiB - 1)
        self.memory = self.spin(0.5, round(mem_max * 2) / 2.0, 0.5, 1)
        form.add_row(kiteui.Row("Memory", "GB", icon="kite-machines-memory-symbolic", control=self.memory))
        self.cpus = self.spin(1, max(1, self.host["cpus"]), 1, 0)
        form.add_row(kiteui.Row("Processors", "Of this computer's %d" % self.host["cpus"], icon="cpu-symbolic",
                                control=self.cpus))
        self.disk = self.spin(4, 2048, 4, 0)
        form.add_row(kiteui.Row("Disk", "GB, the most it can grow to; it takes only what is used",
                                icon="drive-harddisk-symbolic", control=self.disk))
        body.pack_start(form, False, False, 0)
        self.firmware = kiteui.label("", "kite-muted", wrap=True)
        body.pack_start(self.firmware, False, False, 0)
        self.warnings = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.pack_start(self.warnings, False, False, 0)

        foot = Gtk.Box(spacing=8)
        self.create_button = kiteui.pill_button("Create and start", suggested=True)
        self.create_button.connect("clicked", lambda _b: self.create())
        foot.pack_end(self.create_button, False, False, 0)
        cancel = kiteui.pill_button("Cancel")
        cancel.connect("clicked", lambda _b: self.page.back())
        foot.pack_end(cancel, False, False, 0)
        body.pack_start(foot, False, False, 0)

        for widget in (self.memory, self.cpus):
            widget.connect("value-changed", lambda *_a: self.check())
        self.inner.add_named(frame, "details")
        frame.show_all()
        self.apply_entry(self.entry, found)
        self.inner.set_visible_child_name("details")

    @staticmethod
    def spin(low, high, step, digits):
        spin = Gtk.SpinButton.new_with_range(low, high, step)
        spin.set_digits(digits)
        spin.set_numeric(True)
        kiteui.add_class(spin, "kite-field")
        spin.set_valign(Gtk.Align.CENTER)
        return spin

    def os_button(self):
        button = Gtk.MenuButton(label="Change")
        kiteui.add_class(button, "kite-pill", "compact")
        pop = Gtk.Popover()
        kiteui.add_class(pop, "kite-menu")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)
        search = Gtk.SearchEntry(placeholder_text="Search systems")
        kiteui.add_class(search, "kite-field")
        box.pack_start(search, False, False, 0)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.set_size_request(300, 280)
        listbox = Gtk.ListBox()
        kiteui.add_class(listbox, "kite-machines-os-list")
        kiteui.let_go(scroller).add(listbox)
        box.pack_start(scroller, True, True, 0)
        pop.add(box)
        box.show_all()
        button.set_popover(pop)
        state = {"gen": 0}

        def fill(text):
            state["gen"] += 1
            gen = state["gen"]

            def work():
                return osinfo.known(text)[:200]

            def done(entries):
                if gen != state["gen"]:
                    return
                for child in listbox.get_children():
                    listbox.remove(child)
                if not text:
                    for kind in ("linux", "other"):
                        listbox.add(self.os_list_row(osinfo.generic(kind)))
                for e in entries:
                    listbox.add(self.os_list_row(e))
                listbox.show_all()
            self.ctx.run(work, done)
        search.connect("search-changed", lambda e: fill(e.get_text()))
        listbox.connect("row-activated", lambda _l, row: self.pick_os(row.entry, pop))
        pop.connect("show", lambda _p: (fill(search.get_text()), search.grab_focus()))
        return button

    @staticmethod
    def os_list_row(entry):
        row = Gtk.ListBoxRow()
        row.entry = entry
        lab = kiteui.label(entry["name"], ellipsize=True)
        lab.set_margin_top(6)
        lab.set_margin_bottom(6)
        lab.set_margin_start(6)
        row.add(lab)
        return row

    def pick_os(self, entry, pop):
        if entry is None:
            return
        pop.popdown()
        self.apply_entry(entry, True, chosen=True)

    def apply_entry(self, entry, found, chosen=False):
        self.entry = entry
        self.defaults = osinfo.defaults(entry, self.host)
        self.os_row.title.set_text(entry["name"])
        if chosen:
            sub = "Chosen by you"
        elif found:
            sub = "Found on the installer"
        else:
            sub = "Could not tell what is on this installer: choose the system, or keep these settings"
        self.os_row.set_subtitle(sub)
        d = self.defaults
        name = entry["name"] if entry.get("family") != "other" else os.path.splitext(os.path.basename(self.iso))[0]
        if name.startswith("Microsoft "):
            name = name[len("Microsoft "):]
        if not self.name_entry.get_text() or chosen:
            self.name_entry.set_text(name)
        self.memory.set_value(d["memory_mib"] / 1024.0)
        self.cpus.set_value(d["vcpus"])
        self.disk.set_value(d["disk_gib"])
        fw = "UEFI" if d["firmware"] == "uefi" else "BIOS (older systems)"
        extras = [x for x, on in (("Secure Boot", d["secure_boot"]), ("TPM 2.0", d["tpm"])) if on]
        net = ("An Intel network card and a SATA disk, which Windows has drivers for" if d["windows"] else
               "A virtio network card and disk")
        self.firmware.set_text("Firmware: %s%s. %s. The machine reaches the internet through this computer; "
                               "reach its own services with port forwards in its settings."
                               % (fw, (" with " + " and ".join(extras)) if extras else "", net))
        self.check()

    def check(self):
        for child in self.warnings.get_children():
            self.warnings.remove(child)
            child.destroy()
        texts = list(self.defaults["warnings"]) if self.defaults else []
        mem = self.memory.get_value() * GiB
        if mem > self.host["memory_bytes"] * 0.6:
            texts.append("That is more than half of this computer's %s of memory: KiteOS and your apps will "
                         "slow down while the machine runs." % ui_vms.size(self.host["memory_bytes"]))
        if self.entry and mem < self.entry.get("ram_min", 0):
            texts.append("%s needs at least %s of memory." % (self.entry["name"],
                                                              ui_vms.size(self.entry["ram_min"])))
        for text in texts:
            self.warnings.pack_start(kiteui.banner(text, "warning"), False, False, 0)
        self.warnings.show_all()

    # ---- 3. create ----
    def create(self):
        if self.creating:
            return
        name = self.name_entry.get_text().strip()
        if not name:
            self.name_entry.grab_focus()
            return
        d = self.defaults
        spec = {
            "name": name, "os_id": self.entry.get("id") or "", "os_name": self.entry["name"],
            "windows": d["windows"], "memory_mib": int(self.memory.get_value() * 1024),
            "vcpus": int(self.cpus.get_value()),
            "disks": [{"size_gib": int(self.disk.get_value())}], "iso": self.iso,
            "firmware": d["firmware"], "secure_boot": d["secure_boot"], "tpm": d["tpm"],
            "kvm": self.host["kvm"], "video": "virtio",
        }
        self.creating = True
        self.create_button.set_sensitive(False)
        folder = self.ctx.prefs.get("vm_folder") or ""
        page = self.page

        def work():
            m = page.manager or self.ctx.vms()
            if folder:
                m.images_dir = folder
            made = m.create(spec)
            m.start(made)
            return made

        def done(made):
            self.creating = False
            page.queue_refresh(10)
            page.wanted = made
            page.home()
            self.ctx.open_console(made)

        def failed(error):
            self.creating = False
            self.create_button.set_sensitive(True)
            kiteui.message(self.get_toplevel(), "The machine could not be made", ui_vms.words(error), error=True)
            return False
        self.ctx.run(work, done, failed)
