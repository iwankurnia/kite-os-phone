"""phoneshell: KiteOS's shell on a phone (docs/MOBILE-SHELL.md).

One process (kite-mobile-shell, application org.kiteos.Shell) shows Home, the
bars, Start, both shades, Task view's words and the small cards. What it knows
comes from kite-shell's own services, used as modules (kiteshell.notify,
quick.Status, mpris, media, flight, hotspot, power, hang ...); how it looks
comes from kitemobile. The compositor moves everything (docs/MOTION-CONTRACT.md).

Files without GTK, tested on their own: arrange, notes, tiles, pinpad, words."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL_LIB = os.environ.get("KITE_SHELL_LIB", "/usr/lib/kite/shell")
SHARE = os.environ.get("KITE_MOBILE_SHARE", "/usr/share/kite/mobile")


def paths():
    """kitemobile, kiteshell and kiteui can be imported from here on."""
    for path in (SHELL_LIB, os.environ.get("KITE_UI_DIR", "/usr/lib/kite/ui"), os.path.dirname(HERE)):
        if path not in sys.path:
            sys.path.append(path)


def log(text):
    print("kite-mobile-shell: %s" % text, flush=True)


paths()
