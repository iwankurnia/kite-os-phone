"""Preview on a phone (docs/design/screens/Preview): the photos on the phone, one
photo with swipe and pinch, its editing, and PDFs.

What a picture or a PDF is, every edit with its undo, saving (a new file, then
its name) are kite-preview's own window class. Here are the screens, and two
things that keep a finger smooth: a photo lies under the window as a texture
(photo.py), and a PDF is a photo of itself while two fingers zoom it.

    PhotosPage      photos by month
    viewer          a photo over the whole screen; bars come and go with a tap
    editing         the same photo, drawn by the laptop's view with its tools
    PdfPage         pages, find, marks
"""
import os

import gi

gi.require_version("Gtk", "3.0")
import cairo  # noqa: E402
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from kiteapps import textio  # noqa: E402
from kitefiles import names, sidebar, trash  # noqa: E402
from kitemobile import curves, metrics  # noqa: E402
from kitemobile.touch import lead, when  # noqa: E402

from . import away, called, photo, share, space, under  # noqa: E402
from .files import data  # noqa: E402
from .form import Form, Nothing, focus_soon, light  # noqa: E402
from .kept import Kept, as_it_was, unsaved  # noqa: E402
from .sealed import Seal  # noqa: E402
from .longlist import PHOTOS, Look, LongList  # noqa: E402
from .parts import FootPage, Note, OverTop, ToolBar, fit_words, on_night, symbol_surface  # noqa: E402
from .pictures import Pictures  # noqa: E402

ROOM = 1800                     # px a photo is read at first; its own size when zoomed further
APART = 16                      # between two photos while one follows the other
ZOOM_TAP = 2.5                  # what two taps zoom to, times the whole picture
TOUCH = 28                      # how near a finger has to be to a corner of the selection
# four places over the five of the other bar, the fifth is the colour; a place with several tools asks which
TOOLS = [("Draw", [("pen", "Draw", "kite-preview-pen-symbolic")]),
         ("Shapes", [("rect", "Rectangle", "kite-preview-rect-symbolic"), ("ellipse", "Oval", "kite-preview-ellipse-symbolic"),
                     ("line", "Line", "kite-preview-line-symbolic"), ("arrow", "Arrow", "kite-preview-arrow-symbolic")]),
         ("Text", [("text", "Text", "insert-text-symbolic")]),
         ("Hide", [("blur", "Blur an area", "view-conceal-symbolic"), ("pixelate", "Pixelate an area", "view-app-grid-symbolic")])]
MARKS = [("highlight", "Highlight", "kite-preview-highlight-symbolic"),
         ("underline", "Underline", "format-text-underline-symbolic"),
         ("strike", "Strike out", "format-text-strikethrough-symbolic"), ("note", "Note", "kite-preview-note-symbolic")]


class PhotosPage(FootPage):
    """The photos on the phone, by month."""

    def __init__(self, window):
        self.found, self.album, self.albums = [], "", []      # every photo; the folder of Pictures that is shown, "" for all
        self.holder = Gtk.Box(no_show_all=True)
        self.holder.kite_bleeds = True          # the chips bring their own margins
        super().__init__("Photos", order=("choose",), on_refresh=self.reload, top=self.holder,
                         actions=[km.IconButton("document-open-symbolic", "Open another file", window.open_dialog)])
        self.viewer = window
        self.choosing = False
        self.pics = Pictures(Gdk.Display.get_default().get_monitor(0).get_scale_factor())
        self.longs = LongList(self.scroller, self.describe, self.tapped, self.held, kind=PHOTOS)
        self.add(self.longs)
        self.on_shown = self.reload
        window.phone.step(lambda: self.choosing and window.phone.top() is self, lambda: self.choose(False))

    def reload(self):
        folder = next((p for k, _l, p in sidebar.user_dirs() if k == "PICTURES"), data.HOME)
        if not self.longs.sections:
            self.set_state("loading")

        def done(found):
            if self.scroller.refreshing:
                self.refreshed()
            self.found = found
            self._make_albums(folder)
            self._show_album()
            if found:
                self.set_state("ready")
            else:
                self.set_state("empty", "No photos yet", "What Camera takes and what you copy into Pictures shows up here.",
                               "camera-photo-symbolic", ("Open a file", self.viewer.open_dialog))
        kiteui.run_async(lambda: data.pictures_below(folder), done)

    def _make_albums(self, folder):
        """Camera, Screenshots and whatever else is a folder in Pictures, the fullest first; nothing where there is none."""
        self.folder = folder
        count = {}
        for item in self.found:
            name = data.album_of(item.path, folder)
            count[name] = count.get(name, 0) + 1
        albums = sorted((name for name in count if name), key=lambda name: (-count[name], name.lower()))[:12]
        if self.album not in albums:
            self.album = ""
        if albums != self.albums:
            self.albums = albums
            for child in self.holder.get_children():
                child.destroy()
            if albums:
                self.chips = km.Chips([("", "All")] + [(name, called(name)) for name in albums], self.choose_album, self.album, name="Albums")
                self.holder.pack_start(self.chips, True, True, 0)
                self.chips.show()
            self.holder.set_visible(bool(albums))

    def choose_album(self, name):
        if self.choosing:
            self.choose(False)
        self.album = name
        self.chips.set_active_id(name)
        self._show_album()
        self.scroller.get_vadjustment().set_value(0)

    def _show_album(self):
        self.longs.set_sections(data.by_month(i for i in self.found if not self.album or data.album_of(i.path, self.folder) == self.album))

    def describe(self, item):
        from kitefiles import thumbs
        px = 112 * self.pics.scale
        picture = self.pics.get((item.path, item.mtime), lambda: thumbs.load(item.path, px), lambda _k: self.longs.update(item),
                                lambda _k: item in self.longs.near)
        return Look(item.name, "", picture, full=True, name="%s, %s" % (item.name, data.day(item.mtime)),
                    symbol=symbol_surface(self, "image-x-generic-symbolic", metrics.ICON))

    def tapped(self, item):
        if self.choosing:
            self.longs.toggle(item)
            self._words()
        else:
            self.viewer.open_images([i.path for i in self.longs.items()], item.path)

    def held(self, item):
        if self.choosing:
            self.tapped(item)
        else:
            self.choose(True, item)

    def choose(self, on, *first):
        self.choosing = self.quiet_back = on
        self.longs.set_selecting(on, first)
        if on:
            paths = lambda: [i.path for i in self.longs.items() if i in self.longs.selected]       # noqa: E731
            self.tools = ToolBar([("send-to-symbolic", "Share", lambda: share.files(self.viewer, paths())),
                                  ("edit-delete-symbolic", "Delete", lambda: self.throw_away(paths()))])
            self.foot_bar("choose", self.tools)
            self._words()
        else:
            self.foot_bar("choose", None)
            self.set_title("Photos")
        self.viewer.phone.frame.pages_changed()

    def _words(self):
        n = len(self.longs.selected)
        self.set_title("%d chosen" % n if n else "Choose photos")
        self.tools.set_sensitive(n > 0)

    def throw_away(self, paths):
        self.choose(False)
        self.viewer.throw_away(paths, self.reload)


def flat(state):
    """A PDF's (pages, marks, what is in its form's fields) as JSON can have it: no pairs as keys."""
    if state is None:
        return None
    pages, marks, values = state
    return pages, marks, [[source, group, value] for (source, group), value in values.items()]


def full(state):
    """And back; one that an older KiteOS kept has no fields."""
    pages, marks, values = (*state, ())[:3]
    return pages, marks, {(source, group): value for source, group, value in values}


