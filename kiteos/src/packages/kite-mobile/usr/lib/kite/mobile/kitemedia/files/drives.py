"""The phone's storage, its memory card, sticks and drives on the USB port, and
folders on the network, as one list that changes by itself.

What a drive is and may do comes from Files' own modules (kitefiles.udisks,
drivetools, sidebar); GVfs mounts, unmounts and asks for passwords. Nothing
is polled: UDisks and GVfs tell when something is plugged in or taken out.
"""
import re

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import ownstorage  # noqa: E402
from kitefiles import drivetools, names, sidebar, udisks  # noqa: E402

from kitemobile import metrics  # noqa: E402

from . import data  # noqa: E402

PHONE, CARD, STICK, CAMERA, NETWORK = "phone", "card", "stick", "camera", "network"
ICONS = {PHONE: "phone", CARD: "media-flash", STICK: "drive-removable-media", CAMERA: "camera-photo", NETWORK: "folder-remote"}
SIGNALS = ("mount-added", "mount-removed", "mount-changed", "volume-added", "volume-removed", "volume-changed",
           "drive-connected", "drive-disconnected")


class Drive:
    """KIND as above. PATH: where it is open, or None. OBJ: the Gio.Mount,
    Gio.Volume or drivetools.Item behind it; URI: a network folder's address;
    WHY: the reason it cannot be opened."""

    def __init__(self, kind, name, path=None, obj=None, uri=None, why="", ejector=None, kept=False):
        self.kind, self.name, self.path, self.obj = kind, name, path, obj
        self.uri, self.why, self.ejector, self.kept = uri, why, ejector, kept

    @property
    def icon(self):
        return ICONS[self.kind]

    def __repr__(self):
        return "Drive(%r, %r, %r)" % (self.kind, self.name, self.path)


