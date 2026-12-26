"""kitemedia: the phone form of KiteOS's Files, Camera, Music, Video, Preview,
Notes, Text Editor, Terminal, Calculator, Screenshot, Sound Recorder, Paint
and Font Viewer (docs/MOBILE-APPS.md).

Each app is one module (Files a package) with make_app(), which the laptop's
app calls first thing on a phone (kiteapps.common.phone). What an app knows and
does stays where it is, in kiteapps, kitefiles, kitepaint and kitenotes: here
are only the screens.

Shared:
    longlist   rows or pictures by the thousand, a screenful of widgets
    pictures   small pictures made off the main loop, few kept
    shade      progress and news in the notification shade
    share      "Share": the shell's sheet, or our own
    launch     open a file with another app, in a scope of its own
    media      sound and picture players (GStreamer), MPRIS
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APPS_DIR = os.environ.get("KITE_APPS_DIR", "/usr/lib/kite/apps")
SHELL_DIR = os.environ.get("KITE_SHELL_LIB", "/usr/lib/kite/shell")
SHARE_DIR = os.environ.get("KITE_MOBILE_SHARE", "/usr/share/kite/mobile")
CSS = os.path.join(SHARE_DIR, "media.css")


def paths():
    """kitemobile, kiteapps, kitefiles and kiteshell can be imported from here on."""
    for path in (os.path.dirname(HERE), APPS_DIR, SHELL_DIR):
        if path not in sys.path:
            sys.path.append(path)


paths()


def look():
    """The kit's style sheet and ours, once."""
    if not getattr(look, "done", False):
        look.done = True
        import kiteui
        from kitemobile import look as kit
        kiteui.init(None)
        kit.load()
        kit.app_css(CSS)
        from kiteapps import clockring
        from kitefiles import names, thumbs
        thumbs.SMALL_CACHE = True
        if clockring.twelve_hours():
            names.clock = twelve


def twelve(t):
    """"2:05 pm", in every language: strftime has no word for it in German and others."""
    return "%d:%02d %s" % (t.tm_hour % 12 or 12, t.tm_min, "am" if t.tm_hour < 12 else "pm")


def called(path):
    """The name of the file or folder PATH, as it can be put on the screen."""
    from kitefiles import names
    return names.shown(os.path.basename(path.rstrip("/")) or path)


def plural(n, one, many=None):
    """"1 file", "2 files"."""
    return "%s %s" % ("{:,}".format(n), one if n == 1 else many or one + "s")