def window(Base, ImageView, PdfView, pv, load_picture, write_picture, writable):     # noqa: N803 - classes
    class PhotoView(ImageView):
        """Looking: a texture under the window, moved by the finger. Editing
        (or without the compositor's part): the laptop's drawing."""

        def __init__(self, win):
            super().__init__(win)
            light(self, False, "kite-preview-canvas")
            light(self, True, "kk-canvas")
            self.layer = photo.Layer(self)
            self.slide = 0.0                    # px the photos are moved aside
            self.speed = curves.Speed()
            self.stop = None                    # ends the movement under way
            self.way = None                     # what the finger does: "slide", "pan", "pinch"
            self.sizes = {}                     # path -> (w, h) in the picture's own pixels
            self.asked = set()
            self.key = None
            self.drawn = 0
            self.connect("map", lambda *_: GLib.idle_add(self.again))
            tap = self.tap = Gtk.GestureMultiPress.new(self)
            tap.connect("released", self._tapped)
            self.tap_timer = 0

        @property
        def glass(self):
            """The photo is shown by the compositor now."""
            w = self.win
            return self.layer.usable and self.anim_iter is None and not w.editing and not w.image_tail() and \
                w.adjust_preview is None and self.straighten is None

        def again(self):
            if self.pixbuf is not None and self.win.kind == "image":
                self._texture()
            return False

        # -- content
        def set_picture(self, pixbuf, pic_w, pic_h, refit):
            super().set_picture(pixbuf, pic_w, pic_h, refit)
            path = self.win.path
            if self.win.image_edited():
                self.drawn += 1
                self.key = (path, self.drawn)
            else:
                self.key = path
                self.sizes[path] = (pic_w, pic_h)
            self._texture()

        def _texture(self):
            """The picture that is shown, on the graphics chip."""
            if not self.glass or self.pixbuf is None or not self.layer.attach():
                self.queue_draw()
                return
            key, pixbuf = self.key, self.pixbuf
            now = getattr(self, "textured", None)
            if self.layer.has(key) and now is not None and now[0] == key and now[1] is pixbuf:
                self.show_now()
                return

            def done(made):
                if key != self.key or not self.get_mapped():
                    made.close()
                    return
                self.textured = (key, pixbuf)
                self.layer.put(key, made)
                self.show_now()
                self._beside()
            kiteui.run_async(lambda: photo.pixels(pixbuf), done)
            self.show_now()

        def clear(self):
            super().clear()
            self.key = None
            self.layer.keep(())

        # -- the photos before and after are made ready
        def neighbour(self, step):
            n = self.win.index + step
            return self.win.files[n] if self.win.kind == "image" and 0 <= n < len(self.win.files) else None

        def _beside(self):
            near = [p for p in (self.neighbour(1), self.neighbour(-1)) if p]
            self.layer.keep({self.key, self.win.path, *near})
            for path in near:
                if self.layer.has(path) or path in self.asked:
                    continue
                self.asked.add(path)

                def work(path=path):
                    pixbuf, w, h, _anim, _reduced = load_picture(path, ROOM, ROOM)
                    return path, photo.pixels(pixbuf), (w, h)

                def done(found):
                    path, made, size = found
                    self.asked.discard(path)
                    if self.get_mapped() and path in (self.neighbour(1), self.neighbour(-1), self.win.path):
                        self.sizes[path] = size
                        if not self.layer.has(path):
                            self.layer.put(path, made)
                            self.show_now()
                            return
                    made.close()
                kiteui.run_async(work, done, lambda _e, path=path: self.asked.discard(path))

        # -- where it lies
        def fit_value(self):
            if self.win.editing:
                from kiteapps import imglist
                vw, vh = self.view()
                return imglist.fit_zoom(self.pic_w, self.pic_h, vw - 2 * space.MARGIN, vh - 2 * space.MARGIN)
            return self._fits(self.pic_w, self.pic_h)

        def _fits(self, w, h):
            """The whole picture in sight; a small one up to twice its size."""
            vw, vh = self.view()
            return min(vw / w, vh / h, 2.0) if w and h else 1.0

        def queue_draw(self):                   # what the laptop's code asks for: here mostly a new place
            if getattr(self, "layer", None) is not None and self.glass:
                self.show_now()
            super().queue_draw()

        def show_now(self):
            if not self.glass or self.layer.under is None:
                return
            vw, vh = self.view()
            key = self.key if self.key and self.layer.has(self.key) else self.win.path
            places = [(key, self.ox + self.slide, self.oy, self.pic_w * self.zoom, self.pic_h * self.zoom)]
            if self.slide:
                step = 1 if self.slide < 0 else -1
                path = self.neighbour(step)
                if path in self.sizes:
                    w, h = self.sizes[path]
                    k = self._fits(w, h)
                    places.append((path, step * (vw + APART) + self.slide + (vw - w * k) / 2, (vh - h * k) / 2, w * k, h * k))
            self.layer.show(places)

        def _draw(self, widget, cr):
            if self.glass:
                there = self.layer.under is not None
                cr.set_operator(cairo.OPERATOR_SOURCE)
                cr.set_source_rgba(0, 0, 0, 0 if there else 1)
                cr.paint()
                return False
            return super()._draw(widget, cr)

        # -- fingers
        def _halt(self):
            if self.stop:
                self.stop()
                self.stop = None

        def _begin(self, gesture, x, y):
            if self.win.editing:
                if self.win.tool == "select" and self.pixbuf is not None and not self.pinched:
                    rect = self.selection_on_screen()
                    handle = pv.handle_at(rect, x, y, TOUCH) if rect else None
                    if handle:                  # a finger is wider than the mark it means
                        self.start = (x, y)
                        self.drag_mode = ("handle", handle, self.win.selection)
                        return
                    if rect:                    # beside the frame: it stays (a mouse begins a new one there)
                        self.drag_mode = None
                        return
                super()._begin(gesture, x, y)
                return
            self._halt()
            self.way, self.speed, self.across = None, curves.Speed(), curves.Speed()
            for speed in (self.speed, self.across):
                speed.add(when(gesture), 0.0)
            self.begun = (self.ox, self.oy, self.slide)

        def _update(self, gesture, dx, dy):
            if self.win.editing:
                mode = self.drag_mode
                if self.win.crop_shape and isinstance(mode, tuple) and mode[0] == "handle":
                    self.win.selection = pv.drag_shaped(mode[2], mode[1], dx / self.zoom, dy / self.zoom, self.pic_w, self.pic_h,
                                                        self.win.crop_shape, 16)
                    self.queue_draw()
                    return
                super()._update(gesture, dx, dy)
                return
            if self.pinched or self.pixbuf is None:
                return
            if self.way is None:
                if max(abs(dx), abs(dy)) < metrics.SLOP:
                    return
                self.way = "pan" if self.zoom > self.fit_value() * 1.02 else "slide"
                self.lead = (lead(dx), lead(dy))
            now = when(gesture)
            self.speed.add(now, dx)
            self.across.add(now, dy)
            dx, dy = dx - self.lead[0], dy - self.lead[1]
            if self.way == "pan":
                self._pan_to(self.begun[0] + dx, self.begun[1] + dy)
            else:
                slide = self.begun[2] + dx
                if self.neighbour(1 if slide < 0 else -1) is None:
                    slide = curves.rubber(slide, self.view()[0])
                self.slide = slide
            self._moved()

        def _moved(self):
            if self.glass:
                self.show_now()
            else:
                self.queue_draw()

        def _pan_to(self, ox, oy):
            from kiteapps import imglist
            vw, vh = self.view()
            self.ox = imglist.clamp_offset(ox, self.pic_w * self.zoom, vw)
            self.oy = imglist.clamp_offset(oy, self.pic_h * self.zoom, vh)

        def _end(self, gesture, dx, dy):
            if self.win.editing:
                super()._end(gesture, dx, dy)
                return
            way, self.way = self.way, None
            now = when(gesture)
            if self.pinched or way is None:
                if self.slide:
                    self._slide_to(0)
                return
            vx, vy = self.speed.value(now), self.across.value(now)
            if way == "pan":
                if max(abs(vx), abs(vy)) > curves.FLING_MIN:
                    ox, oy = self.ox, self.oy
                    one, two = curves.Fling(vx or 0.01), curves.Fling(vy or 0.01)
                    self._run(max(one.duration, two.duration),
                              lambda t: self._pan_to(ox + one.position(min(t, one.duration)), oy + two.position(min(t, two.duration))))
                return
            width = self.view()[0]
            end = curves.projected(self.slide, vx)
            step = 0 if abs(end) < width / 2.0 else 1 if end < 0 else -1
            if step and self.neighbour(step) is not None:
                self._slide_to(-step * (width + APART), lambda: self.win.go(step))
            else:
                self._slide_to(0)

        def _slide_to(self, goal, done=None):
            start = self.slide

            def move(t):
                part = 1.0 - (1.0 - min(1.0, t / 0.26)) ** 3.2
                self.slide = start + (goal - start) * part

            def over():
                if done is None or not done():  # (go() answers False when a question was answered with "stay")
                    self.slide = 0.0
                self._moved()
            self._run(0.26, move, over)

        def _run(self, seconds, step, done=None):
            """STEP(seconds since) on each frame, then DONE()."""
            self._halt()
            if metrics.reduced_motion():
                seconds = 0.0
            state = {"start": None}

            def tick(_w, clock):
                now = clock.get_frame_time() / 1e6
                if state["start"] is None:
                    state["start"] = now
                t = now - state["start"]
                step(min(t, seconds) if seconds else 1.0)
                self._moved()
                if t < seconds:
                    return True
                self.stop = None
                if done:
                    done()
                return False
            handle = self.add_tick_callback(tick)
            self.stop = lambda: self.remove_tick_callback(handle)

        def arrived(self):
            """Another photo is the one shown now (go())."""
            self.slide = 0.0
            size = self.sizes.get(self.win.path)
            if size and self.layer.has(self.win.path):
                self.key = self.win.path
                self.pic_w, self.pic_h = size
                self.fit = True
                self.refit()
                self.show_now()

        def _pinch(self, _gesture, scale):
            """Both fingers hold the points of the picture they began on."""
            _ok, x, y = self.pinch.get_bounding_box_center()
            if self.way != "pinch":
                self._halt()
                self.way, self.slide = "pinch", 0.0
                self.held = (getattr(self, "_pinch_start", self.zoom), (x - self.ox) / self.zoom, (y - self.oy) / self.zoom)
                if not getattr(self, "pinch_ends", False):
                    self.pinch_ends = True
                    self.pinch.connect("end", self._pinch_over)
                    self.pinch.connect("cancel", self._pinch_over)
            zoom0, px, py = self.held
            least = self.fit_value()
            zoom = zoom0 * scale
            if zoom < least:                    # it gives a little, and comes back
                zoom = least * (0.7 + 0.3 * zoom / least)
            self.zoom = min(zoom, max(8.0, least * 8))
            self.fit = False
            self.ox, self.oy = x - px * self.zoom, y - py * self.zoom
            if self.pic_w * self.zoom <= self.view()[0] or self.win.editing:
                self._pan_to(self.ox, self.oy)
            self._moved()

        def _pinch_over(self, *_):
            if self.way != "pinch":
                return
            self.way = None
            least = self.fit_value()
            if self.zoom < least * 1.02:
                self.zoom_to(least)
            else:
                self._pan_to(self.ox, self.oy)
                self.win.need_sharp(self.zoom * self.get_scale_factor())
                self._moved()
                self._say_size()

        def _say_size(self):
            """For who does not see it."""
            km.set_name(self, "The photo, %d %%" % round(100 * self.zoom / (self.fit_value() or 1)))

        def zoom_to(self, goal, point=None):
            from kiteapps import imglist
            vw, vh = self.view()
            px, py = point or (vw / 2.0, vh / 2.0)
            z0, ox, oy = self.zoom, self.ox, self.oy

            def move(t):
                part = 1.0 - (1.0 - min(1.0, t / 0.22)) ** 3.2
                self.zoom = z0 + (goal - z0) * part
                self._pan_to(imglist.zoom_about(z0, self.zoom, ox, px), imglist.zoom_about(z0, self.zoom, oy, py))

            def over():
                self.fit = abs(goal - self.fit_value()) < 1e-6
                self.win.need_sharp(self.zoom * self.get_scale_factor())
                self._say_size()
            self._run(0.22, move, over)

        def _tapped(self, _gesture, count, x, y):
            if self.win.editing or self.pixbuf is None:
                return
            if self.tap_timer:
                GLib.source_remove(self.tap_timer)
                self.tap_timer = 0
            if count == 2:
                least = self.fit_value()
                self.zoom_to(least if self.zoom > least * 1.05 else least * ZOOM_TAP, (x, y))
            elif count == 1 and self.way is None:
                self.tap_timer = GLib.timeout_add(220, self._one_tap)

        def _one_tap(self):
            self.tap_timer = 0
            self.win.toggle_bars()
            return False

        def _press(self, _w, event):
            self.pinched = False
            return False

    class PagesView(PdfView):
        BAR_ROOM = EDGE = 0                     # no scroll bar: the same margin on both sides
        """A PDF's pages. While two fingers zoom, a photo of what is in sight
        is moved and scaled by the compositor; the pages are drawn again
        when the fingers are gone."""

        def __init__(self, win):
            super().__init__(win)
            self.pinch = Gtk.GestureZoom.new(self.area)
            self.pinch.connect("begin", self._pinch_begins)
            self.pinch.connect("scale-changed", self._pinches)
            self.pinch.connect("end", self._pinched)
            self.pinch.connect("cancel", self._pinched)
            self.held = None
            tap = self.tap = Gtk.GestureMultiPress.new(self.area)
            tap.connect("released", self._tapped)
            self.closer = 0                     # the movement after two taps
            km.on_long_press(self.area, self._long)
            self.long = self.area.kite_long_press
            self.curtain = None                 # PdfPage's: the hole over the pages

        def _tapped(self, _gesture, count, x, y):
            """Two taps: twice as large where they were, and back, as a photo does."""
            if count != 2 or self.win.tool is not None or self.held is not None or self.closer:
                return
            self.win.set_text_selection(None)
            goal = ZOOM_TAP if self.mode == "width" else self._width_scale() / self.scale
            self._pinch_begins((x, y))
            began, seconds = [None], 0.0 if metrics.reduced_motion() else 0.22

            def tick(_w, clock):
                now = clock.get_frame_time() / 1e6
                began[0] = began[0] or now
                part = min(1.0, (now - began[0]) / seconds) if seconds else 1.0
                self._pinches(None, 1.0 + (goal - 1.0) * (1.0 - (1.0 - part) ** 3.2))
                if part < 1.0 and self.held is not None:
                    return True
                self.closer = 0
                self._pinched()
                return False
            self.closer = self.add_tick_callback(tick)

        def _width_scale(self):
            return max(0.05, (self.get_allocated_width() - 2 * space.HEAD_GAP) / float(max(1.0, self.page_dims(
                self.current_page())[0])))

        def _pinch_begins(self, spot=None, *_):
            if self.closer:
                self.remove_tick_callback(self.closer)
                self.closer = 0
            x, y = spot if isinstance(spot, tuple) else self.pinch.get_bounding_box_center()[1:]
            spot = self.area.translate_coordinates(self, x, y)
            self.held = {"scale": self.scale, "at": spot, "factor": 1.0, "centre": spot, "h": self.get_hadjustment().get_value(),
                         "v": self.get_vadjustment().get_value(), "photo": False}
            if self.press is not None:
                self.press = None
                self.win.set_text_selection(None)
            if self.curtain is None or not self.curtain.layer.usable:
                return
            k, w, h = self.get_scale_factor(), self.get_allocated_width(), self.get_allocated_height()
            light(self.win, True, "kk-see-through")     # only while there is something under it
            made = under.Pixels(w * k, h * k)
            surface = made.surface()
            surface.set_device_scale(k, k)
            cr = cairo.Context(surface)
            found, c = self.get_style_context().lookup_color("kite_page")
            cr.set_source_rgb(*((c.red, c.green, c.blue) if found else (0.9, 0.9, 0.9)))
            cr.paint()
            self.draw(cr)
            surface.flush()
            if self.curtain.layer.put("pages", made):
                self.held["photo"] = True
                self.curtain.show()
                self._place()

        def _place(self):
            held, w, h = self.held, self.get_allocated_width(), self.get_allocated_height()
            f = held["factor"]
            x = held["centre"][0] - held["at"][0] * f
            y = held["centre"][1] - held["at"][1] * f
            self.curtain.layer.show([("pages", x, y, w * f, h * f)])

        def _pinches(self, _gesture, factor):
            if self.held is None:
                return
            low, high = 0.4 * self.held["scale"], 6.0
            self.held["factor"] = max(low / self.held["scale"], min(high / self.held["scale"], factor))
            if self.held["photo"]:
                self._place()

        def _pinched(self, *_):
            held, self.held = self.held, None
            if held is None:
                return
            f = held["factor"]
            wide = self._width_scale()
            # near the width it snaps to it: that is what one reads at
            if abs(held["scale"] * f / wide - 1.0) < 0.06 or held["scale"] * f < wide:
                self.set_mode("width")
            else:
                self.set_mode(None, held["scale"] * f)
            self.anchor = None
            km.set_name(self, "The pages, %d %%" % round(100 * self.scale / wide))

            def go():
                self.get_hadjustment().set_value((held["h"] + held["at"][0]) * f - held["centre"][0])
                self.get_vadjustment().set_value((held["v"] + held["at"][1]) * f - held["centre"][1])
                GLib.timeout_add(120, self._curtain_off)
                return False
            GLib.idle_add(go)

        def _curtain_off(self):
            if self.held is None and self.curtain is not None:
                self.curtain.hide()
                light(self.win, False, "kk-see-through")
                self.curtain.layer.keep(())
            return False

        def _long(self):
            """A long press chooses the word under it (and marks it, with a tool)."""
            _ok, x, y = self.long.get_point(None)
            pos = self.page_at(x, y)
            if pos is not None:
                self.win.select_word(pos, self.to_page(pos, x, y))
                self.win.text_chosen()

        def _press(self, w, event):
            if self.win.tool is None:           # a finger scrolls; words are chosen by a long press
                self.press = None
                pos = self.page_at(event.x, event.y)
                note = self.win.note_at(pos, self.to_page(pos, event.x, event.y), 14 / self.page_scale(pos)) \
                    if pos is not None else None
                if note is not None:
                    self.noting = (note, pos, self.to_page(pos, event.x, event.y), event.x, event.y)
                    return True
                return False
            return super()._press(w, event)

        def _release(self, w, event):
            answer = super()._release(w, event)
            if self.win.text_selection:
                self.win.text_chosen()
            return answer

        def tool_changed(self, tool):
            """With a marking tool a finger marks; without one it scrolls."""
            kinetic = getattr(self, "kite_kinetic", None)
            if kinetic is not None:
                kinetic.drag.set_propagation_phase(Gtk.PropagationPhase.NONE if tool else Gtk.PropagationPhase.CAPTURE)

    class Curtain(Gtk.DrawingArea):
        """A hole over the pages, there while they are zoomed."""

        def __init__(self):
            super().__init__()
            self.set_no_show_all(True)
            self.layer = photo.Layer(self, colour=None)
            self.connect("draw", self._clear)

        def _clear(self, _w, cr):
            cr.set_operator(cairo.OPERATOR_SOURCE)
            cr.set_source_rgba(0, 0, 0, 0)
            cr.paint()
            return False

    class PhonePreview(Base):
        """See kite-preview's PreviewWindow."""

        # -------------------------------------------------------- screens --
        def _build(self):
            self.phone = Form(self)
            under.see_through(self)
            light(self, False, "kk-see-through")
            self.editing = False
            self.panel_name = None
            self.photo_page = self.pdf_page = None
            for name in ("sidebar", "sidebar_rev", "sidebar_button", "inspector", "inspector_rev", "inspector_button",
                         "toolbar_rev", "findbar_rev", "markup_button", "search_button", "image_tools", "pdf_tools",
                         "broken_reason", "colour_swatch", "zoom_text"):
                setattr(self, name, Nothing())
            self.image_view = PhotoView(self)
            self.pdf_view = PagesView(self)
            self.find_count = km.Label("", use="value")
            self.stack = self                   # `stack.set_visible_child_name(...)`
            self._build_colours()
            self.photos = PhotosPage(self)
            # edits are on the disk a second after they were made, and offered again when the app was ended before
            # they were saved (no memory left, an empty battery)
            self.kept = Kept("preview", {"path": None, "stamp": None, "kind": None, "state": None, "sealed": None})
            self.seal = self.sealing = None         # what closes the edits of a PDF with a password (sealed.py)
            self.seen_stamp, self.edited, self.offered = None, False, False
            self.connect("notify::is-active", lambda *_: self.is_active() or not self.kept.timer or self.kept.now())

        def _apply_narrow(self):
            return False

        def _allocated(self, *_):
            """One width."""

        def _pointer(self, *_):
            return False

        def _state(self, *_):
            return False

        def show_all(self):
            super().show_all()
            if self.kind is None and not self.phone.stack.pages:
                # a file that came with the call is opened in this same turn; else the photos
                GLib.idle_add(self._first)

        def _first(self):
            if not self.phone.stack.pages:
                self.phone.push(self.photos)
                if self._waiting():
                    self._offer()
            return False

        # -- edits that outlive the app
        def _waiting(self):
            """Edits of the last time, for a file that is still as it was then?"""
            path = self.kept["path"]
            if path is None or self.edited or self.offered:
                return False
            if (self.kept["state"] is None and self.kept["sealed"] is None) or textio.stamp(path) != self.kept["stamp"]:
                self._forget_edits()
                return False
            return True

        def _forget_edits(self):
            self.edited = False
            for key in ("path", "stamp", "kind", "state", "sealed"):
                self.kept[key] = None
            self.kept.now()

        def _keep_edits(self):
            if self.dirty():
                if self.kind == "pdf" and len(self.sources) != 1:
                    return
                state, sealed = (self.img_hist if self.kind == "image" else self.pdf_hist).state, None
                password = self.sources[0]["password"] if self.kind == "pdf" else None
                if password:                    # words from a locked PDF do not go to the disk in the open
                    if self.seal is None or self.seal.password != password:
                        self._make_seal(password)
                        return
                    if state == getattr(self, "sealed_state", None) and self.kept["sealed"] is not None:
                        return                  # (each time it is closed it looks otherwise)
                    self.sealed_state = state
                    state, sealed = None, self.seal.close(flat(state))
                self.edited = True
                state = flat(state) if self.kind == "pdf" else state
                for key, value in (("path", self.path), ("stamp", self.seen_stamp), ("kind", self.kind), ("state", state),
                                   ("sealed", sealed)):
                    self.kept[key] = value
            elif self.edited:                   # saved, thrown away or all undone
                self._forget_edits()
            elif self.kept["path"] is not None and self.kept["path"] == self.path and self._there() and self._waiting():
                self.offered = True
                GLib.idle_add(lambda: self._offer() and False)

        def _make_seal(self, password, words=None, then=None):
            """The key takes a moment, on another thread; then the edits are kept, or THEN has it."""
            if self.sealing == password and then is None:
                return
            self.sealing = password

            def done(seal):
                self.sealing = None
                self.seal = seal
                (then or self._keep_edits)()

            def failed(e):                      # no python3-cryptography, no memory: in memory only, as before
                print("kite-preview: the changes are not kept: %s" % e, flush=True)
                if then is not None:
                    self.sealing = None
                    if isinstance(e, ValueError):
                        self._forget_edits()
                    km.message(self, "The changes cannot be put back", "They are not whole." if isinstance(e, ValueError) else
                               "Not just now. They stay where they are: open the PDF again later.")
            kiteui.run_async(lambda: Seal(password, words), done, failed)

        def _there(self):
            return self.base is not None if self.kind == "image" else self.kind == "pdf" and bool(self.sources)

        def _offer(self):
            self.offered = True
            path, state, kind = self.kept["path"], as_it_was(self.kept["state"]), self.kept["kind"]

            def go_on():
                if self.path == path and self._there():
                    self._unseal() if self.kept["sealed"] else self._put_back(state)
                    return
                self.put_back = (path, state)
                self.open_images([path], path) if kind == "image" else self.open_pdf(path)
            km.ActionSheet(self, "“%s” was not saved" % called(path), [
                ("document-edit-symbolic", "Go on with the changes", go_on),
                ("edit-delete-symbolic", "Throw them away", self._forget_edits, "danger")],
                text="Preview was ended before the changes were saved.").open()

        def _unseal(self):
            """The edits of a PDF with a password: it was asked for when the PDF was opened."""
            words, password, path = self.kept["sealed"], self.sources[0]["password"] or "", self.path

            def then():
                if self.path != path:               # another one was opened meanwhile: these stay for the next time
                    return
                try:
                    state = as_it_was(self.seal.open(words))
                except ValueError as e:
                    print("kite-preview: %s" % e, flush=True)
                    self._forget_edits()
                    km.message(self, "The changes cannot be put back", "The PDF has another password than it had then.")
                    return
                self._put_back(state)
            self._make_seal(password, words, then)

        def _put_back(self, state):
            try:
                if self.kind == "image":
                    self.ensure_full(lambda: (self.img_hist.push(state), self.refresh_image(refit=True), self.edit(True)))
                else:
                    self.pdf_hist.push(full(state))
                    self.after_pages_changed()
                    self.update_ui()
            except (IndexError, KeyError, TypeError, ValueError) as e:      # of another KiteOS: the file is as it was
                print("kite-preview: %s" % e, flush=True)
                self._forget_edits()

        put_back = None

        def save(self, then=None, over=False, settled=None):
            """Two apps on one photo: what the other one wrote is not written over without a word. (Of a PDF the laptop's asks.)"""
            if self.kind == "image" and not over and self.writing is None and self.dirty() and self.seen_stamp is not None and \
                    textio.stamp(self.path) not in (None, self.seen_stamp) and \
                    not km.confirm(self, "“%s” has changed" % called(self.path), "Another app wrote it since it was opened "
                                   "here. Saving puts this one in its place.", ok="Save anyway", danger=True):
                return
            self.saving = True
            try:
                super().save(then, over, settled)
            finally:
                self.saving = False

        saving = False                          # write_file() is about this very file

        def write_file(self, work, done, failed):
            path = self.path if self.saving else None

            def written(result):
                if path is not None and self.path == path:
                    self.seen_stamp = textio.stamp(path)
                done(result)
            super().write_file(work, written, failed)

        def set_visible_child_name(self, name):
            if name in ("image", "pdf"):
                self.seen_stamp = textio.stamp(self.path)
            if name == "image":
                self._enter_photo()
                self.trouble.set_visible(False)
            elif name == "broken":
                self._enter_photo()
                self._say_trouble()
            elif name == "pdf":
                self._enter_pdf()
            elif name == "empty":
                self._first()
                if self.phone.top() is not self.photos and self.photos in self.phone.stack.pages:
                    self.phone.pop(self.photos)

        def decode_room(self):
            return ROOM, ROOM

        # -- one photo
        def _enter_photo(self):
            if self.photo_page is not None:
                return
            page = self.photo_page = Gtk.Overlay()
            kiteui.add_class(page, "kk-black")
            page.on_left = self._left_photo
            page.over_foot = lambda: self.foot.get_allocated_height() + self.foot.get_margin_bottom() \
                if self.foot.get_visible() else 0
            page.on_back = self._back
            page.quiet_back = False
            page.add(self.image_view)
            self.top_row = OverTop()
            top = self.top_row.row
            self.back_button = km.IconButton("go-previous-symbolic", "Back", self.phone.frame.back, side="start")
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            self.name_words, self.fact_words = km.Label("", use="head"), km.Label("", use="second")
            words.pack_start(self.name_words, False, False, 0)
            words.pack_start(self.fact_words, False, False, 0)
            top.pack_start(self.back_button, False, False, 0)
            top.pack_start(words, True, True, 0)
            self.more_button = km.IconButton("view-more-symbolic", "More", self.more, side="end")
            self.save_button = km.TextButton("Save", self.save)
            self.save_button.set_size_request(metrics.EDGE, metrics.EDGE)       # it stands in a corner
            self.undo_button = km.IconButton("edit-undo-symbolic", "Undo", self.undo)
            self.redo_button = km.IconButton("edit-redo-symbolic", "Redo", self.redo)
            for button in (self.undo_button, self.redo_button, self.save_button, self.more_button):
                button.show_all()
                button.set_no_show_all(True)
                top.pack_start(button, False, False, 0)
            page.add_overlay(self.top_row)
            foot = self.foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.HEAD_GAP, valign=Gtk.Align.END)
            for side in ("start", "end"):
                getattr(foot, "set_margin_" + side)(space.MARGIN)
            page.add_overlay(foot)
            for bar in (self.top_row, foot):
                bar.connect("size-allocate", lambda *_: GLib.idle_add(self._make_room))
            page.connect("draw", self._black)
            from kitemobile.window import StateView
            self.trouble = StateView("failed", "Cannot open this picture", "", "image-missing-symbolic")
            kiteui.add_class(self.trouble, "kk-on-black")
            self.trouble.set_no_show_all(True)
            page.add_overlay(self.trouble)
            page.set_overlay_pass_through(self.trouble, True)
            self.phone.on_fit(self._fit)
            self._bars()
            self._fit()
            self.phone.push(page)
            light(self, True, "kk-see-through")

        def _left_photo(self):
            self.photo_page.remove(self.image_view)
            for child in self.foot.get_children():      # the editing tools are used again for the next photo
                self.foot.remove(child)
            self.photo_page = None
            self.phone.frame.on_fit.remove(self._fit)
            self.editing = False
            light(self, False, "kk-see-through")
            self._reset_document()
            self.kind, self.files, self.index, self.path, self.base = None, [], -1, None, None
            self.image_view.clear()

        def _fit(self):
            top, _right, bottom, _left = self.phone.insets()
            if self.photo_page is not None:
                self.top_row.set_inset(top)
                self.foot.set_margin_bottom(bottom + space.HEAD_GAP)

        def _make_room(self):
            """While a photo is edited its tools cover nothing of it."""
            view = self.image_view
            top = self.top_row.get_allocated_height() if self.editing else 0
            bottom = self.foot.get_allocated_height() + self.foot.get_margin_bottom() if self.editing else 0
            if self.photo_page is not None and (view.get_margin_top(), view.get_margin_bottom()) != (top, bottom):
                view.set_margin_top(top)
                view.set_margin_bottom(bottom)
            return False

        def _black(self, _page, cr):
            if self.editing or not self.image_view.glass:
                cr.set_source_rgb(0, 0, 0)
                cr.paint()
            return False

        def _say_trouble(self):
            for label in self.trouble.get_children()[2:3]:
                label.destroy()
            text = km.Label(self.load_failed or "", lines=4, xalign=0.5)
            text.set_justify(Gtk.Justification.CENTER)
            self.trouble.pack_start(text, False, False, 0)
            text.show()
            self.trouble.show()

        look_bar = None

        def _bars(self):
            """The foot: what can be done with the photo, or the editing tools."""
            for child in self.foot.get_children():
                self.foot.remove(child)
            light(self.foot, self.editing, "kk-editing")
            if not self.editing:
                self.look_bar = ToolBar([
                    ("send-to-symbolic", "Share", lambda: self._saved_first(lambda: share.files(self, [self.path]))),
                    ("document-edit-symbolic", "Edit", lambda: self.edit(True)),
                    ("dialog-information-symbolic", "Details", self.details),
                    ("edit-delete-symbolic", "Delete", self.trash_current)], night=True)
                self.foot.pack_start(self.look_bar, False, False, 0)
            else:
                self.foot.pack_start(self.panel_box, False, False, 0)
                self.foot.pack_start(self.tool_row, False, False, 0)
                self.foot.pack_start(self.edit_row, False, False, 0)
            self.foot.show_all()
            for row in (self.tool_row, self.edit_row):
                row.set_visible(not self.panel_name)
            self.panel_box.set_visible(bool(self.panel_box.get_children()))

        def toggle_bars(self):
            on = not self.top_row.get_visible()
            self.top_row.set_visible(on)
            self.foot.set_visible(on)

        # -- editing
        def _build_colours(self):
            """The editing tools: made once, used for each photo."""
            self.tool_buttons = {}
            row = self.tool_row = Gtk.Box(homogeneous=True)
            kiteui.add_class(row, "kk-tools")
            on_night(row)

            def place(button, image, words):
                column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.SMALL, valign=Gtk.Align.CENTER)
                column.pack_start(image, False, False, 0)
                button.words = km.Label(words, use="hint", xalign=0.5)
                fit_words(button.words)
                column.pack_start(button.words, False, False, 0)
                button.add(column)
                kiteui.add_class(button, "kk-tool")
                row.pack_start(button, True, True, 0)
                return button
            for name, tools in TOOLS:
                image = kiteui.icon_image(tools[0][2], metrics.ICON)
                button = place(Gtk.ToggleButton(), image, name)
                button.image, button.tools = image, tools
                km.set_name(button, name)
                button.connect("toggled", self._tool_tapped)
                self.tool_buttons[name] = button
            self.colour_dot = Gtk.DrawingArea()
            self.colour_dot.set_size_request(metrics.ICON, metrics.ICON)
            self.colour_dot.set_halign(Gtk.Align.CENTER)
            self.colour_dot.set_valign(Gtk.Align.CENTER)
            self.colour_dot.connect("draw", self._draw_dot)
            colour = place(Gtk.Button(), self.colour_dot, "Colour")
            km.set_name(colour, "Colour and line")
            colour.connect("clicked", lambda *_: self.choose_colour())
            self.panel_box = Gtk.Box()
            self.panel_box.set_no_show_all(True)
            self.edit_row = ToolBar([("kite-preview-crop-symbolic", "Crop", self.start_crop),
                                     ("object-rotate-right-symbolic", "Turn", lambda: self.rotate(90)),
                                     ("rotation-allowed-symbolic", "Level", lambda: self.panel("straighten")),
                                     ("kite-preview-adjust-symbolic", "Adjust", lambda: self.panel("adjust")),
                                     ("applications-graphics-symbolic", "Filters", lambda: self.panel("filters"))], night=True)
            self.adjust_scales = [km.Slider(0, low, 100, 1, lambda _v: self._adjust_moved(), name)
                                  for name, low, _tip in self.ADJUST_SLIDERS]
            for scale, (_name, low, _tip) in zip(self.adjust_scales, self.ADJUST_SLIDERS):
                scale.set_has_origin(low == 0)      # less and more: nothing is "full"
            self.filter_buttons = {}
            for name, title, tip in pv.FILTERS:
                button = Gtk.Button()
                column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.SMALL)
                button.image = Gtk.Image()
                button.image.set_size_request(*self.FILTER_THUMB)
                column.pack_start(button.image, False, False, 0)
                column.pack_start(km.Label(title, use="hint", xalign=0.5), False, False, 0)
                button.add(column)
                kiteui.add_class(button, "kk-filter")
                km.set_name(button, "%s: %s" % (title, tip))
                button.connect("clicked", lambda _b, n=name: self._filter_chosen(n))
                self.filter_buttons[name] = button
            most = pv.STRAIGHTEN_MAX
            self.straighten_scale = km.Slider(0, -most, most, 0.1, lambda _v: self._straighten_moved(), "Level")
            self.straighten_scale.set_has_origin(False)
            self.crop_button = self.delete_page_button = Nothing()

        def _draw_dot(self, area, cr):
            r, g, b = pv.hex_to_rgb(self.settings[self.colour_key()])
            size = area.get_allocated_width() / 2.0
            cr.arc(size, size, size - 1, 0, 6.2832)
            cr.set_source_rgb(r, g, b)
            cr.fill_preserve()
            cr.set_source_rgba(0.5, 0.5, 0.5, 0.5)
            cr.set_line_width(1)
            cr.stroke()
            return False

        def edit(self, on):
            if on and (self.base is None or self.failed_picture()):
                return
            self.panel(None)
            self.editing = on
            self.photo_page.quiet_back = on
            if not on:
                self.set_tool(None)
            self.image_view.slide = 0.0
            self.image_view.fit = True
            self._bars()
            self._make_room()
            self.image_view.refit()
            if on:
                self.image_view.queue_draw()
            else:
                self.image_view.again()
            self.phone.back_changed()
            self.update_ui()

        def _tool_tapped(self, button):
            """Into the hand, or out of it; a place with several tools asks for one."""
            if getattr(self, "_tools_busy", False):
                return
            self.panel(None)
            if not button.get_active():
                self.set_tool(None)
            elif len(button.tools) == 1:
                self.set_tool(button.tools[0][0])
            else:
                picked = []

                def pick(tool):
                    picked.append(tool)
                    self.set_tool(tool)
                sheet = km.ActionSheet(self, button.words.get_text(), [(icon, name, lambda t=tool: pick(t))
                                                                       for tool, name, icon in button.tools])

                def nothing():
                    if not picked:
                        self.set_tool(None)
                    return False
                sheet.on_closed = lambda _r: GLib.timeout_add(60, nothing) and None     # (what was picked is told after this)
                sheet.open()

        def set_tool(self, tool):
            super().set_tool(tool)
            self._tools_busy = True
            for button in self.tool_buttons.values():
                mine = next((t for t in button.tools if t[0] == tool), None)
                button.set_active(mine is not None)
                if mine is not None:
                    button.image.set_from_icon_name(mine[2], Gtk.IconSize.BUTTON)
                    button.image.set_pixel_size(metrics.ICON)
            self._tools_busy = False
            self.pdf_view.tool_changed(tool)

        def start_crop(self):
            """A frame a little inside the picture; its corners and edges follow
            the finger."""
            if self.base is None:
                return
            self.panel(None)
            self.set_tool("select")
            self.panel("crop")
            self.shape_crop("free")

        crop_shape = None                       # width to height of the frame, or None: any

        def shape_crop(self, name):
            w, h = self.image_size()
            long = {"free": None, "square": 1.0, "4:3": 4 / 3.0, "16:9": 16 / 9.0}[name]
            self.crop_shape = long and (long if w >= h else 1 / long)
            self.selection = tuple(int(v) for v in pv.frame_of(w, h, self.crop_shape)) if long else \
                (int(w * 0.08), int(h * 0.08), int(w * 0.84), int(h * 0.84))
            self.image_view.queue_draw()

        def panel(self, name):
            """One of the panels over the tools; what the last one changed stays."""
            before, self.panel_name = self.panel_name, None
            if before == "straighten":
                self._straighten_closed()
            elif before in ("adjust", "filters"):
                self._colour_closed()
            elif before == "crop":
                self.crop_shape = None
                if self.tool == "select":
                    self.set_tool(None)
            for child in self.panel_box.get_children():
                for held in (*self.adjust_scales, self.straighten_scale, *self.filter_buttons.values()):
                    if held.get_parent() is not None and held.is_ancestor(child):
                        held.get_parent().remove(held)
                child.destroy()
            for row in (self.tool_row, self.edit_row):      # a panel stands in their place: the photo keeps its room
                row.set_visible(name is None or name == before)
            if name is None or name == before:
                self.panel_box.hide()
                return
            self.panel_name = name
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.HEAD_GAP)
            kiteui.add_class(box, "kk-panel")
            on_night(box)
            done = ("Done", lambda: self.panel(None))
            other = None
            if name == "crop":
                w, h = self.image_size()
                shapes = km.Segmented([("free", "Free"), ("square", "1:1"), ("4:3", "4:3" if w >= h else "3:4"),
                                       ("16:9", "16:9" if w >= h else "9:16")], self.shape_crop, "free", name="Shape")
                kiteui.add_class(shapes, "kk-inside")
                box.pack_start(shapes, False, False, 0)
                done, other = ("Crop", self._crop_now), ("Cancel", lambda: self.panel(None))
            elif name == "straighten":
                box.pack_start(self.straighten_scale, False, False, 0)
                other = ("Reset", lambda: self.straighten_scale.set_value(0))
                self._straighten_opened()
            elif name == "adjust":
                names_ = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
                for (words, _low, _tip), scale in zip(self.ADJUST_SLIDERS, self.adjust_scales):
                    line = Gtk.Box(spacing=space.CARD_GAP)
                    label = km.Label(words, use="second")
                    names_.add_widget(label)
                    line.pack_start(label, False, False, 0)
                    line.pack_start(scale, True, True, 0)
                    box.pack_start(line, False, False, 0)
                other = ("Reset", self._adjust_reset)
                self._colour_opened()
            elif name == "filters":
                strip = Gtk.Box(spacing=space.HEAD_GAP)
                for button in self.filter_buttons.values():
                    strip.pack_start(button, False, False, 0)
                box.pack_start(km.Scroller(strip, horizontal=True), False, False, 0)
                self._colour_opened()
                self._fill_filters()
            line = Gtk.Box(spacing=space.CARD_GAP, homogeneous=True)
            for words, callback, kind in ((*(other or ()), "plain"), (*done, "main")) if other else ((*done, "main"),):
                button = km.BigButton(words, callback, kind=kind)
                line.pack_start(button, True, True, 0)
            box.pack_start(line, False, False, 0)
            self.panel_box.pack_start(box, True, True, 0)
            box.show_all()
            self.panel_box.show()

        def _crop_now(self):
            self.crop()
            self.panel(None)

        def choose_colour(self):
            sheet = km.Sheet(self, "Colour and line")
            key = self.colour_key()
            row = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, max_children_per_line=6,
                              min_children_per_line=4, column_spacing=space.HEAD_GAP, row_spacing=space.HEAD_GAP)
            for name, colour in (pv.HIGHLIGHT_COLOURS if key == "highlight_colour" else pv.MARKUP_COLOURS):
                row.add(Swatch(name, colour, colour == self.settings[key], lambda c=colour: (
                    self._set_setting(key, c), self.colour_dot.queue_draw(), sheet.close())))
            sheet.add(row)
            if self.kind == "image":
                sheet.add(km.Section("Line"), km.Segmented([(w, n) for w, n in zip(pv.MARKUP_WIDTHS, ("Thin", "Medium", "Thick"))],
                                                           lambda w: self._set_setting("markup_width", w),
                                                           self.settings["markup_width"], name="Line"))
            sheet.open()

        # ------------------------------------------- what the laptop's asks --
        def update_ui(self):
            unsaved(self.dirty())
            if self.put_back and self.put_back[0] == self.path and self._there():
                state, self.put_back = self.put_back[1], None
                GLib.idle_add(lambda: (self._unseal() if self.kept["sealed"] else self._put_back(state)) and False)
                return
            self._keep_edits()
            if self.photo_page is not None and self.kind == "image" and self.path:
                self.name_words.set_text("Edit" if self.editing else names.without_extension(called(self.path)))
                facts = ["%d of %d" % (self.index + 1, len(self.files))] if len(self.files) > 1 else []
                w, h = self.image_size()
                if w and not self.failed_picture():
                    facts.append("%d × %d" % (w, h))
                if self.dirty():
                    facts.append("Edited")
                self.fact_words.set_text(" · ".join(facts))
                usable = not self.failed_picture()
                self.undo_button.set_visible(self.editing)
                self.redo_button.set_visible(self.editing)
                self.undo_button.set_sensitive(self.img_hist.can_undo)
                self.redo_button.set_sensitive(self.img_hist.can_redo)
                self.save_button.set_visible(self.editing or self.dirty())
                self.save_button.set_sensitive(self.dirty())
                self.more_button.set_visible(not self.editing)
                self.edit_row.set_sensitive(usable)
                if self.look_bar is not None:
                    self.look_bar.buttons["Edit"].set_sensitive(usable)
            elif self.pdf_page is not None and self.kind == "pdf":
                self.pdf_page.say_page()
            self.set_title(called(self.path) if self.path else "Preview")

        def zoom_changed(self):
            """Nothing says how far it is zoomed: one sees it."""

        def refresh_inspector(self):
            """The details are a page, made when asked for."""

        def show_markup(self, on):
            if not on and self.editing:
                self.edit(False)

        def say(self, text, stay=False):
            """STAY: "Saving…", which is over before it was read, mostly; what follows takes its place."""
            self.phone.snack(text)

        def unsay(self):
            """A snack goes by itself."""

        def notice(self, key, words):
            """The laptop has a line for it under its bars: here it is said once."""
            if words and self.notices.get(key) != words:
                self.phone.snack(words)
            self.notices[key] = words

        def go(self, delta):
            """True when another photo is shown now."""
            if self.kind != "image":
                return super().go(delta)
            n = self.index + delta
            if not 0 <= n < len(self.files):
                return False
            before = self.index
            self.guard(lambda: self.show_image(n))
            if self.index != before:
                self.image_view.arrived()
                return True
            return False

        def _back(self):
            """Back: a panel, the editing, then the photo (asking for what is
            not saved)."""
            if self.panel_name:
                self.panel(None)
                return True
            if self.editing:
                self.edit(False)
                return True
            if self.dirty():
                self.guard(lambda: self.phone.pop())
                return True
            return False

        def ask_save(self):
            answer = {"what": "cancel"}
            sheet = km.Sheet(self, "Keep the changes to “%s”?" % names.without_extension(called(self.path or "Photo")))

            def row(icon, title, second, what, danger=False):
                def pick():
                    answer["what"] = what
                    sheet.close(True)
                return km.Row(title, second, icon=icon, chevron=False, destructive=danger, on_activate=pick)
            card = km.Card(row("document-save-symbolic", "Save", "In place of the file as it was", "save"))
            if self.kind == "image":
                card.add_row(row("edit-copy-symbolic", "Save as a copy", "The file stays as it was", "copy"))
            sheet.add(card, km.Card(row("edit-delete-symbolic", "Throw them away", None, "discard", True)))
            sheet.run()
            what = answer["what"]
            if what == "copy":
                what = "discard" if self.save_copy() else "cancel"
            if what == "discard":               # they are not offered again
                hist = self.img_hist if self.kind == "image" else self.pdf_hist
                hist.reset(hist.state)
                self._forget_edits()
            return what

        def save_copy(self):
            """The picture with its edits beside the file it came from."""
            folder, name = os.path.split(self.path)
            fmt = pv.format_of_path(self.path)
            if fmt not in pv.export_formats("image", writable):
                fmt, name = "png", os.path.splitext(name)[0] + ".png"
            target = os.path.join(folder, names.free_name(name, lambda n: os.path.lexists(os.path.join(folder, n))))
            try:
                self._write_as(target, fmt)
            except (GLib.Error, OSError, cairo.Error, RuntimeError) as e:
                km.message(self, "Could not save the copy", getattr(e, "message", None) or str(e))
                return False
            self.say("Saved as “%s”" % called(target))
            return True

        def _write_as(self, target, fmt):
            write_picture(self.picture_maker()(), target, fmt, self.settings["jpeg_quality"], self.path,
                          pv.touched(self.img_hist.state[0]))

        def export_dialog(self, then=None):
            """Which kind, then its name and place: the laptop's one window has both side by side. THEN() when it was saved
            (save() asks for this where a kind of picture can be read and not written)."""
            if self.kind == "pdf":
                self._pdf_copy(then)
                return
            if self.kind != "image" or self.failed_picture():
                return
            own = pv.format_of_path(self.path)
            sheet, card = km.Sheet(self, "Save as another kind"), km.Card()
            for fmt in pv.export_formats("image", writable):
                if fmt != own:
                    card.add_row(km.Row(pv.format_info(fmt)[1], chevron=False, on_activate=lambda f=fmt: sheet.close(f)))
            sheet.add(card)
            fmt = sheet.run()
            if fmt and self._export_as(fmt) and then is not None:
                then()

        def _pdf_copy(self, then):
            """Beside the file it came from: where a signed one, or one another app changed, must stay as it is."""
            folder, name = os.path.split(self.path)
            name = names.free_name(name, lambda n: os.path.lexists(os.path.join(folder, n)))
            self.export(os.path.join(folder, name), "pdf", self.settings["jpeg_quality"], then)

        def _export_as(self, fmt):
            dialog = Gtk.FileChooserDialog(title="Save as %s" % pv.format_info(fmt)[1], transient_for=self,
                                           action=Gtk.FileChooserAction.SAVE)
            dialog.add_button("Save", Gtk.ResponseType.OK)
            dialog.set_do_overwrite_confirmation(True)
            dialog.set_current_folder(os.path.dirname(self.path))
            dialog.set_current_name(pv.with_extension(os.path.basename(self.path), fmt))
            answer, asked = dialog.run(), dialog.get_filename()
            dialog.destroy()
            if answer != Gtk.ResponseType.OK or not asked:
                return False
            target = pv.with_extension(asked, fmt)
            if not kiteui.confirm_replace(self, asked, target):
                return False
            try:
                self._write_as(target, fmt)
            except (GLib.Error, OSError, cairo.Error, RuntimeError) as e:
                km.message(self, "It could not be saved", getattr(e, "message", None) or str(e))
                return False
            self.say("Saved as “%s”" % called(target))
            return True

        def _saved_first(self, then):
            if self.dirty():
                self.guard(then)
            else:
                then()

        def trash_current(self):
            if self.kind != "image" or not self.path:
                return
            self.throw_away([self.path])

        def throw_away(self, paths, after=None):
            """To the trash at once, with the way back in sight."""
            if self.writing is not None:            # its save would put it there again after it went
                self.writing.append(lambda: self.throw_away(paths, after))
                return
            thrown, gone = [], []
            for path in paths:
                item = away.throw(self, path)
                if item is None:                # it is still there, and so are those after it
                    break
                gone.append(path)
                if item is not True:
                    thrown.append(item)
            paths, files, index = gone, list(self.files), self.index
            if not gone:
                return
            if self.photo_page is not None and self.path in paths:
                self.img_hist.reset(((), pv.ADJUST_NONE))
                left = [f for f in files if f not in paths]
                if left:
                    self.files = left
                    self.show_image(min(index, len(left) - 1))
                    self.image_view.arrived()
                else:
                    self.phone.pop()

            def back():
                for item in thrown:
                    try:
                        trash.restore(item)
                    except OSError as e:
                        km.message(self, "Could not put it back", e.strerror or str(e))
                if self.photo_page is not None and files:
                    self.files = files
                    self.show_image(index)
                    self.image_view.arrived()
                self.photos.reload()
            if thrown:
                self.phone.snack("Moved to the trash" if len(thrown) == 1 else "Moved %d photos to the trash" % len(thrown),
                                 undo=back)
            else:
                self.phone.snack("Deleted")
            if after:
                after()
            elif self.photos in self.phone.stack.pages:
                self.photos.reload()

        # ------------------------------------------------- menus, details --
        def more(self):
            actions = [("document-open-symbolic", "Open with", self._open_with),
                       ("edit-copy-symbolic", "Copy", self.copy),
                       ("document-save-as-symbolic", "Save as another kind", self.export_dialog),
                       ("kite-preview-resize-symbolic", "Resize", self.resize_dialog),
                       ("preferences-desktop-wallpaper-symbolic", "Use as wallpaper", self.set_wallpaper),
                       ("object-flip-horizontal-symbolic", "Flip left to right", lambda: self.flip("h")),
                       ("qr-code-symbolic", "Read a QR code in it", self.read_code)]
            km.ActionSheet(self, called(self.path or "Photo"), actions).open()

        def _open_with(self):
            from . import launch
            launch.open_with([self.path], self, but="kite-preview.desktop")

        def read_code(self):
            """Only when somebody asks: each photo looked at would cost for nothing."""
            from gi.repository import GdkPixbuf
            from kiteqr import find, sheet
            path = self.path

            def work():
                largest = 3000                          # points: more shows no more of a code, and is much memory
                _kind, wide, high = GdkPixbuf.Pixbuf.get_file_info(path)
                if max(wide, high) > largest:
                    return find.in_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(path, largest, largest, True))
                return find.in_pixbuf(GdkPixbuf.Pixbuf.new_from_file(path))

            def done(found):
                if not found:
                    km.message(self, "No QR code found", "It has to be whole in the photo, sharp, and not too small.")
                elif len(found) == 1:
                    sheet.show(self, found[0], self.phone.snack)
                else:
                    from kiteqr import words
                    km.choose(self, "%d codes" % len(found), [(raw, words.parse(raw).title, words.parse(raw).second or None) for raw in found], None,
                              lambda raw: sheet.show(self, raw, self.phone.snack))
            kiteui.run_async(work, done, lambda _e: km.message(self, "The photo cannot be read"))

        def details(self):
            page = km.Page("Details")
            for title, rows in self.inspector_sections():
                if rows:
                    page.add(km.Section(title), km.Card(*(km.Row(name, names.shown(self.place(value) if name == "Folder" else str(value)),
                                                                 lines=3) for name, value in rows)))
            light(self, False, "kk-see-through")
            page.on_left = lambda: light(self, self.photo_page is not None, "kk-see-through")
            self.phone.push(page)

        @staticmethod
        def place(folder):
            """Where a file is, in the phone's words."""
            inside = os.path.relpath(folder, data.HOME)
            if inside == ".":
                return "Phone storage"
            return folder if inside.startswith("..") else " › ".join(["Phone storage", *inside.split(os.sep)])

        # ------------------------------------------------------------ PDF --
        def _enter_pdf(self):
            if self.pdf_page is None:
                self.pdf_page = PdfPage(self)
                self.phone.push(self.pdf_page)

        def text_chosen(self):
            if self.pdf_page is not None:
                self.pdf_page.chosen()

        def draw_dots(self):
            self.colour_dot.queue_draw()

    class PdfPage(FootPage):
        def __init__(self, win):
            super().__init__("", order=("find", "text", "marks"), scroll=False, actions=[
                km.IconButton("system-search-symbolic", "Find", self.find), km.IconButton("view-more-symbolic", "More", self.menu)])
            self.win_, self.view = win, win.pdf_view
            over = Gtk.Overlay()
            over.add(self.view)
            self.curtain = self.view.curtain = Curtain()
            over.add_overlay(self.curtain)
            over.set_overlay_pass_through(self.curtain, True)
            self.over = over
            self.fill(over)
            self.on_left = self._left
            self.on_back = self._back
            self.buttons = {}

        def say_page(self):
            win = self.win_
            n = len(win.pdf_pages())
            self.set_title(names.without_extension(called(win.path)))
            self.set_subtitle("Page %d of %d%s" % (min(self.view.current_page(), n - 1) + 1, n, " · Edited" if win.dirty() else "")
                              if n else "")
            self.quiet_back = win.dirty()

        def _left(self):
            win = self.win_
            self.over.remove(self.view)
            self.view.curtain = None
            win.pdf_page = None
            win._reset_document()
            win.kind, win.path, win.sources, win.files = None, None, [], []
            self.view.drop_cache()

        def _back(self):
            win = self.win_
            for name in ("find", "marks"):
                if name in self.bars:
                    self._close(name)
                    return True
            if win.dirty():
                win.guard(lambda: win.phone.pop())
                return True
            return False

        def _close(self, name):
            self.foot_bar(name, None)
            if name == "find":
                win = self.win_
                win.search_token += 1
                win.search_hits, win.search_index = [], -1
                self.view.area.queue_draw()
            else:
                self.win_.set_tool(None)

        # -- find
        def find(self):
            if "find" in self.bars:
                self._close("find")
                return
            win = self.win_
            field = win.find_entry = km.SearchField("Find in the document", win.search)
            field.set_width_chars(4)
            field.connect("activate", lambda *_: win.step_search(1))
            row = Gtk.Box(spacing=space.SMALL)
            kiteui.add_class(row, "kk-tools", "kk-find")
            from kitemobile import glass
            glass.behind(row, glass.Glass(metrics.ROUND))
            win.find_count = km.Label("", use="hint", xalign=0.5)
            win.find_count.set_width_chars(7)
            row.pack_start(field, True, True, 0)
            row.pack_start(win.find_count, False, False, 0)
            row.pack_start(km.IconButton("go-up-symbolic", "The one before", lambda: win.step_search(-1)), False, False, 0)
            row.pack_start(km.IconButton("go-down-symbolic", "The next one", lambda: win.step_search(1)), False, False, 0)
            self.foot_bar("find", row)
            focus_soon(field)

        # -- words that were chosen
        def chosen(self):
            win = self.win_
            if win.text_selection is None or win.tool in ("highlight", "underline", "strike"):
                self.foot_bar("text", None)
                return
            text = win.text_selection["text"]
            self.foot_bar("text", Note(None, "“%s”" % " ".join(text.split())[:80], buttons=[
                km.IconButton("edit-copy-symbolic", "Copy", self._copy),
                km.IconButton("kite-preview-highlight-symbolic", "Highlight", lambda: self._mark("highlight")),
                km.IconButton("window-close-symbolic", "Do nothing", self._drop)]))

        def _copy(self):
            self.win_.copy()
            self._drop()

        def _mark(self, kind):
            self.win_.mark_selection(kind)
            self.foot_bar("text", None)

        def _drop(self):
            self.win_.set_text_selection(None)
            self.foot_bar("text", None)

        # -- marks
        def marks(self):
            win = self.win_
            row = Gtk.Box(homogeneous=True)
            kiteui.add_class(row, "kk-tools")
            from kitemobile import glass
            glass.behind(row, glass.Glass(metrics.ROUND))
            self.buttons = {}
            for tool, name, icon in MARKS:
                button = Gtk.ToggleButton()
                button.add(kiteui.icon_image(icon, metrics.ICON))
                kiteui.add_class(button, "kk-tool")
                km.set_name(button, name)
                button.connect("toggled", self._tool, tool)
                self.buttons[tool] = button
                row.pack_start(button, True, True, 0)
            for icon, name, callback in (("edit-undo-symbolic", "Undo", win.undo), ("window-close-symbolic", "Done",
                                                                                    lambda: self._close("marks"))):
                button = Gtk.Button()
                button.add(kiteui.icon_image(icon, metrics.ICON))
                kiteui.add_class(button, "kk-tool")
                km.set_name(button, name)
                button.connect("clicked", lambda _b, c=callback: c())
                row.pack_start(button, True, True, 0)
            self.foot_bar("marks", row)

        def _tool(self, button, tool):
            if button.get_active():
                for name, other in self.buttons.items():
                    if name != tool:
                        other.set_active(False)
                self.win_.set_tool(tool)
            elif self.win_.tool == tool:
                self.win_.set_tool(None)

        def menu(self):
            win = self.win_
            page = self.view.current_page()
            km.ActionSheet(win, called(win.path), [
                ("document-save-symbolic", "Save", win.save, None if win.dirty() else "off"),
                ("send-to-symbolic", "Share", lambda: win._saved_first(lambda: share.files(win, [win.path]))),
                ("kite-preview-highlight-symbolic", "Mark words", self.marks),
                ("go-jump-symbolic", "Go to a page", self.go_to), None,
                ("object-rotate-right-symbolic", "Turn this page", lambda: win.rotate_pages(90, [page])),
                ("edit-delete-symbolic", "Take out this page", lambda: self.take_out(page),
                 None if len(win.pdf_pages()) > 1 else "off"),
                ("dialog-information-symbolic", "Details", win.details)]).open()

        def take_out(self, page):
            self.win_.delete_pages([page])
            self.win_.phone.snack("Page %d is out. It is final when you save." % (page + 1), undo=self.win_.undo)

        def go_to(self):
            count = len(self.win_.pdf_pages())
            text = km.ask_text(self.win_, "Go to a page", "1 to %d" % count, ok="Go", purpose="number")
            if text and text.strip().isdigit():
                self.view.go_to_page(max(0, min(count - 1, int(text) - 1)))
    return PhonePreview


