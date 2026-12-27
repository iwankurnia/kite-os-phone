"""Video on a phone (docs/design/screens/Video): the videos on the phone, and the
player. GStreamer, tracks, subtitles, resuming and MPRIS are kite-video's own
Player class; here are its screens and the fingers:

    a tap                       controls there or gone
    two taps at a side          10 seconds back or on
    sideways                    through the film, the time in the middle
    up and down, left half      brightness (put back afterwards)
    up and down, right half     loudness

Each has a button or a key as well. The picture lies under the window
(under.py), so subtitles and controls over it cost nothing while they stand still.

Left while it plays, the film stops and goes on when one comes back. "Go on when
you leave" in More lets the sound play on, with the shade's card as the remote; the
picture is not decoded meanwhile.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gst", "1.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, GdkPixbuf, GLib, Gst, Gtk  # noqa: E402

from kiteapps import common, picfile, picview, substream  # noqa: E402
from kitefiles import names, sidebar  # noqa: E402
from kitemobile import metrics  # noqa: E402

from . import away, called, plug, share, space, under  # noqa: E402
from .files import data  # noqa: E402
from .form import Form, Sight, light  # noqa: E402
from .longlist import Look, LongList  # noqa: E402
from .parts import FootPage, OverTop, symbol_surface  # noqa: E402
from .pictures import Pictures  # noqa: E402

HIDE_AFTER = int(os.environ.get("KITE_VIDEO_BARS_MS", "3000"))
SKIP = 10                       # seconds, two taps
WIDE = 90.0                     # seconds of film for a finger across the whole screen
PLAY_VIDEO = 1                  # playbin's flag for the picture


def make_sink():
    picture = under.Picture()
    return (picture.sink, picture, "own") if picture.sink is not None else None


def videos_below(folders, cancel=None, limit=5000):
    """[Item] of the videos in FOLDERS and the folders inside, the newest first."""
    from kiteapps import videodata
    out, stack, seen = [], list(folders), set()
    while stack and len(out) < limit and not (cancel is not None and cancel.is_set()):
        folder = stack.pop()
        if folder in seen:
            continue
        seen.add(folder)
        try:
            found = data.scan(folder, cancel)
        except OSError:
            continue
        for item in found:
            if item.hidden:
                continue
            if item.is_dir:
                if not os.path.islink(item.path):
                    stack.append(item.path)
            elif item.name.lower().endswith(videodata.VIDEO_EXTS):
                out.append(item)
    return sorted(out, key=lambda i: -i.mtime)


LENGTH = "tEXt::Thumb::Movie::Length"       # the shared cache's own name for it, whole seconds
lengths = {}                    # path -> seconds, as its picture was looked at


def length_of(path):
    """Seconds, or 0: from the file's head, nothing is decoded."""
    gi.require_version("GstPbutils", "1.0")
    from gi.repository import GstPbutils
    try:
        return GstPbutils.Discoverer.new(2 * Gst.SECOND).discover_uri(names.path_to_uri(path)).get_duration() // Gst.SECOND
    except GLib.Error:
        return 0


