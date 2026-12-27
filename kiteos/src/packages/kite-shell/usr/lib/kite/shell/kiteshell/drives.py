"""Removable drives for the shell (what thunar-volman did in the XFCE session).

When a USB stick, SD card or phone is plugged in, GVfs's volume monitor says
so; the shell mounts it and shows a notice with an "Open" button that opens it
in Files. Nothing is polled: Gio.VolumeMonitor delivers udisks2's events.

Rules:
* only volumes that can be removed (or ejected) and that the system marks as
  "automount" are mounted, so internal partitions are left alone;
* a volume that was already there when the shell started is not announced
  (no burst of notices at login), but is mounted if it should be;
* the choice lives in ~/.config/kite/desktop.json: "automount" (default
  true) and "automount_open" (default false: a notice, not a window).

Costs nothing while idle: one D-Bus match on udisks2 through GVfs.
"""
import json
import os

from gi.repository import Gio, GLib

CONFIG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                      "kite", "desktop.json")
FILES = ("kite-files", "thunar", "nautilus", "xdg-open")


def settings():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    return {"automount": bool(data.get("automount", True)),
            "open": bool(data.get("automount_open", False))}


def wanted(removable, can_eject, should_automount, already_mounted):
    """Mount this volume on our own?"""
    return bool(should_automount and (removable or can_eject) and not already_mounted)


UNLOCKED_S = 3
LOCK = "org.kiteos.Lock"                        # on the bus while the lock screen is there


def locked():
    try:
        return Gio.bus_get_sync(Gio.BusType.SESSION, None).call_sync(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner", GLib.Variant("(s)", (LOCK,)),
            GLib.VariantType.new("(b)"), Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
    except GLib.Error:
        return False


def is_encrypted(device):
    """What udev says of DEVICE ("/dev/sdb1")."""
    try:
        number = os.stat(device).st_rdev
        with open("/run/udev/data/b%d:%d" % (os.major(number), os.minor(number)), encoding="utf-8", errors="replace") as f:
            text = f.read()
    except (OSError, TypeError):
        return False
    return "E:ID_FS_USAGE=crypto\n" in text or "E:ID_FS_TYPE=BitLocker\n" in text


def file_manager():
    for name in FILES:
        path = GLib.find_program_in_path(name)
        if path:
            return path
    return None


class Drives:
    def __init__(self, app):
        self.app = app
        self.monitor = Gio.VolumeMonitor.get()
        self.monitor.connect("volume-added", self.on_volume_added)
        self.monitor.connect("mount-added", self.on_mount_added)
        self.announce = set()                     # volume ids we mounted ourselves
        self.later = {}                           # plugged in while the screen was locked
        Gio.bus_watch_name(Gio.BusType.SESSION, LOCK, Gio.BusNameWatcherFlags.NONE, None, self.unlocked)
        action = Gio.SimpleAction.new("open-location", GLib.VariantType.new("s"))
        action.connect("activate", lambda _a, uri: self.open(uri.get_string()))
        app.add_action(action)
        # Volumes present at start: mount quietly.
        for volume in self.monitor.get_volumes():
            self.consider(volume, quiet=True)

    @staticmethod
    def removable(volume):
        drive = volume.get_drive()
        return bool(drive and (drive.is_removable() or drive.is_media_removable()))

    def just_come(self, volume):
        """GVfs says so of what appears within five seconds of its drive (later it is a drive somebody works on)."""
        return volume.should_automount()

    def consider(self, volume, quiet=False):
        if not settings()["automount"]:
            return
        if not wanted(self.removable(volume), volume.can_eject(), self.just_come(volume),
                      volume.get_mount() is not None):
            return
        key = volume.get_identifier("unix-device") or volume.get_name()
        if not quiet:
            self.announce.add(key)
        if locked():                            # plugged in by somebody else, perhaps: when its owner is back
            self.later[key] = (volume, quiet)
            return
        volume.mount(Gio.MountMountFlags.NONE, None, None, self.mounted, key)

    def unlocked(self, *_args):
        """The lock screen's name has gone from the bus; one that died comes back within a second or two."""
        if self.later:
            GLib.timeout_add_seconds(UNLOCKED_S, self.open_later)

    def open_later(self):
        """What was plugged in while the screen was locked."""
        if locked():
            return False                        # (it was the lock screen starting again)
        later, self.later = self.later, {}
        there = {v.get_identifier("unix-device") or v.get_name() for v in self.monitor.get_volumes()}
        for key, (volume, quiet) in later.items():
            if key in there:
                self.consider(volume, quiet)
        return False

    def mounted(self, volume, result, key):
        try:
            volume.mount_finish(result)
        except GLib.Error as e:
            said = key in self.announce
            self.announce.discard(key)
            if e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.ALREADY_MOUNTED):
                return
            print("kiteshell.drives: %s: %s" % (key, e.message))
            if said:
                self.say_why(volume, key)

    def say_why(self, volume, key):
        """It could not be opened: locked with a password (Files asks for it), or damaged."""
        name = volume.get_name() or "The drive"
        locked_one = volume.get_identifier("class") == "device" and is_encrypted(volume.get_identifier("unix-device"))
        note = Gio.Notification.new("%s is locked" % name if locked_one else "%s could not be opened" % name)
        note.set_category("x-kite.answer")
        note.set_body("It is encrypted. Open it in Files and type its password." if locked_one else
                      "It may be damaged, or have a format that this computer does not know. Files can check it.")
        icon = volume.get_symbolic_icon()
        if icon is not None:
            note.set_icon(icon)
        note.add_button_with_target("Open Files", "app.open-location", GLib.Variant("s", "computer:"))
        note.set_default_action_and_target("app.open-location", GLib.Variant("s", "computer:"))
        self.app.send_notification("drive-" + key, note)

    def on_volume_added(self, _monitor, volume):
        self.consider(volume)

    def on_mount_added(self, _monitor, mount):
        volume = mount.get_volume()
        if volume is None:
            return
        key = volume.get_identifier("unix-device") or volume.get_name()
        if key not in self.announce:
            return
        self.announce.discard(key)
        uri = mount.get_root().get_uri()
        if settings()["open"]:
            self.open(uri)
            return
        note = Gio.Notification.new(mount.get_name())
        note.set_body("Connected. Remove it safely from Files when you are done.")
        icon = mount.get_symbolic_icon()
        if icon is not None:
            note.set_icon(icon)
        note.add_button_with_target("Open", "app.open-location", GLib.Variant("s", uri))
        note.set_default_action_and_target("app.open-location", GLib.Variant("s", uri))
        self.app.send_notification("drive-" + key, note)

    @staticmethod
    def open(uri):
        program = file_manager()
        if program:
            try:
                started = GLib.spawn_async([program, uri], flags=GLib.SpawnFlags.DEFAULT)
                from . import appscope      # the file manager in a scope of its own
                appscope.spawned(started, program)
            except GLib.Error as e:
                print("kiteshell.drives: %s" % e.message)


_state = None


def start(app):
    global _state
    _state = Drives(app)
    return _state
