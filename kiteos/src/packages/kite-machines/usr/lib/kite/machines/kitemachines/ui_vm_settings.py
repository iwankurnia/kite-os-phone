"""A virtual machine's settings, a view of the Virtual machines page: name,
processors, memory, disks (add, grow), CD/DVD, port forwards, shared folder,
3D, firmware and TPM (read only), and for Windows the virtio drivers
(virtio-win, downloaded from the Fedora project only when asked).

Every change is saved at once (libvirt's definition); what a running
machine can only take at its next start says so.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import osinfo, ui_vms, virt, vmxml  # noqa: E402

GiB = 1024 ** 3


def virtio_win_path():
    return os.path.join(virt.data_dir(), "virtio-win.iso")


class SettingsView(Gtk.Box):
    def __init__(self, page, name):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.page = page
        self.ctx = page.ctx
        self.name = name
        self.spec = None
        self.info = None
        frame, _head, self.body = ui_vms.view_frame(page, "Settings of %s" % name)
        self.pack_start(frame, True, True, 0)
        spinner = Gtk.Spinner()
        spinner.start()
        self.body.pack_start(spinner, False, False, 24)
        self.reload()

    def shown(self):
        pass

    def hidden(self):
        pass

    def reload(self, *_args):
        name = self.name

        def work():
            m = self.page.manager or self.ctx.vms()
            return m.spec(name), m.info(name)

        def failed(error):
            self.ctx.toast(ui_vms.words(error))
            return False
        self.ctx.run(work, self.fill, failed)

    def act(self, work, done_words=None, later_words=None):
        """Run WORK(manager) -> next_start (bool); a toast says when it applies."""
        def words(next_start):
            if next_start and later_words:
                return later_words
            return done_words
        self.page.act(self.name, work, words if (done_words or later_words) else None, after=self.reload,
                      refused=self.reload)          # (a switch or a list goes back to how it is)

    # ---- the page ----
    def fill(self, result):
        self.spec, self.info = result
        spec, info = result
        running = info["state"] not in ("off",)
        place = kiteui.focus_place(self.body)
        for child in self.body.get_children():
            self.body.remove(child)
            child.destroy()
        later = "Saved: it applies from the machine's next start."
        if running:
            self.body.pack_start(kiteui.banner(
                "The machine is %s: changes to processors, memory, network, the shared folder and 3D apply "
                "from its next start." % info["state_text"].lower()), False, False, 0)

        # general
        self.body.pack_start(kiteui.section_label("General"), False, False, 0)
        general = kiteui.Card()
        name_entry = Gtk.Entry(text=self.name)
        kiteui.add_class(name_entry, "kite-field")
        name_entry.set_width_chars(20)
        rename = kiteui.pill_button("Rename", compact=True)
        rename.set_sensitive(info["state"] == "off")
        box = Gtk.Box(spacing=8)
        box.pack_start(name_entry, True, True, 0)
        box.pack_start(rename, False, False, 0)
        rename.connect("clicked", lambda _b: self.rename(name_entry.get_text()))
        name_entry.connect("activate", lambda e: rename.get_sensitive() and self.rename(e.get_text()))
        general.add_row(kiteui.Row("Name", None if info["state"] == "off" else "Shut it down to rename it",
                                   icon="edit-rename-symbolic", control=box))
        self.body.pack_start(general, False, False, 0)

        # hardware
        self.body.pack_start(kiteui.section_label("Hardware"), False, False, 0)
        hw = kiteui.Card()
        host = virt.host()
        cpus = Gtk.SpinButton.new_with_range(1, max(1, host["cpus"]), 1)
        cpus.set_value(spec["vcpus"])
        kiteui.add_class(cpus, "kite-field")
        hw.add_row(kiteui.Row("Processors", "Of this computer's %d" % host["cpus"], icon="cpu-symbolic",
                              control=cpus))
        mem = Gtk.SpinButton.new_with_range(0.25, max(1.0, host["memory_bytes"] / GiB - 0.5), 0.25)
        mem.set_digits(2)
        mem.set_value(spec["memory_mib"] / 1024.0)
        kiteui.add_class(mem, "kite-field")
        hw.add_row(kiteui.Row("Memory", "GB, of this computer's %s" % ui_vms.size(host["memory_bytes"]),
                              icon="kite-machines-memory-symbolic", control=mem))
        self.body.pack_start(hw, False, False, 0)
        apply_box = Gtk.Box()
        apply = kiteui.pill_button("Apply", compact=True)
        apply.set_sensitive(False)
        apply_box.pack_end(apply, False, False, 0)
        self.body.pack_start(apply_box, False, False, 0)

        def changed(*_a):
            apply.set_sensitive(int(cpus.get_value()) != spec["vcpus"] or
                                int(mem.get_value() * 1024) != spec["memory_mib"])
        cpus.connect("value-changed", changed)
        mem.connect("value-changed", changed)

        def do_apply(_b):
            n, mib = int(cpus.get_value()), int(round(mem.get_value() * 1024))
            name = self.name
            self.act(lambda m: m.set_vcpus(name, n) | m.set_memory(name, mib), "Saved", later)
        apply.connect("clicked", do_apply)

        # disks
        self.body.pack_start(kiteui.section_label("Disks"), False, False, 0)
        disks = kiteui.Card()
        for d in info["disks"]:
            grow = kiteui.pill_button("Grow…", compact=True)
            grow.connect("clicked", lambda _b, disk=d: self.grow(disk))
            grow.set_sensitive(info["state"] != "suspended")
            sub = "%s of %s used · %s, %s" % (ui_vms.size(d["allocation"]), ui_vms.size(d["capacity"]),
                                              (d.get("format") or "").upper(), (d.get("bus") or "").upper())
            disks.add_row(kiteui.Row(os.path.basename(d["path"] or d["target"]), sub, icon="drive-harddisk-symbolic",
                                     control=grow))
        add = kiteui.pill_button("Add a disk…", compact=True)
        add.connect("clicked", lambda _b: self.add_disk())
        disks.add_row(kiteui.Row("Another disk", "An empty disk, ready to be formatted in the machine",
                                 icon="list-add-symbolic", control=add))
        self.body.pack_start(disks, False, False, 0)

        # CD/DVD
        self.body.pack_start(kiteui.section_label("CD/DVD"), False, False, 0)
        cd = kiteui.Card()
        cd_box = Gtk.Box(spacing=8)
        choose = kiteui.pill_button("Choose…", compact=True)
        choose.connect("clicked", lambda _b: self.choose_iso())
        cd_box.pack_start(choose, False, False, 0)
        if spec.get("iso"):
            eject = kiteui.pill_button("Eject", icon="media-eject-symbolic", compact=True)
            eject.connect("clicked", lambda _b: self.set_media(None))
            cd_box.pack_start(eject, False, False, 0)
        cd.add_row(kiteui.Row(os.path.basename(spec["iso"]) if spec.get("iso") else "Empty",
                              spec.get("iso") or "No disc in the drive", icon="media-optical-symbolic",
                              control=cd_box))
        if spec.get("windows"):
            have = os.path.isfile(virtio_win_path())
            get = kiteui.pill_button("Insert" if have else "Download and insert", compact=True)
            get.connect("clicked", lambda _b: self.virtio_win())
            cd.add_row(kiteui.Row("Windows drivers (virtio-win)",
                                  "Drivers and guest tools for faster disks and network, and screen resizing. "
                                  "About 700 MB from the Fedora project." if not have else
                                  "Downloaded: put it in the drive, then run virtio-win-guest-tools.exe.",
                                  icon="folder-download-symbolic", control=get))
        self.body.pack_start(cd, False, False, 0)

        # network
        self.body.pack_start(kiteui.section_label("Network: port forwards"), False, False, 0)
        net = kiteui.Card()
        forwards = list(spec.get("forwards") or [])
        if spec.get("network") != "passt":
            net.add_row(kiteui.Row("Port forwards need the passt network",
                                   "This machine uses %s networking." % (spec.get("network") or "no"),
                                   icon="network-wired-symbolic"))
        else:
            for f in forwards:
                remove = kiteui.round_button("user-trash-symbolic", "Remove this forward")
                remove.connect("clicked", lambda _b, ff=f: self.set_forwards([x for x in forwards if x is not ff]))
                net.add_row(kiteui.Row("%s %d → %d" % (f["proto"].upper(), f["host"], f["guest"]),
                                       "localhost:%d on this computer reaches port %d in the machine"
                                       % (f["host"], f["guest"]), icon="network-wired-symbolic", control=remove))
            add_box = kiteui.Wrap(spacing=6)
            host_port = Gtk.SpinButton.new_with_range(1, 65535, 1)
            host_port.set_value(8080 if not any(f["host"] == 8080 for f in forwards) else 8081)
            guest_port = Gtk.SpinButton.new_with_range(1, 65535, 1)
            guest_port.set_value(80)
            for spin in (host_port, guest_port):
                kiteui.add_class(spin, "kite-field")
                spin.set_width_chars(5)
            proto = Gtk.ComboBoxText()
            proto.append("tcp", "TCP")
            proto.append("udp", "UDP")
            proto.set_active_id("tcp")
            add_box.pack_start(host_port, False, False, 0)
            add_box.pack_start(kiteui.label("→"), False, False, 0)
            add_box.pack_start(guest_port, False, False, 0)
            add_box.pack_start(proto, False, False, 0)
            add_f = kiteui.pill_button("Add", compact=True)
            add_f.connect("clicked", lambda _b: self.set_forwards(forwards + [{
                "proto": proto.get_active_id(), "host": int(host_port.get_value()),
                "guest": int(guest_port.get_value())}]))
            add_box.pack_start(add_f, False, False, 0)
            net.add_row(kiteui.Row("Forward a port", "This computer's port → the machine's port",
                                   icon="list-add-symbolic", control=add_box))
        self.body.pack_start(net, False, False, 0)
        self.body.pack_start(kiteui.label(
            "The machine reaches the internet through this computer. Ports below 1024 on this computer "
            "need the system's permission: use 8080 for 80, 2222 for 22.", "kite-muted", wrap=True),
            False, False, 0)

        # shared folder
        self.body.pack_start(kiteui.section_label("Shared folder"), False, False, 0)
        share = kiteui.Card()
        share_box = Gtk.Box(spacing=8)
        pick = kiteui.pill_button("Choose…", compact=True)
        pick.connect("clicked", lambda _b: self.choose_share())
        share_box.pack_start(pick, False, False, 0)
        if spec.get("shared_folder"):
            stop = kiteui.pill_button("Stop sharing", compact=True)
            stop.connect("clicked", lambda _b: self.set_share(None))
            share_box.pack_start(stop, False, False, 0)
        share.add_row(kiteui.Row(spec.get("shared_folder") or "Not shared",
                                 "A folder of this computer, open in the machine" if not spec.get("shared_folder")
                                 else "Shared with the machine as “%s”" % spec.get("share_tag", vmxml.SHARE_TAG),
                                 icon="folder-publicshare-symbolic", control=share_box))
        self.body.pack_start(share, False, False, 0)
        if spec.get("shared_folder"):
            how = ("In Windows, install WinFsp and the virtio-win guest tools; the folder appears as a drive."
                   if spec.get("windows") else
                   "In the machine (Linux): sudo mount -t virtiofs %s /mnt" % spec.get("share_tag", vmxml.SHARE_TAG))
            self.body.pack_start(kiteui.label(how, "kite-muted", selectable=True, wrap=True), False, False, 0)

        # display
        self.body.pack_start(kiteui.section_label("Display"), False, False, 0)
        disp = kiteui.Card()
        switch = Gtk.Switch(active=bool(spec.get("accel3d")))
        switch.connect("notify::active", lambda s, _p: self.set_3d(s.get_active()))
        disp.add_row(kiteui.Row("3D acceleration", "For Linux machines with a desktop that needs it. It uses more "
                                "power, and some graphics drivers draw it wrongly.",
                                icon="preferences-desktop-display-symbolic", control=switch))
        self.body.pack_start(disp, False, False, 0)

        # firmware (read only)
        self.body.pack_start(kiteui.section_label("Firmware"), False, False, 0)
        fw = kiteui.Card()
        fw.add_row(kiteui.Row("UEFI" if spec["firmware"] == "uefi" else "BIOS",
                              "Secure Boot on" if spec.get("secure_boot") else
                              ("Secure Boot off" if spec["firmware"] == "uefi" else "Older systems start this way"),
                              icon="security-high-symbolic"))
        fw.add_row(kiteui.Row("TPM 2.0" if spec.get("tpm") else "No TPM",
                              "A software TPM kept with the machine (swtpm)" if spec.get("tpm")
                              else "Windows 11 needs one; set when the machine is made",
                              icon="changes-prevent-symbolic"))
        speed = "Hardware virtualisation (KVM)" if spec.get("kvm") else "Emulated without KVM: slow"
        fw.add_row(kiteui.Row(speed, None, icon="cpu-symbolic"))
        self.body.pack_start(fw, False, False, 0)
        self.body.show_all()
        kiteui.focus_at(self.body, place)

    # ---- changes ----
    def rename(self, text):
        new = vmxml.safe_name(text)
        old = self.name
        if new == old:
            return

        def work(m):
            return m.rename(old, new)

        def after(result):
            self.name = result
            self.page.wanted = result
            self.page.home()
        self.page.act(old, work, "Renamed to %s" % new, after=after)

    def grow(self, disk):
        now = disk["capacity"] / float(GiB)
        text = kiteui.ask_text(self.get_toplevel(), "Grow %s" % os.path.basename(disk["path"]),
                               "It is %.0f GB now. A disk can only grow; afterwards, make the partition in "
                               "the machine bigger too." % now, value="%d" % (int(now) + 10), ok="Grow",
                               placeholder="Size in GB")
        if not text:
            return
        try:
            size = float(text.replace(",", ".").replace("GB", "").strip())
        except ValueError:
            self.ctx.toast("Write the new size in GB, such as 40.")
            return
        name, target = self.name, disk["target"]
        self.act(lambda m: m.resize_disk(name, target, size), "The disk is now %.0f GB" % size)

    def add_disk(self):
        text = kiteui.ask_text(self.get_toplevel(), "Add a disk", "Its size in GB: the most it can grow to; it "
                               "takes only what is used.", value="20", ok="Add", placeholder="Size in GB")
        if not text:
            return
        try:
            size = float(text.replace(",", ".").replace("GB", "").strip())
        except ValueError:
            self.ctx.toast("Write the size in GB, such as 20.")
            return
        name = self.name
        self.act(lambda m: m.add_disk(name, size), "Disk added", "Disk added: it appears at the machine's next start.")

    def choose_iso(self):
        dialog = Gtk.FileChooserNative.new("Choose a disc image", self.get_toplevel(),
                                           Gtk.FileChooserAction.OPEN, "Insert", "Cancel")
        filt = Gtk.FileFilter()
        filt.set_name("Disc images (.iso)")
        filt.add_pattern("*.iso")
        filt.add_pattern("*.ISO")
        dialog.add_filter(filt)
        answer = dialog.run()
        path = dialog.get_filename() if answer == Gtk.ResponseType.ACCEPT else None
        dialog.destroy()
        if path:
            self.set_media(path)

    def set_media(self, path):
        name = self.name
        self.act(lambda m: m.set_media(name, path), "Ejected" if not path else "Inserted",
                 "Saved: the drive is added at the machine's next start.")

    def virtio_win(self):
        dest = virtio_win_path()
        if os.path.isfile(dest):
            self.set_media(dest)
            return
        if not kiteui.confirm(self.get_toplevel(), "Download the Windows drivers?",
                              "virtio-win.iso (about 700 MB) from fedorapeople.org, the Fedora project's "
                              "build of the virtio drivers for Windows. It is kept for every Windows machine.",
                              ok="Download"):
            return
        task = ui_vms.TaskView(self.page, "Downloading the Windows drivers", "virtio-win.iso", cancellable=True)

        def work():
            def on(done, total):
                if total:
                    task.progress(done / float(total), "%s of %s" % (kiteui.format_size(done),
                                                                     kiteui.format_size(total)))
            return osinfo.download(osinfo.VIRTIO_WIN_URL, dest, progress=on, cancel=task.cancel_event)

        def done(_path):
            task.finish()
            self.set_media(dest)

        def failed(error):
            task.finish()
            if not task.cancel_event.is_set():
                kiteui.message(self.get_toplevel(), "The download did not finish", ui_vms.words(error), error=True)
            return False
        self.page.push(task)
        self.ctx.run(work, done, failed)

    def set_forwards(self, forwards):
        name = self.name
        self.act(lambda m: m.set_forwards(name, forwards), "Saved",
                 "Saved: the forwards work from the machine's next start.")

    def choose_share(self):
        dialog = Gtk.FileChooserNative.new("Share a folder with the machine", self.get_toplevel(),
                                           Gtk.FileChooserAction.SELECT_FOLDER, "Share", "Cancel")
        answer = dialog.run()
        path = dialog.get_filename() if answer == Gtk.ResponseType.ACCEPT else None
        dialog.destroy()
        if path:
            self.set_share(path)

    def set_share(self, path):
        name = self.name
        self.act(lambda m: m.set_shared_folder(name, path), "Saved",
                 "Saved: the folder is shared from the machine's next start.")

    def set_3d(self, on):
        if self.spec is not None and bool(self.spec.get("accel3d")) == on:
            return
        name = self.name
        self.act(lambda m: m.set_3d(name, on), "Saved", "Saved: it applies from the machine's next start.")
