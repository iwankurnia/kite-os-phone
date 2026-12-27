"""Pictures for another app: chosen from the phone's photos, or taken now.

    pick.photos(window, answer, multiple=False)     a page with the photos by month; ANSWER([paths]), empty: Back
    pick.camera(answer, video=False, still=True, env=None)
                                                    Camera, which hands over what it takes; ANSWER([path]), empty: put away

What is taken for another app is no photo of one's own: it goes into the folder of things that are only there to be handed
on (share.py) and is thrown away after a day.
"""
import os
import tempfile

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, Gio, GLib  # noqa: E402

from kitemobile import metrics  # noqa: E402

from . import look, share  # noqa: E402
from .files import data  # noqa: E402
from .longlist import PHOTOS, Look, LongList  # noqa: E402
from .parts import symbol_surface  # noqa: E402
from .pictures import Pictures  # noqa: E402

CAMERA = os.environ.get("KITE_CAMERA", "kite-camera")


class Photos(km.Page):
    def __init__(self, answer, multiple=False):
        self.button = km.BigButton("Choose", self.done) if multiple else None
        super().__init__("Choose photos" if multiple else "Choose a photo", foot=self.button)
        self.answer, self.multiple = answer, multiple
        self.pics = Pictures(Gdk.Display.get_default().get_monitor(0).get_scale_factor())
        self.longs = LongList(self.scroller, self.describe, self.tapped, kind=PHOTOS)
        self.add(self.longs)
        self.on_shown, self.on_left = self.load, self.left
        if multiple:
            self.longs.set_selecting(True)
            self.button.set_sensitive(False)

    def load(self):
        folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or os.path.expanduser("~/Pictures")
        self.set_state("loading")

        def there(found):
            if self.column is None or self.answer is None:
                return
            self.longs.set_sections(found)
            self.set_state("ready") if found else self.set_state("empty", "No photos yet", "What Camera takes and what you copy into Pictures "
                                                                 "shows up here.", "camera-photo-symbolic")
        kiteui.run_async(lambda: data.by_month(data.pictures_below(folder)), there)

    def describe(self, item):
        from kitefiles import thumbs
        px = 112 * self.pics.scale
        picture = self.pics.get((item.path, item.mtime), lambda: thumbs.load(item.path, px), lambda _k: self.longs.update(item),
                                lambda _k: item in self.longs.near)
        return Look(item.name, "", picture, full=True, name="%s, %s" % (item.name, data.day(item.mtime)),
                    symbol=symbol_surface(self, "image-x-generic-symbolic", metrics.ICON))

    def tapped(self, item):
        if not self.multiple:
            return self.done([item.path])
        self.longs.toggle(item)
        n = len(self.longs.selected)
        self.set_title("%d chosen" % n if n else "Choose photos")
        self.button.set_sensitive(n > 0)
        return None

    def done(self, paths=None):
        answer, self.answer = self.answer, None
        if paths is None:
            paths = [i.path for i in self.longs.items() if i in self.longs.selected]
        self.window.pop()
        answer(paths)

    def left(self):
        self.pics.close()
        answer, self.answer = self.answer, None
        if answer:
            answer([])


def photos(window, answer, multiple=False):
    look()
    window.push(Photos(answer, multiple))


def camera(answer, video=False, still=True, env=None):
    """STILL, VIDEO: what is wanted; both: the person chooses there. ENV: what Camera gets beside our own (a token that lets it
    come to the front). Returns False when there is no Camera."""
    folder = tempfile.mkdtemp(prefix="camera-", dir=share.folder_for_now())
    launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE)
    for name, value in (env or {}).items():
        launcher.unsetenv(name) if value is None else launcher.setenv(name, value, True)
    try:
        child = launcher.spawnv([CAMERA, "--for", "both" if still and video else "video" if video else "photo", folder])
    except GLib.Error:
        return False

    def ended(child, result):
        try:
            _ok, said, _ = child.communicate_utf8_finish(result)
        except GLib.Error:
            said = ""
        path = (said or "").strip().split("\n")[-1]
        good = os.path.dirname(path) == folder and os.path.isfile(path)
        if not good:
            try:
                os.rmdir(folder)
            except OSError:
                pass                            # (something was taken and not wanted: it goes with the day)
        answer([path] if good else [])
    child.communicate_utf8_async(None, None, ended)
    return True
