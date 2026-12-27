#!/usr/bin/python3
"""Files' form for formatting a card, with a card that is not there: the longest dialog of a laptop's on the phone."""
import sys

sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/apps", "/usr/lib/kite/ui"]
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
from gi.repository import GLib, Gtk  # noqa: E402

km.Page
from kitefiles import drivetools, udisks as u  # noqa: E402

B, D, SIZE = "/org/freedesktop/UDisks2/block_devices/", "/org/freedesktop/UDisks2/drives/Card", 32 * 10 ** 9


def block(name, **more):
    return dict({"Device": list(name.encode()), "PreferredDevice": list(name.encode()), "Symlinks": [], "Drive": D, "Size": SIZE, "IdType": "",
                 "IdLabel": "", "IdUsage": "", "HintSystem": False, "HintIgnore": False, "CryptoBackingDevice": "/", "DeviceNumber": 0,
                 "MDRaidMember": "/", "ReadOnly": False}, **more)


OBJS = {D: {u.DRIVE: {"Removable": True, "ConnectionBus": "sdio", "MediaRemovable": False, "MediaAvailable": True, "Optical": False,
                      "MediaCompatibility": [], "Model": "SD32G", "Vendor": "", "Size": SIZE}},
        B + "card": {u.BLOCK: block("/dev/card"), u.PTABLE: {"Type": "dos"}},
        B + "card1": {u.BLOCK: block("/dev/card1", IdType="exfat", IdLabel="CAMERA", IdUsage="filesystem"), u.FS: {"MountPoints": []},
                      u.PART: {"Table": B + "card", "Number": 1}}}


def ask(window):
    print("format:", drivetools.FormatDialog(window, OBJS, D).ask(), flush=True)
    return False


def make(app):
    window = km.PhoneWindow(application=app, title="Files")
    window.push(km.Page("Files", Gtk.Box()))
    GLib.timeout_add(400, ask, window)
    return window


km.Application("org.kiteos.Test.Format", make, name="kite-files").run(sys.argv[:1])