class Drives:
    """One for the app. listen(callback); storage() and network() -> [Drive]."""

    def __init__(self):
        self.listeners = []
        self.monitor = Gio.VolumeMonitor.get()
        self.links = [self.monitor.connect(name, lambda *_: self._changed()) for name in SIGNALS]
        self.client = udisks.Client.acquire()
        self.client.listen(self._changed)
        self.timer = 0

    def close(self):
        for link in self.links:
            self.monitor.disconnect(link)
        self.links = []
        self.client.unlisten(self._changed)
        udisks.Client.release()

    def listen(self, callback):
        self.listeners.append(callback)

    def _changed(self):
        if not self.timer:                      # a card brings five signals at once
            self.timer = GLib.timeout_add(150, self._tell)

    def _tell(self):
        self.timer = 0
        for callback in list(self.listeners):
            callback()
        return False

    # -- what there is
    def storage(self):
        """The phone first, then what is plugged in."""
        out = [Drive(PHONE, "Phone storage", data.HOME)]
        mounts = [m for m in self.monitor.get_mounts() if not m.is_shadowed()]
        volumes = self.monitor.get_volumes()
        objs = self.client.snapshot()
        if objs:
            groups, mounts, volumes = drivetools.pair(objs, mounts, volumes, udisks.system_device_numbers())
            for node, items, gdrive in groups:
                kind = CARD if udisks.prop(objs, node.drive, udisks.DRIVE, "ConnectionBus") == "sdio" else STICK
                for item in items:
                    ejector = gdrive if gdrive is not None and drivetools.can_eject(gdrive) else item.mount
                    out.append(Drive(kind, card_name(kind, item.title), item.path, item, why=item.reason, ejector=ejector))
        for mount in mounts:
            root = mount.get_root()
            uri = root.get_uri()
            if uri.startswith(sidebar.PHONE_URIS):
                out.append(Drive(CAMERA, mount.get_name(), root.get_path(), mount, ejector=mount))
            elif uri.startswith("file://") and "/gvfs/" not in (root.get_path() or ""):
                out.append(Drive(STICK, mount.get_name(), root.get_path(), mount, ejector=mount))
        for volume in volumes:
            if volume.get_mount() is None and volume.can_mount() and not ownstorage.built_in(volume):
                out.append(Drive(STICK, volume.get_name(), None, volume, why="Not open"))
        return out

    def network(self):
        """Folders on other computers: connected ones, then those kept."""
        out, there = [], set()
        for mount in self.monitor.get_mounts():
            root = mount.get_root()
            uri, path = root.get_uri(), root.get_path()
            if mount.is_shadowed() or uri.startswith(("file://",) + tuple(sidebar.PHONE_URIS)):
                continue
            out.append(Drive(NETWORK, mount.get_name(), path, mount, uri=uri, ejector=mount))
            there.add(uri.rstrip("/"))
        for uri, label in sidebar.read_bookmarks():
            if names.uri_to_path(uri) is not None:
                continue
            if uri.rstrip("/") in there:
                next(d for d in out if d.uri.rstrip("/") == uri.rstrip("/")).kept = True
            else:
                out.append(Drive(NETWORK, label, uri=uri, kept=True))
        return out

    def names(self):
        """[(path, name)] for data.where()."""
        return [(d.path, d.name) for d in self.storage() + self.network() if d.path and d.path != data.HOME]

    def of(self, path):
        """The Drive PATH is on (the phone's own storage when on no other)."""
        best = None
        for drive in self.storage() + self.network():
            root = (drive.path or "").rstrip("/")
            if root and (path == root or path.startswith(root + "/")) and (best is None or len(root) > len(best.path)):
                best = drive
        return best

    # -- open, put away
    def open(self, drive, window, done):
        """Open DRIVE and call DONE(path); says itself what went wrong."""
        if drive.path:
            done(drive.path)
        elif drive.kind == NETWORK:
            self.connect_to(drive.uri, window, done)
        elif isinstance(drive.obj, Gio.Volume):
            self._mount(drive.obj, window, done)
        elif drive.obj is not None and drive.obj.gvolume is not None:
            self._mount(drive.obj.gvolume, window, done)
        elif drive.obj is not None and drive.obj.info.state == "closed":
            drivetools.open_block(window, drive.obj.info.fs, done)
        else:
            km.message(window, "“%s” cannot be opened" % drive.name,
                       "%s. A card or stick from a camera or another computer may need to be formatted here, which "
                       "deletes what is on it." % (drive.why or "KiteOS does not know how it is written"))

    def _mount(self, volume, window, done):
        def finished(vol, result):
            try:
                vol.mount_finish(result)
            except GLib.Error as e:
                if not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.FAILED_HANDLED):
                    wrong = "ncorrect passphrase" in e.message or "o key available" in e.message
                    km.message(window, "Could not open “%s”" % vol.get_name(),
                               "That password was not right." if wrong else e.message)
                return
            mount = vol.get_mount()
            path = mount.get_root().get_path() if mount is not None else None
            if path:
                done(path)
        volume.mount(Gio.MountMountFlags.NONE, Asker(window, volume.get_name()), None, finished)

    def connect_to(self, uri, window, done, keep=False, failed=None):
        gfile = Gio.File.new_for_uri(uri)
        cancel = Gio.Cancellable()

        def there():
            path = gfile.get_path()
            if not path:
                failed_with("%s is connected, but its files cannot be shown here." % uri)
                return
            if keep:
                sidebar.add_network_bookmark(uri)
            done(path)

        def failed_with(words):
            (failed or (lambda text: km.message(window, "Could not connect", text)))(words)

        def finished(f, result):
            try:
                f.mount_enclosing_volume_finish(result)
            except GLib.Error as e:
                if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.ALREADY_MOUNTED):
                    pass
                elif e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.FAILED_HANDLED) or \
                        e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
                    failed_with("")
                    return
                else:
                    failed_with(e.message)
                    return
            there()
        gfile.mount_enclosing_volume(Gio.MountMountFlags.NONE, Asker(window, host_of(uri)), cancel, finished)
        return cancel

    def eject(self, drive, window, done):
        """Write out what is still in memory and let go: DONE(None) when it can
        be taken out, DONE(words) when not."""
        obj = drive.ejector
        operation = Asker(window, drive.name)

        def finished(thing, result, how):
            try:
                getattr(thing, how + "_finish")(result)
                done(None)
            except GLib.Error as e:
                # Everything is written and closed; what failed is the order to push it out. A card in the phone's slot has no such
                # thing, nor have most sticks.
                if not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.BUSY) and thing is drive.ejector and ownstorage.nothing_open(thing):
                    return done(None)
                if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.BUSY) or "busy" in e.message.lower():
                    done("Something is still using it. Close what is open from it, and try again.")
                elif not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.FAILED_HANDLED):
                    done(e.message)
                else:
                    done("")
        none = Gio.MountUnmountFlags.NONE
        if isinstance(obj, Gio.Drive) and not obj.can_eject() and obj.can_stop():
            obj.stop(none, operation, None, finished, "stop")
        elif isinstance(obj, (Gio.Drive, Gio.Volume)) or (isinstance(obj, Gio.Mount) and obj.can_eject()):
            obj.eject_with_operation(none, operation, None, finished, "eject_with_operation")
        elif isinstance(obj, Gio.Mount):
            obj.unmount_with_operation(none, operation, None, finished, "unmount_with_operation")
        else:
            done("It is not open.")


