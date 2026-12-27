"""Screenshot on a phone (docs/design/screens/Screenshot): a picture or a video of
the screen, now or in a few seconds. (Power and Volume down together take a
picture anywhere: that is the shell's, with its small card.)

Taking, recording, pausing, joining and saving are kite-screenshot-app's own.
Two things differ. A picture is saved at once: there is no "not saved yet" that
could be forgotten. And there is no choice of an area or a window: a phone shows
one app, and Preview crops with a finger better than one can aim beforehand.

A video goes on while other apps are in front, so this app is not paused and
the phone stays awake until it is stopped (kiteapps.awake.Work).
"""

import gi

gi.require_version("Gtk", "3.0")
import cairo  # noqa: E402
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from kiteapps import awake, ticker  # noqa: E402
from kitefiles import trash  # noqa: E402
from kitemobile import glass, metrics  # noqa: E402

from . import away, called, launch, share, space  # noqa: E402
from .form import Form, Nothing  # noqa: E402
from .parts import ToolBar  # noqa: E402

STOP_WORDS = "Stop it here, or in Screenshot."
VIDEO = (720, 20)               # what this processor encodes beside the app that is filmed


class Shown(Gtk.DrawingArea):
    """The picture, whole, as large as there is room, with KiteOS's round corners."""

    def __init__(self):
        super().__init__()
        self.pixbuf = self.surface = None
        km.set_name(self, "The screenshot")
        self.connect("draw", self._draw)

    def set_from_pixbuf(self, pixbuf, _full=None):
        self.pixbuf, self.surface = pixbuf, None
        self.queue_draw()

    def _draw(self, _w, cr):
        if self.pixbuf is None:
            return False
        w, h = self.get_allocated_width(), self.get_allocated_height()
        pw, ph = self.pixbuf.get_width(), self.pixbuf.get_height()
        k = min(w / pw, h / ph)
        x, y = (w - pw * k) / 2.0, (h - ph * k) / 2.0
        glass.outline(cr, x, y, pw * k, ph * k, metrics.ROUND, metrics.ROUND)
        cr.save()
        cr.clip_preserve()
        cr.translate(x, y)
        cr.scale(k, k)
        Gdk.cairo_set_source_pixbuf(cr, self.pixbuf, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_GOOD)
        cr.paint()
        cr.restore()
        found, line = self.get_style_context().lookup_color("km_line")
        if found:
            cr.set_source_rgba(line.red, line.green, line.blue, line.alpha)
            cr.set_line_width(1)
            cr.stroke()
        return False