class Swatch(Gtk.Button):
    """A colour to choose, 48 to touch."""

    def __init__(self, name, colour, chosen, on_click):
        super().__init__()
        self.colour, self.chosen = colour, chosen
        area = Gtk.DrawingArea()
        area.set_size_request(metrics.APP, metrics.APP)
        area.set_halign(Gtk.Align.CENTER)
        area.set_valign(Gtk.Align.CENTER)
        area.connect("draw", self._round)
        self.add(area)
        kiteui.add_class(self, "km-icon")
        km.set_name(self, name + (", chosen" if chosen else ""))
        self.connect("clicked", lambda *_: on_click())

    def _round(self, area, cr):
        size = area.get_allocated_width() / 2.0
        rgba = Gdk.RGBA()
        rgba.parse(self.colour)
        if self.chosen:
            found, c = area.get_style_context().lookup_color("kite_accent")
            cr.set_source_rgb(c.red, c.green, c.blue)
            cr.set_line_width(2)
            cr.arc(size, size, size - 1, 0, 6.2832)
            cr.stroke()
        cr.arc(size, size, size - 4, 0, 6.2832)
        cr.set_source_rgb(rgba.red, rgba.green, rgba.blue)
        cr.fill_preserve()
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.4)
        cr.set_line_width(1)
        cr.stroke()
        return False

