"""Is this a phone with the image's test tools: USB network and ssh? The image
switches them on through systemd units (docs/IMAGE.md); without them there is
no page Developer."""
import glob
import os

UNITS = ("/usr/lib/systemd/system", "/etc/systemd/system")


def usb_unit():
    """The unit that gives a computer a network over the USB cable, or None."""
    for folder in UNITS:
        for path in sorted(glob.glob(os.path.join(os.environ.get("KITE_ROOT", "") + folder, "kite-usb*.service"))):
            return os.path.basename(path)
    return None


def has_ssh():
    return any(os.path.exists(os.environ.get("KITE_ROOT", "") + p) for p in ("/usr/sbin/sshd",))


def installed():
    return usb_unit() is not None