def keep(pix, path, uri, kept):
    """PIX for the shared cache, with what the freedesktop.org standard has beside it."""
    try:
        os.makedirs(os.path.dirname(kept), mode=0o700, exist_ok=True)
        width, height = pix.get_width(), pix.get_height()
        small = pix.scale_simple(128, max(1, 128 * height // width), GdkPixbuf.InterpType.BILINEAR) if width > 128 else pix
        small.savev(kept + ".kite-new", "png", ["tEXt::Thumb::URI", "tEXt::Thumb::MTime", LENGTH],
                    [uri, str(int(os.stat(path).st_mtime)), str(lengths.get(path, 0))])
        os.replace(kept + ".kite-new", kept)
    except (GLib.Error, OSError):
        pass


def still(path, side):
    """A picture out of a video for the list: the shared cache's, else one from
    a tenth of the way in, kept there for Files and Camera too. And its length."""
    from kiteapps import cameradata
    uri = names.path_to_uri(path)
    kept = cameradata.thumbnail_path(uri)
    try:
        pix = GdkPixbuf.Pixbuf.new_from_file(kept)
        if pix.get_option("tEXt::Thumb::MTime") in (None, str(int(os.stat(path).st_mtime))):
            told = pix.get_option(LENGTH) or ""
            if told.isdecimal():
                lengths[path] = int(told)
            elif not common.is_a_list(path):    # Camera's, or another program's
                lengths[path] = length_of(path)
                keep(pix, path, uri, kept)
            return pix
    except (GLib.Error, OSError):
        pass
    if common.is_a_list(path):
        return None
    pipe = Gst.parse_launch("uridecodebin name=in ! videoconvertscale ! video/x-raw,format=RGB,width=%d,pixel-aspect-ratio=1/1 ! "
                            "appsink name=out max-buffers=1 sync=false" % side)
    pipe.get_by_name("in").set_property("uri", uri)
    try:
        pipe.set_state(Gst.State.PAUSED)
        if pipe.get_state(4 * Gst.SECOND)[0] not in (Gst.StateChangeReturn.SUCCESS, Gst.StateChangeReturn.NO_PREROLL):
            return None
        ok, length = pipe.query_duration(Gst.Format.TIME)
        lengths[path] = length // Gst.SECOND if ok and length > 0 else 0
        if ok and length > 0:
            pipe.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT, length // 10)
            pipe.get_state(4 * Gst.SECOND)
        # (with a limit: a damaged film may never give a picture, and all others wait behind it)
        sample = pipe.get_by_name("out").emit("try-pull-preroll", 4 * Gst.SECOND)
        if sample is None:
            return None
        shape = sample.get_caps().get_structure(0)
        width, height = shape.get_value("width"), shape.get_value("height")
        buf = sample.get_buffer()
        good, info = buf.map(Gst.MapFlags.READ)
        if not good:
            return None
        try:
            raw = bytes(info.data)
        finally:
            buf.unmap(info)
    finally:
        pipe.set_state(Gst.State.NULL)
    pix = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(raw), GdkPixbuf.Colorspace.RGB, False, 8, width, height,
                                          len(raw) // height)
    keep(pix, path, uri, kept)
    return pix


class VideosPage(FootPage):
    """What is on the phone to watch."""

    def __init__(self, player, videodata):
        self.field = None
        super().__init__("Videos", actions=[km.IconButton("document-open-symbolic", "Open another file", player.open_dialog)],
                         on_refresh=self.reload)
        self.player, self.videodata = player, videodata
        self.pics = Pictures(Gdk.Display.get_default().get_monitor(0).get_scale_factor(), 8 * 1024 * 1024)
        self.longs = LongList(self.scroller, self.describe, lambda item: player.open_path(item.path), self.menu, self.menu)
        self.add(self.longs)
        self.on_shown = self.reload
        self.connect("map", lambda *_: self.longs.update())

    def reload(self):
        folders = [path for key, _label, path in sidebar.user_dirs() if key == "VIDEOS"]
        folders += [os.path.join(path, "Camera") for key, _label, path in sidebar.user_dirs() if key == "PICTURES"]
        if not self.longs.sections:
            self.set_state("loading")

        def done(found):
            if self.scroller.refreshing:
                self.refreshed()
            self.longs.set_sections([(None, found)])
            if found:
                self.set_state("ready")
            else:
                self.set_state("empty", "No videos yet", "What Camera records and what you copy into Videos shows up here.",
                               "video-x-generic-symbolic", ("Open a file", self.player.open_dialog))
        kiteui.run_async(lambda: videos_below(folders), done)

    def describe(self, item):
        at, long = self.player.store.position(item.path), lengths.get(item.path)
        words = [self.videodata.format_time(long)] if long else []
        words.append("goes on at %s" % self.videodata.format_time(at) if at else data.second_line(item))
        second = " · ".join(words) if long else words[0][:1].upper() + words[0][1:]
        picture = self.pics.get((item.path, item.mtime), lambda: still(item.path, 240), lambda _k: self.longs.update(item),
                                lambda _k: item in self.longs.near)
        return Look(names.without_extension(item.name), second, picture, full=True,
                    symbol=symbol_surface(self, "video-x-generic-symbolic", metrics.ICON))

    def menu(self, item):
        window = self.player
        actions = [("media-playback-start-symbolic", "Play from the start", lambda: window.open_path(item.path, start=0)),
                   ("send-to-symbolic", "Share", lambda: share.files(window, [item.path])), None,
                   ("edit-delete-symbolic", "Move to the trash", lambda: self.throw_away(item))]
        km.ActionSheet(window, item.name, actions).open()

    def throw_away(self, item):
        from kitefiles import trash
        thrown = away.throw(self.player, item.path)
        if thrown is None:
            return
        self.reload()

        def back():
            try:
                trash.restore(thrown)
            except OSError as e:
                km.message(self.player, "Could not put it back", e.strerror or str(e))
            self.reload()
        if thrown is True:
            self.player.phone.snack("Deleted “%s”" % item.name)
        else:
            self.player.phone.snack("Moved “%s” to the trash" % item.name, undo=back)


def file_number(file):
    """Which language of a file with pictures is read (None: the first, or a file of words)."""
    return getattr(file, "number", None)


def window(Base, videodata):                    # noqa: N803 - a class
    class PhonePlayer(Base):
        """See kite-video's Player."""

        # -------------------------------------------------------- screens --
        def _build(self):
            self.phone = Form(self)
            self.drawn = False
            self.connect_after("draw", lambda *_: setattr(self, "drawn", True))
            self.see_through = under.see_through(self)
            light(self, False, "kk-see-through")
            self.brightness = None              # (kiteshell's, the value before) once a finger moved it
            self.loudness = None
            self.shown = False                  # the player is the page on top
            self.used = False
            self.unseen = False
            self.goes_on = False
            self.turned = False
            self.waiting = None
            self.gesture = None
            self.plug = plug.Plug(lambda: self.want_play and self.toggle_play())    # headphones pulled out

            over = self.overlay = Gtk.Overlay()
            self.area = Gtk.EventBox(visible_window=False)
            self.area.set_above_child(True)     # the picture has a window of its own, which would take the finger
            over.add(self.area)
            self.sub_css = Gtk.CssProvider()
            self.sub_label, self.sign_label = self._words_label(Gtk.Align.END), self._words_label(Gtk.Align.START)
            self.tracks = substream.Tracks(self._subtitles_came)        # those in the film
            self.pic_view = picview.PictureLayer()                      # and the ones that are pictures
            over.add_overlay(self.pic_view)
            over.set_overlay_pass_through(self.pic_view, True)
            self.chip, self.chip_again = Gtk.Box(), Gtk.Button()        # the laptop's; here it is a snack

            self.word = km.Label("", "kk-over-word", xalign=0.5, use="head")        # what a finger does now
            self.word.set_halign(Gtk.Align.CENTER)
            self.word.set_valign(Gtk.Align.CENTER)
            self.word.set_no_show_all(True)
            over.add_overlay(self.word)
            over.set_overlay_pass_through(self.word, True)

            self.top_row = OverTop()
            back = km.IconButton("go-previous-symbolic", "Back", self.phone.frame.back, side="start")
            self.title_words = km.Label("", use="head")
            more = km.IconButton("view-more-symbolic", "More", self.more, side="end")
            self.top_row.row.pack_start(back, False, False, 0)
            self.top_row.row.pack_start(self.title_words, True, True, 0)
            self.top_row.row.pack_start(more, False, False, 0)
            over.add_overlay(self.top_row)

            self.revealer = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.NONE)
            self.revealer.set_valign(Gtk.Align.END)
            self.revealer.add(self._build_controls())
            self.revealer.set_reveal_child(True)
            over.add_overlay(self.revealer)
            over.connect("size-allocate", self._sized)
            self._gestures()

            self.error_holder = Gtk.Box()
            self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
            self.stack.add_named(over, "video")
            self.stack.add_named(self.error_holder, "error")
            self.stack.show_all()
            self.videos = VideosPage(self, videodata)
            self.phone.push(self.videos)
            self.phone.on_fit(self._fit)
            self.sight = Sight(self, self._front)

        def _words_label(self, where):
            label = super()._words_label(where)
            label.get_style_context().remove_class("kite-subtitle")
            kiteui.add_class(label, "kk-subtitle")
            for side in ("start", "end"):
                getattr(label, "set_margin_" + side)(space.MARGIN)
            return label

        def _build_controls(self):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.HEAD_GAP)
            kiteui.add_class(card, "kk-video-card")
            line = Gtk.Box(spacing=space.CARD_GAP)
            self.elapsed = km.Label("0:00", "kk-figures", use="value")
            self.total = km.Label("0:00", "kk-figures", use="value", xalign=1.0)
            sides = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)        # the bar stays in the middle
            for label in (self.elapsed, self.total):
                sides.add_widget(label)
            self.seek = km.Slider(0, 0, 1, 1, name="How far the video is")
            self.seek.connect("change-value", lambda _s, _how, value: self.dragging or self.seek_to(value, accurate=True))
            self.seek.connect("state-flags-changed", self._seek_touched)
            line.pack_start(self.elapsed, False, False, 0)
            line.pack_start(self.seek, True, True, 0)
            line.pack_start(self.total, False, False, 0)
            card.pack_start(line, False, False, 0)
            # one row, the play button in the middle, as much on its left as on its right
            keys = Gtk.Box(spacing=space.HEAD_GAP, halign=Gtk.Align.CENTER)
            self.sub_button = km.IconButton("media-view-subtitles-symbolic", "Subtitles", self.choose_subtitles)
            self.audio_button = km.IconButton("audio-x-generic-symbolic", "Audio track", self.choose_audio)
            self.play_button = km.IconButton("media-playback-start-symbolic", "Play", self.toggle_play, size=metrics.APP)
            kiteui.add_class(self.play_button, "kk-play")
            self.fs_button = km.IconButton("object-rotate-right-symbolic", "Turn the picture", self.toggle_fullscreen)
            for key in (self.sub_button, km.IconButton("media-seek-backward-symbolic", "Back 10 seconds", lambda: self.skip(-10)),
                        self.play_button, km.IconButton("media-seek-forward-symbolic", "Forward 30 seconds", lambda: self.skip(30)),
                        self.fs_button):
                keys.pack_start(key, False, False, 0)
            card.pack_start(keys, False, False, 0)
            self.vol = Gtk.Adjustment(value=1.0, lower=0.0, upper=1.0)      # the phone's own loudness is used
            self.mute_button = self.vol_button = self.fs_button
            return card

        def _fit(self):
            top, _right, bottom, _left = self.phone.insets()
            self.top_row.set_inset(top)
            for side in ("start", "end"):
                getattr(self.revealer, "set_margin_" + side)(space.MARGIN)
            self.revealer.set_margin_bottom(bottom + space.HEAD_GAP)
            self._place_texts()

        def _sized(self, _w, area):
            px = max(16, min(28, min(area.width, area.height) // 18))
            if px != self.sub_px:
                self.sub_px = px
                self.sub_css.load_from_data(("label { font-size: %dpx; }" % px).encode())
            # not in here: GTK forgets a new size that is asked for while it shares out the old one
            GLib.idle_add(lambda: (self._place_texts(), False)[1], priority=GLib.PRIORITY_HIGH_IDLE)

        def _place_texts(self):
            top, _right, bottom, _left = self.phone.insets()
            bars = self.revealer.get_reveal_child()
            # (what the bars will take: they have no height yet when they come, and lay on the words for a moment)
            lift = bottom + space.MARGIN + (self.revealer.get_child().get_preferred_height()[1] + space.HEAD_GAP
                                            if bars else 0)
            if self.sub_label.get_margin_bottom() != lift:
                self.sub_label.set_margin_bottom(lift)
            low = top + space.MARGIN + (self.top_row.get_preferred_height()[1] if bars else 0)
            if self.sign_label.get_margin_top() != low:
                self.sign_label.set_margin_top(low)
            self.pic_view.set_controls(lift - space.MARGIN)

        def show_start(self):
            """The list of videos (or the player, when a file came with the call)."""

        # -- the player's page. Back takes a page away for good, so what is on it
        # is put into a new one each time.
        def _enter(self):
            if self.shown:
                return
            self.shown = True
            if self.used:                       # a sink that has lost its place on the screen draws nowhere the next time
                self._drop_pipeline()
                self._build_pipeline("cairo" if self.sink_kind == "cairo" else "gl")
            self.used = True
            page = Gtk.Box()
            page.on_left = lambda: self._left(page)
            page.pack_start(self.stack, True, True, 0)
            self.phone.push(page)
            light(self, self.sink_kind == "own", "kk-see-through")

        def _left(self, page):
            self.remember(save=True)
            self._use_file(None)                # (what reads it stops, too)
            self._drop_subtitles()
            self.playbin.set_state(Gst.State.NULL)
            self.want_play = self.prerolled = self.shown = False
            self.path = self.pending = self.waiting = None
            self.plug.watch(False)
            self._release()
            self._stop_tick()
            self._light_back()
            if hasattr(self.picture, "set_shown"):
                self.picture.set_shown(False)   # the next film opens the hole when it is there
            page.remove(self.stack)
            light(self, False, "kk-see-through")
            self.app.mpris.changed(Metadata=True, PlaybackStatus=True)

        def _build_pipeline(self, kind):
            super()._build_pipeline(kind)
            self.picture = self.area.get_children()[0]
            if self.shown:
                light(self, self.sink_kind == "own", "kk-see-through")

        def open_path(self, path, **how):
            if not self.drawn and common.is_a_list(path):       # a question needs the window it is asked in
                GLib.timeout_add(200, lambda: self.open_path(path, **how) and False)
                return
            if self.fetches(path):
                return
            self._enter()
            self.title_words.set_text(names.without_extension(called(path)))
            self.stack.set_visible_child_name("video")
            if hasattr(self.picture, "ready") and not self.picture.ready():
                # the window is not on the screen yet: as soon as it is
                if self.waiting is None:
                    self.picture.connect_after("map", lambda *_: GLib.idle_add(self._mapped))
                self.waiting = (path, how)
                return
            super().open_path(path, **how)
            self._poke()

        def _mapped(self):
            if self.waiting is not None and self.picture.get_mapped():
                (path, how), self.waiting = self.waiting, None
                self.open_path(path, **how)
                if self.waiting is not None:    # there, but without a size yet
                    GLib.timeout_add(40, self._mapped)
            return False

        def _ready(self):
            super()._ready()
            if hasattr(self.picture, "set_shown"):
                self.picture.set_shown(self.has_video())

        def _message(self, bus, msg):
            super()._message(bus, msg)
            if msg.type == Gst.MessageType.ERROR and hasattr(self.picture, "set_shown"):
                self.picture.set_shown(False)

        def _failed(self, message, unknown=False):
            if not self.error_holder.get_children():
                self.error_page = Gtk.Box()     # the laptop's page has these three; ours is the kit's
                for _ in range(3):
                    self.error_page.pack_start(Gtk.Label(), False, False, 0)
            super()._failed(message, unknown)
            for child in self.error_holder.get_children():
                child.destroy()
            title, text = (label.get_text() for label in self.error_page.get_children()[1:3])
            if "type of stream" in text or "decode" in text.lower() or "plug-in" in text.lower():     # GStreamer's own words
                text = "The file is damaged, or of a kind KiteOS has no player for."
            from kitemobile.window import StateView
            page = StateView("failed", title, text, "video-x-generic-symbolic", ("Go back", self.phone.frame.back))
            page.set_hexpand(True)
            kiteui.add_class(self.error_holder, "kk-page-colour")
            self.error_holder.pack_start(page, True, True, 0)
            self.error_holder.show_all()

        # ------------------------------------------------- there and gone --
        def _poke(self):
            self._show_controls()
            if self.hide_id:
                GLib.source_remove(self.hide_id)
                self.hide_id = 0
            if self.want_play and self.path:
                self.hide_id = GLib.timeout_add(HIDE_AFTER, self._hide_controls)

        def _show_controls(self):
            if not self.revealer.get_reveal_child():
                self.revealer.set_reveal_child(True)
                self._place_texts()
                self.top_row.show()
                GLib.idle_add(lambda: self._place_texts() and False)
            self._sync_tick()

        def _hide_controls(self):
            self.hide_id = 0
            if not self.want_play or self.dragging or self.phone.frame.sheets:
                return False
            self.revealer.set_reveal_child(False)
            self._place_texts()
            self.top_row.hide()
            self._place_texts()
            self._sync_tick()
            return False

        def _set_cursor(self, _visible):
            """No pointer on a phone."""

        def _update_play(self):
            from .music import set_symbol
            set_symbol(self.play_button, *(("media-playback-pause-symbolic", "Pause") if self.want_play else
                                           ("media-playback-start-symbolic", "Play")))
            self.app.mpris.changed(PlaybackStatus=True)
            self.plug.watch(self.want_play)
            self._sync_tick()

        def _update_time(self, pos):
            if not self.dragging:
                self.seek.get_adjustment().set_value(pos)
                self.elapsed.set_text(videodata.format_time(pos))

        def _read_duration(self):
            ok, length = self.playbin.query_duration(Gst.Format.TIME)
            if ok and length > 0:
                self.duration = length / Gst.SECOND
                self.seek.get_adjustment().set_upper(max(1.0, self.duration))
                self.total.set_text(videodata.format_time(self.duration))

        def _show_chip(self, text, again=True):
            if again:
                self.phone.snack(text, action="Start over", on_action=lambda: self.seek_to(0, accurate=True))
            else:
                self.phone.snack(text)

        def _hide_chip(self):
            return False                        # a snack goes by itself

        def _seek_touched(self, slider, _before):
            held = bool(slider.get_state_flags() & Gtk.StateFlags.ACTIVE)
            if held and not self.dragging:
                self.dragging = True
                GLib.timeout_add(120, self._scrub)
            elif self.dragging and not held:
                self.dragging = False
                self.seek_to(slider.get_value(), accurate=True)
                self._poke()

        def _scrub(self):
            """The film follows the finger, by its key frames, eight times a second."""
            if self.dragging:
                value = self.seek.get_value()
                self.elapsed.set_text(videodata.format_time(value))
                if abs(value - getattr(self, "scrubbed", -1)) > 0.5:
                    self.scrubbed = value
                    self.playbin.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT |
                                             Gst.SeekFlags.SNAP_NEAREST, int(value * Gst.SECOND))
            return self.dragging

        # ---------------------------------------------------------- finger --
        def _gestures(self):
            drag = self.drag = Gtk.GestureDrag.new(self.area)
            drag.connect("drag-begin", lambda *_: setattr(self, "gesture", None))
            drag.connect("drag-update", self._finger)
            drag.connect("drag-end", self._finger_up)
            tap = self.tap = Gtk.GestureMultiPress.new(self.area)
            tap.connect("released", self._tapped)

        def _tapped(self, _gesture, count, x, _y):
            if self.gesture is not None:
                return
            width = self.area.get_allocated_width()
            if count >= 2 and count % 2 == 0 and not width / 3.0 < x < width * 2 / 3.0:
                step = -SKIP if x < width / 2.0 else SKIP
                self.skip(step)
                self._say("%s %d seconds" % ("Back" if step < 0 else "On", SKIP), 700)
            elif count == 1:
                if self.revealer.get_reveal_child() and self.want_play:
                    self._hide_controls()
                else:
                    self._poke()

        def _finger(self, gesture, dx, dy):
            if not self.path or not self.prerolled:
                return
            width, height = self.area.get_allocated_width(), self.area.get_allocated_height()
            if self.gesture is None:
                if max(abs(dx), abs(dy)) < 2 * metrics.SLOP:
                    return
                _ok, x, _y = gesture.get_start_point()
                if abs(dx) > abs(dy):
                    self.gesture = ("seek", self.position())
                elif x < width / 2.0:
                    level = self._bright()
                    self.gesture = ("light", level.percent) if level is not None else ("none", 0)
                else:
                    level = self._loud()
                    self.gesture = ("sound", level.percent) if level is not None else ("none", 0)
                self.begun = (dx, dy)
            what, start = self.gesture
            if what == "seek":
                at = videodata.seek_target(start, (dx - self.begun[0]) / width * min(WIDE, max(10.0, self.duration)), self.duration)
                self.goal = at
                self._say("%s   %s%d s" % (videodata.format_time(at), "+" if at >= start else "−", abs(round(at - start))))
            elif what in ("light", "sound"):
                value = int(max(1 if what == "light" else 0, min(100, start - (dy - self.begun[1]) / (height * 0.6) * 100)))
                level = self.brightness[0] if what == "light" else self.loudness
                if value != level.percent:
                    level.set_percent(value)
                self._say("%s %d %%" % ("Brightness" if what == "light" else "Loudness", value))

        def _finger_up(self, *_):
            if self.gesture is not None:
                if self.gesture[0] == "seek":
                    self.seek_to(self.goal, accurate=True)
                self._say("", 0)
                GLib.idle_add(lambda: setattr(self, "gesture", None))

        def _say(self, text, ms=None):
            self.word.set_text(text)
            self.word.set_visible(bool(text))
            if ms:
                GLib.timeout_add(ms, lambda: self.word.get_text() == text and self.word.hide() and False)

        def _bright(self):
            if self.brightness is None:
                try:
                    from kiteshell import media
                    level = media.Brightness()
                except ImportError:
                    return None
                if not level.available:
                    return None
                self.brightness = (level, level.percent)
            return self.brightness[0]

        def _light_back(self):
            """The screen as bright as it was before the film."""
            if self.brightness is not None:
                level, before = self.brightness
                self.brightness = None
                level.set_percent(before)

        def _loud(self):
            if self.loudness is None:
                try:
                    from kiteshell import media
                    self.loudness = media.Volume()
                except ImportError:
                    return None
            return self.loudness if self.loudness.available else None

        # ----------------------------------------------------- away, back --
        def _front(self, seen):
            """Out of sight the sound goes on (or the film stops, as chosen in
            More); the picture is not decoded, and the screen may go off."""
            self.unseen = not seen
            if not self.path:
                return
            if self.unseen:
                self.remember(save=True)
                self._stop_tick()
                self._light_back()
                self.goes_on = self.want_play   # a film that was only stopped because one left it
                if self.want_play and not self.store.get("background", False):
                    self.pause()
                elif self.want_play and self.has_sound():
                    self._release()
                    self._picture_runs(False)
                elif self.want_play:
                    self.pause()
            else:
                self._picture_runs(True)
                if self.goes_on and not self.want_play:
                    self.play()
                self.goes_on = False
                if self.want_play:
                    self.awake.hold(self.get_window())
                self._poke()

        def has_sound(self):
            return self.playbin.get_property("n-audio") > 0

        def _picture_runs(self, on):
            flags = int(self.playbin.get_property("flags"))
            wanted = flags | PLAY_VIDEO if on else flags & ~PLAY_VIDEO
            if wanted != flags:
                self.playbin.set_property("flags", wanted)
                if on:                          # a picture for this moment, not at the next key frame
                    self.seek_to(self.position(), accurate=True, quiet=True)

        def play(self):
            super().play()
            if self.unseen:                     # from the shade or a headset: sound only
                self._release()
                self._stop_tick()

        def _sync_tick(self):
            if self.unseen:
                self._stop_tick()
            else:
                super()._sync_tick()

        # ----------------------------------------------------------- menus --
        def choose_subtitles(self):
            items, own = [("off", "Off")], self.text_streams() if self.prerolled else []
            items += [(("own", idx), videodata.track_label("subtitle", idx + 1, tags)) for idx, tags in own]
            for sub in self.subs if self.path else ():
                if not picfile.is_picture(sub):
                    items.append((("file", sub, None), videodata.subtitle_label(self.path, sub)))
                    continue
                found, _first = self.sub_tracks.get(sub) or ([("", None)], None)
                items += [(("file", sub, number), videodata.picture_label(self.path, sub, language, len(found) > 1))
                          for language, number in self._languages(sub, found)]
            items.append(("open", "Open a subtitle file"))
            file = self.sub_file
            active = "off" if not self.subs_on or not (own or file) else ("own", self.sub_track) if file is None else next(
                (key for key, _words in items if key[0] == "file" and key[1] == file.path and file_number(file) in (key[2], None)), "off")

            def pick(which):
                if which == "off":
                    self.set_subtitles(None)
                elif which == "open":
                    self.open_subtitle_dialog()
                elif which[0] == "own":
                    self.set_subtitles(which[1])
                else:
                    self.use_subtitle_file(which[1], which[2])
            km.choose(self, "Subtitles", items, active, pick)

        def choose_audio(self):
            count = self.playbin.get_property("n-audio") if self.prerolled else 0
            if not count:
                self.phone.snack("This video has no sound")
                return
            items = [(i, videodata.track_label("audio", i + 1, self._tags(self.playbin.emit("get-audio-tags", i))))
                     for i in range(count)]
            km.choose(self, "Audio track", items, self.playbin.get_property("current-audio"),
                      lambda i: self.playbin.set_property("current-audio", i))

        def more(self):
            sheet = km.Sheet(self, called(self.path or "Video"))
            sheet.add(km.Card(km.SwitchRow("Go on when you leave", "The sound plays on; the shade has the buttons",
                                           active=bool(self.store.get("background", False)),
                                           on_change=lambda on: (self.store.set("background", on), self.store.save()))),
                      km.Card(km.Row("Share", icon="send-to-symbolic", chevron=False,
                                     on_activate=lambda: (sheet.close(), share.files(self, [self.path])))))
            sheet.open()

        def toggle_fullscreen(self):
            """A phone's film fills the screen anyway. Held sideways without the
            screen turning by itself, the picture alone is turned."""
            self.turned = not self.turned
            if hasattr(self.picture, "set_turn"):
                self.picture.set_turn("90r" if self.turned else "identity")
            else:
                self.phone.snack("Turn the phone: the picture turns with it")
            self._poke()

        def _state(self, *_):
            return False

        # -- one loudness on a phone, its own
        def apply_volume(self):
            self.volume = 1.0
            self.playbin.set_property("volume", 1.0)
            self.playbin.set_property("mute", False)

        def shutdown(self):
            self._light_back()
            super().shutdown()
    return PhonePlayer