def card_name(kind, title):
    """A card or stick without a name of its own ("64 GB FAT") is called what it is."""
    plain = names.shown(title).strip()
    if not plain or re.match(r"[\d.]+ [KMGT]?B( |$)", plain):
        return "SD card" if kind == CARD else "USB stick"
    return plain


def host_of(uri):
    rest = uri.split("://", 1)[-1]
    return rest.split("/", 1)[0].split("@")[-1] or uri


def met_first(message, choices):
    """GVfs' question about a server it does not know ("Identity Verification Failed", of a computer that has done nothing wrong), in words
    that say what to do. Anything else, and other languages, as they are."""
    found = re.search(r"identity of “([^” ]+).*?first time.*?“(SHA256:[^”]+|[0-9a-fA-F:]{32,})”", message, re.S)
    if found is None or len(choices) != 2:
        return message, choices
    return ("Is this the right computer?\nThis phone has not met %s before. It shows this code: %s\n\nAt home you can go on. Elsewhere, compare "
            "the code with whoever looks after that computer." % found.groups(), ["It is the right one", "Cancel"])


class Asker(Gio.MountOperation):
    """Answers GVfs' questions with sheets: name and password for a network
    folder or a locked drive, and choices ("it is in use")."""
    __gtype_name__ = "KiteMediaAsker"

    def __init__(self, window, name):
        super().__init__()
        self.where, self.title = window, name
        self.typed = None                       # the name that was given; asked again, one of the two was wrong

    def do_ask_password(self, _message, user, domain, flags):
        GLib.idle_add(self._password, user, domain, flags)

    def _password(self, user, domain, flags):
        wants = Gio.AskPasswordFlags
        sheet = km.Sheet(self.where, self.title, on_closed=lambda _r: self._closed(sheet))
        words = "Sign in to open it." if flags & wants.NEED_USERNAME else "It is locked with a password."
        if self.typed is not None:
            words = "The name or the password was not right. Try again." if flags & wants.NEED_USERNAME else "That password was not right. Try again."
        sheet.add(km.Label(words, lines=3, use="second"))
        name = password = realm = None
        if flags & wants.NEED_USERNAME:
            name = km.Field("Name", self.typed or user or "", purpose="name")
            sheet.add(name)
        if flags & wants.NEED_DOMAIN and domain and domain.upper() != "WORKGROUP":
            realm = km.Field("Domain", domain)
            sheet.add(realm)
        if flags & wants.NEED_PASSWORD:
            password = km.Field("Password", purpose="password", on_done=lambda _t: answer())
            sheet.add(password)
        keep = None
        if flags & wants.SAVING_SUPPORTED:
            keep = km.SwitchRow("Remember the password", active=True)
            sheet.add(km.Card(keep))

        def answer(guest=False):
            self.typed = name.get_text() if name is not None else ""
            if name is not None:
                self.set_username(name.get_text())
            if flags & wants.NEED_DOMAIN:
                self.set_domain(realm.get_text() if realm is not None else domain or "")
            if password is not None:
                self.set_password(password.get_text())
            self.set_anonymous(guest)
            self.set_password_save(Gio.PasswordSave.PERMANENTLY if keep is not None and keep.switch.get_active() and
                                   not guest else Gio.PasswordSave.NEVER)
            sheet.result = True
            sheet.close()
            self.reply(Gio.MountOperationResult.HANDLED)
        foot = Gtk.Box(spacing=metrics.GAP, homogeneous=True)
        if flags & wants.ANONYMOUS_SUPPORTED:
            foot.pack_start(km.BigButton("As a guest", lambda: answer(True), kind="plain"), True, True, 0)
        foot.pack_start(km.BigButton("Open", answer), True, True, 0)
        sheet.set_foot(foot)
        sheet.open()
        (name if name is not None and not (self.typed or user) else password or name).entry.grab_focus()
        return False

    def _closed(self, sheet):
        if not sheet.result:
            self.reply(Gio.MountOperationResult.ABORTED)

    def do_ask_question(self, message, choices):
        GLib.idle_add(self._question, message, list(choices))

    def _question(self, message, choices):
        message, choices = met_first(message, choices)
        first, _nl, rest = message.partition("\n")
        actions = [(None, words, lambda n=n: self._chosen(n)) for n, words in enumerate(choices)]
        state = {"answered": False}
        self._state = state
        sheet = km.ActionSheet(self.where, first, actions, text=rest or None)
        sheet.on_closed = lambda _r: GLib.idle_add(lambda: (state["answered"] or
                                                            self.reply(Gio.MountOperationResult.ABORTED)) and False)
        sheet.open()
        return False

    def _chosen(self, n):
        self._state["answered"] = True
        self.set_choice(n)
        self.reply(Gio.MountOperationResult.HANDLED)