def window(Base, shots, screenrec):         # noqa: N803 - a class
    screenrec.SMALL = VIDEO

    class PhoneShooter(Base):
        # a phone's windows shrink away, on slow cores for longer than the laptop's 350 ms: the picture had this
        # window in it then, half faded
        GONE_AFTER = 900

        def _build(self):
            self.phone = Form(self)
            self.mode, self.now, self.hold, self.leaving = "screen", "capture", None, False
            self.stack = self
            for name in ("title_label", "hint_label", "delay_row", "sound_row", "warning_label", "warning", "window_note",
                         "mode_group", "copy_button", "open_button", "paint_button", "save_as_button", "save_button",
                         "rec_hint", "pause_icon", "back_button"):
                setattr(self, name, Nothing())
            self.caption, self.video_caption = km.Label("", use="second", xalign=0.5), km.Label("", use="second", xalign=0.5)
            self.preview = Shown()
            self.take_button = km.BigButton("Take a screenshot", self.take, icon="camera-photo-symbolic")
            self.record_button = km.BigButton("Start recording", self.record, icon="media-record-symbolic")
            self.pages = {}
            self.ticker = Nothing()             # the time counts on the recording's page
            self.phone.push(self._capture_page())

        def on_rescued(self, found):
            if found and not self.closed:
                self.phone.snack("A recording that was cut off is in Videos: %s" % called(found[0]))

        def get_visible_child_name(self):       # what the laptop's code asks its stack
            return self.now

        def set_centre(self, _widget):
            """A phone's title row has no middle."""

        # ------------------------------------------------------ choosing --
        def _capture_page(self):
            both = Gtk.Box()
            for button in (self.take_button, self.record_button):
                button.show_all()
                button.set_no_show_all(True)
                both.pack_start(button, True, True, 0)
            page = self.capture = km.Page("Screenshot", foot=both)
            self.sound_card = km.Card(km.Row("Sound", icon="audio-volume-high-symbolic", value="None", on_activate=self._pick_sound))
            self.about = km.Label("", "km-second", lines=5, use="second")
            page.add(km.Segmented([("picture", "Picture", "camera-photo-symbolic"), ("video", "Video", "camera-video-symbolic")],
                                  self.set_kind, self.kind, name="Picture or video"),
                     km.Section("When"),
                     km.Segmented([(0, "Now"), (3, "In 3 s"), (10, "In 10 s")],
                                  lambda v: setattr(self, "delay", int(v)), 0, name="When"),
                     self.sound_card, self.about)
            self.sound_card.show_all()
            self.sound_card.set_no_show_all(True)
            return page

        def _pick_sound(self):
            names = {"computer": "What the phone plays"}
            items = [(key, names.get(key, words)) for key, words in screenrec.SOUNDS]

            def chosen(key):
                self.sound = key
                self.sound_card.get_children()[0].set_value(dict(items)[key])
            km.choose(self, "Sound of the video", items, self.sound, chosen)

        def set_mode(self, mode):
            self.mode = "screen"
            video = self.kind == "video"
            missing = screenrec.tools_missing("screen") if video else [t for t in shots.tools_missing() if t != "slurp"]
            self.about.set_text(screenrec.missing_text(missing, video) or (
                "The whole screen is filmed, and what you open next with it. It goes on until you stop it in the shade or here."
                if video else "This window goes away first. Power and Volume down together take a screenshot anywhere, at once."))
            self.sound_card.set_visible(video)
            self.take_button.set_visible(not video)
            self.record_button.set_visible(video)
            self.take_button.set_sensitive(not missing)
            self.record_button.set_sensitive(not missing and not self.session.active)

        # ----------------------------------------------- one page a state --
        def show_page(self, name):
            before, self.now = self.now, name
            filming = self.session.active
            if filming and self.hold is None and hasattr(awake, "Work"):
                self.hold = awake.Work("kite-screenshot", "Recording the screen")
            elif not filming and self.hold is not None:
                self.hold.done()
                self.hold = None
            if name != before or name == "capture":
                if self.phone.top() is not self.capture:
                    self.phone.pop(self.capture)
                if name != "capture":
                    self.phone.push({"result": self._result_page, "recording": self._recording_page,
                                     "video": self._video_page}[name]())
            self.update_tick()

        def _over(self, page):
            """Back, or the page is left: to the first page."""
            def left():
                self._apart(self.preview, self.caption, self.video_caption)     # used again on the next page
                if self.now == page.state_name:
                    self.show_capture()
            page.on_left = left
            return page

        # -- a picture
        def _taken(self, taken):
            super()._taken(taken)
            if taken is not None:
                self.save(then=lambda _path: self.caption.set_text("Saved in Pictures, Screenshots"))

        def _result_page(self):
            page = km.Page("Screenshot taken", scroll=False, foot=ToolBar([
                ("send-to-symbolic", "Share", lambda: self.saved_path and share.files(self, [self.saved_path])),
                ("document-edit-symbolic", "Edit", self.open_in_images),
                ("edit-copy-symbolic", "Copy", lambda: (self.copy(), self.phone.snack("Copied"))),
                ("edit-delete-symbolic", "Delete", self.throw_away)]))
            page.state_name = "result"
            self._apart(self.preview, self.caption)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.CARD_GAP)
            for side in ("start", "end", "bottom"):
                getattr(box, "set_margin_" + side)(space.MARGIN)
            box.pack_start(self.preview, True, True, 0)
            box.pack_start(self.caption, False, False, 0)
            page.fill(box)
            return self._over(page)

        @staticmethod
        def _apart(*widgets):
            for widget in widgets:
                if widget.get_parent() is not None:
                    widget.get_parent().remove(widget)

        def open_in_images(self):
            self.save(then=lambda path: launch.open_files([path], self))

        def throw_away(self, path=None):
            path = path or self.saved_path
            thrown = away.throw(self, path) if path else True        # (it could not be saved: there is no file)
            if thrown is None:
                return
            self.saved_path = self.video_path = None
            self.show_capture()

            def back():
                try:
                    trash.restore(thrown)
                except OSError as e:
                    km.message(self, "Could not put it back", e.strerror or str(e))
            if thrown is True:
                self.phone.snack("Deleted")
            else:
                self.phone.snack("Moved to the trash", undo=back)

        # -- a video
        def _recording_page(self):
            self.elapsed_label = km.Number("0:00")
            self.ticker.set_running(False)
            self.ticker = ticker.Ticker(self.elapsed_label, self._tick, next_delay=lambda: 1 - self.session.elapsed() % 1)
            self.rec_title = km.Label("Recording", use="head", xalign=0.5)
            self.rec_detail = km.Label("", use="second", xalign=0.5, lines=2)
            self.pause_button = km.BigButton("Pause", self.toggle_pause, kind="plain")
            self.pause_label = self.pause_button.words
            self.stop_button = km.BigButton("Stop", self.stop_recording, kind="danger")
            pair = Gtk.Box(spacing=space.CARD_GAP, homogeneous=True)
            pair.pack_start(self.pause_button, True, True, 0)
            pair.pack_start(self.stop_button, True, True, 0)
            page = km.Page("Recording", scroll=False, foot=pair)
            page.state_name = "recording"
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.HEAD_GAP, valign=Gtk.Align.CENTER)
            hint = km.Label("Go to any app: the recording goes on.", use="second", xalign=0.5, lines=2)
            for label in (self.rec_title, self.elapsed_label, self.rec_detail, hint):
                box.pack_start(label, False, False, 0)
            page.fill(box)
            page.quiet_back = True
            page.on_back = lambda: self.phone.snack("The recording goes on until you stop it") or True
            return page

        def show_recording(self):
            if self.now != "recording":
                self.show_page("recording")     # its labels are made with it
            super().show_recording()

        def show_tray(self):
            """The shade has the Stop button."""

        def _video_page(self):
            page = km.Page("Recording saved", scroll=False, foot=ToolBar([
                ("send-to-symbolic", "Share", lambda: self.video_path and share.files(self, [self.video_path])),
                ("media-playback-start-symbolic", "Play", lambda: launch.open_files([self.video_path], self)),
                ("folder-symbolic", "In Files", self.show_video_in_files),
                ("edit-delete-symbolic", "Delete", lambda: self.throw_away(self.video_path))]))
            page.state_name = "video"
            self._apart(self.video_caption)
            self.video_caption.set_line_wrap(True)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.MARGIN, valign=Gtk.Align.CENTER)
            box.pack_start(kiteui.icon_image("video-x-generic", 48), False, False, 0)
            box.pack_start(self.video_caption, False, False, 0)
            for side in ("start", "end"):
                getattr(box, "set_margin_" + side)(space.MARGIN)
            page.fill(box)
            return self._over(page)

        def on_destroy(self, *args):
            super().on_destroy(*args)
            if self.hold is not None:
                self.hold.done()
                self.hold = None

        def on_delete(self, *args):
            """The card was swiped away. A phone has no hidden windows to find
            again: a recording ends, is saved, and then the app goes."""
            if self.session.active:
                self.leaving = True
                self.stop_recording()
            return super().on_delete(*args)

        def present(self):
            if not self.leaving:
                super().present()

        def show_video(self, path, seconds):
            super().show_video(path, seconds)
            if self.leaving:
                GLib.idle_add(lambda: self.destroy() and False)
    return PhoneShooter
